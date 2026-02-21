"""
Enhanced Handlers with MCP Integration and Persistent Storage

These handlers replace the basic pricing logic with sophisticated MCP-based
tariff building and user profile persistence.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4, UUID

from apps.mcp.tariff_mcp_server import tariff_mcp_server
from apps.shared.cache import get_json, set_json
from apps.shared.config import CONFIG
from apps.shared.config_loader import get_config_loader
from apps.shared.event_store import add_outbox, append_events, get_engine, new_event
from apps.shared.schemas import EventType
from apps.shared.state import QUESTION_MAP, merge_state, missing_fields, next_missing_field
from apps.shared.user_profiles import (
    ensure_user_profile_schema,
    get_or_create_user_profile,
    update_user_profile,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def enhanced_data_check(ctx) -> dict[str, Any] | None:
    """
    Enhanced data check with persistent user profile storage.

    Checks if user has an existing profile and only asks for missing data.
    """
    engine = get_engine()

    # Run blocking DB operations in executor to avoid blocking event loop
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, ensure_user_profile_schema, engine)

    # Get or create user profile
    user_email = ctx.session.state.get("email")
    user_phone = ctx.session.state.get("phone")
    user_id_str = ctx.session.state.get("user_id")
    user_id = UUID(user_id_str) if user_id_str else None

    user_profile = await loop.run_in_executor(
        None,
        get_or_create_user_profile,
        engine,
        user_email,
        user_phone,
        user_id,
    )

    # Store user_id in session
    ctx.session.state["user_id"] = user_profile["user_id"]

    # Merge profile data into session state
    if user_profile["profile_data"]:
        ctx.session.state = merge_state(ctx.session.state, user_profile["profile_data"])

    # Check for missing fields using the CURRENT session state (not historical profile).
    # profile_data only reflects past quotes; this session may have already collected fields
    # via comercial_intake / ux_interpreter or the pending_field pre-processor in main.py.
    missing = missing_fields(ctx.session.state)

    if not missing:
        ctx.session.state["pending_field"] = None

        # Log returning user
        if user_profile["is_returning"]:
            event = new_event(
                session_id=ctx.session.id,
                event_type=EventType.USER_MESSAGE_RECEIVED,
                payload={
                    "event": "returning_user",
                    "quote_count": user_profile["quote_count"],
                    "last_quote_id": user_profile.get("last_quote_id"),
                },
                quote_id=ctx.session.state.get("quote_id"),
            )
            await loop.run_in_executor(None, append_events, engine, [event])

        return None  # All data complete, proceed to pricing

    # Ask for next missing field
    next_field = next_missing_field(ctx.session.state)
    state_delta = {}

    if next_field:
        state_delta["pending_field"] = next_field
        ctx.session.state["pending_field"] = next_field

    question = QUESTION_MAP.get(next_field, "Necesito más datos para cotizar.")

    # Personalized greeting for returning users
    if not ctx.session.state.get("greeted"):
        state_delta["greeted"] = True
        ctx.session.state["greeted"] = True

        if user_profile["is_returning"]:
            question = (
                f"¡Bienvenido de nuevo! Veo que ya cotizaste con nosotros {user_profile['quote_count']} veces. "
                f"Solo necesito confirmar: {question}"
            )
        else:
            question = (
                "Hola, soy tu asistente de cotización de seguros de auto. "
                f"{question} Puedes responder de forma natural."
            )

    event = new_event(
        session_id=ctx.session.id,
        event_type=EventType.MISSING_FIELDS_REQUESTED,
        payload={"missing_fields": missing, "is_returning": user_profile["is_returning"]},
        quote_id=ctx.session.state.get("quote_id"),
    )
    await loop.run_in_executor(None, append_events, engine, [event])

    ctx.end_invocation = True
    return {
        "text": question,
        "missing_fields": missing,
        "actions": {"escalate": True, "state_delta": state_delta},
    }


async def mcp_enhanced_pricing(ctx) -> dict[str, Any]:
    """
    Enhanced pricing using MCP server with multi-model risk scoring
    and dynamic premium calculation.
    """
    if ctx.session.state.get("dependency_failed"):
        return None
    if ctx.session.state.get("uw_declined"):
        return {"pricing": {"status": "DECLINED"}}

    # Prepare data for MCP tools
    driver_profile = {
        "driver_age": ctx.session.state.get("driver_age"),
        "years_license": ctx.session.state.get("years_license"),
        "claims_count_last3y": ctx.session.state.get("claims_count_last3y", 0),
        "loyalty_tier": ctx.session.state.get("loyalty_tier", "new"),
    }

    vehicle_data = {
        "vehicle_age": ctx.session.state.get("vehicle_age"),
        "vehicle_segment": ctx.session.state.get("vehicle_segment", "B"),
        "fuel_type": ctx.session.state.get("fuel_type"),
        "annual_mileage": ctx.session.state.get("annual_mileage"),
        "garage_profile": ctx.session.state.get("garage_profile"),
        "usage_type": ctx.session.state.get("usage_type"),
        "postal_zone": ctx.session.state.get("postal_zone"),
        "payment_frequency": ctx.session.state.get("payment_frequency"),
        "emissions_band": ctx.session.state.get("emissions_band"),
    }

    # Step 1: Multi-Model Risk Scoring
    risk_result = await tariff_mcp_server.execute_tool(
        "multi_model_risk_score",
        {
            "driver_profile": driver_profile,
            "vehicle_data": vehicle_data,
            "historical_claims": [],  # TODO: Load from history
            "telematics_data": ctx.session.state.get("telematics_data"),
        },
        session_id=str(ctx.session.id),
    )

    if not risk_result["success"]:
        return {"pricing": {"error": risk_result.get("error")}}

    risk_scores = risk_result["result"]

    # Load market conditions from database configuration
    config = get_config_loader()
    market_config = config.get_model_config('market_conditions', 'latest')

    # Step 2: Dynamic Premium Calculation
    pricing_result = await tariff_mcp_server.execute_tool(
        "calculate_dynamic_premium",
        {
            "features": {**driver_profile, **vehicle_data},
            "risk_scores": risk_scores,
            "market_conditions": market_config,
        },
        session_id=str(ctx.session.id),
    )

    if not pricing_result["success"]:
        return {"pricing": {"error": pricing_result.get("error")}}

    pricing_data = pricing_result["result"]

    # Store in session
    ctx.session.state = merge_state(
        ctx.session.state,
        {
            "risk_scores": risk_scores,
            "base_premium": pricing_data["base_premium"],
            "risk_adjusted_premium": pricing_data["risk_adjusted_premium"],
            "pricing_breakdown": pricing_data,
        },
    )

    return {
        "pricing": {
            "base_premium": pricing_data["base_premium"],
            "risk_adjusted_premium": pricing_data["risk_adjusted_premium"],
            "risk_category": risk_scores["risk_category"],
            "model_scores": risk_scores["model_scores"],
            "audit_id": pricing_result["audit_id"],
        }
    }


async def mcp_smart_discounts(ctx) -> dict[str, Any]:
    """
    Apply smart discounts using MCP server
    """
    if ctx.session.state.get("dependency_failed"):
        return None

    base_premium = ctx.session.state.get("risk_adjusted_premium", 0.0)

    # Prepare user profile for discount calculation
    user_profile = {
        "loyalty_tier": ctx.session.state.get("loyalty_tier", "new"),
        "fuel_type": ctx.session.state.get("fuel_type"),
        "garage_profile": ctx.session.state.get("garage_profile"),
        "vehicle_features": ctx.session.state.get("vehicle_features", []),
        "telematics_behavior": ctx.session.state.get("telematics_behavior"),
        "existing_products": ctx.session.state.get("existing_products", []),
    }

    discount_result = await tariff_mcp_server.execute_tool(
        "apply_smart_discounts",
        {"base_premium": base_premium, "user_profile": user_profile},
        session_id=str(ctx.session.id),
    )

    if not discount_result["success"]:
        return {"discounts": {"error": discount_result.get("error")}}

    discount_data = discount_result["result"]

    ctx.session.state = merge_state(
        ctx.session.state,
        {
            "total_premium": discount_data["final_premium"],
            "discount_details": discount_data,
        },
    )

    return {
        "discounts": {
            "total_discount_rate": discount_data["total_discount_rate"],
            "discount_amount": discount_data["discount_amount"],
            "final_premium": discount_data["final_premium"],
            "applied_discounts": discount_data["applied_discounts"],
        }
    }


async def mcp_enhanced_commit(ctx) -> dict[str, Any]:
    """
    Enhanced commit with explainability and user profile updates
    """
    if ctx.session.state.get("dependency_failed"):
        return {"status": "DEPENDENCY_UNAVAILABLE"}

    engine = get_engine()
    quote_id = ctx.session.state.get("quote_id") or uuid4()
    ctx.session.state = merge_state(ctx.session.state, {"quote_id": quote_id})

    # Generate explanation using MCP
    explanation_result = await tariff_mcp_server.execute_tool(
        "generate_explanation",
        {
            "quote_data": dict(ctx.session.state),
            "pricing_breakdown": ctx.session.state.get("pricing_breakdown", {}),
        },
        session_id=str(ctx.session.id),
    )

    explanation = None
    if explanation_result["success"]:
        explanation = explanation_result["result"]["explanation_text"]
        ctx.session.state["explanation"] = explanation

    # Calculate age price variation for compliance check
    base_premium = ctx.session.state.get("base_premium", 0.0)
    risk_adjusted = ctx.session.state.get("risk_adjusted_premium", 0.0)
    age_variation = abs(risk_adjusted - base_premium) / base_premium if base_premium > 0 else 0.0

    # Regulatory compliance check
    compliance_result = await tariff_mcp_server.execute_tool(
        "compliance_validation",
        {
            "pricing_decision": {
                "factors_used": list(ctx.session.state.keys()),
                "age_price_variation": age_variation,
                "has_explanation": explanation is not None,
                "gdpr_compliant": True,
            },
            "jurisdiction": "spain",
        },
        session_id=str(ctx.session.id),
    )

    if not compliance_result["success"] or not compliance_result["result"]["compliant"]:
        # Log compliance failure
        print(f"⚠️  Compliance check failed: {compliance_result.get('result', {})}")

    # Update user profile with collected data
    user_id = UUID(ctx.session.state["user_id"])
    profile_updates = {
        k: v
        for k, v in ctx.session.state.items()
        if k
        in [
            "driver_age",
            "years_license",
            "postal_zone",
            "annual_mileage",
            "vehicle_age",
            "fuel_type",
            "claims_count_last3y",
            "loyalty_tier",
            "garage_profile",
            "usage_type",
            "payment_frequency",
            "plate_number",
        ]
    }

    # Update user profile in executor to avoid blocking
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, update_user_profile, engine, user_id, profile_updates, quote_id)

    # Save quote event
    total_premium = ctx.session.state.get("total_premium") or 0.0
    offers = ctx.session.state.get("offers") or []

    payload = {
        "quote_id": str(quote_id),
        "user_id": str(user_id),
        "ts": _now(),
        "base_premium": ctx.session.state.get("base_premium"),
        "total_premium": total_premium,
        "offers": offers,
        "explanation": explanation,
        "risk_scores": ctx.session.state.get("risk_scores"),
        "compliance": compliance_result.get("result") if compliance_result["success"] else None,
    }

    event = new_event(
        session_id=ctx.session.id,
        event_type=EventType.QUOTE_COMPUTED,
        payload=payload,
        quote_id=quote_id,
    )
    # Run DB operations in executor
    loop2 = asyncio.get_event_loop()
    await loop2.run_in_executor(None, append_events, engine, [event])
    await loop2.run_in_executor(None, add_outbox, engine, "quote.computed.v1", {"quote_id": str(quote_id), "user_id": str(user_id)})

    # Store initial UI payload and basic commercial copy immediately (before worker enhances it)
    from apps.shared.payload_store import upsert_ui_payload, upsert_commercial_copy, upsert_nba_payload

    basic_ui_payload = {
        "ui_version": "v1",
        "generated_at": _now(),
        "quote_summary": {
            "total_premium": total_premium,
            "offers": offers,
            "explanation": explanation,
        },
        "status": "initial",
    }

    basic_commercial_copy = (
        f"¡Tu seguro de auto con Mutua está listo!\n\n"
        f"Prima total: {total_premium:.2f}€/año\n\n"
        f"Hemos calculado tu tarifa personalizada teniendo en cuenta tu perfil de conductor "
        f"y las características de tu vehículo. "
        f"{'Esta prima incluye descuentos por fidelidad. ' if ctx.session.state.get('loyalty_tier') != 'nuevo' else ''}"
        f"Elige la opción que mejor se adapte a tus necesidades.\n\n"
        f"El worker generará un copy comercial más completo en breve."
    )

    # Load NBA configuration from database
    config = get_config_loader()
    nba_config = config.get_model_config('nba_defaults', 'latest')

    basic_nba_payload = {
        "next_best_action": "review_quote",
        "confidence": nba_config.get('default_confidence', 0.85),
        "status": "initial",
    }

    # Store immediately for quick UI display
    await loop2.run_in_executor(None, upsert_ui_payload, quote_id, basic_ui_payload)
    await loop2.run_in_executor(None, upsert_commercial_copy, quote_id, basic_commercial_copy)
    await loop2.run_in_executor(None, upsert_nba_payload, quote_id, basic_nba_payload)

    ctx.end_invocation = True

    # Format response with explanation
    offers_line = ", ".join(f'{offer["name"]} {offer["premium"]}€' for offer in offers)

    if ctx.session.state.get("dgt_validation_pending"):
        text = (
            f"⚠️ Prima estimada (pendiente validación matrícula DGT): {total_premium:.2f}€/año.\n"
            f"No hemos podido consultar los datos del vehículo en el registro de la DGT en este momento. "
            f"Las cifras son orientativas con un perfil de vehículo estándar. "
            f"Confirmaremos la tarifa definitiva en cuanto validemos la matrícula."
        )
    else:
        text = f"✅ Listo! Tu prima es {total_premium:.2f}€/año."

    if offers_line:
        text = f"{text}\n\n📋 Opciones: {offers_line}."

    if explanation:
        text = f"{text}\n\n{explanation}"

    return {
        "text": text,
        "quote_id": str(quote_id),
        "status": "QUOTE_COMPUTED",
        "payload": payload,
        "actions": {"escalate": True},
    }
