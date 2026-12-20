"""Deterministic offline unit tests for DNS, TCP, and HTTP(S) probes."""

from __future__ import annotations

import asyncio
import socket
from typing import Any

import httpx
import pytest

from otel_net_prober.config import ProbeType, TargetConfig
from otel_net_prober.probes import probe_dns, probe_http, probe_tcp


class _DummyWriter:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        return None


async def test_probe_dns_success(monkeypatch: pytest.MonkeyPatch) -> None:
    loop = asyncio.get_running_loop()

    async def fake_getaddrinfo(*_args: Any, **_kwargs: Any) -> list[Any]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0)),
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2606:2800:220:1:248:1893:25c8:1946", 0)),
        ]

    monkeypatch.setattr(loop, "getaddrinfo", fake_getaddrinfo)
    target = TargetConfig(name="example-dns", type=ProbeType.DNS, target="example.com")
    result = await probe_dns(target, timeout_seconds=2.0)

    assert result.success is True
    assert result.probe_type == ProbeType.DNS
    assert result.resolved_ips == ["2606:2800:220:1:248:1893:25c8:1946", "93.184.216.34"]
    assert result.error is None
    assert result.duration_ms >= 0.0


async def test_probe_dns_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    loop = asyncio.get_running_loop()

    async def fake_getaddrinfo(*_args: Any, **_kwargs: Any) -> list[Any]:
        raise socket.gaierror("NXDOMAIN")

    monkeypatch.setattr(loop, "getaddrinfo", fake_getaddrinfo)
    target = TargetConfig(name="bad-dns", type=ProbeType.DNS, target="nonexistent.invalid")
    result = await probe_dns(target, timeout_seconds=2.0)

    assert result.success is False
    assert result.error is not None
    assert "NXDOMAIN" in result.error


async def test_probe_tcp_success(monkeypatch: pytest.MonkeyPatch) -> None:
    dummy_writer = _DummyWriter()

    async def fake_open_connection(_host: str, _port: int) -> tuple[object, _DummyWriter]:
        return object(), dummy_writer

    monkeypatch.setattr(asyncio, "open_connection", fake_open_connection)
    target = TargetConfig(name="edge-tcp", type=ProbeType.TCP, target="1.1.1.1", port=443)
    result = await probe_tcp(target, timeout_seconds=2.0)

    assert result.success is True
    assert result.target == "1.1.1.1:443"
    assert dummy_writer.closed is True


async def test_probe_tcp_connection_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_open_connection(_host: str, _port: int) -> tuple[object, _DummyWriter]:
        raise ConnectionRefusedError("Connection refused")

    monkeypatch.setattr(asyncio, "open_connection", fake_open_connection)
    target = TargetConfig(name="closed-tcp", type=ProbeType.TCP, target="127.0.0.1", port=9999)
    result = await probe_tcp(target, timeout_seconds=2.0)

    assert result.success is False
    assert result.error is not None
    assert "Connection refused" in result.error


async def test_probe_http_success() -> None:
    transport = httpx.MockTransport(lambda _req: httpx.Response(200, text="ok"))
    target = TargetConfig(
        name="api-health",
        type=ProbeType.HTTP,
        target="https://service.local/healthz",
        expected_status=200,
    )
    async with httpx.AsyncClient(transport=transport) as client:
        result = await probe_http(target, timeout_seconds=2.0, client=client)

    assert result.success is True
    assert result.status_code == 200
    assert result.error is None


async def test_probe_http_unexpected_status() -> None:
    transport = httpx.MockTransport(lambda _req: httpx.Response(503, text="unavailable"))
    target = TargetConfig(
        name="api-health",
        type=ProbeType.HTTP,
        target="https://service.local/healthz",
        expected_status=200,
    )
    async with httpx.AsyncClient(transport=transport) as client:
        result = await probe_http(target, timeout_seconds=2.0, client=client)

    assert result.success is False
    assert result.status_code == 503
    assert result.error is not None
    assert "503" in result.error


async def test_probe_http_timeout() -> None:
    def _raise_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    transport = httpx.MockTransport(_raise_timeout)
    target = TargetConfig(
        name="slow-api",
        type=ProbeType.HTTP,
        target="https://service.local/slow",
    )
    async with httpx.AsyncClient(transport=transport) as client:
        result = await probe_http(target, timeout_seconds=0.5, client=client)

    assert result.success is False
    assert result.error is not None
    assert "timed out" in result.error
