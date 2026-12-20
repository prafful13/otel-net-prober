"""Configuration models and YAML loader for otel-net-prober."""

from __future__ import annotations

import os
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, model_validator


class ProbeType(StrEnum):
    """Supported synthetic probe types."""

    DNS = "dns"
    TCP = "tcp"
    HTTP = "http"


class TargetConfig(BaseModel):
    """Configuration for a single synthetic probe target."""

    name: str = Field(min_length=1, description="Human-readable unique target identifier.")
    type: ProbeType = Field(description="Probe protocol type (dns, tcp, or http).")
    target: str = Field(min_length=1, description="Hostname, IP, or URL to probe.")
    port: int | None = Field(
        default=None, ge=1, le=65535, description="TCP port (required for tcp)."
    )
    interval_seconds: float | None = Field(
        default=None, gt=0, description="Per-target probe interval override in seconds."
    )
    timeout_seconds: float | None = Field(
        default=None, gt=0, description="Per-target probe timeout override in seconds."
    )
    http_method: str = Field(default="GET", description="HTTP method for http probes.")
    expected_status: int | None = Field(
        default=200,
        ge=100,
        le=599,
        description="Expected HTTP status code (if None, any 2xx succeeds).",
    )
    verify_tls: bool = Field(default=True, description="Verify TLS certificates for HTTPS probes.")
    labels: dict[str, str] = Field(
        default_factory=dict, description="Additional static labels attached to spans and metrics."
    )

    @model_validator(mode="after")
    def validate_target_fields(self) -> TargetConfig:
        """Ensure protocol-specific required fields are valid."""
        if self.type == ProbeType.TCP and self.port is None:
            raise ValueError(f"TCP target '{self.name}' requires a 'port' value.")
        if self.type == ProbeType.HTTP and not (
            self.target.startswith("http://") or self.target.startswith("https://")
        ):
            raise ValueError(f"HTTP target '{self.name}' must start with 'http://' or 'https://'.")
        return self


class OtelConfig(BaseModel):
    """OpenTelemetry exporter and resource configuration."""

    service_name: str = Field(default="otel-net-prober", min_length=1)
    otlp_endpoint: str = Field(default="http://localhost:4317", min_length=1)
    insecure: bool = Field(default=True)
    export_interval_ms: int = Field(default=10_000, ge=500)
    console_export: bool = Field(default=False)


class ProberConfig(BaseModel):
    """Top-level configuration for otel-net-prober."""

    region: str = Field(default="local", min_length=1)
    cluster: str = Field(default="k3s-dev", min_length=1)
    default_interval_seconds: float = Field(default=15.0, gt=0)
    default_timeout_seconds: float = Field(default=5.0, gt=0)
    max_concurrency: int = Field(default=20, ge=1)
    otel: OtelConfig = Field(default_factory=OtelConfig)
    targets: list[TargetConfig] = Field(min_length=1)

    def effective_interval(self, target: TargetConfig) -> float:
        """Return the effective probe interval for a target."""
        return (
            target.interval_seconds
            if target.interval_seconds is not None
            else self.default_interval_seconds
        )

    def effective_timeout(self, target: TargetConfig) -> float:
        """Return the effective probe timeout for a target."""
        return (
            target.timeout_seconds
            if target.timeout_seconds is not None
            else self.default_timeout_seconds
        )


def load_config(path: str | Path) -> ProberConfig:
    """Load and validate configuration from a YAML file with env var overrides."""
    config_path = Path(path)
    raw_text = config_path.read_text(encoding="utf-8")
    data: dict[str, Any] = yaml.safe_load(raw_text) or {}

    if not isinstance(data, dict):
        raise ValueError(f"Expected mapping at root of {config_path}")

    # Apply environment variable overrides for container / k8s deployments.
    if env_region := os.getenv("PROBER_REGION"):
        data["region"] = env_region
    if env_cluster := os.getenv("PROBER_CLUSTER"):
        data["cluster"] = env_cluster

    otel_section = dict(data.get("otel") or {})
    if env_endpoint := os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        otel_section["otlp_endpoint"] = env_endpoint
    if env_service := os.getenv("OTEL_SERVICE_NAME"):
        otel_section["service_name"] = env_service
    if otel_section:
        data["otel"] = otel_section

    return ProberConfig.model_validate(data)
