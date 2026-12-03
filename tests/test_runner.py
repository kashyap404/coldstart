"""Tests for verdict parsing."""

from __future__ import annotations

import unittest

from coldstart.model import ERROR, FAIL, PASS
from coldstart.runner import classify


class ClassifyTests(unittest.TestCase):
    def test_bound_reached_is_pass(self) -> None:
        text = "Checking...\nBound reached with no violations!\n"
        self.assertEqual(classify(text), PASS)

    def test_counterexample_is_fail(self) -> None:
        text = "counterexample for alpha:\ncycle 0:\nAssertion can be violated!\n"
        self.assertEqual(classify(text), FAIL)

    def test_unknown_output_is_error(self) -> None:
        self.assertEqual(classify("something else"), ERROR)
        self.assertEqual(classify(""), ERROR)

    def test_pass_wins_when_both_strings_appear(self) -> None:
        text = "Assertion can be violated!\nBound reached with no violations!\n"
        self.assertEqual(classify(text), PASS)


if __name__ == "__main__":
    unittest.main()
