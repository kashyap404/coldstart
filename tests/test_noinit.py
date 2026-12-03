"""Tests for IR preset stripping."""

from __future__ import annotations

import unittest

from coldstart.noinit import NoInitError, add_zero_presets, strip_presets

IR = """module {
  hw.module @top(in %clk : !seq.clock) {
    %r = seq.firreg %r clock %clk preset 0 : i1
    %s = seq.firreg %r clock %clk preset 1 : i1
  }
  hw.module @keep(in %clk : !seq.clock) {
    %k = seq.firreg %k clock %clk preset 0 : i1
  }
}
"""


class StripTests(unittest.TestCase):
    def test_strips_every_module_by_default(self) -> None:
        result = strip_presets(IR)
        self.assertNotIn("preset", result.text)
        self.assertEqual(result.presets_removed, 3)
        self.assertEqual(set(result.modules), {"top", "keep"})

    def test_exclude_keeps_checker_state(self) -> None:
        result = strip_presets(IR, exclude=("keep",))
        self.assertEqual(result.presets_removed, 2)
        self.assertEqual(result.modules, ("top",))
        self.assertIn("%k = seq.firreg %k clock %clk preset 0 : i1", result.text)
        self.assertNotIn("preset", result.text.split("@keep")[0])

    def test_module_allowlist(self) -> None:
        result = strip_presets(IR, modules=("keep",))
        self.assertEqual(result.presets_removed, 1)
        self.assertEqual(result.modules, ("keep",))
        self.assertIn("%r = seq.firreg %r clock %clk preset 0 : i1", result.text)

    def test_missing_module_is_rejected(self) -> None:
        with self.assertRaises(NoInitError):
            strip_presets(IR, modules=("missing",))

    def test_initial_block_is_rejected(self) -> None:
        text = """module {
  hw.module @top(in %clk : !seq.clock) {
    hw.initial {
      hw.output %x : i1
    }
  }
}
"""
        with self.assertRaises(NoInitError) as caught:
            strip_presets(text)
        self.assertIn("initial block", str(caught.exception))

    def test_no_presets_is_not_an_error(self) -> None:
        text = IR.replace(" preset 0", "").replace(" preset 1", "")
        result = strip_presets(text)
        self.assertEqual(result.presets_removed, 0)
        self.assertEqual(result.text, text)

    def test_idempotent(self) -> None:
        once = strip_presets(IR)
        twice = strip_presets(once.text)
        self.assertEqual(twice.presets_removed, 0)
        self.assertEqual(once.text, twice.text)

    def test_preserves_unrelated_text_and_newlines(self) -> None:
        result = strip_presets(IR)
        self.assertTrue(result.text.endswith("\n"))
        self.assertIn("hw.module @top", result.text)
        self.assertIn("hw.module @keep", result.text)
        self.assertIn("clock %clk : i1", result.text)

    def test_extern_modules_are_skipped(self) -> None:
        text = """module {
  hw.module.extern @ext(in %clk : !seq.clock)
  hw.module @top(in %clk : !seq.clock) {
    %r = seq.firreg %r clock %clk preset 0 : i1
  }
}
"""
        result = strip_presets(text)
        self.assertEqual(result.presets_removed, 1)
        self.assertEqual(result.modules, ("top",))


ZERO_IR = """module {
  hw.module @top(in %clk : !seq.clock, in %rst : i1) {
    %a = seq.firreg %a clock %clk : i1
    %b = seq.firreg %b clock %clk preset 1 : i1
    %c = seq.firreg %c clock %clk reset sync %rst, %false : i1
  }
  hw.module @keep(in %clk : !seq.clock) {
    %k = seq.firreg %k clock %clk : i1
  }
}
"""


class ZeroTests(unittest.TestCase):
    def test_adds_zero_to_registers_without_a_preset(self) -> None:
        result = add_zero_presets(ZERO_IR)
        self.assertEqual(result.presets_added, 3)
        self.assertEqual(set(result.modules), {"top", "keep"})
        self.assertIn("%a = seq.firreg %a clock %clk preset 0 : i1", result.text)
        self.assertIn(
            "%c = seq.firreg %c clock %clk reset sync %rst, %false preset 0 : i1",
            result.text,
        )

    def test_keeps_an_explicit_preset(self) -> None:
        result = add_zero_presets(ZERO_IR)
        self.assertIn("%b = seq.firreg %b clock %clk preset 1 : i1", result.text)

    def test_module_allowlist(self) -> None:
        result = add_zero_presets(ZERO_IR, modules=("keep",))
        self.assertEqual(result.presets_added, 1)
        self.assertEqual(result.modules, ("keep",))
        self.assertIn("%a = seq.firreg %a clock %clk : i1", result.text)

    def test_missing_module_is_rejected(self) -> None:
        with self.assertRaises(NoInitError):
            add_zero_presets(ZERO_IR, modules=("missing",))

    def test_compreg_is_rejected(self) -> None:
        text = """module {
  hw.module @top(in %clk : !seq.clock) {
    %a = seq.compreg %a, %clk : i1
  }
}
"""
        with self.assertRaises(NoInitError) as caught:
            add_zero_presets(text)
        self.assertIn("seq.compreg", str(caught.exception))

    def test_initial_block_is_rejected(self) -> None:
        text = """module {
  hw.module @top(in %clk : !seq.clock) {
    hw.initial {
      hw.output %x : i1
    }
  }
}
"""
        with self.assertRaises(NoInitError) as caught:
            add_zero_presets(text)
        self.assertIn("initial block", str(caught.exception))

    def test_idempotent(self) -> None:
        once = add_zero_presets(ZERO_IR)
        twice = add_zero_presets(once.text)
        self.assertEqual(twice.presets_added, 0)
        self.assertEqual(once.text, twice.text)

    def test_round_trip_with_strip(self) -> None:
        zeroed = add_zero_presets(ZERO_IR)
        stripped = strip_presets(zeroed.text)
        self.assertEqual(stripped.presets_removed, 4)
        self.assertNotIn(" preset ", stripped.text)


if __name__ == "__main__":
    unittest.main()
