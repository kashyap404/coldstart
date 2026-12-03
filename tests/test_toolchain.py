"""Tests for toolchain discovery."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from coldstart.toolchain import ToolchainError, resolve_toolchain
from support import make_toolchain


class ToolchainTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.bin_dir, self.z3 = make_toolchain(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_explicit_paths(self) -> None:
        toolchain = resolve_toolchain(
            self.root, circt_bin=str(self.bin_dir), z3_lib=str(self.z3)
        )
        self.assertEqual(toolchain.circt_bin, self.bin_dir.resolve())
        self.assertEqual(toolchain.z3_lib, self.z3.resolve())
        self.assertEqual(toolchain.circt_version, "CIRCT fake-test")
        self.assertTrue(toolchain.circt_verilog.is_file())
        self.assertTrue(toolchain.circt_bmc.is_file())

    def test_missing_circt_is_rejected(self) -> None:
        empty = self.root / "empty"
        empty.mkdir()
        with self.assertRaises(ToolchainError):
            resolve_toolchain(self.root, circt_bin=str(empty), z3_lib=str(self.z3))

    def test_missing_z3_is_rejected(self) -> None:
        with self.assertRaises(ToolchainError):
            resolve_toolchain(
                self.root,
                circt_bin=str(self.bin_dir),
                z3_lib=str(self.root / "missing.dylib"),
            )


if __name__ == "__main__":
    unittest.main()
