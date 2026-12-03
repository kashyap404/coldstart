#!/usr/bin/env python3
"""Fetch the pinned Ibex release used by the case study.

The tarball is downloaded into .tools, checked against a known SHA-256, and
extracted to .tools/ibex. Nothing is vendored in the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

COMMIT = "38c070939183cc10940b66c8e9e04eeca6b65470"
VERSION = "v2.1.0"
SHA256 = "0133b85df0a997c339e79302e1ab5ef27439434a20a5ee58f96c9adcd57e5cc7"
URL = f"https://codeload.github.com/lowRISC/ibex/tar.gz/{COMMIT}"

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / ".tools"
ARCHIVE = TOOLS / f"ibex-{VERSION}.tar.gz"
TARGET = TOOLS / "ibex"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force", action="store_true", help="download and extract again"
    )
    parser.add_argument(
        "--check", action="store_true", help="verify the extract without downloading"
    )
    args = parser.parse_args(argv)

    if args.check:
        return 0 if _check() else 1

    TOOLS.mkdir(parents=True, exist_ok=True)
    if args.force or not ARCHIVE.is_file():
        _download()
    digest = _sha256(ARCHIVE)
    if digest != SHA256:
        print(
            f"checksum mismatch for {ARCHIVE}\n"
            f"  expected {SHA256}\n"
            f"  got      {digest}",
            file=sys.stderr,
        )
        return 1

    if args.force and TARGET.exists():
        shutil.rmtree(TARGET)
    if not TARGET.is_dir():
        _extract()

    if not _check():
        return 1
    print(f"ibex {VERSION} ({COMMIT}) is ready at {TARGET}")
    return 0


def _download() -> None:
    print(f"fetching ibex {VERSION} from {URL}")
    with urllib.request.urlopen(URL, timeout=120) as response, ARCHIVE.open("wb") as out:
        shutil.copyfileobj(response, out)


def _extract() -> None:
    tmp = TOOLS / "ibex-extract"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir()
    with tarfile.open(ARCHIVE, "r:gz") as archive:
        try:
            archive.extractall(tmp, filter="data")
        except TypeError:
            archive.extractall(tmp)
    roots = [path for path in tmp.iterdir() if path.is_dir()]
    if len(roots) != 1:
        raise SystemExit(f"unexpected archive layout under {tmp}")
    roots[0].rename(TARGET)
    shutil.rmtree(tmp)


def _check() -> bool:
    required = [
        TARGET / "rtl" / "ibex_fetch_fifo.sv",
        TARGET / "rtl" / "ibex_pkg.sv",
        TARGET / "vendor" / "lowrisc_ip" / "ip" / "prim" / "rtl" / "prim_assert.sv",
    ]
    missing = [str(path) for path in required if not path.is_file()]
    if not missing:
        return True
    print(
        "ibex is not ready. Run tools/fetch_ibex.py first.\n"
        "Missing:\n  " + "\n  ".join(missing),
        file=sys.stderr,
    )
    return False


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


if __name__ == "__main__":
    raise SystemExit(main())
