"""
Feature Flags for Migration & Rollout Strategy

Provides runtime-readable flags for gradual rollout and safe rollback.
All flags are read from environment variables so they can be changed
without redeployment (just update the env var and restart).

Rollback procedure for each phase:
    Phase 2 (Config from DB):   CONFIG_SOURCE=hardcoded
    Phase 3 (Orchestrator):     USE_ORCHESTRATOR=false
    Phase 1 (LLM extraction):   USE_LLM_EXTRACTION=false

Usage:
    from apps.shared.feature_flags import flags

    if flags.use_orchestrator:
        result = orchestrator.execute_workflow(session, message)
    else:
        result = runner.run(session, message)
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FeatureFlags:
    """
    Feature flags for the Tarificador system.

    Each flag has:
    - env_var:    environment variable name
    - default:    value when env var is not set
    - description: what the flag controls
    - rollback:   what to set to rollback
    """

    # ── Phase 2: Config from database ──────────────────────────────────────
    config_source: str = field(default_factory=lambda: os.getenv("CONFIG_SOURCE", "database"))
    """
    "database" (default): All pricing parameters loaded from actuarial_parameters,
                           discount_rules, regulatory_constraints tables.
    "hardcoded"           : Emergency rollback — uses hardcoded Python dicts.
                           Only valid if the old hardcoded code still exists.

    Rollback: export CONFIG_SOURCE=hardcoded && restart
    """

    # ── Phase 1: LLM extraction ─────────────────────────────────────────────
    use_llm_extraction: bool = field(
        default_factory=lambda: os.getenv("USE_LLM_EXTRACTION", "true").lower() == "true"
    )
    """
    True  (default): ux_interpreter LLM agent extracts all user input.
    False           : Fallback to structured parsing (JSON/key=value only).

    Rollback: export USE_LLM_EXTRACTION=false && restart
    """

    # ── Phase 3: Orchestrator ───────────────────────────────────────────────
    use_orchestrator: bool = field(
        default_factory=lambda: os.getenv("USE_ORCHESTRATOR", "true").lower() == "true"
    )
    """
    True  (default): PricingOrchestrator manages the workflow with explicit teams.
    False           : Falls back to LiveLoopAgent (original implicit orchestration).

    Rollback: export USE_ORCHESTRATOR=false && restart
    """

    # ── Phase 4: Circuit breakers ───────────────────────────────────────────
    use_circuit_breakers: bool = field(
        default_factory=lambda: os.getenv("USE_CIRCUIT_BREAKERS", "true").lower() == "true"
    )
    """
    True  (default): Circuit breakers protect DGT and MCP calls.
    False           : Direct calls (useful if circuit breaker thresholds are misconfigured).

    Rollback: export USE_CIRCUIT_BREAKERS=false && restart
    """

    # ── Phase 4: Health checks ──────────────────────────────────────────────
    strict_health_checks: bool = field(
        default_factory=lambda: os.getenv("STRICT_HEALTH_CHECKS", "true").lower() == "true"
    )
    """
    True  (default): /health/ready returns 503 if any circuit breaker is open.
    False           : /health/ready only checks DB connectivity (more permissive).
    """

    # ── Traffic rollout ─────────────────────────────────────────────────────
    orchestrator_rollout_pct: int = field(
        default_factory=lambda: int(os.getenv("ORCHESTRATOR_ROLLOUT_PCT", "100"))
    )
    """
    0-100: Percentage of traffic routed to the new orchestrator.
    Set to 10, 50, then 100 during gradual rollout.

    Example: export ORCHESTRATOR_ROLLOUT_PCT=10 && restart
    """

    def to_dict(self) -> dict[str, Any]:
        """Return all flags as a dict for /health/flags endpoint."""
        return {
            "config_source": self.config_source,
            "use_llm_extraction": self.use_llm_extraction,
            "use_orchestrator": self.use_orchestrator,
            "use_circuit_breakers": self.use_circuit_breakers,
            "strict_health_checks": self.strict_health_checks,
            "orchestrator_rollout_pct": self.orchestrator_rollout_pct,
        }

    def log_active_flags(self) -> None:
        """Log the current state of all flags on startup."""
        logger.info("Feature flags:")
        for key, value in self.to_dict().items():
            env_var = key.upper()
            source = "(env)" if os.getenv(env_var) else "(default)"
            logger.info(f"  {env_var}={value} {source}")

    @property
    def is_rollback_mode(self) -> bool:
        """True if any flag is in rollback state."""
        return (
            self.config_source == "hardcoded"
            or not self.use_llm_extraction
            or not self.use_orchestrator
            or not self.use_circuit_breakers
        )

    def should_use_orchestrator(self, request_id: str | None = None) -> bool:
        """
        Determine if this specific request should use the orchestrator.
        Respects both the flag and the rollout percentage.
        """
        if not self.use_orchestrator:
            return False
        if self.orchestrator_rollout_pct >= 100:
            return True
        if self.orchestrator_rollout_pct <= 0:
            return False

        # Hash the request_id to get a stable 0-99 bucket
        if request_id:
            bucket = hash(request_id) % 100
            return bucket < self.orchestrator_rollout_pct

        # No request_id: use rollout percentage as probability
        import random
        return random.random() * 100 < self.orchestrator_rollout_pct


# ─── Global singleton ─────────────────────────────────────────────────────────

flags = FeatureFlags()
