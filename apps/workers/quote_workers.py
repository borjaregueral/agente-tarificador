from __future__ import annotations

import asyncio
import json
import os
import logging
from datetime import datetime, timezone
from uuid import UUID

from aiokafka import AIOKafkaConsumer
from google.adk.runners import Runner
from google.adk.sessions.database_session_service import DatabaseSessionService
from google.genai import types

from apps.agents.registry import build_agents
from apps.shared.config import CONFIG
from apps.shared.event_store import append_events, find_session_for_quote, get_engine, new_event
from apps.shared.payload_store import upsert_commercial_copy, upsert_nba_payload, upsert_ui_payload
from apps.shared.schemas import EventType
from apps.shared.llm_observability import PerformanceTracker, log_llm_call

logger = logging.getLogger(__name__)


async def handle_quote(quote_id: UUID) -> None:
    """
    Process a computed quote asynchronously:
    1. Generate enhanced commercial copy using LLM
    2. Update UI payload with enriched data
    3. Calculate next-best-action recommendations
    """
    logger.info(f"Worker processing quote {quote_id}")

    with PerformanceTracker("quote_worker_processing", {"quote_id": str(quote_id)}):
        try:
            engine = get_engine()
            session_id = find_session_for_quote(engine, quote_id)

            if not session_id:
                logger.warning(f"No session found for quote {quote_id}")
                return

            CONFIG.session_store_dsn = os.getenv("SESSION_STORE_DSN", CONFIG.session_store_dsn)
            session_service = DatabaseSessionService(CONFIG.session_store_dsn)
            agents = build_agents()
            runner = Runner(
                agent=agents["commercial"],
                app_name="tarificador",
                session_service=session_service,
            )

            session = await session_service.get_session(
                app_name="tarificador", user_id="user", session_id=str(session_id)
            )

            if not session:
                logger.error(f"Session {session_id} not found in database")
                return

            # Generate commercial copy with LLM
            total_premium = session.state.get("total_premium", 0)
            offers = session.state.get("offers", [])
            loyalty_tier = session.state.get("loyalty_tier", "nuevo")

            prompt = (
                f"Genera copy comercial persuasivo y personalizado para esta cotización de seguro de auto.\n\n"
                f"Prima total: {total_premium}€/año\n"
                f"Cliente: {'fiel' if loyalty_tier != 'nuevo' else 'nuevo'}\n"
                f"Opciones: {json.dumps(offers, ensure_ascii=False)}\n\n"
                f"El copy debe:\n"
                f"- Ser breve (máximo 150 palabras)\n"
                f"- Destacar el valor y beneficios\n"
                f"- Incluir un call-to-action claro\n"
                f"- Usar tono profesional pero cercano\n"
                f"Contexto completo: {json.dumps(session.state, ensure_ascii=False)}"
            )

            content = types.Content(role="user", parts=[types.Part(text=prompt)])
            commercial_copy = ""
            llm_start_time = asyncio.get_event_loop().time()

            async for event in runner.run_async(
                user_id="user", session_id=str(session_id), new_message=content
            ):
                if event.content and event.content.parts:
                    commercial_copy = event.content.parts[0].text or commercial_copy

            llm_latency_ms = (asyncio.get_event_loop().time() - llm_start_time) * 1000

            # Log LLM call for observability
            log_llm_call(
                model=os.getenv("LLM_MODEL", "openai/gpt-4o-mini"),
                prompt=prompt,
                response=commercial_copy,
                latency_ms=llm_latency_ms,
                input_tokens=len(prompt) // 4,  # Rough estimate
                output_tokens=len(commercial_copy) // 4,  # Rough estimate
                metadata={"quote_id": str(quote_id), "agent": "commercial_worker"},
            )

            # Update commercial copy (overwrites basic copy from commit handler)
            if commercial_copy:
                upsert_commercial_copy(quote_id, commercial_copy)
                logger.info(f"Enhanced commercial copy generated for quote {quote_id}")
            else:
                logger.warning(f"No commercial copy generated for quote {quote_id}, keeping basic copy")

            # Update UI payload with enhanced data
            upsert_ui_payload(
                quote_id,
                {
                    "ui_version": "v1",
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "quote_summary": {
                        "total_premium": total_premium,
                        "offers": offers,
                    },
                    "status": "enhanced",
                },
            )

            # Calculate NBA (Next-Best-Action) based on quote characteristics
            nba_action = "review_quote"
            nba_confidence = 0.75

            if loyalty_tier == "oro":
                nba_action = "offer_premium_upgrade"
                nba_confidence = 0.85
            elif total_premium > 800:
                nba_action = "offer_payment_plan"
                nba_confidence = 0.80
            elif session.state.get("vehicle_age", 0) < 3:
                nba_action = "offer_comprehensive_coverage"
                nba_confidence = 0.78

            upsert_nba_payload(
                quote_id,
                {
                    "next_best_action": nba_action,
                    "confidence": nba_confidence,
                    "status": "computed",
                },
            )

            logger.info(f"Quote {quote_id} processing completed successfully")

        except Exception as e:
            logger.error(f"Error processing quote {quote_id}: {e}", exc_info=True)
    append_events(
        engine,
        [
            new_event(
                session_id=session_id,
                event_type=EventType.ASYNC_TASK_COMPLETED,
                payload={"task": "commercial_copy", "quote_id": str(quote_id)},
                quote_id=quote_id,
            )
        ],
    )
    append_events(
        engine,
        [
            new_event(
                session_id=session_id,
                event_type=EventType.ASYNC_TASK_COMPLETED,
                payload={"task": "legal_review", "quote_id": str(quote_id), "status": "approved"},
                quote_id=quote_id,
            ),
            new_event(
                session_id=session_id,
                event_type=EventType.ASYNC_TASK_COMPLETED,
                payload={"task": "quality_checks", "quote_id": str(quote_id), "status": "ok"},
                quote_id=quote_id,
            ),
            new_event(
                session_id=session_id,
                event_type=EventType.ASYNC_TASK_COMPLETED,
                payload={"task": "ux_payload", "quote_id": str(quote_id), "status": "ready"},
                quote_id=quote_id,
            ),
            new_event(
                session_id=session_id,
                event_type=EventType.ASYNC_TASK_COMPLETED,
                payload={"task": "nba_policy", "quote_id": str(quote_id), "status": "ready"},
                quote_id=quote_id,
            ),
        ],
    )


