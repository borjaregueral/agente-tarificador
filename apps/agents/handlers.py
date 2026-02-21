from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
import logging

from google.adk.events.event_actions import EventActions
from google.genai import types

from apps.shared.cache import get_json, set_json
from apps.shared.clients import fetch_dgt, fetch_mcp
from apps.shared.config import CONFIG
from apps.shared.event_store import add_outbox, append_events, get_engine, new_event
from apps.shared.input_parser import coerce_for_field, parse_user_input
from apps.shared.schemas import EventType
from apps.shared.scoring import score_pure_premium
from apps.shared.state import QUESTION_MAP, merge_state, missing_fields, next_missing_field
from apps.shared.tools import retrieve_snippets_tool
from apps.shared.llm_observability import PerformanceTracker
from apps.shared.circuit_breaker import with_timeout

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def handle_user_input(ctx, user_text: str) -> None:
    """
    Handle user input and update session state.

    NOTE: User input extraction is now handled by the ux_interpreter LLM agent
    in the main planner loop. This function only handles structured input (JSON/key=value)
    and pending field responses.

    The ux_interpreter agent provides superior extraction accuracy using natural language
    understanding instead of fragile regex patterns.
    """
    # Only parse structured input (JSON or key=value format)
    # Free-text extraction is handled by ux_interpreter LLM agent
    updates = parse_user_input(user_text)

    # Handle pending field responses (when user answers a specific question)
    pending = ctx.session.state.get("pending_field")
    if not updates and pending and user_text.strip():
        updates = {pending: coerce_for_field(pending, user_text.strip())}

    # Merge updates into session state
    ctx.session.state = merge_state(ctx.session.state, updates)


async def data_check(ctx) -> dict[str, Any] | None:
    missing = missing_fields(ctx.session.state)
    if not missing:
        ctx.session.state["pending_field"] = None
        return None
    next_field = next_missing_field(ctx.session.state)
    state_delta = {}
    if next_field:
        state_delta["pending_field"] = next_field
        ctx.session.state["pending_field"] = next_field
    question = QUESTION_MAP.get(
        next_field,
        "Necesito completar datos para cotizar. Puedes responder en JSON o key=value.",
    )
    if not ctx.session.state.get("greeted"):
        state_delta["greeted"] = True
        ctx.session.state["greeted"] = True
        question = (
            "Hola, soy el cotizador online de auto de Mutua. "
            f"{question} Puedes responder con una frase."
        )
    event = new_event(
        session_id=ctx.session.id,
        event_type=EventType.MISSING_FIELDS_REQUESTED,
        payload={"missing_fields": missing},
        quote_id=ctx.session.state.get("quote_id"),
    )
    append_events(get_engine(), [event])
    ctx.end_invocation = True
    return {
        "text": question,
        "missing_fields": missing,
        "actions": {"escalate": True, "state_delta": state_delta},
    }


async def dgt_lookup(ctx) -> dict[str, Any]:
    plate_number = ctx.session.state.get("plate_number")
    if not plate_number:
        raise ValueError("plate_number missing")
    cache_key = f"dgt:{plate_number}"
    cached = await get_json(cache_key)
    if cached:
        logger.info(f"DGT cache HIT for plate {plate_number}")
        ctx.session.state = merge_state(
            ctx.session.state,
            {
                "vehicle_segment": cached["segment"],
                "emissions_band": cached["emissions_band"],
                "vehicle_brand": cached["brand"],
                "vehicle_model": cached["model"],
            },
        )
        return {"dgt": cached, "cache": "HIT"}

    with PerformanceTracker("dgt_lookup", {"plate": plate_number, "session_id": ctx.session.id}):
        try:
            dgt = await asyncio.wait_for(
                ctx.agent.run_tool(
                    ctx,
                    "dgt_lookup",
                    lambda: fetch_dgt(
                        plate_number,
                        base_url=ctx.session.state["dgt_base_url"],
                        delay_ms=ctx.session.state.get("dgt_delay_ms"),
                    ),
                ),
                timeout=CONFIG.deps.dgt_timeout_ms / 1000.0,
            )
        except asyncio.TimeoutError:
            logger.warning(
                f"DGT lookup TIMEOUT for plate {plate_number} ({CONFIG.deps.dgt_timeout_ms}ms) — "
                "using defaults, marking quote as pending DGT validation"
            )
            ctx.session.state = merge_state(
                ctx.session.state,
                {
                    "vehicle_segment": ctx.session.state.get("vehicle_segment") or "C",
                    "emissions_band": ctx.session.state.get("emissions_band") or "B",
                    "dgt_validation_pending": True,
                    "dgt_error": "timeout",
                },
            )
            return {"dgt": {"segment": "C", "emissions_band": "B"}, "status": "PENDING_VALIDATION"}
        except Exception as exc:
            logger.warning(
                f"DGT lookup failed for plate {plate_number}: {exc} — "
                "using defaults, marking quote as pending DGT validation"
            )
            ctx.session.state = merge_state(
                ctx.session.state,
                {
                    "vehicle_segment": ctx.session.state.get("vehicle_segment") or "C",
                    "emissions_band": ctx.session.state.get("emissions_band") or "B",
                    "dgt_validation_pending": True,
                    "dgt_error": str(exc),
                },
            )
            return {"dgt": {"segment": "C", "emissions_band": "B"}, "status": "PENDING_VALIDATION"}

        dgt = dgt.result if hasattr(dgt, "result") else dgt
        ctx.session.state = merge_state(
            ctx.session.state,
            {
                "vehicle_segment": dgt.segment,
                "emissions_band": dgt.emissions_band,
                "vehicle_brand": dgt.brand,
                "vehicle_model": dgt.model,
            },
        )
        payload = {
            "plate_number": dgt.plate_number,
            "brand": dgt.brand,
            "model": dgt.model,
            "segment": dgt.segment,
            "emissions_band": dgt.emissions_band,
        }
        await set_json(cache_key, payload, ttl_seconds=3600)
        logger.info(f"DGT lookup SUCCESS for plate {plate_number}: {dgt.brand} {dgt.model}")
        return {"dgt": payload, "cache": "MISS"}


