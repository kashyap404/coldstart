"""Top-level orchestration for a coldstart run."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from .manifest import load_manifest, select_cases
from .model import Manifest
from .report import Report
from .runner import Runner
from .toolchain import Toolchain, resolve_toolchain


def resolve_manifest_path(path: str | Path | None = None) -> Path:
    if path:
        return Path(path).expanduser().resolve()

    candidates = [
        Path.cwd() / "cases.json",
        Path(__file__).resolve().parent.parent / "cases.json",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate

    raise FileNotFoundError(
        "no cases.json found; run from the coldstart repository or pass --manifest"
    )


def run_check(
    manifest_path: str | Path | None = None,
    *,
    toolchain: Toolchain | None = None,
    circt_bin: str | None = None,
    z3_lib: str | None = None,
    case_names: list[str] | None = None,
    bound: int | None = None,
    timeout: int | None = None,
    build_dir: str | Path | None = None,
    jobs: int = 1,
    progress: Callable[[str], None] | None = None,
) -> Report:
    """Check every selected case and return a structured report."""

    path = resolve_manifest_path(manifest_path)
    manifest = load_manifest(path)
    selected = select_cases(manifest.cases, case_names)
    active = toolchain or resolve_toolchain(path.parent, circt_bin, z3_lib)

    build = (
        Path(build_dir).expanduser().resolve()
        if build_dir
        else (Path.cwd() / "build").resolve()
    )
    runner = Runner(
        active,
        build,
        timeout=timeout or manifest.timeout,
        progress=progress,
    )

    work: list[tuple] = []
    for case in selected:
        effective_bound = bound or case.bound or manifest.bound
        work.append((case, effective_bound, "case"))
        if case.fixed:
            work.append((case.fixed, effective_bound, "fixed"))

    if jobs <= 1 or len(work) <= 1:
        designs = [runner.run_case(*item) for item in work]
    else:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            designs = list(pool.map(lambda item: runner.run_case(*item), work))

    return Report(manifest=manifest, toolchain=active, designs=designs)


def describe_manifest(manifest: Manifest) -> list[dict[str, object]]:
    rows = []
    for case in manifest.cases:
        for kind, item in (("case", case), ("fixed", case.fixed)):
            if item is None:
                continue
            rows.append(
                {
                    "name": item.name,
                    "kind": kind,
                    "class": item.klass,
                    "top": item.top,
                    "bound": item.bound or manifest.bound,
                    "noinit": item.noinit.as_dict(),
                    "noinit_summary": item.noinit.summary(),
                    "defines": list(item.defines),
                    "rewrite": list(item.rewrites),
                    "property": item.prop,
                }
            )
    return rows
