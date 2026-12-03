"""Explicit IR rewrites needed by some designs.

These rewrites change the IR before it reaches circt-bmc. Each one is opt-in
through the manifest so that a report never hides an approximation.
"""

from __future__ import annotations

from dataclasses import dataclass

SUPPORTED = ("async-resets-as-sync",)


class RewriteError(ValueError):
    """A rewrite is unknown or cannot be applied."""


@dataclass(frozen=True)
class RewriteResult:
    text: str
    counts: dict[str, int]


def apply_rewrites(text: str, rewrites: tuple[str, ...]) -> RewriteResult:
    counts: dict[str, int] = {}
    unknown = [name for name in rewrites if name not in SUPPORTED]
    if unknown:
        raise RewriteError(
            f"unknown rewrite(s): {', '.join(unknown)}. "
            f"Supported rewrites: {', '.join(SUPPORTED)}"
        )

    for name in rewrites:
        if name == "async-resets-as-sync":
            text, count = _async_resets_as_sync(text)
            counts[name] = count

    return RewriteResult(text=text, counts=counts)


def _async_resets_as_sync(text: str) -> tuple[str, int]:
    """Replace reset async with reset sync on register operations.

    circt-bmc cannot lower registers with an asynchronous reset. Treating the
    reset as synchronous is exact for the cycle after a clock edge, which is
    what the bounded check explores. Reports mark this as an approximation.
    """

    count = 0
    lines = []
    for line in text.splitlines(keepends=True):
        if "seq.firreg" in line and "reset async" in line:
            count += line.count("reset async")
            line = line.replace("reset async", "reset sync")
        lines.append(line)
    return "".join(lines), count
