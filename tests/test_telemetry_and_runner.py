"""Tests verifying OpenTelemetry span and golden-signal metric emission via in-memory exporters."""

from __future__ import annotations

import asyncio
import socket
from typing import Any

import httpx
import pytest
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from otel_net_prober.config import OtelConfig, ProberConfig, ProbeType, TargetConfig
from otel_net_prober.runner import ProbeRunner
from otel_net_prober.telemetry import setup_telemetry


class _DummyWriter:
    def close(self) -> None:
        return None

    async def wait_closed(self) -> None:
        return None


async def test_runner_emits_spans_and_golden_signal_metrics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Mock DNS & TCP sockets so the test runs completely offline and deterministically.
    loop = asyncio.get_running_loop()

    async def fake_getaddrinfo(*_args: Any, **_kwargs: Any) -> list[Any]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", 0))]

    async def fake_open_connection(_host: str, _port: int) -> tuple[object, _DummyWriter]:
        return object(), _DummyWriter()

    monkeypatch.setattr(loop, "getaddrinfo", fake_getaddrinfo)
    monkeypatch.setattr(asyncio, "open_connection", fake_open_connection)

    def _http_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ok":
            return httpx.Response(200, text="healthy")
        return httpx.Response(500, text="internal error")

    transport = httpx.MockTransport(_http_handler)

    config = ProberConfig(
        region="us-west-2",
        cluster="k3s-dev",
        otel=OtelConfig(service_name="otel-net-prober-test"),
        targets=[
            TargetConfig(name="dns-ok", type=ProbeType.DNS, target="cloudflare.com"),
            TargetConfig(name="tcp-ok", type=ProbeType.TCP, target="1.1.1.1", port=443),
            TargetConfig(name="http-ok", type=ProbeType.HTTP, target="https://mock.local/ok"),
            TargetConfig(name="http-fail", type=ProbeType.HTTP, target="https://mock.local/fail"),
        ],
    )

    span_exporter = InMemorySpanExporter()
    metric_reader = InMemoryMetricReader()
    telemetry = setup_telemetry(
        config,
        span_exporter=span_exporter,
        metric_reader=metric_reader,
    )

    async with httpx.AsyncClient(transport=transport) as client:
        runner = ProbeRunner(config, telemetry, http_client=client)
        results = await runner.run_once()

    try:
        assert len(results) == 4
        by_name = {r.target_name: r for r in results}
        assert by_name["dns-ok"].success is True
        assert by_name["tcp-ok"].success is True
        assert by_name["http-ok"].success is True
        assert by_name["http-fail"].success is False

        # Every result carries trace & span IDs and topology labels.
        for res in results:
            assert res.trace_id is not None and len(res.trace_id) == 32
            assert res.span_id is not None and len(res.span_id) == 16
            assert res.region == "us-west-2"
            assert res.cluster == "k3s-dev"

        # Verify exported spans and attributes.
        spans = span_exporter.get_finished_spans()
        assert len(spans) == 4
        spans_by_target = {s.attributes["probe.name"]: s for s in spans if s.attributes}

        for name in ("dns-ok", "tcp-ok", "http-ok", "http-fail"):
            span = spans_by_target[name]
            assert span.attributes is not None
            assert span.attributes["service.name"] == "otel-net-prober-test"
            assert span.attributes["region"] == "us-west-2"
            assert span.attributes["cluster"] == "k3s-dev"
            assert "probe.type" in span.attributes
            assert "probe.target" in span.attributes

        assert spans_by_target["http-ok"].status.status_code == StatusCode.OK
        assert spans_by_target["http-fail"].status.status_code == StatusCode.ERROR

        # Verify golden-signal metrics.
        metrics_data = metric_reader.get_metrics_data()
        assert metrics_data is not None

        metrics_by_name: dict[str, Any] = {}
        for resource_metrics in metrics_data.resource_metrics:
            for scope_metrics in resource_metrics.scope_metrics:
                for metric in scope_metrics.metrics:
                    metrics_by_name[metric.name] = metric

        assert "probe.duration.ms" in metrics_by_name
        assert "probe.requests.total" in metrics_by_name
        assert "probe.errors.total" in metrics_by_name
        assert "probe.target.up" in metrics_by_name

        # Total requests == 4 across all targets.
        req_points = metrics_by_name["probe.requests.total"].data.data_points
        assert sum(p.value for p in req_points) == 4

        # Total errors == 1 (only http-fail).
        err_points = metrics_by_name["probe.errors.total"].data.data_points
        assert sum(p.value for p in err_points) == 1
        assert err_points[0].attributes["probe.name"] == "http-fail"

        # Target up gauge reports 1 for healthy targets and 0 for http-fail.
        up_points = {
            p.attributes["probe.name"]: p.value
            for p in metrics_by_name["probe.target.up"].data.data_points
        }
        assert up_points == {
            "dns-ok": 1,
            "tcp-ok": 1,
            "http-ok": 1,
            "http-fail": 0,
        }

        # Latency histogram recorded 4 observations total.
        hist_points = metrics_by_name["probe.duration.ms"].data.data_points
        assert sum(p.count for p in hist_points) == 4
    finally:
        telemetry.shutdown()
