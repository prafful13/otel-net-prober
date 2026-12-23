"""OpenTelemetry Synthetic Network & Service Prober."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("otel-net-prober")
except PackageNotFoundError:  # pragma: no cover
    __version__ = "0.2.0"

__all__ = ["__version__"]
