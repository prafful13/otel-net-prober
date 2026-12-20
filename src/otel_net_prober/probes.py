"""Async synthetic probe implementations for DNS, TCP, and HTTP(S)."""

from __future__ import annotations

import asyncio
import contextlib
import socket
import time

import httpx

from otel_net_prober.config import ProbeType, TargetConfig
from otel_net_prober.models import ProbeResult


async def probe_dns(target: TargetConfig, timeout_seconds: float) -> ProbeResult:
    """Resolve a hostname via the event loop's async DNS resolver."""
    start = time.perf_counter()
    loop = asyncio.get_running_loop()
    try:
        infos = await asyncio.wait_for(
            loop.getaddrinfo(target.target, None, type=socket.SOCK_STREAM),
            timeout=timeout_seconds,
        )
        duration_ms = (time.perf_counter() - start) * 1000.0
        resolved_ips = sorted({str(info[4][0]) for info in infos})
        if not resolved_ips:
            return ProbeResult(
                target_name=target.name,
                probe_type=ProbeType.DNS,
                target=target.target,
                success=False,
                duration_ms=duration_ms,
                error="DNS resolution returned no IP addresses",
            )
        return ProbeResult(
            target_name=target.name,
            probe_type=ProbeType.DNS,
            target=target.target,
            success=True,
            duration_ms=duration_ms,
            resolved_ips=resolved_ips,
        )
    except TimeoutError:
        duration_ms = (time.perf_counter() - start) * 1000.0
        return ProbeResult(
            target_name=target.name,
            probe_type=ProbeType.DNS,
            target=target.target,
            success=False,
            duration_ms=duration_ms,
            error=f"DNS resolution timed out after {timeout_seconds}s",
        )
    except OSError as exc:
        duration_ms = (time.perf_counter() - start) * 1000.0
        return ProbeResult(
            target_name=target.name,
            probe_type=ProbeType.DNS,
            target=target.target,
            success=False,
            duration_ms=duration_ms,
            error=f"DNS resolution failed: {exc}",
        )


async def probe_tcp(target: TargetConfig, timeout_seconds: float) -> ProbeResult:
    """Measure TCP 3-way handshake reachability to host:port."""
    if target.port is None:
        raise ValueError(f"TCP target '{target.name}' requires a port")

    start = time.perf_counter()
    target_label = f"{target.target}:{target.port}"
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(target.target, target.port),
            timeout=timeout_seconds,
        )
        duration_ms = (time.perf_counter() - start) * 1000.0
        writer.close()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
        return ProbeResult(
            target_name=target.name,
            probe_type=ProbeType.TCP,
            target=target_label,
            success=True,
            duration_ms=duration_ms,
        )
    except TimeoutError:
        duration_ms = (time.perf_counter() - start) * 1000.0
        return ProbeResult(
            target_name=target.name,
            probe_type=ProbeType.TCP,
            target=target_label,
            success=False,
            duration_ms=duration_ms,
            error=f"TCP connect timed out after {timeout_seconds}s",
        )
    except OSError as exc:
        duration_ms = (time.perf_counter() - start) * 1000.0
        return ProbeResult(
            target_name=target.name,
            probe_type=ProbeType.TCP,
            target=target_label,
            success=False,
            duration_ms=duration_ms,
            error=f"TCP connect failed: {exc}",
        )


async def probe_http(
    target: TargetConfig,
    timeout_seconds: float,
    *,
    client: httpx.AsyncClient | None = None,
) -> ProbeResult:
    """Execute an HTTP(S) synthetic probe and validate status code."""
    start = time.perf_counter()
    owns_client = client is None
    active_client = (
        client
        if client is not None
        else httpx.AsyncClient(verify=target.verify_tls, follow_redirects=True)
    )
    try:
        response = await active_client.request(
            method=target.http_method.upper(),
            url=target.target,
            timeout=timeout_seconds,
        )
        duration_ms = (time.perf_counter() - start) * 1000.0
        if target.expected_status is not None:
            ok = response.status_code == target.expected_status
        else:
            ok = 200 <= response.status_code < 300

        error_msg = (
            None
            if ok
            else (
                f"Unexpected HTTP status {response.status_code} "
                f"(expected {target.expected_status or '2xx'})"
            )
        )
        return ProbeResult(
            target_name=target.name,
            probe_type=ProbeType.HTTP,
            target=target.target,
            success=ok,
            duration_ms=duration_ms,
            status_code=response.status_code,
            error=error_msg,
        )
    except httpx.TimeoutException:
        duration_ms = (time.perf_counter() - start) * 1000.0
        return ProbeResult(
            target_name=target.name,
            probe_type=ProbeType.HTTP,
            target=target.target,
            success=False,
            duration_ms=duration_ms,
            error=f"HTTP request timed out after {timeout_seconds}s",
        )
    except httpx.HTTPError as exc:
        duration_ms = (time.perf_counter() - start) * 1000.0
        return ProbeResult(
            target_name=target.name,
            probe_type=ProbeType.HTTP,
            target=target.target,
            success=False,
            duration_ms=duration_ms,
            error=f"HTTP request failed: {exc}",
        )
    finally:
        if owns_client:
            await active_client.aclose()


async def execute_probe(
    target: TargetConfig,
    timeout_seconds: float,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> ProbeResult:
    """Dispatch a probe target to its protocol-specific implementation."""
    if target.type == ProbeType.DNS:
        return await probe_dns(target, timeout_seconds)
    if target.type == ProbeType.TCP:
        return await probe_tcp(target, timeout_seconds)
    if target.type == ProbeType.HTTP:
        return await probe_http(target, timeout_seconds, client=http_client)
    raise ValueError(f"Unsupported probe type: {target.type}")
