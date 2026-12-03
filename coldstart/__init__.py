"""coldstart: find designs that depend on FPGA power-up state.

The public entry point is :func:`coldstart.run_check`. It takes a manifest
path and returns a structured report, so the checker can be used as a library
or as a CI gate without going through the command line.
"""

from .checker import run_check
from .manifest import ManifestError, load_manifest, select_cases
from .model import Case, Expect, Manifest, NoInitSpec
from .noinit import (
    NoInitError,
    StripResult,
    ZeroResult,
    add_zero_presets,
    strip_presets,
)
from .report import Report
from .rewrite import RewriteError, apply_rewrites
from .toolchain import Toolchain, ToolchainError, resolve_toolchain
from .version import __version__

__all__ = [
    "Case",
    "Expect",
    "Manifest",
    "ManifestError",
    "NoInitSpec",
    "NoInitError",
    "Report",
    "RewriteError",
    "StripResult",
    "Toolchain",
    "ToolchainError",
    "ZeroResult",
    "__version__",
    "add_zero_presets",
    "apply_rewrites",
    "load_manifest",
    "resolve_toolchain",
    "run_check",
    "select_cases",
    "strip_presets",
]
