"""Find and describe the CIRCT and Z3 tools coldstart needs."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class ToolchainError(RuntimeError):
    """CIRCT or Z3 could not be found."""


@dataclass(frozen=True)
class Toolchain:
    circt_bin: Path
    z3_lib: Path
    circt_version: str = "unknown"
    z3_version: str = "unknown"

    @property
    def circt_verilog(self) -> Path:
        return self.circt_bin / "circt-verilog"

    @property
    def circt_bmc(self) -> Path:
        return self.circt_bin / "circt-bmc"

    def as_dict(self) -> dict[str, str]:
        return {
            "circt_bin": str(self.circt_bin),
            "circt_version": self.circt_version,
            "z3_lib": str(self.z3_lib),
            "z3_version": self.z3_version,
        }


def resolve_toolchain(
    root: Path,
    circt_bin: str | None = None,
    z3_lib: str | None = None,
) -> Toolchain:
    circt = _resolve_circt(root, circt_bin)
    z3 = _resolve_z3(z3_lib)
    return Toolchain(
        circt_bin=circt,
        z3_lib=z3,
        circt_version=_circt_version(circt),
        z3_version=_z3_version(),
    )


def _resolve_circt(root: Path, explicit: str | None) -> Path:
    if explicit:
        path = Path(explicit).expanduser()
        if (path / "circt-verilog").is_file() and (path / "circt-bmc").is_file():
            return path.resolve()
        raise ToolchainError(
            f"--circt-bin does not contain circt-verilog and circt-bmc: {path}"
        )

    candidates: list[str] = []
    env = os.environ.get("CIRCT_BIN")
    if env:
        candidates.append(env)
    candidates.append(str(root / ".tools" / "circt" / "bin"))
    candidates.extend(str(path) for path in sorted(root.glob(".tools/circt/*/bin")))

    for candidate in candidates:
        path = Path(candidate).expanduser()
        if (path / "circt-verilog").is_file() and (path / "circt-bmc").is_file():
            return path.resolve()

    verilog = shutil.which("circt-verilog")
    bmc = shutil.which("circt-bmc")
    if verilog and bmc:
        return Path(verilog).resolve().parent

    raise ToolchainError(
        "could not find circt-verilog and circt-bmc.\n"
        "  pass --circt-bin, set CIRCT_BIN, or extract a release under .tools/circt.\n"
        "  releases: https://github.com/llvm/circt/releases"
    )


def _resolve_z3(explicit: str | None) -> Path:
    if explicit:
        path = Path(explicit).expanduser()
        if path.is_file():
            return path.resolve()
        raise ToolchainError(f"--z3-lib is not a file: {path}")

    candidates: list[str] = []
    env = os.environ.get("Z3_LIB")
    if env:
        candidates.append(env)

    brew = shutil.which("brew")
    if brew:
        try:
            prefix = subprocess.run(
                [brew, "--prefix", "z3"],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout.strip()
        except (subprocess.SubprocessError, OSError):
            prefix = ""
        if prefix:
            candidates.append(str(Path(prefix) / "lib" / "libz3.dylib"))
            candidates.append(str(Path(prefix) / "lib" / "libz3.so"))

    candidates += [
        "/opt/homebrew/lib/libz3.dylib",
        "/usr/local/lib/libz3.dylib",
        "/usr/lib/libz3.so",
        "/usr/lib/x86_64-linux-gnu/libz3.so",
        "/usr/lib/aarch64-linux-gnu/libz3.so",
    ]

    from ctypes.util import find_library

    found = find_library("z3")
    if found:
        candidates.append(found)
        if not Path(found).is_absolute():
            candidates.append(str(Path("/usr/lib") / found))
            candidates.append(str(Path("/usr/local/lib") / found))

    for candidate in candidates:
        path = Path(candidate).expanduser()
        if path.is_file():
            return path.resolve()

    raise ToolchainError(
        "could not find the Z3 shared library.\n"
        "  pass --z3-lib, or set Z3_LIB to libz3.dylib or libz3.so.\n"
        "  macOS: brew install z3   Debian/Ubuntu: apt install libz3-dev"
    )


def _circt_version(circt_bin: Path) -> str:
    text = _run_text([str(circt_bin / "circt-verilog"), "--version"])
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in lines:
        if line.startswith("CIRCT"):
            return line
    return lines[0] if lines else "unknown"


def _z3_version() -> str:
    z3 = shutil.which("z3")
    if not z3:
        return "unknown"
    text = _run_text([z3, "--version"])
    first = text.splitlines()[0].strip() if text.strip() else ""
    return first or "unknown"


def _run_text(argv: list[str]) -> str:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=10)
    except (subprocess.SubprocessError, OSError):
        return ""
    return (proc.stdout + proc.stderr).strip()
