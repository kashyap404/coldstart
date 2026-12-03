"""Helpers for tests that run the CLI against fake CIRCT tools."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

FAKE_VERILOG = '''#!/usr/bin/env python3
import sys
from pathlib import Path

args = sys.argv[1:]
if "--version" in args:
    print("CIRCT fake-test")
    raise SystemExit(0)
if "-o" not in args:
    print("missing -o", file=sys.stderr)
    raise SystemExit(3)

out = Path(args[args.index("-o") + 1])
define = "-DNO_INIT" in args
ir = """module {
  hw.module @top(in %clk : !seq.clock) {
    %r = seq.firreg %r clock %clk preset 0 : i1
    %q = seq.firreg %r clock %clk : i1
    verif.clocked_assert %r, posedge %clk : i1
  }
}
"""
if define:
    ir = ir.replace(" preset 0", "")
out.write_text(ir)
'''

FAKE_BMC = '''#!/usr/bin/env python3
import sys
from pathlib import Path

text = Path(sys.argv[-1]).read_text()
if "preset" in text:
    print("Bound reached with no violations!")
else:
    print("Assertion can be violated!")
'''


def make_toolchain(root: Path) -> tuple[Path, Path]:
    bin_dir = root / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    _script(bin_dir / "circt-verilog", FAKE_VERILOG)
    _script(bin_dir / "circt-bmc", FAKE_BMC)

    z3 = root / "libz3.dylib"
    z3.write_bytes(b"")
    return bin_dir, z3


def write_manifest(root: Path, payload: dict, *, name: str = "cases.json") -> Path:
    path = root / name
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def touch(root: Path, name: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("// test design\n", encoding="utf-8")
    return path


def base_case(**overrides: object) -> dict:
    case = {
        "name": "alpha",
        "top": "top",
        "file": "design.sv",
        "class": "demo",
        "property": "state is legal",
        "expect": {"init": "PASS", "noinit": "FAIL"},
    }
    case.update(overrides)
    return case


def base_manifest(case: dict | None = None, **overrides: object) -> dict:
    payload = {
        "schema": "coldstart.cases.v2",
        "bound": 4,
        "cases": [case or base_case()],
    }
    payload.update(overrides)
    return payload


def _script(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    os.utime(path, None)
