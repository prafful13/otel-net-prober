# Contributing to `otel-net-prober`

Thank you for your interest in contributing to `otel-net-prober`! We welcome bug reports, feature requests, documentation improvements, and pull requests.

## Development Setup

### Prerequisites
- Python **3.11+**
- [`uv`](https://docs.astral.sh/uv/) for dependency management and virtualenvs
- Docker & Docker Compose (optional, for running the full local observability stack)

### Install & Verify Locally

```bash
git clone https://github.com/prafful13/otel-net-prober.git
cd otel-net-prober

uv sync --all-groups
uv run ruff check .
uv run ruff format --check .
uv run pytest -v
```

## Coding Standards

- **Typing:** Use strict Python type hints across `src/` and `tests/`. Maintain compatibility with Python **3.11+**.
- **Formatting & Linting:** All code must pass `uv run ruff check .` and `uv run ruff format --check .`.
- **Testing:** Add deterministic, offline unit tests for new probe types, configuration options, or telemetry signals. Mock network and socket boundaries so `pytest` runs fast with no internet dependency.
- **Telemetry Contract:** Preserve OpenTelemetry semantic naming and attributes (`probe.duration.ms`, `probe.requests.total`, `probe.errors.total`, `probe.target.up`, and `trace_id`/`span_id` log correlation).
- **Security:** Never commit plaintext secrets, tokens, or credentials.

## Pull Request Process

1. Fork the repository and create a feature branch from `main` (e.g., `feat/tls-expiry-probe` or `fix/dns-timeout`).
2. Make your changes and include relevant tests and documentation updates.
3. Run the local quality checks (`ruff check`, `ruff format --check`, `pytest -v`).
4. Open a pull request with a clear description of the motivation, changes, and verification steps.

## Reporting Issues

Please use the GitHub issue templates for [bug reports](https://github.com/prafful13/otel-net-prober/issues/new?template=bug_report.yml) and [feature requests](https://github.com/prafful13/otel-net-prober/issues/new?template=feature_request.yml).
