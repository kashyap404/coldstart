"""Tests for the manifest loader."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from coldstart.manifest import ManifestError, load_manifest, select_cases
from support import base_case, base_manifest, touch, write_manifest


class ManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        touch(self.root, "design.sv")
        (self.root / "rtl").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_v2_manifest_defaults(self) -> None:
        path = write_manifest(self.root, base_manifest())
        manifest = load_manifest(path)

        self.assertEqual(manifest.schema, "coldstart.cases.v2")
        self.assertEqual(manifest.bound, 4)
        self.assertEqual(manifest.timeout, 120)
        self.assertEqual(manifest.noinit.mode, "define")
        self.assertEqual(manifest.noinit.define, "NO_INIT")

        case = manifest.cases[0]
        self.assertEqual(case.name, "alpha")
        self.assertEqual(case.top, "top")
        self.assertEqual(case.files, ((self.root / "design.sv").resolve(),))
        self.assertEqual(case.expect.label(), "PASS/FAIL")
        self.assertIsNone(case.fixed)

    def test_v1_manifest_still_loads(self) -> None:
        payload = {
            "bound": 7,
            "cases": [
                {
                    "name": "old",
                    "file": "design.sv",
                    "class": "legacy",
                    "property": "p",
                    "expect": {"init": "PASS", "noinit": "FAIL"},
                }
            ],
        }
        path = write_manifest(self.root, payload)
        manifest = load_manifest(path)
        self.assertEqual(manifest.schema, "coldstart.cases.v1")
        self.assertEqual(manifest.bound, 7)
        self.assertEqual(manifest.cases[0].top, "old")

    def test_fixed_case_inherits_property_and_noinit(self) -> None:
        case = base_case(
            noinit={"mode": "strip", "modules": ["alpha"]},
            fixed={
                "name": "alpha_fixed",
                "file": "design.sv",
                "expect": {"init": "PASS", "noinit": "PASS"},
            },
        )
        path = write_manifest(self.root, base_manifest(case))
        manifest = load_manifest(path)

        fixed = manifest.cases[0].fixed
        self.assertIsNotNone(fixed)
        assert fixed is not None
        self.assertEqual(fixed.name, "alpha_fixed")
        self.assertEqual(fixed.klass, "fixed")
        self.assertEqual(fixed.prop, "state is legal")
        self.assertEqual(fixed.noinit.mode, "strip")
        self.assertEqual(fixed.noinit.modules, ("alpha",))

    def test_missing_file_is_rejected(self) -> None:
        path = write_manifest(self.root, base_manifest(base_case(file="nope.sv")))
        with self.assertRaises(ManifestError) as caught:
            load_manifest(path)
        self.assertIn("nope.sv", str(caught.exception))

    def test_duplicate_names_are_rejected(self) -> None:
        case = base_case(
            fixed={
                "name": "alpha",
                "file": "design.sv",
                "expect": {"init": "PASS", "noinit": "PASS"},
            }
        )
        path = write_manifest(self.root, base_manifest(case))
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_bad_expected_verdict_is_rejected(self) -> None:
        case = base_case(expect={"init": "PASS", "noinit": "ERROR"})
        path = write_manifest(self.root, base_manifest(case))
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_bad_noinit_mode_is_rejected(self) -> None:
        case = base_case(noinit={"mode": "guess"})
        path = write_manifest(self.root, base_manifest(case))
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_define_mode_rejects_modules(self) -> None:
        case = base_case(noinit={"mode": "define", "modules": ["alpha"]})
        path = write_manifest(self.root, base_manifest(case))
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_strip_mode_rejects_define(self) -> None:
        case = base_case(noinit={"mode": "strip", "define": "NO_INIT"})
        path = write_manifest(self.root, base_manifest(case))
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_unknown_keys_are_rejected(self) -> None:
        case = base_case(bogus=True)
        path = write_manifest(self.root, base_manifest(case))
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_file_and_files_together_are_rejected(self) -> None:
        case = base_case(files=["design.sv"])
        path = write_manifest(self.root, base_manifest(case))
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_select_cases_preserves_manifest_order(self) -> None:
        payload = base_manifest()
        payload["cases"] = [
            base_case(name="one"),
            base_case(name="two"),
            base_case(name="three"),
        ]
        path = write_manifest(self.root, payload)
        manifest = load_manifest(path)

        selected = select_cases(manifest.cases, ["three", "one"])
        self.assertEqual([case.name for case in selected], ["one", "three"])

    def test_select_unknown_case_is_rejected(self) -> None:
        path = write_manifest(self.root, base_manifest())
        manifest = load_manifest(path)
        with self.assertRaises(ManifestError):
            select_cases(manifest.cases, ["missing"])

    def test_invalid_json_is_rejected(self) -> None:
        path = self.root / "bad.json"
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_defines_and_rewrites_are_parsed(self) -> None:
        case = base_case(
            defines=["SYNTHESIS", "WIDTH=32"],
            rewrite=["async-resets-as-sync"],
        )
        path = write_manifest(self.root, base_manifest(case))
        manifest = load_manifest(path)
        case = manifest.cases[0]
        self.assertEqual(case.defines, ("SYNTHESIS", "WIDTH=32"))
        self.assertEqual(case.rewrites, ("async-resets-as-sync",))

    def test_manifest_defines_and_rewrites_are_inherited(self) -> None:
        payload = base_manifest(
            defines=["SYNTHESIS"],
            rewrite=["async-resets-as-sync"],
        )
        path = write_manifest(self.root, payload)
        manifest = load_manifest(path)
        self.assertEqual(manifest.defines, ("SYNTHESIS",))
        self.assertEqual(manifest.rewrites, ("async-resets-as-sync",))
        self.assertEqual(manifest.cases[0].defines, ("SYNTHESIS",))
        self.assertEqual(manifest.cases[0].rewrites, ("async-resets-as-sync",))

    def test_bad_define_is_rejected(self) -> None:
        case = base_case(defines=["not a macro"])
        path = write_manifest(self.root, base_manifest(case))
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_unknown_rewrite_is_rejected(self) -> None:
        case = base_case(rewrite=["make-it-fast"])
        path = write_manifest(self.root, base_manifest(case))
        with self.assertRaises(ManifestError) as caught:
            load_manifest(path)
        self.assertIn("make-it-fast", str(caught.exception))

    def test_fixed_inherits_defines_and_rewrites(self) -> None:
        case = base_case(
            defines=["SYNTHESIS"],
            rewrite=["async-resets-as-sync"],
            fixed={
                "name": "alpha_fixed",
                "file": "design.sv",
                "expect": {"init": "PASS", "noinit": "PASS"},
            },
        )
        path = write_manifest(self.root, base_manifest(case))
        manifest = load_manifest(path)
        fixed = manifest.cases[0].fixed
        self.assertIsNotNone(fixed)
        assert fixed is not None
        self.assertEqual(fixed.defines, ("SYNTHESIS",))
        self.assertEqual(fixed.rewrites, ("async-resets-as-sync",))


class RepositoryManifestTests(unittest.TestCase):
    def test_repository_manifest_loads(self) -> None:
        root = Path(__file__).resolve().parent.parent
        manifest = load_manifest(root / "cases.json")
        self.assertEqual(len(manifest.cases), 7)
        self.assertEqual(manifest.bound, 12)

        designs = []
        for case in manifest.cases:
            designs.append(case)
            if case.fixed:
                designs.append(case.fixed)
        self.assertEqual(len(designs), 13)
        self.assertEqual(len({design.name for design in designs}), 13)

    def test_repository_manifest_has_both_noinit_modes(self) -> None:
        root = Path(__file__).resolve().parent.parent
        manifest = load_manifest(root / "cases.json")
        modes = {
            design.noinit.mode
            for case in manifest.cases
            for design in (case, case.fixed)
            if design is not None
        }
        self.assertEqual(modes, {"define", "strip"})


if __name__ == "__main__":
    unittest.main()
