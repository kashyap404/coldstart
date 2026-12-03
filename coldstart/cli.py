"""Command line interface for coldstart."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from pathlib import Path

from .checker import describe_manifest, resolve_manifest_path, run_check
from .manifest import ManifestError, load_manifest
from .noinit import NoInitError
from .report import (
    Report,
    render_counterexamples,
    render_header,
    render_summary,
    render_table,
)
from .toolchain import Toolchain, ToolchainError, resolve_toolchain
from .version import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="coldstart",
        description=(
            "Check whether a design depends on FPGA power-up state by comparing "
            "bounded model checks with and without register initial values."
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="run init and no-init checks")
    _tool_args(check)
    check.add_argument("--manifest", help="case manifest, default cases.json")
    check.add_argument(
        "--case",
        action="append",
        dest="cases",
        metavar="NAME",
        help="run one case, repeatable",
    )
    check.add_argument("--bound", type=int, help="override the cycle bound")
    check.add_argument("--timeout", type=int, help="per-command timeout in seconds")
    check.add_argument("--build-dir", help="directory for IR and logs")
    check.add_argument("--jobs", type=int, default=1, help="designs to run in parallel")
    check.add_argument(
        "--json",
        nargs="?",
        const="-",
        metavar="PATH",
        help="write a JSON report, or - for stdout",
    )
    check.add_argument(
        "--show-cex", action="store_true", help="print failing runs and compile errors"
    )
    check.add_argument(
        "--fail-on-flip",
        action="store_true",
        help="exit 1 if any design changes verdict between init and no-init",
    )
    check.add_argument("--quiet", action="store_true", help="hide the header")
    check.add_argument("--verbose", action="store_true", help="print each command")

    listing = sub.add_parser("list", help="list designs in a manifest")
    listing.add_argument("--manifest", help="case manifest, default cases.json")
    listing.add_argument("--json", action="store_true", help="print JSON")

    doctor = sub.add_parser("doctor", help="check the toolchain and manifest")
    _tool_args(doctor)
    doctor.add_argument("--manifest", help="case manifest, default cases.json")
    doctor.add_argument("--json", action="store_true", help="print JSON")

    return parser


def _tool_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--circt-bin", help="directory containing circt-verilog and circt-bmc"
    )
    parser.add_argument("--z3-lib", help="path to libz3.dylib or libz3.so")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "check":
            return _check(args)
        if args.command == "list":
            return _list(args)
        if args.command == "doctor":
            return _doctor(args)
    except (ManifestError, ToolchainError, NoInitError, FileNotFoundError) as exc:
        print(f"coldstart: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("coldstart: interrupted", file=sys.stderr)
        return 130

    parser.print_help()
    return 2


def _check(args: argparse.Namespace) -> int:
    _positive(args.bound, "--bound")
    _positive(args.timeout, "--timeout")
    _positive(args.jobs, "--jobs")

    progress = None
    if args.verbose:
        progress = lambda line: print(f"  {line}", file=sys.stderr)

    report = run_check(
        args.manifest,
        circt_bin=args.circt_bin,
        z3_lib=args.z3_lib,
        case_names=args.cases,
        bound=args.bound,
        timeout=args.timeout,
        build_dir=args.build_dir,
        jobs=args.jobs,
        progress=progress,
    )

    code = _exit_code(report, fail_on_flip=args.fail_on_flip)

    if args.json == "-":
        print(report.to_json())
        return code

    if args.json:
        path = Path(args.json).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(report.to_json() + "\n", encoding="utf-8")
        if not args.quiet:
            print(f"wrote {path}", file=sys.stderr)

    if not args.quiet:
        print(render_header(report))
        print()
    print(render_table(report))
    print()
    print(render_summary(report))

    if args.show_cex:
        blocks = render_counterexamples(report)
        if blocks:
            print()
            print(blocks)

    return code


def _exit_code(report: Report, *, fail_on_flip: bool) -> int:
    summary = report.summary()
    if summary["mismatch"]:
        return 1
    if fail_on_flip and summary["flips"]:
        return 1
    return 0


def _list(args: argparse.Namespace) -> int:
    manifest = load_manifest(resolve_manifest_path(args.manifest))
    rows = describe_manifest(manifest)

    if args.json:
        payload = {
            "schema": manifest.schema,
            "manifest": str(manifest.path),
            "bound": manifest.bound,
            "designs": rows,
        }
        print(json.dumps(payload, indent=2))
        return 0

    headers = ["design", "kind", "class", "bound", "no-init", "property"]
    table = [
        [
            str(row["name"]),
            str(row["kind"]),
            str(row["class"]),
            str(row["bound"]),
            str(row["noinit_summary"]),
            str(row["property"]),
        ]
        for row in rows
    ]
    widths = [
        max(len(str(row[index])) for row in [headers] + table)
        for index in range(len(headers))
    ]
    print("  ".join(header.ljust(width) for header, width in zip(headers, widths)))
    print("  ".join("-" * width for width in widths))
    for row in table:
        print("  ".join(str(cell).ljust(width) for cell, width in zip(row, widths)))
    return 0


def _doctor(args: argparse.Namespace) -> int:
    root = Path(__file__).resolve().parent.parent
    try:
        manifest_path = resolve_manifest_path(args.manifest)
        manifest = load_manifest(manifest_path)
        manifest_status = f"{manifest_path} ({len(manifest.cases)} cases)"
        manifest_error = ""
    except (FileNotFoundError, ManifestError) as exc:
        manifest_status = "not usable"
        manifest_error = str(exc)

    try:
        toolchain = resolve_toolchain(root, args.circt_bin, args.z3_lib)
    except ToolchainError as exc:
        if args.json:
            print(
                json.dumps(
                    {
                        "schema": "coldstart.doctor.v1",
                        "version": __version__,
                        "python": platform.python_version(),
                        "manifest": manifest_status,
                        "ready": False,
                        "error": str(exc),
                    },
                    indent=2,
                )
            )
        else:
            print(f"coldstart {__version__}")
            print(f"python    {platform.python_version()} ({sys.executable})")
            print(f"manifest  {manifest_status}")
            print(f"status    not ready")
            print()
            print(exc)
        return 2

    if args.json:
        print(
            json.dumps(
                {
                    "schema": "coldstart.doctor.v1",
                    "version": __version__,
                    "python": platform.python_version(),
                    "manifest": manifest_status,
                    "toolchain": toolchain.as_dict(),
                    "ready": True,
                },
                indent=2,
            )
        )
        return 0

    print(f"coldstart {__version__}")
    print(f"python    {platform.python_version()} ({sys.executable})")
    print(f"manifest  {manifest_status}")
    print(f"circt     {toolchain.circt_bin} ({toolchain.circt_version})")
    print(f"z3        {toolchain.z3_lib} ({toolchain.z3_version})")
    print("status    ready")
    if manifest_error:
        print()
        print(manifest_error)
    return 0


def _positive(value: int | None, name: str) -> None:
    if value is not None and value < 1:
        raise ManifestError(f"{name}: expected a positive integer, got {value}")


if __name__ == "__main__":
    raise SystemExit(main())
