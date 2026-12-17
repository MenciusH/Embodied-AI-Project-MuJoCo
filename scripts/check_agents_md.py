#!/usr/bin/env python3
"""Lint AGENTS.md: max 200 lines and 8000 Unicode characters."""

from pathlib import Path
import sys

MAX_LINES = 200
MAX_CHARS = 8000
AGENTS = Path(__file__).resolve().parents[1] / "AGENTS.md"


def main() -> int:
    if not AGENTS.is_file():
        print(f"missing {AGENTS}", file=sys.stderr)
        return 1

    text = AGENTS.read_text(encoding="utf-8")
    lines = len(text.splitlines())
    chars = len(text)

    problems = []
    if lines > MAX_LINES:
        problems.append(f"lines {lines} > {MAX_LINES}")
    if chars > MAX_CHARS:
        problems.append(f"chars {chars} > {MAX_CHARS}")

    status = "OK" if not problems else "FAIL: " + "; ".join(problems)
    print(f"AGENTS.md: {lines}/{MAX_LINES} lines, {chars}/{MAX_CHARS} chars - {status}")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
