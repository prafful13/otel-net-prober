# otel-net-prober

[![CI](https://github.com/prafful13/otel-net-prober/actions/workflows/ci.yml/badge.svg)](https://github.com/prafful13/otel-net-prober/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)

**OpenTelemetry Synthetic Network & Service Prober + k3s Observability Stack.**

`otel-net-prober` continuously executes asynchronous **DNS**, **TCP connect**, and **HTTP(S)** synthetic probes configured via external YAML, emitting vendor-neutral **OpenTelemetry traces and golden-signal metrics** over OTLP/gRPC alongside structured JSON logs correlated by `trace_id` and `span_id`.

---

## Why `otel-net-prober`? (vs. Prometheus Blackbox Exporter & SaaS Synthetics)

| Capability | `otel-net-prober` | Prometheus Blackbox Exporter | SaaS Synthetics (Datadog / Checkly / Pingdom) |
| --- | --- | --- | --- |
| **Native OTLP Traces** | Native OTel `CLIENT` spans (`probe.dns`, `probe.tcp`, `probe.http`) over OTLP/gRPC | Metrics only (no trace spans) | Vendor-proprietary traces or extra add-on |
| **Trace-Correlated Logs** | Structured JSON logs on `stdout` stamped with `trace_id` & `span_id` | Uncorrelated text logs | Proprietary log correlation |
| **Golden-Signal Metrics** | OTel latency histogram, request/error counters, and availability gauge | Scrape-only Prometheus metrics | Vendor-specific metric schemas |
| **Turnkey Grafana Stack** | `docker compose up` with OTel Collector, Prometheus & pre-provisioned Grafana dashboard | Requires manual Prometheus + Grafana wiring | Managed UI with per-check SaaS billing |
| **Vendor Lock-In & Cost** | **Zero SaaS lock-in** — 100% open-source Apache-2.0, runs locally or on k3s/k8s | Open-source, Prometheus-centric | Per-run / per-location SaaS pricing & lock-in |

---

## Architecture

```mermaid
flowchart LR
    CFG["config.yaml / k8s ConfigMap"] --> PROBER["otel-net-prober (asyncio)"]

    PROBER -->|DNS lookup| T_DNS["DNS Targets"]
    PROBER -->|TCP handshake| T_TCP["TCP Endpoints"]
    PROBER -->|HTTP/S GET| T_HTTP["HTTP(S) Services"]

    PROBER -->|OTLP/gRPC :4317\nTraces + Golden Signals| OTEL["OpenTelemetry Collector"]
    OTEL -->|Prometheus Exporter :8889| PROM["Prometheus"]
    PROM -->|PromQL| GRAF["Grafana\n(Pre-provisioned Dashboard)"]
```

### Telemetry Contract

| Signal | Name | Type / Unit | Key Attributes |
| --- | --- | --- | --- |
| Trace | `probe.dns`, `probe.tcp`, `probe.http` | Span (`CLIENT`) | `service.name`, `probe.name`, `probe.type`, `probe.target`, `region`, `cluster`, `probe.success`, `probe.duration_ms` |
| Metric | `probe.duration.ms` | Histogram (`ms`) | `service.name`, `probe.name`, `probe.type`, `probe.target`, `region`, `cluster`, `status` |
| Metric | `probe.requests.total` | Counter (`1`) | `service.name`, `probe.name`, `probe.type`, `probe.target`, `region`, `cluster`, `status` |
| Metric | `probe.errors.total` | Counter (`1`) | `service.name`, `probe.name`, `probe.type`, `probe.target`, `region`, `cluster` |
| Metric | `probe.target.up` | Gauge (`1` / `0`) | `service.name`, `probe.name`, `probe.type`, `probe.target`, `region`, `cluster` |
| Logs | Structured JSON (`stdout`) | JSON | `trace_id`, `span_id`, `service.name`, `region`, `cluster`, `probe.type`, `probe.target`, `duration_ms`, `success` |

---

## Quickstart

### 1. One-Command CLI (`uvx`)

Run a one-shot synthetic probe directly without cloning or managing a virtualenv (exits `0` if all targets are up, `1` otherwise):

```bash
uvx otel-net-prober run --config config.yaml --once
```

### 2. One-Command Container (`ghcr.io`)

Pull and run the multi-arch (`linux/amd64`, `linux/arm64`) container image with your own `config.yaml`:

```bash
docker run --rm -v "$(pwd)/config.yaml:/etc/otel-net-prober/config.yaml:ro" \
  ghcr.io/prafful13/otel-net-prober:latest run --config /etc/otel-net-prober/config.yaml --once
```

### 3. Full Local Observability Stack (`docker compose`)

Spin up `otel-net-prober` + `otel-collector` + `prometheus` + `grafana` with a pre-provisioned dashboard:

```bash
docker compose up -d
# or: make up
```

- **Grafana:** `http://localhost:3000` (anonymous admin enabled; open **Observability -> OTel Synthetic Network Prober Overview**)
- **Prometheus:** `http://localhost:9090`
- **OTel Collector Metrics:** `http://localhost:8889/metrics`

Stop the stack:

```bash
docker compose down
# or: make down
```

### 4. Local Development (`uv`)

```bash
uv sync --all-groups
uv run ruff check .
uv run pytest

# One-shot synthetic probe run (exits 0 if all targets are up, 1 otherwise)
uv run otel-net-prober run --config config.yaml --once
```

### 5. Local Kubernetes (`k3s-dev`)

Build the container image and deploy the stateless `ConfigMap`-backed manifests into the `observability` namespace:

```bash
make docker-build
# If using k3s / Colima / Lima, import the local image into containerd as needed
make k8s-deploy
kubectl -n observability get pods,svc
```

Runtime targets and intervals live in `k8s/configmap.yaml`, so you can tune probe schedules without rebuilding the container image.

---

## Configuration Reference

`config.yaml` supports environment variable overrides for container and Kubernetes deployments:

| Environment Variable | Overrides |
| --- | --- |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `otel.otlp_endpoint` |
| `OTEL_SERVICE_NAME` | `otel.service_name` |
| `PROBER_REGION` | `region` |
| `PROBER_CLUSTER` | `cluster` |

Example `config.yaml`:

```yaml
region: local
cluster: k3s-dev
default_interval_seconds: 15
default_timeout_seconds: 5
max_concurrency: 20

otel:
  service_name: otel-net-prober
  otlp_endpoint: http://localhost:4317
  insecure: true
  export_interval_ms: 10000

targets:
  - name: cloudflare-dns
    type: dns
    target: cloudflare.com

  - name: cloudflare-tcp-443
    type: tcp
    target: 1.1.1.1
    port: 443

  - name: example-https
    type: http
    target: https://example.com
    http_method: GET
    expected_status: 200
```

---

## Repository Layout

```text
otel-net-prober/
├── .github/
│   ├── ISSUE_TEMPLATE/                # Bug report & feature request forms
│   └── workflows/
│       ├── ci.yml                     # uv + ruff + pytest + BuildKit CI
│       └── release.yml                # Tag-triggered multi-arch GHCR & PyPI Trusted Publisher
├── deploy/
│   ├── otel-collector-config.yaml     # OTLP -> Prometheus + debug pipeline
│   ├── prometheus.yml                 # Scrapes otel-collector:8889
│   └── grafana/
│       ├── provisioning/              # Auto-provisioned datasource & dashboards
│       └── dashboards/prober-overview.json
├── k8s/                               # k3s-dev namespace, configmap, deployment, service
├── src/otel_net_prober/
│   ├── cli.py                         # CLI (`run --config ... [--once]`)
│   ├── config.py                      # Pydantic v2 config & YAML/env loader
│   ├── models.py                      # Structured ProbeResult model
│   ├── probes.py                      # Async DNS, TCP, HTTP(S) probes
│   ├── runner.py                      # Concurrency-bounded scheduler + OTel spans/metrics
│   └── telemetry.py                   # OTel SDK setup & structured JSON logging
├── tests/                             # Deterministic offline unit tests + OTel in-memory assertions
├── CHANGELOG.md
├── CONTRIBUTING.md
├── config.yaml
├── docker-compose.yml
├── Dockerfile
├── Makefile
└── pyproject.toml
```

---

## License

Licensed under the [Apache License 2.0](LICENSE).
