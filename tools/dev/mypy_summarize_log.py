# tools/dev/mypy_summarize_log.py
# mypy_summarize_log.py
# Purpose: summarize a mypy output log (Top files / Top error codes) to drive "homomorphic cluster" fixes.

from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path


FILE_RE = re.compile(r"^(?P<file>[^:]+):(?P<line>\d+):\s+(?P<kind>error|note):")
CODE_RE = re.compile(r"\[(?P<code>[a-z0-9\-]+)\]\s*$")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--log", required=True, help="Path to mypy output log")
    parser.add_argument("--top", type=int, default=30, help="Top N")
    args = parser.parse_args()

    log_path = Path(args.log)
    text = log_path.read_text(encoding="utf-8", errors="replace").splitlines()

    files: Counter[str] = Counter()
    codes: Counter[str] = Counter()

    for line in text:
        m = FILE_RE.match(line)
        if not m:
            continue
        if " error:" not in line:
            continue
        files[m.group("file")] += 1
        cm = CODE_RE.search(line)
        if cm:
            codes[cm.group("code")] += 1

    print("top_files")
    for f, c in files.most_common(args.top):
        print(f"{c:5d}  {f}")

    print("top_codes")
    for code, c in codes.most_common(args.top):
        print(f"{c:5d}  {code}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
