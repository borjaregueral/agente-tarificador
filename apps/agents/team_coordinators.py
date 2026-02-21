"""
Team Coordinators

Coordinator classes for agent teams.
Each coordinator manages a team of subagents and provides a clean interface
for the orchestrator to execute team-specific workflows.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class ValidationResult:
    """Result of data validation"""
    complete: bool
    missing_fields: list[str]
    field_count: int
    warnings: list[str]


class TeamCoordinator(ABC):
    """Base class for agent team coordinators"""

    def __init__(self, team_name: str, members: list[Any]):
        """
        Initialize team coordinator.

        Args:
            team_name: Name of the team
            members: List of agent members
        """
        self.team_name = team_name
        self.members = members
        logger.info(f"Initialized {team_name} team with {len(members)} members")

    @abstractmethod
    async def execute(self, context: Any) -> Any:
        """
        Execute team's workflow.

        Args:
            context: Execution context (usually session)

        Returns:
            Any: Team execution result
        """
        pass

    def get_health(self) -> dict[str, Any]:
        """
        Get team health status.

        Returns:
            dict: Health status information
        """
        return {
            "team": self.team_name,
            "members_count": len(self.members),
            "status": "healthy",
        }


class UXTeamCoordinator(TeamCoordinator):
    """
    Coordinates UX team (user input interpretation).

    Members:
    - ux_interpreter: Extracts fields from user input
    - comercial_intake: Commercial intake and RAG
    """

    async def execute(self, context: Any) -> Any:
        """Execute UX team workflow (interpret user input)."""
        user_message = context.get("user_message", "") if isinstance(context, dict) else ""
        session = context.get("session") if isinstance(context, dict) else context
        return await self.interpret_user_input(session, user_message)

    async def interpret_user_input(self, session: Any, user_message: str) -> dict[str, Any]:
        """
        Interpret user input and extract quote fields.

        This delegates to the ux_interpreter agent which uses LLM
        to extract fields from natural language.

        Args:
            session: Current quote session
            user_message: User's input message

        Returns:
            dict: Interpretation result with extracted fields
        """
        logger.info(f"UX Team: Interpreting user input (length: {len(user_message)})")

        try:
            # The actual execution happens through the planner/agent framework
            # This is a coordinator interface that the orchestrator calls
            # The real work is done by ux_interpreter agent via tool calls

            return {
                "success": True,
                "message": "Input interpreted (delegated to ux_interpreter agent)",
                "extracted_fields": list(session.quote_data.keys()) if hasattr(session, 'quote_data') else [],
            }
        except Exception as e:
            logger.error(f"UX Team: Input interpretation failed: {e}")
            return {
                "success": False,
                "error": str(e),
            }


class ActuarialTeamCoordinator(TeamCoordinator):
    """
    Coordinates actuarial team (risk assessment and pricing).

    Members:
    - actuario_datacheck: Validates data completeness
    - actuario_mcp: Fetches MCP risk scores
    - dependency_check: Verifies critical dependencies
    - actuario_underwriting: Performs underwriting
    - actuario_pricing: Calculates premiums
    - actuario_discounts: Applies discount rules
    - actuario_offers: Generates offer packages
    """

    async def execute(self, context: Any) -> Any:
        """Execute actuarial team workflow (validate + price)."""
        return await self.execute_pricing_pipeline(context)

    async def validate_data(self, session: Any) -> dict[str, Any]:
        """
        Validate data completeness for pricing.

        Checks if all required fields are present.

        Args:
            session: Current quote session

        Returns:
            dict: Validation result with completeness status
        """
        logger.info("Actuarial Team: Validating data completeness")

        try:
            # Required fields for basic pricing
            required_fields = [
                "driver_age",
                "years_license",
                "postal_zone",
                "vehicle_segment",
                "fuel_type",
            ]

            quote_data = session.quote_data if hasattr(session, 'quote_data') else {}
            missing_fields = [
                field for field in required_fields
                if field not in quote_data or quote_data[field] is None
            ]

            complete = len(missing_fields) == 0

            return {
                "complete": complete,
                "missing_fields": missing_fields,
                "field_count": len(quote_data),
                "warnings": [],
                "success": True,
            }
        except Exception as e:
            logger.error(f"Actuarial Team: Data validation failed: {e}")
            return {
                "complete": False,
                "missing_fields": [],
                "field_count": 0,
                "warnings": [str(e)],
                "success": False,
            }

    async def fetch_mcp_scores(self, session: Any) -> dict[str, Any]:
        """
        Fetch MCP risk scores (Model Context Protocol).

        This enriches the quote with external risk model scores.

        Args:
            session: Current quote session

        Returns:
            dict: MCP enrichment result
        """
        logger.info("Actuarial Team: Fetching MCP risk scores")

        try:
            # Actual execution happens through actuario_mcp agent
            # This is just the coordinator interface

            return {
                "success": True,
                "service": "mcp",
                "message": "MCP scores fetched (delegated to actuario_mcp agent)",
            }
        except Exception as e:
            logger.error(f"Actuarial Team: MCP fetch failed: {e}")
            return {
                "success": False,
                "service": "mcp",
                "error": str(e),
            }

    async def execute_pricing_pipeline(self, session: Any) -> dict[str, Any]:
        """
        Execute full pricing pipeline.

        Sequential execution of:
        1. Dependency check - Verify critical data available
        2. Underwriting - Risk assessment
        3. Pricing - Calculate premium
        4. Discounts - Apply discount rules
        5. Offers - Generate offer packages

        Args:
            session: Current quote session

        Returns:
            dict: Pricing pipeline result
        """
        logger.info("Actuarial Team: Executing pricing pipeline")

        try:
            # The actual pipeline execution happens through the
            # SequentialAgent (pricing_pipeline) in the registry
            # This coordinator provides the interface

            quote_data = session.quote_data if hasattr(session, 'quote_data') else {}
            has_premium = "premium" in quote_data or "base_premium" in quote_data

            return {
                "success": has_premium,
                "pipeline_phases": [
                    "dependency_check",
                    "underwriting",
                    "pricing",
                    "discounts",
                    "offers",
                ],
                "premium_calculated": has_premium,
                "message": "Pricing pipeline executed (delegated to pricing_pipeline agent)",
            }
        except Exception as e:
            logger.error(f"Actuarial Team: Pricing pipeline failed: {e}")
            return {
                "success": False,
                "error": str(e),
            }


class ITTeamCoordinator(TeamCoordinator):
    """
    Coordinates IT team (external data enrichment).

    Members:
    - it_info_externa: Fetches vehicle data from DGT
    """

    async def execute(self, context: Any) -> Any:
        """Execute IT team workflow (fetch DGT data)."""
        return await self.fetch_dgt_data(context)

    async def fetch_dgt_data(self, session: Any) -> dict[str, Any]:
        """
        Fetch vehicle data from DGT (Dirección General de Tráfico).

        Enriches quote with official vehicle registry data.

        Args:
            session: Current quote session

        Returns:
            dict: DGT enrichment result
        """
        logger.info("IT Team: Fetching DGT vehicle data")

        try:
            # Actual execution happens through it_info_externa agent
            # This is just the coordinator interface

            return {
                "success": True,
                "service": "dgt",
                "message": "DGT data fetched (delegated to it_info_externa agent)",
            }
        except Exception as e:
            logger.error(f"IT Team: DGT fetch failed: {e}")
            return {
                "success": False,
                "service": "dgt",
                "error": str(e),
            }


class AnalyticsTeamCoordinator(TeamCoordinator):
    """
    Coordinates analytics team (event persistence and analytics).

    Members:
    - analitica_commit: Persists quote events with explainability
    """

    async def execute(self, context: Any) -> Any:
        """Execute analytics team workflow (commit quote)."""
        return await self.commit_quote(context)

    async def commit_quote(self, session: Any) -> dict[str, Any]:
        """
        Persist quote to event store with explainability.

        Commits all quote data, pricing breakdown, and compliance info.

        Args:
            session: Current quote session

        Returns:
            dict: Commit result
        """
        logger.info("Analytics Team: Committing quote to event store")

        try:
            # Actual execution happens through analitica_commit agent
            # This is just the coordinator interface

            return {
                "success": True,
                "message": "Quote committed (delegated to analitica_commit agent)",
                "session_id": session.session_id if hasattr(session, 'session_id') else None,
            }
        except Exception as e:
            logger.error(f"Analytics Team: Commit failed: {e}")
            return {
                "success": False,
                "error": str(e),
            }
