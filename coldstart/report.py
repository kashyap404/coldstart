"""Result types and rendering for a coldstart run."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .model import ERROR, Case, Expect, Manifest
from .toolchain import Toolchain
from .version import __version__

REPORT_SCHEMA = "coldstart.report.v1"


@dataclass
class RunOutcome:
    """One compile or BMC result for one mode."""

    verdict: str
    exit_code: int
    duration_s: float
    log: str
    ir: str
    output: str
    compile_log: str = ""
    compile_output: str = ""
    compile_ok: bool = True
    presets_removed: int | None = None
    presets_added: int | None = None
    rewrites: dict[str, int] | None = None

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "verdict": self.verdict,
            "exit_code": self.exit_code,
            "duration_s": self.duration_s,
            "log": self.log,
            "ir": self.ir,
            "compile_log": self.compile_log,
            "compile_ok": self.compile_ok,
            "output_tail": tail(self.output),
        }
        if self.compile_output:
            data["compile_output_tail"] = tail(self.compile_output)
        if self.presets_removed is not None:
            data["presets_removed"] = self.presets_removed
        if self.presets_added is not None:
            data["presets_added"] = self.presets_added
        if self.rewrites:
            data["rewrites"] = dict(self.rewrites)
        return data


@dataclass
class DesignResult:
    """Init and no-init results for one design."""

    case: Case
    kind: str
    bound: int
    init: RunOutcome
    noinit: RunOutcome
    expected: Expect
    match: bool
    flip: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.case.name,
            "kind": self.kind,
            "class": self.case.klass,
            "property": self.case.prop,
            "top": self.case.top,
            "files": [str(path) for path in self.case.files],
            "include": [str(path) for path in self.case.include],
            "defines": list(self.case.defines),
            "rewrite": list(self.case.rewrites),
            "bound": self.bound,
            "noinit": self.case.noinit.as_dict(),
            "expected": self.expected.as_dict(),
            "observed": {
                "init": self.init.verdict,
                "noinit": self.noinit.verdict,
            },
            "match": self.match,
            "flip": self.flip,
            "runs": {
                "init": self.init.as_dict(),
                "noinit": self.noinit.as_dict(),
            },
        }


@dataclass
class Report:
    manifest: Manifest
    toolchain: Toolchain | None
    designs: list[DesignResult]
    generated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )

    def summary(self) -> dict[str, int]:
        total = len(self.designs)
        mismatch = sum(1 for design in self.designs if not design.match)
        errors = sum(
            1
            for design in self.designs
            if ERROR in (design.init.verdict, design.noinit.verdict)
        )
        flips = sum(1 for design in self.designs if design.flip)
        return {
            "designs": total,
            "ok": total - mismatch,
            "mismatch": mismatch,
            "error": errors,
            "flips": flips,
        }

    def warnings(self) -> list[str]:
        notes = []
        for design in self.designs:
            rewrites = design.init.rewrites or {}
            for name, count in sorted(rewrites.items()):
                if not count:
                    continue
                if name == "async-resets-as-sync":
                    notes.append(
                        f"{design.case.name}: treated {count} asynchronous reset(s) "
                        "as synchronous; circt-bmc can only explore synchronous resets"
                    )
                else:
                    notes.append(
                        f"{design.case.name}: rewrite {name} changed {count} site(s)"
                    )

            if design.case.noinit.mode != "strip":
                continue
            removed = design.noinit.presets_removed
            if removed == 0 and design.noinit.compile_ok:
                notes.append(
                    f"{design.case.name}: strip mode removed no presets, so the "
                    "init and no-init IR are identical"
                )
        return notes

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": REPORT_SCHEMA,
            "tool": "coldstart",
            "version": __version__,
            "generated_at": self.generated_at,
            "manifest": str(self.manifest.path),
            "case_schema": self.manifest.schema,
            "bound": self.manifest.bound,
            "defines": list(self.manifest.defines),
            "rewrite": list(self.manifest.rewrites),
            "default_noinit": self.manifest.noinit.as_dict(),
            "toolchain": self.toolchain.as_dict() if self.toolchain else None,
            "summary": self.summary(),
            "designs": [design.as_dict() for design in self.designs],
        }

    def to_json(self) -> str:
        return json.dumps(self.as_dict(), indent=2, sort_keys=False)


def tail(text: str, limit: int = 40) -> str:
    lines = text.strip().splitlines()
    if len(lines) <= limit:
        return "\n".join(lines)
    return "\n".join(["..."] + lines[-limit:])


def render_header(report: Report) -> str:
    lines = [f"coldstart {__version__}", f"manifest  {report.manifest.path}"]
    if report.toolchain:
        lines.append(
            f"circt     {report.toolchain.circt_bin} ({report.toolchain.circt_version})"
        )
        lines.append(
            f"z3        {report.toolchain.z3_lib} ({report.toolchain.z3_version})"
        )
    lines.append(f"bound     {report.manifest.bound} cycles")
    if report.manifest.defines:
        lines.append("defines   " + ", ".join(report.manifest.defines))
    summaries = list(dict.fromkeys(design.case.noinit.summary() for design in report.designs))
    if len(summaries) == 1:
        lines.append(f"no-init   {summaries[0]}")
    elif summaries:
        lines.append("no-init   mixed, see the designs below")
    rewrites = list(
        dict.fromkeys(
            name for design in report.designs for name in design.case.rewrites
        )
    )
    if rewrites:
        lines.append("rewrite   " + ", ".join(rewrites))
    return "\n".join(lines)


def render_table(report: Report) -> str:
    headers = ["design", "class", "init", "no-init", "flip", "expected", "status"]
    rows = []
    for design in report.designs:
        status = "ok" if design.match else "MISMATCH"
        if ERROR in (design.init.verdict, design.noinit.verdict):
            status = "ERROR"
        rows.append(
            [
                design.case.name,
                design.case.klass,
                design.init.verdict,
                design.noinit.verdict,
                "yes" if design.flip else "no",
                design.expected.label(),
                status,
            ]
        )

    widths = [
        max(len(str(row[index])) for row in [headers] + rows)
        for index in range(len(headers))
    ]
    lines = [
        "  ".join(header.ljust(width) for header, width in zip(headers, widths)),
        "  ".join("-" * width for width in widths),
    ]
    for row in rows:
        lines.append(
            "  ".join(str(cell).ljust(width) for cell, width in zip(row, widths))
        )
    return "\n".join(lines)


def render_summary(report: Report) -> str:
    summary = report.summary()
    lines = [
        f"{summary['designs']} design(s): {summary['ok']} ok, "
        f"{summary['mismatch']} mismatch, {summary['error']} error, "
        f"{summary['flips']} flip(s)"
    ]
    if summary["mismatch"] == 0:
        lines.append("all designs match the manifest")
    for note in report.warnings():
        lines.append(f"note: {note}")
    return "\n".join(lines)


def render_counterexamples(report: Report) -> str:
    blocks = []
    for design in report.designs:
        for label, run in (("init", design.init), ("no-init", design.noinit)):
            if run.verdict not in (ERROR, "FAIL"):
                continue
            header = f"--- {design.case.name} ({label}) ---"
            if not run.compile_ok:
                blocks.append(header + "\n" + (run.compile_output or run.output))
            else:
                blocks.append(header + "\n" + run.output)
    return "\n\n".join(blocks)
