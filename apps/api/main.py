from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncGenerator
from uuid import UUID, uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from google.adk.runners import Runner, RunConfig
from google.adk.events.event import Event
from google.adk.events.event_actions import EventActions
from google.adk.agents.live_request_queue import LiveRequestQueue
from google.adk.sessions.database_session_service import DatabaseSessionService
from google.genai import types
from sse_starlette.sse import EventSourceResponse

from apps.agents.registry import build_agents
from apps.agents.orchestrator import init_orchestrator, get_orchestrator
from apps.agents.team_coordinators import (
    UXTeamCoordinator,
    ActuarialTeamCoordinator,
    ITTeamCoordinator,
    AnalyticsTeamCoordinator,
)
from apps.api.event_bus import EventBus
from apps.shared.config import CONFIG
from apps.shared.event_store import append_events, ensure_schema, get_engine, new_event
from apps.shared.input_parser import coerce_for_field, parse_user_input
from apps.shared.state import missing_fields
from apps.shared.schemas import EventType
from apps.api.metrics import metrics_endpoint, metrics_middleware, llm_metrics_json
from apps.api.telemetry import setup_tracing
from apps.shared.payload_store import fetch_payloads
from apps.api.fake_dependencies import router as fake_router

# Load environment variables from .env file
load_dotenv()

# Setup logging
import logging
from pathlib import Path

# Create logs directory if it doesn't exist
Path("logs").mkdir(exist_ok=True)

# Basic logging configuration
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)s | %(name)s:%(lineno)d | %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('logs/api.log', encoding='utf-8')
    ]
)

# Suppress noisy third-party loggers
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("Starting Tarificador API")

    try:
        ensure_schema(get_engine())
        logger.info("✓ Database schema initialized")
    except Exception as e:
        logger.warning(f"⚠ Warning: Could not initialize database: {e}")
        logger.warning("  Make sure PostgreSQL is running and accessible")

    setup_tracing(app)
    logger.info("✓ Tracing configured")

    # Initialize ConfigurationLoader (must happen before building agents)
    try:
        from apps.shared.config_loader import init_config_loader
        from apps.shared.event_store import get_engine as get_db_engine
        init_config_loader(get_db_engine())
        logger.info("✓ ConfigurationLoader initialized")

        # Initialize MCP server resources (deferred from module-level)
        from apps.mcp.tariff_mcp_server import tariff_mcp_server
        tariff_mcp_server.init_resources()
        logger.info("✓ MCP server resources initialized from database")
    except Exception as e:
        logger.warning(f"⚠ Warning: Could not initialize ConfigurationLoader: {e}")

    # Preload ML models for performance
    try:
        from apps.shared.scoring import load_models
        load_models()
        logger.info("✓ ML models preloaded and cached")
    except Exception as e:
        logger.warning(f"⚠ Warning: Could not preload ML models: {e}")

    # Build agents and runner (after config_loader is ready)
    global agents, runner
    try:
        agents = build_agents()
        runner = Runner(
            agent=agents["planner"],
            app_name=APP_NAME,
            session_service=session_service,
        )
        logger.info("✓ Agents built and runner initialized")
    except Exception as e:
        logger.warning(f"⚠ Warning: Could not build agents: {e}")

    # Initialize orchestrator with team coordinators
    try:
        orchestrator = init_orchestrator()

        orchestrator.register_team("ux", UXTeamCoordinator(
            "UX",
            [agents.get("planner")],
        ))
        orchestrator.register_team("actuarial", ActuarialTeamCoordinator(
            "Actuarial",
            [agents.get("planner")],
        ))
        orchestrator.register_team("it", ITTeamCoordinator(
            "IT",
            [agents.get("planner")],
        ))
        orchestrator.register_team("analytics", AnalyticsTeamCoordinator(
            "Analytics",
            [agents.get("planner")],
        ))
        logger.info("✓ PricingOrchestrator initialized with 4 teams")
    except Exception as e:
        logger.warning(f"⚠ Warning: Could not initialize orchestrator: {e}")

    # Initialize StubServiceManager
    try:
        from apps.shared.stub_manager import init_stub_manager
        from apps.shared.config_loader import get_config_loader
        stub_mgr = init_stub_manager(get_config_loader())
        logger.info("✓ StubServiceManager initialized")
    except Exception as e:
        logger.warning(f"⚠ Warning: Could not initialize StubServiceManager: {e}")

    # Log feature flag state
    from apps.shared.feature_flags import flags
    flags.log_active_flags()
    if flags.is_rollback_mode:
        logger.warning("⚠ One or more flags are in ROLLBACK mode: %s", flags.to_dict())

    APP_NAME_VAL = os.getenv("APP_NAME", "tarificador")
    logger.info(f"🚀 Tarificador API started successfully - APP_NAME: {APP_NAME_VAL}")

    yield

    # Shutdown
    logger.info("Shutting down Tarificador API")


