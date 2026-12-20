"""OpenTelemetry instrumentation and structured logging setup."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.metrics import Counter, Histogram, Meter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    ConsoleMetricExporter,
    MetricReader,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
)
from opentelemetry.trace import Tracer

from otel_net_prober import __version__
from otel_net_prober.config import ProberConfig


class GaugeInstrument(Protocol):
    """Protocol for OpenTelemetry synchronous gauge instruments."""

    def set(self, amount: int | float, attributes: dict[str, str] | None = None) -> None: ...


@dataclass(slots=True)
class TelemetryContext:
    """Holds OpenTelemetry providers and golden-signal instruments."""

    tracer_provider: TracerProvider
    meter_provider: MeterProvider
    tracer: Tracer
    meter: Meter
    probe_duration_ms: Histogram
    probe_requests_total: Counter
    probe_errors_total: Counter
    target_up: GaugeInstrument

    def force_flush(self, timeout_millis: int = 5_000) -> None:
        """Flush buffered spans and metrics."""
        self.tracer_provider.force_flush(timeout_millis=timeout_millis)
        self.meter_provider.force_flush(timeout_millis=timeout_millis)

    def shutdown(self) -> None:
        """Flush and cleanly shut down providers."""
        self.tracer_provider.shutdown()
        self.meter_provider.shutdown()


def setup_telemetry(
    config: ProberConfig,
    *,
    span_exporter: SpanExporter | None = None,
    metric_reader: MetricReader | None = None,
    register_global: bool = False,
) -> TelemetryContext:
    """Configure OpenTelemetry tracing and metrics providers.

    Supports injecting in-memory exporters/readers for deterministic offline tests.
    """
    resource = Resource.create(
        {
            "service.name": config.otel.service_name,
            "service.version": __version__,
            "region": config.region,
            "cluster": config.cluster,
            "cloud.region": config.region,
            "k8s.cluster.name": config.cluster,
        }
    )

    tracer_provider = TracerProvider(resource=resource)
    if span_exporter is not None:
        tracer_provider.add_span_processor(SimpleSpanProcessor(span_exporter))
    else:
        otlp_span_exporter = OTLPSpanExporter(
            endpoint=config.otel.otlp_endpoint,
            insecure=config.otel.insecure,
        )
        tracer_provider.add_span_processor(BatchSpanProcessor(otlp_span_exporter))
        if config.otel.console_export:
            tracer_provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))

    readers: list[MetricReader] = []
    if metric_reader is not None:
        readers.append(metric_reader)
    else:
        otlp_metric_exporter = OTLPMetricExporter(
            endpoint=config.otel.otlp_endpoint,
            insecure=config.otel.insecure,
        )
        readers.append(
            PeriodicExportingMetricReader(
                otlp_metric_exporter,
                export_interval_millis=config.otel.export_interval_ms,
            )
        )
        if config.otel.console_export:
            readers.append(
                PeriodicExportingMetricReader(
                    ConsoleMetricExporter(),
                    export_interval_millis=config.otel.export_interval_ms,
                )
            )

    meter_provider = MeterProvider(resource=resource, metric_readers=readers)

    if register_global:
        trace.set_tracer_provider(tracer_provider)
        metrics.set_meter_provider(meter_provider)

    tracer = tracer_provider.get_tracer("otel_net_prober", __version__)
    meter = meter_provider.get_meter("otel_net_prober", __version__)

    probe_duration_ms = meter.create_histogram(
        name="probe.duration.ms",
        unit="ms",
        description="Synthetic probe execution latency in milliseconds",
    )
    probe_requests_total = meter.create_counter(
        name="probe.requests.total",
        unit="1",
        description="Total synthetic probe executions",
    )
    probe_errors_total = meter.create_counter(
        name="probe.errors.total",
        unit="1",
        description="Total failed synthetic probe executions",
    )
    target_up = meter.create_gauge(
        name="probe.target.up",
        unit="1",
        description="Target availability state (1 = up, 0 = down)",
    )

    return TelemetryContext(
        tracer_provider=tracer_provider,
        meter_provider=meter_provider,
        tracer=tracer,
        meter=meter,
        probe_duration_ms=probe_duration_ms,
        probe_requests_total=probe_requests_total,
        probe_errors_total=probe_errors_total,
        target_up=target_up,
    )


class JsonLogFormatter(logging.Formatter):
    """Structured JSON formatter with OpenTelemetry correlation fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra_fields = getattr(record, "structured", None)
        if isinstance(extra_fields, dict):
            payload.update(extra_fields)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger with structured JSON output."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
