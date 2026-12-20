"""Command-line interface for otel-net-prober."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import signal
import sys
from collections.abc import Sequence

from otel_net_prober import __version__
from otel_net_prober.config import load_config
from otel_net_prober.runner import ProbeRunner
from otel_net_prober.telemetry import configure_logging, setup_telemetry


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="otel-net-prober",
        description="OpenTelemetry Synthetic Network & Service Prober",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)
    run_parser = subparsers.add_parser("run", help="Run synthetic probes from a config file.")
    run_parser.add_argument(
        "--config",
        "-c",
        required=True,
        help="Path to prober YAML configuration file.",
    )
    run_parser.add_argument(
        "--once",
        action="store_true",
        help="Execute one probe cycle across all targets and exit (0 = all up, 1 = any failed).",
    )
    run_parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Structured log verbosity level.",
    )
    run_parser.add_argument(
        "--json-summary",
        action="store_true",
        help="Print JSON summary of probe results to stdout when running with --once.",
    )
    return parser


async def _run_command(
    config_path: str,
    *,
    once: bool,
    json_summary: bool,
) -> int:
    config = load_config(config_path)
    telemetry = setup_telemetry(config, register_global=True)
    runner = ProbeRunner(config, telemetry)

    try:
        if once:
            results = await runner.run_once()
            if json_summary:
                print(json.dumps([r.model_dump(mode="json") for r in results], indent=2))
            else:
                for res in results:
                    state = "UP" if res.success else "DOWN"
                    detail = f" ({res.error})" if res.error else ""
                    print(
                        f"[{state}] {res.target_name} ({res.probe_type.value}) "
                        f"{res.target} {res.duration_ms:.1f}ms{detail}"
                    )
            return 0 if all(r.success for r in results) else 1

        stop_event = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(sig, stop_event.set)

        await runner.run_forever(stop_event=stop_event)
        return 0
    finally:
        await runner.aclose()
        telemetry.force_flush()
        telemetry.shutdown()


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "run":
        configure_logging(args.log_level)
        return asyncio.run(
            _run_command(
                args.config,
                once=args.once,
                json_summary=args.json_summary,
            )
        )
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