app = FastAPI(title="Tarificador ADK PoC", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.middleware("http")(metrics_middleware)
app.include_router(fake_router)

event_bus = EventBus()
_session_locks: dict[str, asyncio.Lock] = {}
CONFIG.otlp_endpoint = os.getenv("OTLP_ENDPOINT", CONFIG.otlp_endpoint)
CONFIG.kafka_bootstrap = os.getenv("KAFKA_BOOTSTRAP", CONFIG.kafka_bootstrap)
CONFIG.redis_url = os.getenv("REDIS_URL", CONFIG.redis_url)
CONFIG.event_store_dsn = os.getenv("EVENT_STORE_DSN", CONFIG.event_store_dsn)
CONFIG.session_store_dsn = os.getenv("SESSION_STORE_DSN", CONFIG.session_store_dsn)

session_service = DatabaseSessionService(CONFIG.session_store_dsn)
APP_NAME = os.getenv("APP_NAME", "tarificador")

# These are initialized during lifespan (after config_loader is ready)
agents: dict = {}
runner: Runner | None = None


@app.post("/v1/sessions")
async def create_session() -> dict[str, Any]:
    session_id = str(uuid4())
    state = {
        "dgt_base_url": os.getenv("DGT_BASE_URL", "http://localhost:8000"),
        "mcp_base_url": os.getenv("MCP_BASE_URL", "http://localhost:8000"),
    }
    session = await session_service.create_session(
        app_name=APP_NAME, user_id="user", session_id=session_id, state=state
    )
    return {"session_id": session.id}


@app.post("/v1/sessions/{session_id}/messages")
async def send_message(session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    if runner is None:
        raise HTTPException(status_code=503, detail="Agent runner not initialized")
    lock = _session_locks.setdefault(session_id, asyncio.Lock())
    async with lock:
        text = payload.get("text", "")
        session = await session_service.get_session(
            app_name=APP_NAME, user_id="user", session_id=session_id
        )
        if not session:
            raise HTTPException(status_code=404, detail="session not found")

        updates = parse_user_input(text)
        pending_field = session.state.get("pending_field")
        if not updates and pending_field and text.strip():
            updates = {pending_field: coerce_for_field(pending_field, text.strip())}
        if updates:
            state_event = Event(
                author="system",
                actions=EventActions(state_delta=updates),
                custom_metadata={"source": "user_input"},
            )
            await session_service.append_event(session, state_event)

        event = new_event(
            session_id=UUID(session.id) if isinstance(session.id, str) else session.id,
            event_type=EventType.USER_MESSAGE_RECEIVED,
            payload={"text": text, "ts": datetime.now(timezone.utc).isoformat()},
            quote_id=session.state.get("quote_id"),
        )
        append_events(get_engine(), [event])

        live_queue = LiveRequestQueue()
        live_queue.send_content(types.Content(role="user", parts=[types.Part(text=text)]))

        response_text = ""
        status = "OK"
        async for adk_event in runner.run_live(
            user_id="user", session_id=session_id, live_request_queue=live_queue, run_config=RunConfig()
        ):
            serialized = _serialize_adk_event(adk_event)
            if serialized:
                await event_bus.publish(session_id, serialized)
            if adk_event.content and adk_event.content.parts:
                response_text = adk_event.content.parts[0].text or response_text
            if adk_event.custom_metadata and adk_event.custom_metadata.get("status"):
                status = adk_event.custom_metadata["status"]

        return {"response": response_text, "status": status}


@app.get("/v1/sessions/{session_id}/events")
async def stream_events(session_id: str) -> EventSourceResponse:
    queue = event_bus.queue_for(session_id)

    async def event_gen() -> AsyncGenerator[dict[str, Any], None]:
        while True:
            payload = await queue.get()
            yield {"event": "adk_event", "data": json.dumps(payload)}

    return EventSourceResponse(event_gen())


@app.get("/v1/quotes/{quote_id}/ui_payload")
async def get_ui_payload(quote_id: str) -> dict[str, Any]:
    payloads = fetch_payloads(UUID(quote_id))
    return payloads.get("ui_payload") or {}


@app.get("/v1/quotes/{quote_id}/commercial_copy")
async def get_commercial_copy(quote_id: str) -> dict[str, Any]:
    payloads = fetch_payloads(UUID(quote_id))
    return {"copy": payloads.get("commercial_copy")}

@app.get("/v1/sessions/{session_id}")
async def get_session_state(session_id: str) -> dict[str, Any]:
    session = await session_service.get_session(app_name=APP_NAME, user_id="user", session_id=session_id)
    if not session:
        raise HTTPException(status_code=404, detail="session not found")
    return {
        "session_id": session.id,
        "state": session.state,
        "missing_fields": missing_fields(session.state),
        "quote_id": session.state.get("quote_id"),
    }

@app.get("/v1/quotes/{quote_id}")
async def get_quote_view(quote_id: str) -> dict[str, Any]:
    payloads = fetch_payloads(UUID(quote_id))
    return {
        "quote_id": quote_id,
        "ui_payload": payloads.get("ui_payload"),
        "commercial_copy": payloads.get("commercial_copy"),
        "nba_payload": payloads.get("nba_payload"),
    }


@app.get("/metrics")
def metrics() -> Any:
    return metrics_endpoint()


@app.get("/metrics/llm")
async def get_llm_metrics() -> dict[str, Any]:
    """Get LLM observability metrics in JSON format."""
    return llm_metrics_json()


# ─── Health Check Endpoints ──────────────────────────────────────────────────

@app.get("/health")
async def health_check() -> dict[str, Any]:
    """Basic liveness check."""
    return {"status": "healthy", "service": "tarificador"}


@app.get("/health/ready")
async def readiness_check() -> dict[str, Any]:
    """
    Readiness check: verifies database and orchestrator are available.
    Returns 503 if any critical dependency is unavailable.
    """
    checks: dict[str, Any] = {}

    # Check database connectivity
    try:
        from sqlalchemy import text as sa_text
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(sa_text("SELECT 1"))
        checks["database"] = {"status": "healthy"}
    except Exception as e:
        checks["database"] = {"status": "unhealthy", "error": str(e)}

    # Check orchestrator
    try:
        orchestrator = get_orchestrator()
        checks["orchestrator"] = {"status": "healthy"}
    except RuntimeError:
        checks["orchestrator"] = {"status": "not_initialized"}

    # Check circuit breakers (degraded if any are open)
    try:
        from apps.shared.circuit_breaker import get_all_circuit_breakers
        open_breakers = [
            cb.name for cb in get_all_circuit_breakers()
            if cb.state.value == "open"
        ]
        if open_breakers:
            checks["circuit_breakers"] = {
                "status": "degraded",
                "open_services": open_breakers,
            }
        else:
            checks["circuit_breakers"] = {"status": "healthy"}
    except Exception:
        checks["circuit_breakers"] = {"status": "unknown"}

    # Critical checks: database + orchestrator must be healthy
    # Circuit breakers being degraded is acceptable (service still works)
    critical_healthy = all(
        checks[k].get("status") == "healthy"
        for k in ("database", "orchestrator")
        if k in checks
    )
    has_degradation = any(
        c.get("status") == "degraded" for c in checks.values()
    )

    if not critical_healthy:
        status_code = 503
        overall = "not_ready"
    elif has_degradation:
        status_code = 200
        overall = "degraded"
    else:
        status_code = 200
        overall = "ready"

    from fastapi.responses import JSONResponse
    return JSONResponse(
        status_code=status_code,
        content={
            "status": overall,
            "checks": checks,
        },
    )


@app.get("/health/teams")
async def team_health() -> dict[str, Any]:
    """
    Get detailed health status of all orchestrator teams.
    Includes execution metrics (avg, p95, etc.).
    """
    try:
        orchestrator = get_orchestrator()
        return orchestrator.get_health_status()
    except RuntimeError:
        raise HTTPException(
            status_code=503,
            detail="Orchestrator not initialized",
        )


@app.get("/health/circuits")
async def circuit_breaker_health() -> dict[str, Any]:
    """
    Get circuit breaker status for all external services.
    Shows state (closed/open/half_open), failure counts, and thresholds.
    """
    from apps.shared.circuit_breaker import get_all_circuit_breakers

    breakers = get_all_circuit_breakers()
    return {
        "circuit_breakers": {
            cb.name: cb.get_status()
            for cb in breakers
        }
    }


@app.get("/health/stubs")
async def stub_health() -> dict[str, Any]:
    """
    Get stub service report: which services are using fake implementations.
    Critical for detecting mocks accidentally running in production.
    """
    try:
        from apps.shared.stub_manager import get_stub_manager
        return get_stub_manager().get_stub_report()
    except RuntimeError:
        return {"environment": "unknown", "stub_count": 0, "services": {}, "warnings": []}


@app.get("/health/flags")
async def feature_flags_health() -> dict[str, Any]:
    """
    Show active feature flags for this deployment.
    Used to verify rollout state and identify which flags are in rollback mode.
    """
    from apps.shared.feature_flags import flags
    data = flags.to_dict()
    data["rollback_mode"] = flags.is_rollback_mode
    return data


_SILENT_AGENTS = {"UX_InputInterpreter", "Comercial_Intake"}


def _serialize_adk_event(event) -> dict[str, Any] | None:
    # Suppress extraction-only agents — their tool call results are internal,
    # not user-facing messages.
    if event.author in _SILENT_AGENTS:
        return None
    payload = {"author": event.author, "timestamp": event.timestamp}
    if event.content and event.content.parts:
        text = event.content.parts[0].text
        # Skip bare JSON blobs that are tool-call responses leaked as content
        if text and text.strip().startswith("{") and "updated_fields" in text:
            return None
        payload["text"] = text
    if event.custom_metadata:
        payload["metadata"] = event.custom_metadata
    return payload
