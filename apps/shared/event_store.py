from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    insert,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.engine import Engine
from sqlalchemy.sql import select

from apps.shared.config import CONFIG
from apps.shared.schemas import EventRecord, EventType


def get_engine() -> Engine:
    return create_engine(CONFIG.event_store_dsn, pool_pre_ping=True)


def ensure_schema(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                create table if not exists business_events (
                  event_id uuid primary key,
                  session_id uuid not null,
                  quote_id uuid,
                  ts timestamptz not null,
                  type text not null,
                  payload jsonb not null,
                  trace_id text,
                  span_id text
                );
                create table if not exists outbox (
                  id uuid primary key,
                  topic text not null,
                  payload jsonb not null,
                  ts timestamptz not null,
                  published boolean not null default false
                );
                create table if not exists quote_payloads (
                  quote_id uuid primary key,
                  ui_payload jsonb,
                  commercial_copy text,
                  nba_payload jsonb,
                  updated_at timestamptz not null
                );
                """
            )
        )


metadata = MetaData()

events_table = Table(
    "business_events",
    metadata,
    Column("event_id", PGUUID(as_uuid=True), primary_key=True),
    Column("session_id", PGUUID(as_uuid=True), nullable=False),
    Column("quote_id", PGUUID(as_uuid=True)),
    Column("ts", DateTime(timezone=True), nullable=False),
    Column("type", Text, nullable=False),
    Column("payload", JSON, nullable=False),
    Column("trace_id", Text),
    Column("span_id", Text),
)

outbox_table = Table(
    "outbox",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True),
    Column("topic", Text, nullable=False),
    Column("payload", JSON, nullable=False),
    Column("ts", DateTime(timezone=True), nullable=False),
    Column("published", Boolean, nullable=False, default=False),
)


def append_events(engine: Engine, events: Iterable[EventRecord]) -> None:
    payloads = [e.model_dump() for e in events]
    for p in payloads:
        p["type"] = p["type"].value
    with engine.begin() as conn:
        conn.execute(insert(events_table), payloads)


def add_outbox(engine: Engine, topic: str, payload: dict[str, Any]) -> None:
    with engine.begin() as conn:
        conn.execute(
            insert(outbox_table),
            [
                {
                    "id": uuid4(),
                    "topic": topic,
                    "payload": payload,
                    "ts": datetime.now(timezone.utc),
                    "published": False,
                }
            ],
        )


def fetch_unpublished(engine: Engine, limit: int = 100) -> list[dict[str, Any]]:
    with engine.begin() as conn:
        rows = conn.execute(
            select(outbox_table).where(outbox_table.c.published.is_(False)).limit(limit)
        ).fetchall()
    return [dict(row._mapping) for row in rows]


def mark_published(engine: Engine, ids: list[UUID]) -> None:
    if not ids:
        return
    with engine.begin() as conn:
        conn.execute(
            text("update outbox set published = true where id = any(:ids)"),
            {"ids": ids},
        )


def find_session_for_quote(engine: Engine, quote_id: UUID) -> UUID | None:
    with engine.begin() as conn:
        row = conn.execute(
            text("select session_id from business_events where quote_id = :qid limit 1"),
            {"qid": quote_id},
        ).fetchone()
    return row[0] if row else None


def new_event(
    session_id: UUID,
    event_type: EventType,
    payload: dict[str, Any],
    quote_id: UUID | None = None,
    trace_id: str | None = None,
    span_id: str | None = None,
) -> EventRecord:
    return EventRecord(
        event_id=uuid4(),
        session_id=session_id,
        quote_id=quote_id,
        ts=datetime.now(timezone.utc),
        type=event_type,
        payload=payload,
        trace_id=trace_id,
        span_id=span_id,
    )
