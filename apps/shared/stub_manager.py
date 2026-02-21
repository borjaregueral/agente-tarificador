"""
Stub Service Manager

Manages stub/fake services with explicit warnings to prevent accidental production use.
Provides a clear interface to switch between stub and real implementations.

Usage:
    stub_manager = StubServiceManager(config_loader)

    # Register services
    stub_manager.register_service('dgt', stub_impl=fake_dgt, real_impl=real_dgt)
    stub_manager.register_service('mcp', stub_impl=fake_mcp, real_impl=real_mcp)

    # Call service (automatically routes to stub or real based on config)
    result = await stub_manager.call_service('dgt', plate='1234ABC')

    # Get stub report for monitoring
    report = stub_manager.get_stub_report()
"""
from __future__ import annotations

import os
import logging
from typing import Callable, Any, Awaitable
from apps.shared.config_loader import ConfigurationLoader

logger = logging.getLogger(__name__)


class StubServiceManager:
    """
    Manage stub/fake services with explicit warnings.

    Prevents accidental use of mock services in production by:
    1. Logging WARNING when stubs are used in production
    2. Emitting metrics for alerting
    3. Providing visibility into which services are stubbed
    """

    def __init__(self, config_loader: ConfigurationLoader | None = None):
        """
        Initialize stub service manager.

        Args:
            config_loader: Configuration loader to get service endpoint configs.
                          If None, all services default to stub_mode=True.
        """
        self.config = config_loader
        self.services: dict[str, dict[str, Any]] = {}
        self._production_mode = os.getenv("ENV", "development") == "production"

        if self._production_mode:
            logger.info("StubServiceManager initialized in PRODUCTION mode")
        else:
            logger.info("StubServiceManager initialized in DEVELOPMENT mode")

    def register_service(
        self,
        service_name: str,
        stub_impl: Callable[..., Awaitable[Any]],
        real_impl: Callable[..., Awaitable[Any]] | None = None,
        stub_mode: bool | None = None,
    ):
        """
        Register a service with both stub and real implementations.

        Args:
            service_name: Service name (matches service_endpoints table)
            stub_impl: Stub/fake implementation function
            real_impl: Real implementation function (None if not available yet)
            stub_mode: Override stub mode. If None, reads from DB config.
        """
        if stub_mode is not None:
            # Explicit override
            endpoint_config = {
                'stub_mode': stub_mode,
                'stub_config': None,
                'timeout_ms': 5000,
            }
        elif self.config:
            try:
                endpoint_config = self.config.get_service_endpoint(service_name)
            except (ValueError, Exception):
                logger.warning(
                    f"Service {service_name} not found in service_endpoints table. "
                    f"Using defaults: stub_mode=True"
                )
                endpoint_config = {
                    'stub_mode': True,
                    'stub_config': None,
                    'timeout_ms': 5000,
                }
        else:
            endpoint_config = {
                'stub_mode': True,
                'stub_config': None,
                'timeout_ms': 5000,
            }

        self.services[service_name] = {
            "stub_impl": stub_impl,
            "real_impl": real_impl,
            "stub_mode": endpoint_config["stub_mode"],
            "stub_config": endpoint_config.get("stub_config"),
            "config": endpoint_config,
        }

        mode_str = "STUB" if endpoint_config["stub_mode"] else "REAL"
        logger.info(f"Registered service '{service_name}' in {mode_str} mode")

    async def call_service(self, service_name: str, **kwargs) -> Any:
        """
        Call service (stub or real based on configuration).

        Automatically routes to the appropriate implementation and logs warnings
        if stub services are used in production.

        Args:
            service_name: Service name
            **kwargs: Arguments to pass to the service implementation

        Returns:
            Any: Service response

        Raises:
            ValueError: If service not registered or configuration invalid

        Example:
            >>> result = await stub_manager.call_service('dgt', plate='1234ABC')
        """
        service = self.services.get(service_name)
        if not service:
            raise ValueError(
                f"Service {service_name} not registered. "
                f"Call register_service() first."
            )

        stub_mode = service["stub_mode"]

        # CRITICAL: Warn if using stub in production
        if stub_mode and self._production_mode:
            logger.warning(
                f"⚠️  STUB SERVICE IN PRODUCTION: {service_name}",
                extra={
                    "service": service_name,
                    "environment": "production",
                    "alert": "stub_in_production",
                    "stub_config": service["stub_config"],
                }
            )

            # Emit metric for alerting
            try:
                from apps.shared.monitoring import metrics
                metrics.record_stub_call(service_name, "production")
            except ImportError:
                # Metrics not available yet (during early development)
                pass

        # Call appropriate implementation
        if stub_mode:
            logger.info(
                f"Calling STUB for {service_name}",
                extra={"service": service_name, "mode": "stub"}
            )
            return await service["stub_impl"](**kwargs)

        elif service["real_impl"]:
            logger.debug(
                f"Calling REAL implementation for {service_name}",
                extra={"service": service_name, "mode": "real"}
            )
            return await service["real_impl"](**kwargs)

        else:
            raise ValueError(
                f"Service {service_name} configured for real mode but no real "
                f"implementation registered. Either:\n"
                f"1. Set stub_mode=true in service_endpoints table, or\n"
                f"2. Register real implementation with register_service()"
            )

    def get_stub_report(self) -> dict[str, Any]:
        """
        Get report of all services in stub mode.

        Used for monitoring and health check endpoints.

        Returns:
            dict: Report showing which services are stubbed

        Example:
            >>> report = stub_manager.get_stub_report()
            >>> print(report)
            {
                'environment': 'production',
                'stub_count': 2,
                'services': {
                    'dgt': {'stub_mode': True, 'has_real_impl': True},
                    'mcp': {'stub_mode': True, 'has_real_impl': False}
                },
                'warnings': ['dgt', 'mcp']  # Services using stubs
            }
        """
        stubbed_services = []
        service_details = {}

        for name, svc in self.services.items():
            service_details[name] = {
                "stub_mode": svc["stub_mode"],
                "has_real_impl": svc["real_impl"] is not None,
            }

            if svc["stub_mode"]:
                stubbed_services.append(name)

        return {
            "environment": "production" if self._production_mode else "development",
            "stub_count": len(stubbed_services),
            "services": service_details,
            "warnings": stubbed_services,  # Services currently using stubs
        }

    def is_stubbed(self, service_name: str) -> bool:
        """
        Check if a service is currently in stub mode.

        Args:
            service_name: Service name

        Returns:
            bool: True if service is in stub mode

        Example:
            >>> if stub_manager.is_stubbed('dgt'):
            ...     print("Warning: Using fake DGT data")
        """
        service = self.services.get(service_name)
        if not service:
            raise ValueError(f"Service {service_name} not registered")

        return service["stub_mode"]

    def switch_to_real(self, service_name: str):
        """
        Switch a service from stub to real mode (runtime override).

        NOTE: This only changes the in-memory setting. To persist, update the
        service_endpoints table in the database.

        Args:
            service_name: Service name

        Raises:
            ValueError: If service doesn't have real implementation

        Example:
            >>> stub_manager.switch_to_real('dgt')
        """
        service = self.services.get(service_name)
        if not service:
            raise ValueError(f"Service {service_name} not registered")

        if not service["real_impl"]:
            raise ValueError(
                f"Cannot switch {service_name} to real mode: "
                f"no real implementation registered"
            )

        service["stub_mode"] = False
        logger.info(f"Switched {service_name} to REAL mode (runtime override)")

    def switch_to_stub(self, service_name: str):
        """
        Switch a service from real to stub mode (runtime override).

        Useful for testing or when real service is unavailable.

        Args:
            service_name: Service name

        Example:
            >>> stub_manager.switch_to_stub('mcp')
        """
        service = self.services.get(service_name)
        if not service:
            raise ValueError(f"Service {service_name} not registered")

        service["stub_mode"] = True
        logger.info(f"Switched {service_name} to STUB mode (runtime override)")


# Global stub service manager instance (initialized in main app startup)
_stub_manager: StubServiceManager | None = None


def get_stub_manager() -> StubServiceManager:
    """Get global stub service manager instance"""
    if _stub_manager is None:
        raise RuntimeError(
            "StubServiceManager not initialized. "
            "Call init_stub_manager(config_loader) during app startup."
        )
    return _stub_manager


def init_stub_manager(config_loader: ConfigurationLoader) -> StubServiceManager:
    """
    Initialize global stub service manager.

    Call this during application startup after initializing config_loader.

    Args:
        config_loader: Configuration loader instance

    Returns:
        StubServiceManager: Initialized stub service manager
    """
    global _stub_manager
    _stub_manager = StubServiceManager(config_loader)
    logger.info("StubServiceManager initialized")
    return _stub_manager