async def mcp_fanout(ctx) -> dict[str, Any]:
    payload = dict(ctx.session.state)
    base_url = ctx.session.state["mcp_base_url"]
    mcp_timeout = CONFIG.deps.mcp_timeout_ms / 1000.0
    try:
        risk_call = ctx.agent.run_tool(
            ctx,
            "mcp_vehicle_risk_model",
            lambda: fetch_mcp(
                "mcp_vehicle_risk_model",
                payload,
                base_url=base_url,
                delay_ms=ctx.session.state.get("mcp_delay_ms"),
            ),
        )
        fraud_call = ctx.agent.run_tool(
            ctx,
            "mcp_fraud_signal_model",
            lambda: fetch_mcp(
                "mcp_fraud_signal_model",
                payload,
                base_url=base_url,
                delay_ms=ctx.session.state.get("mcp_delay_ms"),
            ),
        )
        cross_call = ctx.agent.run_tool(
            ctx,
            "mcp_cross_sell_propensity",
            lambda: fetch_mcp(
                "mcp_cross_sell_propensity",
                payload,
                base_url=base_url,
                delay_ms=ctx.session.state.get("mcp_delay_ms"),
            ),
        )
        risk, fraud, cross = await asyncio.wait_for(
            asyncio.gather(risk_call, fraud_call, cross_call),
            timeout=mcp_timeout,
        )
    except asyncio.TimeoutError:
        logger.warning(
            f"MCP fanout TIMEOUT ({CONFIG.deps.mcp_timeout_ms}ms) — "
            "continuing without external MCP scores (in-process tariff model will be used)"
        )
        ctx.session.state = merge_state(
            ctx.session.state,
            {"mcp_fanout_pending": True, "mcp_fanout_error": "timeout"},
        )
        return {"mcp": {"status": "PENDING"}, "reason": "timeout"}
    except Exception as exc:
        logger.warning(
            f"MCP fanout failed: {exc} — "
            "continuing without external MCP scores (in-process tariff model will be used)"
        )
        ctx.session.state = merge_state(
            ctx.session.state,
            {"mcp_fanout_pending": True, "mcp_fanout_error": str(exc)},
        )
        return {"mcp": {"status": "PENDING"}}
    risk = risk.result if hasattr(risk, "result") else risk
    fraud = fraud.result if hasattr(fraud, "result") else fraud
    cross = cross.result if hasattr(cross, "result") else cross
    ctx.session.state = merge_state(
        ctx.session.state,
        {
            "mcp_vehicle_risk": risk,
            "mcp_fraud_signal": fraud,
            "mcp_cross_sell": cross,
        },
    )
    return {"mcp": {"risk": risk, "fraud": fraud, "cross_sell": cross}}


async def underwriting(ctx) -> dict[str, Any]:
    if ctx.session.state.get("dependency_failed"):
        return None
    declined = ctx.session.state.get("claims_count_last3y", 0) >= 5
    ctx.session.state = merge_state(ctx.session.state, {"uw_declined": declined})
    return {"underwriting": {"declined": declined}}


