"""
Pricing Orchestrator

Explicit orchestrator for insurance pricing workflow.
Manages agent lifecycle, coordination, and workflow execution.
"""
from __future__ import annotations

import asyncio
import time
import logging
from dataclasses import dataclass
from typing import Any, Callable

from apps.agents.team_coordinators import (
    ActuarialTeamCoordinator,
    ITTeamCoordinator,
    AnalyticsTeamCoordinator,
    UXTeamCoordinator,
)

logger = logging.getLogger(__name__)


@dataclass
class WorkflowResult:
    """Result of a workflow execution"""
    success: bool
    quote_data: dict
    errors: list[str]
    execution_time_ms: float
    team_results: dict[str, Any]
    workflow_phase: str


class PricingOrchestrator:
    """
    Explicit orchestrator for insurance pricing workflow.

    Manages:
    - Agent lifecycle and coordination
    - Team execution and dependencies
    - Workflow phases and transitions
    - Error handling and recovery
    - Observability and metrics

    Workflow Phases:
    1. UX Interpretation - Extract data from user message
    2. Data Validation - Check completeness
    3. Parallel Enrichment - DGT + MCP (simultaneous)
    4. Dependency Check - Verify critical data available
    5. Underwriting - Risk assessment
    6. Pricing - Calculate premium
    7. Discounts - Apply discount rules
    8. Offers - Generate offer packages
    9. Analytics Commit - Persist quote and events
    """

    def __init__(self):
        """Initialize orchestrator with team coordinators"""
        self.teams: dict[str, Any] = {}
        self.health_status: dict[str, str] = {}
        self.execution_metrics: dict[str, list[float]] = {
            "workflow_duration": [],
            "ux_interpretation": [],
            "data_validation": [],
            "parallel_enrichment": [],
            "pricing_pipeline": [],
        }

    def register_team(self, team_name: str, coordinator: Any):
        """
        Register a team coordinator.

        Args:
            team_name: Name of the team (ux, actuarial, it, analytics)
            coordinator: Team coordinator instance
        """
        self.teams[team_name] = coordinator
        self.health_status[team_name] = "unknown"
        logger.info(f"Registered team: {team_name}")

    async def execute_workflow(
        self,
        session: Any,
        user_message: str
    ) -> WorkflowResult:
        """
        Execute full pricing workflow with orchestrated teams.

        This is the main entry point for quote processing.

        Workflow:
        1. UX Interpretation (extract data from user message)
        2. Data Validation (check completeness)
        3. Parallel Enrichment (DGT + MCP)
        4. Dependency Check (verify critical data)
        5. Underwriting & Pricing Pipeline:
           - Underwriting (risk assessment)
           - Pricing (calculate premium)
           - Discounts (apply rules)
           - Offers (generate packages)
        6. Analytics Commit (persist quote)

        Args:
            session: Current quote session
            user_message: User's input message

        Returns:
            WorkflowResult: Workflow execution result with metrics
        """
        start_time = time.time()
        errors: list[str] = []
        team_results: dict[str, Any] = {}
        current_phase = "initialization"

        try:
            logger.info(f"Starting workflow for session {session.session_id}")

            # Phase 1: UX Interpretation
            current_phase = "ux_interpretation"
            ux_start = time.time()

            if "ux" in self.teams:
                logger.info("Phase 1: UX Interpretation")
                ux_result = await self._execute_team(
                    "ux",
                    lambda: self.teams["ux"].interpret_user_input(session, user_message)
                )
                team_results["ux_interpretation"] = ux_result
                self.execution_metrics["ux_interpretation"].append(
                    (time.time() - ux_start) * 1000
                )

            # Phase 2: Data Validation
            current_phase = "data_validation"
            validation_start = time.time()

            if "actuarial" in self.teams:
                logger.info("Phase 2: Data Validation")
                validation_result = await self._execute_team(
                    "actuarial",
                    lambda: self.teams["actuarial"].validate_data(session)
                )
                team_results["data_validation"] = validation_result
                self.execution_metrics["data_validation"].append(
                    (time.time() - validation_start) * 1000
                )

                # Check if we have enough data to proceed
                if not validation_result.get("complete", False):
                    logger.warning("Insufficient data to proceed with pricing")
                    return WorkflowResult(
                        success=False,
                        quote_data=session.quote_data,
                        errors=validation_result.get("missing_fields", []),
                        execution_time_ms=(time.time() - start_time) * 1000,
                        team_results=team_results,
                        workflow_phase="data_validation_incomplete",
                    )

            # Phase 3: Parallel Enrichment (DGT + MCP)
            current_phase = "parallel_enrichment"
            enrichment_start = time.time()

            logger.info("Phase 3: Parallel Enrichment (DGT + MCP)")
            enrichment_tasks = []

            if "it" in self.teams:
                enrichment_tasks.append(
                    self._execute_team(
                        "it",
                        lambda: self.teams["it"].fetch_dgt_data(session)
                    )
                )

            if "actuarial" in self.teams:
                enrichment_tasks.append(
                    self._execute_team(
                        "actuarial",
                        lambda: self.teams["actuarial"].fetch_mcp_scores(session)
                    )
                )

            if enrichment_tasks:
                enrichment_results = await asyncio.gather(
                    *enrichment_tasks,
                    return_exceptions=True
                )

                # Check for failures
                for i, result in enumerate(enrichment_results):
                    service = ["dgt", "mcp"][i] if i < 2 else f"service_{i}"
                    if isinstance(result, Exception):
                        error_msg = f"{service}_unavailable: {str(result)}"
                        errors.append(error_msg)
                        logger.error(f"Enrichment failed for {service}: {result}")
                    else:
                        team_results[f"{service}_enrichment"] = result

                self.execution_metrics["parallel_enrichment"].append(
                    (time.time() - enrichment_start) * 1000
                )

            # Phase 4-8: Pricing Pipeline
            current_phase = "pricing_pipeline"
            pipeline_start = time.time()

            if "actuarial" in self.teams:
                logger.info("Phase 4-8: Pricing Pipeline (Sequential)")
                pricing_result = await self._execute_team(
                    "actuarial",
                    lambda: self.teams["actuarial"].execute_pricing_pipeline(session)
                )
                team_results["pricing_pipeline"] = pricing_result
                self.execution_metrics["pricing_pipeline"].append(
                    (time.time() - pipeline_start) * 1000
                )

                # Check if pricing succeeded
                if not pricing_result.get("success", False):
                    error_msg = pricing_result.get("error", "Pricing pipeline failed")
                    errors.append(error_msg)
                    logger.error(f"Pricing pipeline failed: {error_msg}")

            # Phase 9: Analytics Commit
            current_phase = "analytics_commit"

            if "analytics" in self.teams:
                logger.info("Phase 9: Analytics Commit")
                commit_result = await self._execute_team(
                    "analytics",
                    lambda: self.teams["analytics"].commit_quote(session)
                )
                team_results["analytics_commit"] = commit_result

            # Success!
            execution_time = (time.time() - start_time) * 1000
            self.execution_metrics["workflow_duration"].append(execution_time)

            logger.info(
                f"Workflow completed successfully in {execution_time:.2f}ms "
                f"(errors: {len(errors)})"
            )

            return WorkflowResult(
                success=True,
                quote_data=session.quote_data,
                errors=errors,
                execution_time_ms=execution_time,
                team_results=team_results,
                workflow_phase="completed",
            )

        except Exception as e:
            execution_time = (time.time() - start_time) * 1000
            error_msg = f"Workflow failed in phase '{current_phase}': {str(e)}"
            errors.append(error_msg)
            logger.error(error_msg, exc_info=True)

            return WorkflowResult(
                success=False,
                quote_data=session.quote_data if hasattr(session, 'quote_data') else {},
                errors=errors,
                execution_time_ms=execution_time,
                team_results=team_results,
                workflow_phase=f"{current_phase}_error",
            )

    async def _execute_team(
        self,
        team_name: str,
        func: Callable,
        max_retries: int = 2
    ) -> Any:
        """
        Execute team operation with retry logic.

        Args:
            team_name: Name of the team
            func: Function to execute
            max_retries: Maximum retry attempts

        Returns:
            Any: Result from team operation

        Raises:
            Exception: If all retries fail
        """
        last_exception = None

        for attempt in range(max_retries):
            try:
                result = await func()
                self.health_status[team_name] = "healthy"
                return result
            except Exception as e:
                last_exception = e
                logger.warning(
                    f"Team '{team_name}' attempt {attempt + 1}/{max_retries} failed: {e}"
                )

                if attempt < max_retries - 1:
                    # Exponential backoff
                    delay = 0.1 * (2 ** attempt)
                    await asyncio.sleep(delay)

        # All retries failed
        self.health_status[team_name] = "unhealthy"
        raise last_exception

    def get_health_status(self) -> dict[str, Any]:
        """
        Get health status of all teams and orchestrator.

        Returns:
            dict: Health status information
        """
        return {
            "orchestrator": "healthy",
            "teams": {
                name: {
                    "status": self.health_status.get(name, "unknown"),
                    "coordinator": team.__class__.__name__,
                }
                for name, team in self.teams.items()
            },
            "metrics": self._get_metrics_summary(),
        }

    def _get_metrics_summary(self) -> dict[str, Any]:
        """Get summary of execution metrics"""
        summary = {}

        for metric_name, values in self.execution_metrics.items():
            if values:
                summary[metric_name] = {
                    "count": len(values),
                    "avg_ms": sum(values) / len(values),
                    "min_ms": min(values),
                    "max_ms": max(values),
                    "p95_ms": self._percentile(values, 0.95),
                }

        return summary

    def _percentile(self, values: list[float], percentile: float) -> float:
        """Calculate percentile of values"""
        if not values:
            return 0.0
        sorted_values = sorted(values)
        index = int(len(sorted_values) * percentile)
        return sorted_values[min(index, len(sorted_values) - 1)]


# Global orchestrator instance
_orchestrator: PricingOrchestrator | None = None


def get_orchestrator() -> PricingOrchestrator:
    """Get global orchestrator instance"""
    global _orchestrator
    if _orchestrator is None:
        raise RuntimeError(
            "PricingOrchestrator not initialized. "
            "Call init_orchestrator() during app startup."
        )
    return _orchestrator


def init_orchestrator() -> PricingOrchestrator:
    """
    Initialize global orchestrator.

    Returns:
        PricingOrchestrator: Initialized orchestrator
    """
    global _orchestrator
    _orchestrator = PricingOrchestrator()
    logger.info("PricingOrchestrator initialized")
    return _orchestrator
