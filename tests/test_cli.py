"""Tests for CLI argument parsing and --once exit status behavior."""

from __future__ import annotations

from pathlib import Path

import pytest

from otel_net_prober import cli
from otel_net_prober.config import ProbeType
from otel_net_prober.models import ProbeResult


def test_cli_once_returns_zero_when_all_probes_succeed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        """
targets:
  - name: dns-ok
    type: dns
    target: example.com
""",
        encoding="utf-8",
    )

    async def fake_run_once(_self: object) -> list[ProbeResult]:
        return [
            ProbeResult(
                target_name="dns-ok",
                probe_type=ProbeType.DNS,
                target="example.com",
                success=True,
                duration_ms=4.2,
            )
        ]

    monkeypatch.setattr("otel_net_prober.runner.ProbeRunner.run_once", fake_run_once)
    exit_code = cli.main(["run", "--config", str(cfg_file), "--once"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "[UP] dns-ok (dns) example.com" in captured.out


def test_cli_once_returns_one_when_any_probe_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        """
targets:
  - name: dns-bad
    type: dns
    target: bad.invalid
""",
        encoding="utf-8",
    )

    async def fake_run_once(_self: object) -> list[ProbeResult]:
        return [
            ProbeResult(
                target_name="dns-bad",
                probe_type=ProbeType.DNS,
                target="bad.invalid",
                success=False,
                duration_ms=12.0,
                error="NXDOMAIN",
            )
        ]

    monkeypatch.setattr("otel_net_prober.runner.ProbeRunner.run_once", fake_run_once)
    exit_code = cli.main(["run", "--config", str(cfg_file), "--once"])
    assert exit_code == 1
