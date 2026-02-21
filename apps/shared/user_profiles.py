"""
User Profile Management - Persistent Storage for Customer Data

This module implements persistent user data storage so that returning customers
only need to provide missing information instead of re-entering everything.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.engine import Engine

from apps.shared.config import CONFIG
from apps.shared.state import REQUIRED_FIELDS, missing_fields


metadata = MetaData()

user_profiles_table = Table(
    "user_profiles",
    metadata,
    Column("user_id", PGUUID(as_uuid=True), primary_key=True),
    Column("email", Text, unique=True, nullable=True),
    Column("phone", Text, unique=True, nullable=True),
    Column("profile_data", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("last_quote_id", PGUUID(as_uuid=True), nullable=True),
    Column("quote_count", Integer, default=0),
)


def ensure_user_profile_schema(engine: Engine) -> None:
    """Ensure user_profiles table exists"""
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS user_profiles (
                  user_id UUID PRIMARY KEY,
                  email TEXT UNIQUE,
                  phone TEXT UNIQUE,
                  profile_data JSONB NOT NULL DEFAULT '{}',
                  created_at TIMESTAMPTZ NOT NULL,
                  updated_at TIMESTAMPTZ NOT NULL,
                  last_quote_id UUID,
                  quote_count INTEGER DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_user_profiles_email ON user_profiles(email);
                CREATE INDEX IF NOT EXISTS idx_user_profiles_phone ON user_profiles(phone);
                """
            )
        )


def get_or_create_user_profile(
    engine: Engine,
    email: str | None = None,
    phone: str | None = None,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """
    Get existing user profile or create a new one.

    Returns user profile with:
    - user_id: UUID
    - profile_data: dict with known user data
    - missing_fields: list of fields still needed
    - is_returning: bool indicating if user has quoted before
    """
    with engine.begin() as conn:
        # Try to find existing user by email, phone, or user_id
        query = select(user_profiles_table)

        if email:
            query = query.where(user_profiles_table.c.email == email)
        elif phone:
            query = query.where(user_profiles_table.c.phone == phone)
        elif user_id:
            query = query.where(user_profiles_table.c.user_id == user_id)
        else:
            # Create new user if no identifier provided
            new_user_id = uuid4()
            now = datetime.now(timezone.utc)
            conn.execute(
                insert(user_profiles_table),
                [
                    {
                        "user_id": new_user_id,
                        "email": None,
                        "phone": None,
                        "profile_data": {},
                        "created_at": now,
                        "updated_at": now,
                        "quote_count": 0,
                    }
                ],
            )
            return {
                "user_id": str(new_user_id),
                "profile_data": {},
                "missing_fields": REQUIRED_FIELDS.copy(),
                "is_returning": False,
                "quote_count": 0,
            }

        result = conn.execute(query).fetchone()

        if result:
            # Existing user found
            profile_data = result.profile_data or {}
            missing = missing_fields(profile_data)

            return {
                "user_id": str(result.user_id),
                "email": result.email,
                "phone": result.phone,
                "profile_data": profile_data,
                "missing_fields": missing,
                "is_returning": True,
                "quote_count": int(result.quote_count or 0),
                "last_quote_id": str(result.last_quote_id) if result.last_quote_id else None,
            }
        else:
            # Create new user with provided email/phone
            new_user_id = uuid4()
            now = datetime.now(timezone.utc)
            conn.execute(
                insert(user_profiles_table),
                [
                    {
                        "user_id": new_user_id,
                        "email": email,
                        "phone": phone,
                        "profile_data": {},
                        "created_at": now,
                        "updated_at": now,
                        "quote_count": 0,
                    }
                ],
            )
            return {
                "user_id": str(new_user_id),
                "email": email,
                "phone": phone,
                "profile_data": {},
                "missing_fields": REQUIRED_FIELDS.copy(),
                "is_returning": False,
                "quote_count": 0,
            }


def update_user_profile(
    engine: Engine,
    user_id: UUID,
    updates: dict[str, Any],
    quote_id: UUID | None = None,
) -> dict[str, Any]:
    """
    Update user profile with new data.

    Args:
        user_id: User identifier
        updates: Dictionary of fields to update
        quote_id: Optional quote ID to record as last_quote_id

    Returns:
        Updated profile with missing_fields list
    """
    with engine.begin() as conn:
        # Get current profile
        result = conn.execute(
            select(user_profiles_table).where(user_profiles_table.c.user_id == user_id)
        ).fetchone()

        if not result:
            raise ValueError(f"User {user_id} not found")

        # Merge updates with existing data
        current_data = result.profile_data or {}
        updated_data = {**current_data, **updates}

        # Update profile
        update_values = {
            "profile_data": updated_data,
            "updated_at": datetime.now(timezone.utc),
        }

        if quote_id:
            update_values["last_quote_id"] = quote_id
            update_values["quote_count"] = (result.quote_count or 0) + 1

        conn.execute(
            update(user_profiles_table)
            .where(user_profiles_table.c.user_id == user_id)
            .values(**update_values)
        )

        missing = missing_fields(updated_data)

        return {
            "user_id": str(user_id),
            "profile_data": updated_data,
            "missing_fields": missing,
            "quote_count": update_values.get("quote_count", result.quote_count or 0),
        }


def get_user_quote_history(engine: Engine, user_id: UUID, limit: int = 10) -> list[dict[str, Any]]:
    """
    Get quote history for a user from the event store.

    Returns list of quote events for this user.
    """
    with engine.begin() as conn:
        rows = conn.execute(
            text(
                """
                SELECT event_id, quote_id, ts, payload
                FROM business_events
                WHERE type = 'QuoteComputed'
                  AND session_id IN (
                    SELECT DISTINCT session_id
                    FROM business_events
                    WHERE payload->>'user_id' = :user_id
                  )
                ORDER BY ts DESC
                LIMIT :limit
                """
            ),
            {"user_id": str(user_id), "limit": limit},
        ).fetchall()

    return [
        {
            "event_id": str(row.event_id),
            "quote_id": str(row.quote_id),
            "timestamp": row.ts.isoformat(),
            "payload": row.payload,
        }
        for row in rows
    ]
