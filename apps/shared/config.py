from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Budgets:
    validation_ms: int = 25
    enrichment_parallel_ms: int = 250
    dgt_ms: int = 150
    mcp_ms: int = 150
    underwriting_ms: int = 20
    scoring_ms: int = 40
    discounts_ms: int = 20
    offers_ms: int = 20
    commit_ms: int = 60


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 2
    base_delay_ms: int = 10


@dataclass(frozen=True)
class DependencyConfig:
    dgt_timeout_ms: int = 3000
    mcp_timeout_ms: int = 3000


@dataclass
class AppConfig:
    budgets: Budgets = Budgets()
    retries: RetryPolicy = RetryPolicy()
    deps: DependencyConfig = DependencyConfig()
    event_store_dsn: str = "postgresql+psycopg://postgres:postgres@localhost:5433/tarificador"
    session_store_dsn: str = "postgresql+asyncpg://postgres:postgres@localhost:5433/tarificador"
    redis_url: str = "redis://localhost:6379/0"
    kafka_bootstrap: str = "localhost:9092"
    otlp_endpoint: str = "http://localhost:4318"


CONFIG = AppConfig()
