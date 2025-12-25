#!/usr/bin/env python
"""Analyze high complexity functions from complexity report"""

import json
from pathlib import Path

# Load report
report_path = Path("reports/complexity/complexity_report_20251018_105116.json")
with open(report_path) as f:
    data = json.load(f)

# Extract cyclomatic complexity data
cc_data = data["cyclomatic_complexity"]["data"]
all_functions = []

for filepath, functions in cc_data.items():
    for func in functions:
        all_functions.append(
            {
                "file": filepath,
                "name": func["name"],
                "line": func["lineno"],
                "complexity": func["complexity"],
                "type": func["type"],
            }
        )

# Find high complexity functions (>15)
high_cc = [f for f in all_functions if f["complexity"] > 15]
high_cc_sorted = sorted(high_cc, key=lambda x: x["complexity"], reverse=True)

print("=== High Cyclomatic Complexity Functions (>15) ===\n")
print(f"Total high complexity functions: {len(high_cc)}\n")
print("Top 20:\n")

for i, func in enumerate(high_cc_sorted[:20], 1):
    print(f"{i}. {func['name']} (Complexity: {func['complexity']})")
    print(f"   File: {func['file']}:{func['line']}")
    print()

# Analyze by category
print("\n=== High Complexity by Category ===\n")
categories: dict[str, int] = {}
for func in high_cc:
    filepath = func["file"]
    if "metadata" in filepath:
        cat = "Metadata Managers"
    elif "zui" in filepath:
        cat = "UI Pages"
    elif "zservices" in filepath:
        cat = "Services"
    elif "zcore" in filepath:
        cat = "Core"
    elif "zinfra" in filepath:
        cat = "Infrastructure"
    elif "strategies" in filepath:
        cat = "Strategies"
    else:
        cat = "Other"

    categories[cat] = categories.get(cat, 0) + 1

for cat, count in sorted(categories.items(), key=lambda x: x[1], reverse=True):
    print(f"{cat}: {count} functions")
