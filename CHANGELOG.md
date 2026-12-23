# Changelog

All notable changes to `otel-net-prober` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-12-23

### Added
- Multi-arch (`linux/amd64`, `linux/arm64`) GHCR container release workflow and PyPI Trusted Publisher workflow (`.github/workflows/release.yml`).
- `CONTRIBUTING.md`, `CHANGELOG.md`, and GitHub issue templates for bug reports and feature requests.
- Comparison table and one-command `uvx` / `ghcr.io` quickstarts in `README.md`.
- `[project.urls]` metadata in `pyproject.toml`.

### Changed
- Lowered `requires-python` from `>=3.13` to `>=3.11` for broader ecosystem compatibility.

## [0.1.0] - 2026-04-12

### Added
- Asynchronous synthetic probing engine supporting **DNS**, **TCP connect**, and **HTTP(S)** targets with concurrency limiting and per-target interval/timeout overrides.
- Native OpenTelemetry instrumentation exporting `CLIENT` spans (`probe.dns`, `probe.tcp`, `probe.http`) and golden-signal metrics (`probe.duration.ms`, `probe.requests.total`, `probe.errors.total`, `probe.target.up`) over OTLP/gRPC.
- Trace-correlated structured JSON logging (`trace_id`, `span_id`, `region`, `cluster`, probe outcome).
- Pydantic v2 YAML configuration loader with environment variable overrides (`OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME`, `PROBER_REGION`, `PROBER_CLUSTER`).
- CLI (`otel-net-prober run --config ... [--once] [--json-summary]`) with CI-friendly exit codes.
- Turnkey local observability stack (`docker-compose.yml`) with OpenTelemetry Collector, Prometheus, and pre-provisioned Grafana dashboard.
- Stateless `k3s-dev` Kubernetes manifests (`k8s/`) with `ConfigMap`-backed runtime configuration and hardened non-root container security context.
- Multi-stage BuildKit `Dockerfile`, deterministic offline `pytest` suite with in-memory OTel assertions, and GitHub Actions CI workflow.
