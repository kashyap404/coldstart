"""Tests for the opt-in IR rewrites."""

from __future__ import annotations

import unittest

from coldstart.rewrite import RewriteError, apply_rewrites

IR = """module {
  hw.module @top(in %clk : !seq.clock, in %rst : i1) {
    %a = seq.firreg %a clock %clk reset async %rst, %false : i1
    %b = seq.firreg %b clock %clk reset sync %rst, %false : i1
  }
}
"""


class RewriteTests(unittest.TestCase):
    def test_no_rewrites_is_a_no_op(self) -> None:
        result = apply_rewrites(IR, ())
        self.assertEqual(result.text, IR)
        self.assertEqual(result.counts, {})

    def test_async_resets_become_sync(self) -> None:
        result = apply_rewrites(IR, ("async-resets-as-sync",))
        self.assertNotIn("reset async", result.text)
        self.assertIn("reset sync", result.text)
        self.assertEqual(result.counts, {"async-resets-as-sync": 1})

    def test_unknown_rewrite_is_rejected(self) -> None:
        with self.assertRaises(RewriteError) as caught:
            apply_rewrites(IR, ("make-it-fast",))
        self.assertIn("make-it-fast", str(caught.exception))

    def test_rewrite_is_idempotent(self) -> None:
        once = apply_rewrites(IR, ("async-resets-as-sync",))
        twice = apply_rewrites(once.text, ("async-resets-as-sync",))
        self.assertEqual(twice.text, once.text)
        self.assertEqual(twice.counts, {"async-resets-as-sync": 0})


if __name__ == "__main__":
    unittest.main()
