"""Structured result models for synthetic network probes."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field

from otel_net_prober.config import ProbeType


class ProbeResult(BaseModel):
    """Structured outcome of a single synthetic probe execution."""

    target_name: str
    probe_type: ProbeType
    target: str
    success: bool
    duration_ms: float = Field(ge=0.0)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    status_code: int | None = None
    resolved_ips: list[str] = Field(default_factory=list)
    error: str | None = None
    trace_id: str | None = None
    span_id: str | None = None
    region: str = "local"
    cluster: str = "k3s-dev"
