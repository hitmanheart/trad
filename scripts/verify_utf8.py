#!/usr/bin/env python3
"""Fail-fast UTF-8 validator for pre-commit.

The hook receives the files that are staged for commit and ensures that:
1. They can be decoded as UTF-8.
2. They do not start with a UTF-8 BOM (Git + Windows editors sometimes add it).

If a file trips either rule we exit with a non-zero status so the commit
is blocked before Git has a chance to convert encodings implicitly.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# File patterns or directory fragments that should be skipped entirely.
_SKIP_FRAGMENTS: tuple[str, ...] = (
    ".git/",
    "backups/",
    "node_modules/",
)


def _should_skip(path: Path) -> bool:
    """Return True when the path matches one of the skip fragments."""
    normalized = str(path).replace("\\", "/")
    return any(fragment in normalized for fragment in _SKIP_FRAGMENTS)


def _check_file(path: Path) -> list[str]:
    """Run UTF-8 checks and return a list of human friendly error messages."""
    messages: list[str] = []

    if not path.is_file() or _should_skip(path):
        return messages

    try:
        data = path.read_bytes()
    except FileNotFoundError:
        # The file might have been deleted; nothing to validate.
        return messages
    except OSError as exc:
        messages.append(f"{path}: unable to read file ({exc})")
        return messages

    if not data:
        return messages  # empty files are fine

    if data.startswith(b"\xef\xbb\xbf"):
        messages.append(f"{path}: contains UTF-8 BOM; please save without BOM.")

    try:
        data.decode("utf-8")
    except UnicodeDecodeError as exc:
        snippet = f"offset {exc.start}: byte {exc.object[exc.start:exc.start+4]!r}"
        messages.append(f"{path}: not valid UTF-8 ({snippet})")

    return messages


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify files are UTF-8 encoded")
    parser.add_argument("filenames", nargs="*", help="Files to validate.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv or sys.argv[1:])

    all_messages: list[str] = []
    for name in args.filenames:
        all_messages.extend(_check_file(Path(name)))

    if all_messages:
        print("The following files violate the UTF-8 policy:\n", file=sys.stderr)
        for message in all_messages:
            print(f"  - {message}", file=sys.stderr)
        print(
            "\nFix the files (e.g. re-save as UTF-8 without BOM) and stage them again.",
            file=sys.stderr,
        )
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
