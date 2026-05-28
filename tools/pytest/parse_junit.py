#!/usr/bin/env python3
"""
tools/pytest/parse_junit.py

Parse a pytest-generated JUnit XML report and print a compact clustering summary:
- totals (failures vs errors)
- top failing locations (by file/classname)
- top failure signatures (normalized)
- coarse clusters (top-level package/dir)

This is intended for offline triage and repair planning.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class FailItem:
    kind: str  # "failure" or "error"
    node_key: str  # file path or classname
    node_id: str  # classname::testname
    message: str  # first line


def _first_line(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    return text.splitlines()[0].strip()


def _normalize_signature(text: str, *, max_len: int = 200) -> str:
    if not text:
        return ""
    # Drop volatile tokens to improve clustering.
    text = re.sub(r"0x[0-9a-fA-F]+", "0x?", text)
    text = re.sub(r"\b\d+\b", "N", text)
    # Long quoted payloads tend to include paths or big dicts.
    text = re.sub(r"'[^']{30,}'", "'<long>'", text)
    text = re.sub(r"\"[^\"]{30,}\"", '"<long>"', text)
    return text[:max_len]


def parse_junit(xml_path: Path) -> list[FailItem]:
    root = ET.parse(xml_path).getroot()
    items: list[FailItem] = []

    for tc in root.iter("testcase"):
        classname = tc.attrib.get("classname", "") or ""
        name = tc.attrib.get("name", "") or ""
        file_attr = tc.attrib.get("file", "") or ""
        node_key = file_attr or classname
        node_id = f"{classname}::{name}" if classname else name

        for kind in ("failure", "error"):
            el = tc.find(kind)
            if el is None:
                continue
            msg = _first_line(el.attrib.get("message", "") or "")
            txt = _first_line(el.text or "")
            message = msg or txt
            items.append(FailItem(kind=kind, node_key=node_key, node_id=node_id, message=message))

    return items


def summarize(items: list[FailItem], *, top: int) -> dict[str, Any]:
    by_kind = collections.Counter(i.kind for i in items)
    by_loc = collections.Counter(i.node_key or "<unknown>" for i in items)
    by_sig = collections.Counter(_normalize_signature(i.message) for i in items if i.message)

    coarse: collections.Counter[str] = collections.Counter()
    for i in items:
        key = i.node_key or "<unknown>"
        if "/" in key or key.endswith(".py"):
            coarse[key.split("/", 1)[0]] += 1
            continue
        if "." in key:
            coarse[key.split(".", 1)[0]] += 1
            continue
        coarse[key] += 1

    # tests.* area clustering (useful for planning)
    tests_area: collections.Counter[str] = collections.Counter()
    for i in items:
        key = i.node_key or ""
        if key.startswith("tests."):
            parts = key.split(".")
            # tests.<area>.<module>...
            area = parts[1] if len(parts) > 1 else "<unknown>"
            tests_area[f"tests/{area}"] += 1
        else:
            tests_area["<non-tests>"] += 1

    # Attach a few example node_ids per signature for quick diagnosis
    examples_by_sig: dict[str, list[str]] = {}
    for i in items:
        sig = _normalize_signature(i.message)
        if not sig:
            continue
        bucket = examples_by_sig.setdefault(sig, [])
        if len(bucket) < 3:
            bucket.append(i.node_id)

    return {
        "total_items": len(items),
        "by_kind": dict(by_kind),
        "top_locations": by_loc.most_common(top),
        "top_signatures": [
            {"signature": sig, "count": n, "examples": examples_by_sig.get(sig, [])}
            for sig, n in by_sig.most_common(top)
            if sig
        ],
        "coarse_clusters": coarse.most_common(top),
        "tests_area_clusters": tests_area.most_common(top),
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("xml", type=Path)
    parser.add_argument("--top", type=int, default=25)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    items = parse_junit(args.xml)
    report = summarize(items, top=args.top)

    if args.json:
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
        sys.stdout.write("\n")
        return 0

    sys.stdout.write(f"XML: {args.xml}\n")
    sys.stdout.write(f"Total fail items: {report['total_items']}  Kinds: {report['by_kind']}\n\n")

    sys.stdout.write("Top failing locations:\n")
    for loc, n in report["top_locations"]:
        sys.stdout.write(f"  {n:4d}  {loc}\n")

    sys.stdout.write("\nTop failure/error signatures:\n")
    for item in report["top_signatures"]:
        sig = item["signature"]
        n = item["count"]
        ex = ", ".join(item.get("examples") or [])
        sys.stdout.write(f"  {n:4d}  {sig}\n")
        if ex:
            sys.stdout.write(f"        e.g. {ex}\n")

    sys.stdout.write("\nCoarse clusters:\n")
    for name, n in report["coarse_clusters"]:
        sys.stdout.write(f"  {n:4d}  {name}\n")

    sys.stdout.write("\nTests area clusters:\n")
    for name, n in report["tests_area_clusters"]:
        sys.stdout.write(f"  {n:4d}  {name}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