async def dependency_gate(ctx) -> dict[str, Any] | None:
    dependency = ctx.session.state.get("dependency_failed")
    if not dependency:
        return None
    event = new_event(
        session_id=ctx.session.id,
        event_type=EventType.DEPENDENCY_FAILED,
        payload={"dependency": dependency, "error": ctx.session.state.get("dependency_error")},
        quote_id=ctx.session.state.get("quote_id"),
    )
    append_events(get_engine(), [event])
    ctx.end_invocation = True
    return {
        "text": "No puedo cotizar ahora: dependencia no disponible.",
        "status": "DEPENDENCY_UNAVAILABLE",
        "dependency": dependency,
        "actions": {"escalate": True},
    }


async def pricing_model(ctx) -> dict[str, Any]:
    if ctx.session.state.get("dependency_failed"):
        return None
    if ctx.session.state.get("uw_declined"):
        return {"pricing": {"status": "DECLINED"}}

    with PerformanceTracker("pricing_model", {"session_id": ctx.session.id}):
        features = dict(ctx.session.state)
        pure_premium, decomposition = score_pure_premium(features)
        base = max(pure_premium * 1.2, 150.0)
        ctx.session.state = merge_state(
            ctx.session.state,
            {"pure_premium": pure_premium, "base_premium": base},
        )

    logger.info(f"Pricing calculated: base={base:.2f}, pure={pure_premium:.2f}, session={ctx.session.id}")
    return {"pricing": {"pure_premium": pure_premium, "base_premium": base, **decomposition}}


async def discounts(ctx) -> dict[str, Any]:
    if ctx.session.state.get("dependency_failed"):
        return None
    base = ctx.session.state.get("base_premium", 0.0)
    discount = 0.0
    if ctx.session.state.get("loyalty_tier") == "gold":
        discount += 0.08
    if ctx.session.state.get("garage_profile") == "private":
        discount += 0.04
    discounted = base * (1.0 - discount)
    ctx.session.state = merge_state(
        ctx.session.state,
        {"discounts": {"loyalty": discount}, "total_premium": discounted},
    )
    return {"discounts": {"rate": discount, "total": discounted}}


async def offers(ctx) -> dict[str, Any]:
    if ctx.session.state.get("dependency_failed"):
        return None
    from apps.shared.spanish_tariff_model import calculate_spanish_offers

    total = ctx.session.state.get("total_premium", 0.0)
    # Use Spanish market offers (RC Básico, Terceros Ampliado, Todo Riesgo)
    offers = calculate_spanish_offers(total)
    ctx.session.state = merge_state(ctx.session.state, {"offers": offers})
    return {"offers": offers}


async def commit_events(ctx) -> dict[str, Any]:
    if ctx.session.state.get("dependency_failed"):
        return {"status": "DEPENDENCY_UNAVAILABLE"}
    engine = get_engine()
    quote_id = ctx.session.state.get("quote_id") or uuid4()
    ctx.session.state = merge_state(ctx.session.state, {"quote_id": quote_id})
    payload = {
        "quote_id": str(quote_id),
        "ts": _now(),
        "base_premium": ctx.session.state.get("base_premium"),
        "total_premium": ctx.session.state.get("total_premium"),
        "offers": ctx.session.state.get("offers"),
    }
    event = new_event(
        session_id=ctx.session.id,
        event_type=EventType.QUOTE_COMPUTED,
        payload=payload,
        quote_id=quote_id,
    )
    append_events(engine, [event])
    add_outbox(engine, "quote.computed.v1", {"quote_id": str(quote_id)})
    ctx.end_invocation = True
    total_premium = ctx.session.state.get("total_premium") or 0.0
    offers = ctx.session.state.get("offers") or []
    offers_line = ", ".join(f'{offer["name"]} {offer["premium"]}€' for offer in offers)
    text = f"Listo. Prima estimada: {total_premium:.2f}€ al año."
    if offers_line:
        text = f"{text} Opciones: {offers_line}."
    return {
        "text": text,
        "quote_id": str(quote_id),
        "status": "QUOTE_COMPUTED",
        "payload": payload,
        "actions": {"escalate": True},
    }


async def commercial_copy(ctx) -> dict[str, Any]:
    snippets = await ctx.agent.run_adk_tool(
        ctx, retrieve_snippets_tool, {"query": "argumentario auto online", "top_k": 3}
    )
    items = snippets.result if hasattr(snippets, "result") else snippets
    copy_text = " ".join(item.get("text", "") for item in items)
    return {"commercial_copy": copy_text, "snippets": items}
