"""End to end CLI tests using fake CIRCT executables."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from coldstart import cli
from support import base_case, base_manifest, make_toolchain, touch, write_manifest


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        touch(self.root, "design.sv")
        self.bin_dir, self.z3 = make_toolchain(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, args: list[str]) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(args)
        return code, out.getvalue(), err.getvalue()

    def _tool_args(self) -> list[str]:
        return ["--circt-bin", str(self.bin_dir), "--z3-lib", str(self.z3)]

    def test_check_passes_and_writes_json(self) -> None:
        manifest = write_manifest(self.root, base_manifest())
        report_path = self.root / "report.json"

        code, out, _ = self._run(
            [
                "check",
                "--manifest",
                str(manifest),
                *self._tool_args(),
                "--build-dir",
                str(self.root / "build"),
                "--json",
                str(report_path),
            ]
        )

        self.assertEqual(code, 0)
        self.assertIn("all designs match the manifest", out)
        payload = json.loads(report_path.read_text())
        self.assertEqual(payload["schema"], "coldstart.report.v1")
        self.assertEqual(payload["summary"]["designs"], 1)
        self.assertEqual(payload["summary"]["flips"], 1)
        self.assertEqual(payload["designs"][0]["observed"], {"init": "PASS", "noinit": "FAIL"})
        self.assertTrue(payload["designs"][0]["match"])
        self.assertIn("toolchain", payload)

    def test_check_writes_ir_and_logs(self) -> None:
        manifest = write_manifest(self.root, base_manifest())
        build = self.root / "build"
        code, _, _ = self._run(
            [
                "check",
                "--manifest",
                str(manifest),
                *self._tool_args(),
                "--build-dir",
                str(build),
            ]
        )

        self.assertEqual(code, 0)
        self.assertTrue((build / "alpha" / "init.mlir").is_file())
        self.assertTrue((build / "alpha" / "noinit.mlir").is_file())
        self.assertTrue((build / "alpha" / "bmc-init.log").is_file())
        self.assertTrue((build / "alpha" / "bmc-noinit.log").is_file())

    def test_mismatch_exits_one(self) -> None:
        case = base_case(expect={"init": "PASS", "noinit": "PASS"})
        manifest = write_manifest(self.root, base_manifest(case))

        code, out, err = self._run(
            [
                "check",
                "--manifest",
                str(manifest),
                *self._tool_args(),
                "--build-dir",
                str(self.root / "build"),
            ]
        )

        self.assertEqual(code, 1)
        self.assertIn("MISMATCH", out)

    def test_fail_on_flip_exits_one(self) -> None:
        manifest = write_manifest(self.root, base_manifest())

        code, _, _ = self._run(
            [
                "check",
                "--manifest",
                str(manifest),
                *self._tool_args(),
                "--build-dir",
                str(self.root / "build"),
                "--fail-on-flip",
            ]
        )
        self.assertEqual(code, 1)

    def test_strip_mode_end_to_end(self) -> None:
        case = base_case(noinit={"mode": "strip", "modules": ["top"]})
        manifest = write_manifest(self.root, base_manifest(case))
        report_path = self.root / "report.json"

        code, _, _ = self._run(
            [
                "check",
                "--manifest",
                str(manifest),
                *self._tool_args(),
                "--build-dir",
                str(self.root / "build"),
                "--json",
                str(report_path),
            ]
        )

        self.assertEqual(code, 0)
        payload = json.loads(report_path.read_text())
        design = payload["designs"][0]
        self.assertEqual(design["runs"]["noinit"]["presets_removed"], 2)
        self.assertEqual(design["runs"]["init"]["presets_added"], 1)
        self.assertEqual(design["observed"], {"init": "PASS", "noinit": "FAIL"})

        init_ir = (self.root / "build" / "alpha" / "init.mlir").read_text()
        noinit_ir = (self.root / "build" / "alpha" / "noinit.mlir").read_text()
        self.assertIn("preset 0", init_ir)
        self.assertNotIn("preset 0", noinit_ir)

    def test_strip_mode_with_no_presets_warns(self) -> None:
        case = base_case(
            noinit={"mode": "strip", "exclude": ["top"]},
            expect={"init": "PASS", "noinit": "PASS"},
        )
        manifest = write_manifest(self.root, base_manifest(case))
        report_path = self.root / "report.json"

        code, out, _ = self._run(
            [
                "check",
                "--manifest",
                str(manifest),
                *self._tool_args(),
                "--build-dir",
                str(self.root / "build"),
                "--json",
                str(report_path),
            ]
        )
        self.assertEqual(code, 0)
        payload = json.loads(report_path.read_text())
        self.assertEqual(payload["designs"][0]["runs"]["noinit"]["presets_removed"], 0)
        self.assertIn("removed no presets", out)

    def test_json_stdout_is_only_json(self) -> None:
        manifest = write_manifest(self.root, base_manifest())
        code, out, _ = self._run(
            [
                "check",
                "--manifest",
                str(manifest),
                *self._tool_args(),
                "--build-dir",
                str(self.root / "build"),
                "--json",
                "-",
            ]
        )

        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["tool"], "coldstart")

    def test_show_cex_prints_counterexample(self) -> None:
        manifest = write_manifest(self.root, base_manifest())
        code, out, _ = self._run(
            [
                "check",
                "--manifest",
                str(manifest),
                *self._tool_args(),
                "--build-dir",
                str(self.root / "build"),
                "--show-cex",
            ]
        )

        self.assertEqual(code, 0)
        self.assertIn("Assertion can be violated!", out)

    def test_compile_error_is_reported(self) -> None:
        case = base_case(top="missing_top")
        manifest = write_manifest(self.root, base_manifest(case))

        fake = self.bin_dir / "circt-verilog"
        fake.write_text(
            "#!/usr/bin/env python3\n"
            "import sys\n"
            "if '--version' in sys.argv:\n"
            "    print('CIRCT fake-test')\n"
            "    raise SystemExit(0)\n"
            "print('unknown module', file=sys.stderr)\n"
            "raise SystemExit(1)\n"
        )
        fake.chmod(0o755)

        code, out, _ = self._run(
            [
                "check",
                "--manifest",
                str(manifest),
                *self._tool_args(),
                "--build-dir",
                str(self.root / "build"),
            ]
        )

        self.assertEqual(code, 1)
        self.assertIn("ERROR", out)

    def test_list_json(self) -> None:
        case = base_case(
            fixed={
                "name": "alpha_fixed",
                "file": "design.sv",
                "expect": {"init": "PASS", "noinit": "PASS"},
            }
        )
        manifest = write_manifest(self.root, base_manifest(case))

        code, out, _ = self._run(["list", "--manifest", str(manifest), "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual([row["name"] for row in payload["designs"]], ["alpha", "alpha_fixed"])
        self.assertEqual(payload["designs"][1]["kind"], "fixed")

    def test_doctor_reports_ready(self) -> None:
        manifest = write_manifest(self.root, base_manifest())
        code, out, _ = self._run(
            ["doctor", "--manifest", str(manifest), *self._tool_args()]
        )
        self.assertEqual(code, 0)
        self.assertIn("status    ready", out)

    def test_doctor_json_reports_ready(self) -> None:
        manifest = write_manifest(self.root, base_manifest())
        code, out, _ = self._run(
            ["doctor", "--manifest", str(manifest), *self._tool_args(), "--json"]
        )
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertTrue(payload["ready"])
        self.assertEqual(payload["toolchain"]["circt_version"], "CIRCT fake-test")

    def test_unknown_case_exits_two(self) -> None:
        manifest = write_manifest(self.root, base_manifest())
        code, _, err = self._run(
            [
                "check",
                "--manifest",
                str(manifest),
                "--case",
                "nope",
                *self._tool_args(),
            ]
        )
        self.assertEqual(code, 2)
        self.assertIn("unknown case", err)

    def test_bad_manifest_exits_two(self) -> None:
        path = self.root / "cases.json"
        path.write_text("{broken", encoding="utf-8")
        code, _, err = self._run(["check", "--manifest", str(path), *self._tool_args()])
        self.assertEqual(code, 2)
        self.assertIn("coldstart:", err)


if __name__ == "__main__":
    unittest.main()
