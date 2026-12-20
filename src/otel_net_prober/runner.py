"""Async probe scheduling engine with OpenTelemetry tracing and golden-signal metrics."""

from __future__ import annotations

import asyncio
import logging

import httpx
from opentelemetry.trace import SpanKind, Status, StatusCode

from otel_net_prober.config import ProberConfig, ProbeType, TargetConfig
from otel_net_prober.models import ProbeResult
from otel_net_prober.probes import execute_probe
from otel_net_prober.telemetry import TelemetryContext

logger = logging.getLogger(__name__)


class ProbeRunner:
    """Schedules and executes synthetic probes while emitting OTel traces and metrics."""

    def __init__(
        self,
        config: ProberConfig,
        telemetry: TelemetryContext,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config
        self._telemetry = telemetry
        self._injected_http_client = http_client
        self._verified_client: httpx.AsyncClient | None = None
        self._insecure_client: httpx.AsyncClient | None = None
        self._semaphore = asyncio.Semaphore(config.max_concurrency)

    def _get_http_client(self, verify_tls: bool) -> httpx.AsyncClient:
        if self._injected_http_client is not None:
            return self._injected_http_client
        if verify_tls:
            if self._verified_client is None:
                self._verified_client = httpx.AsyncClient(verify=True, follow_redirects=True)
            return self._verified_client
        if self._insecure_client is None:
            self._insecure_client = httpx.AsyncClient(verify=False, follow_redirects=True)
        return self._insecure_client

    async def aclose(self) -> None:
        """Close managed HTTP client pools."""
        if self._verified_client is not None:
            await self._verified_client.aclose()
            self._verified_client = None
        if self._insecure_client is not None:
            await self._insecure_client.aclose()
            self._insecure_client = None

    async def run_target_once(self, target: TargetConfig) -> ProbeResult:
        """Execute a single synthetic probe with OTel span, metrics, and structured log."""
        timeout_seconds = self._config.effective_timeout(target)
        target_id = (
            f"{target.target}:{target.port}"
            if target.type == ProbeType.TCP and target.port is not None
            else target.target
        )

        common_attrs: dict[str, str] = {
            "service.name": self._config.otel.service_name,
            "probe.name": target.name,
            "probe.type": target.type.value,
            "probe.target": target_id,
            "region": self._config.region,
            "cluster": self._config.cluster,
            **target.labels,
        }

        async with self._semaphore:
            with self._telemetry.tracer.start_as_current_span(
                f"probe.{target.type.value}",
                kind=SpanKind.CLIENT,
                attributes=common_attrs,
            ) as span:
                http_client = (
                    self._get_http_client(target.verify_tls)
                    if target.type == ProbeType.HTTP
                    else None
                )
                result = await execute_probe(
                    target,
                    timeout_seconds,
                    http_client=http_client,
                )

                span_ctx = span.get_span_context()
                trace_id = f"{span_ctx.trace_id:032x}" if span_ctx.trace_id else None
                span_id = f"{span_ctx.span_id:016x}" if span_ctx.span_id else None
                result = result.model_copy(
                    update={
                        "trace_id": trace_id,
                        "span_id": span_id,
                        "region": self._config.region,
                        "cluster": self._config.cluster,
                    }
                )

                span.set_attribute("probe.success", result.success)
                span.set_attribute("probe.duration_ms", round(result.duration_ms, 3))
                if result.status_code is not None:
                    span.set_attribute("http.response.status_code", result.status_code)
                if result.resolved_ips:
                    span.set_attribute("dns.resolved_ips", ",".join(result.resolved_ips))
                if result.success:
                    span.set_status(Status(StatusCode.OK))
                else:
                    span.set_status(Status(StatusCode.ERROR, result.error or "probe failed"))
                    if result.error:
                        span.set_attribute("probe.error", result.error)

                status_label = "success" if result.success else "error"
                metric_attrs = {**common_attrs, "status": status_label}

                self._telemetry.probe_duration_ms.record(result.duration_ms, metric_attrs)
                self._telemetry.probe_requests_total.add(1, metric_attrs)
                if not result.success:
                    self._telemetry.probe_errors_total.add(1, common_attrs)
                self._telemetry.target_up.set(1 if result.success else 0, common_attrs)

                logger.info(
                    "probe completed",
                    extra={
                        "structured": {
                            "service.name": self._config.otel.service_name,
                            "region": self._config.region,
                            "cluster": self._config.cluster,
                            "trace_id": trace_id,
                            "span_id": span_id,
                            "probe.name": result.target_name,
                            "probe.type": result.probe_type.value,
                            "probe.target": result.target,
                            "success": result.success,
                            "duration_ms": round(result.duration_ms, 3),
                            "status_code": result.status_code,
                            "error": result.error,
                        }
                    },
                )
                return result

    async def run_once(self) -> list[ProbeResult]:
        """Run a single cycle across all configured targets concurrently."""
        tasks = [self.run_target_once(target) for target in self._config.targets]
        return list(await asyncio.gather(*tasks))

    async def _target_loop(self, target: TargetConfig, stop_event: asyncio.Event) -> None:
        """Continuously probe a single target on its configured interval."""
        interval = self._config.effective_interval(target)
        while not stop_event.is_set():
            await self.run_target_once(target)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval)
            except TimeoutError:
                continue

    async def run_forever(self, stop_event: asyncio.Event | None = None) -> None:
        """Run all target probe loops until stop_event is signaled."""
        active_stop = stop_event or asyncio.Event()
        tasks = [
            asyncio.create_task(self._target_loop(target, active_stop), name=f"probe:{target.name}")
            for target in self._config.targets
        ]
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await self.aclose()
