"""Stage a git-archive snapshot for Hugging Face review. Does not upload."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from virtual_insanity.publishing import stage_from_git  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dest", type=Path, required=True)
    args = parser.parse_args()
    staged = stage_from_git(args.dest, repo=ROOT)
    print(f"staged {staged}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
