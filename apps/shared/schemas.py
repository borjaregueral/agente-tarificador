from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class DependencyStatus(str, Enum):
    OK = "OK"
    DEPENDENCY_UNAVAILABLE = "DEPENDENCY_UNAVAILABLE"


class EventType(str, Enum):
    USER_MESSAGE_RECEIVED = "UserMessageReceived"
    MISSING_FIELDS_REQUESTED = "MissingFieldsRequested"
    TOOL_CALL_REQUESTED = "ToolCallRequested"
    TOOL_CALL_COMPLETED = "ToolCallCompleted"
    DEPENDENCY_FAILED = "DependencyFailed"
    LATENCY_MEASURED = "LatencyMeasured"
    QUOTE_COMPUTED = "QuoteComputed"
    QUOTE_DECLINED = "QuoteDeclined"
    QUOTE_REFERRED = "QuoteReferred"
    ASYNC_TASK_COMPLETED = "AsyncTaskCompleted"


class EventRecord(BaseModel):
    event_id: UUID
    session_id: UUID
    quote_id: Optional[UUID] = None
    ts: datetime
    type: EventType
    payload: dict[str, Any]
    trace_id: Optional[str] = None
    span_id: Optional[str] = None


class UserMessage(BaseModel):
    session_id: UUID
    text: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class MissingFieldsResponse(BaseModel):
    missing_fields: list[str]
    question: str


class QuoteInput(BaseModel):
    driver_age: int
    years_license: int
    postal_zone: str
    annual_mileage: int
    vehicle_age: int
    fuel_type: str
    claims_count_last3y: int
    loyalty_tier: str
    garage_profile: str
    usage_type: str
    payment_frequency: str
    plate_number: str
    vehicle_segment: Optional[str] = None
    emissions_band: Optional[str] = None


class QuoteOutput(BaseModel):
    quote_id: UUID
    status: str
    base_premium: float
    discounts: dict[str, float]
    total_premium: float
    offers: list[dict[str, Any]]
    breakdown: dict[str, Any]