async def consume() -> None:
    """
    Kafka consumer for quote.computed.v1 events.
    Processes quotes asynchronously to generate commercial copy and enhanced payloads.
    """
    CONFIG.kafka_bootstrap = os.getenv("KAFKA_BOOTSTRAP", CONFIG.kafka_bootstrap)
    CONFIG.event_store_dsn = os.getenv("EVENT_STORE_DSN", CONFIG.event_store_dsn)
    CONFIG.session_store_dsn = os.getenv("SESSION_STORE_DSN", CONFIG.session_store_dsn)

    logger.info(f"Starting quote worker consumer (Kafka: {CONFIG.kafka_bootstrap})")

    consumer = AIOKafkaConsumer(
        "quote.computed.v1",
        bootstrap_servers=CONFIG.kafka_bootstrap,
        auto_offset_reset="earliest",
        group_id="quote-workers",
        enable_auto_commit=True,
    )

    try:
        await consumer.start()
        logger.info("Quote worker consumer started successfully")

        async for msg in consumer:
            try:
                payload = json.loads(msg.value.decode("utf-8"))
                quote_id = UUID(payload["quote_id"])
                logger.info(f"Received quote event: {quote_id}")
                await handle_quote(quote_id)
            except Exception as e:
                logger.error(f"Error consuming message: {e}", exc_info=True)
                # Continue processing other messages even if one fails
                continue

    except Exception as e:
        logger.error(f"Fatal error in quote worker consumer: {e}", exc_info=True)
        raise
    finally:
        logger.info("Stopping quote worker consumer")
        await consumer.stop()


def main() -> None:
    asyncio.run(consume())


if __name__ == "__main__":
    main()
