"""Unit tests for YAML configuration loading and validation."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from otel_net_prober.config import ProberConfig, ProbeType, TargetConfig, load_config


def test_load_config_from_yaml_and_defaults(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        """
region: us-west-2
cluster: prod-eks
default_interval_seconds: 20
default_timeout_seconds: 3
targets:
  - name: dns-check
    type: dns
    target: example.com
  - name: tcp-check
    type: tcp
    target: 10.0.0.1
    port: 443
    timeout_seconds: 1.5
  - name: http-check
    type: http
    target: https://example.com/health
    expected_status: 204
""",
        encoding="utf-8",
    )

    cfg = load_config(cfg_file)
    assert cfg.region == "us-west-2"
    assert cfg.cluster == "prod-eks"
    assert len(cfg.targets) == 3
    assert cfg.effective_interval(cfg.targets[0]) == 20.0
    assert cfg.effective_timeout(cfg.targets[0]) == 3.0
    assert cfg.effective_timeout(cfg.targets[1]) == 1.5
    assert cfg.targets[2].expected_status == 204


def test_load_config_env_overrides(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        """
region: local
cluster: k3s-dev
targets:
  - name: dns-check
    type: dns
    target: example.com
""",
        encoding="utf-8",
    )

    monkeypatch.setenv("PROBER_REGION", "eu-central-1")
    monkeypatch.setenv("PROBER_CLUSTER", "k3s-staging")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://collector:4317")
    monkeypatch.setenv("OTEL_SERVICE_NAME", "custom-prober")

    cfg = load_config(cfg_file)
    assert cfg.region == "eu-central-1"
    assert cfg.cluster == "k3s-staging"
    assert cfg.otel.otlp_endpoint == "http://collector:4317"
    assert cfg.otel.service_name == "custom-prober"


def test_tcp_target_requires_port() -> None:
    with pytest.raises(ValidationError, match="requires a 'port'"):
        TargetConfig(name="bad-tcp", type=ProbeType.TCP, target="1.1.1.1")


def test_http_target_requires_scheme() -> None:
    with pytest.raises(ValidationError, match="must start with"):
        TargetConfig(name="bad-http", type=ProbeType.HTTP, target="example.com")


def test_prober_config_requires_at_least_one_target() -> None:
    with pytest.raises(ValidationError):
        ProberConfig(targets=[])
