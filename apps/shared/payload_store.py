from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any
from uuid import UUID

from sqlalchemy import text

from apps.shared.event_store import get_engine


def upsert_ui_payload(quote_id: UUID, payload: dict[str, Any]) -> None:
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                insert into quote_payloads (quote_id, ui_payload, updated_at)
                values (:quote_id, CAST(:payload AS jsonb), :ts)
                on conflict (quote_id)
                do update set ui_payload = CAST(:payload AS jsonb), updated_at = :ts
                """
            ),
            {
                "quote_id": quote_id,
                "payload": json.dumps(payload, ensure_ascii=True),
                "ts": datetime.now(timezone.utc),
            },
        )


def upsert_commercial_copy(quote_id: UUID, copy_text: str) -> None:
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                insert into quote_payloads (quote_id, commercial_copy, updated_at)
                values (:quote_id, :copy_text, :ts)
                on conflict (quote_id)
                do update set commercial_copy = :copy_text, updated_at = :ts
                """
            ),
            {"quote_id": quote_id, "copy_text": copy_text, "ts": datetime.now(timezone.utc)},
        )


def upsert_nba_payload(quote_id: UUID, payload: dict[str, Any]) -> None:
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                insert into quote_payloads (quote_id, nba_payload, updated_at)
                values (:quote_id, CAST(:payload AS jsonb), :ts)
                on conflict (quote_id)
                do update set nba_payload = CAST(:payload AS jsonb), updated_at = :ts
                """
            ),
            {
                "quote_id": quote_id,
                "payload": json.dumps(payload, ensure_ascii=True),
                "ts": datetime.now(timezone.utc),
            },
        )


def fetch_payloads(quote_id: UUID) -> dict[str, Any]:
    engine = get_engine()
    with engine.begin() as conn:
        row = conn.execute(
            text(
                "select ui_payload, commercial_copy, nba_payload from quote_payloads where quote_id = :id"
            ),
            {"id": quote_id},
        ).fetchone()
    if not row:
        return {}
    return dict(row._mapping)
