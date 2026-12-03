"""Shared data types for the coldstart checker."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PASS = "PASS"
FAIL = "FAIL"
ERROR = "ERROR"
VERDICTS = (PASS, FAIL, ERROR)
EXPECTED_VERDICTS = (PASS, FAIL)


@dataclass(frozen=True)
class Expect:
    """The verdicts a manifest expects for the init and no-init runs."""

    init: str
    noinit: str

    def as_dict(self) -> dict[str, str]:
        return {"init": self.init, "noinit": self.noinit}

    def label(self) -> str:
        return f"{self.init}/{self.noinit}"


@dataclass(frozen=True)
class NoInitSpec:
    """How a no-init run is produced.

    define: compile the design a second time with a preprocessor macro, which
    is what the original coldstart cases use.

    strip: compile once, then remove register preset values from the hardware
    IR of the selected modules. This works on RTL that was not written for
    coldstart, such as third-party cores.
    """

    mode: str = "define"
    define: str = "NO_INIT"
    modules: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        data: dict[str, object] = {"mode": self.mode}
        if self.mode == "define":
            data["define"] = self.define
        if self.modules:
            data["modules"] = list(self.modules)
        if self.exclude:
            data["exclude"] = list(self.exclude)
        return data

    def summary(self) -> str:
        if self.mode == "strip":
            if self.modules:
                return "strip presets in " + ", ".join(self.modules)
            if self.exclude:
                return "strip presets except " + ", ".join(self.exclude)
            return "strip presets in every module"
        return f"compile with -D{self.define}"


@dataclass(frozen=True)
class Case:
    """One design to check, plus the optional fixed variant."""

    name: str
    top: str
    files: tuple[Path, ...]
    klass: str
    prop: str
    expect: Expect
    bound: int | None
    noinit: NoInitSpec
    include: tuple[Path, ...]
    timeout: int | None = None
    note: str = ""
    defines: tuple[str, ...] = ()
    rewrites: tuple[str, ...] = ()
    fixed: Case | None = None


@dataclass(frozen=True)
class Manifest:
    """A validated case manifest."""

    path: Path
    schema: str
    bound: int
    timeout: int
    include: tuple[Path, ...]
    noinit: NoInitSpec
    cases: tuple[Case, ...]
    defines: tuple[str, ...] = ()
    rewrites: tuple[str, ...] = ()
