#!/usr/bin/env python
"""Analyze duplicate code from complexity report"""

import json
from pathlib import Path

# Load report
report_path = Path("reports/complexity/complexity_report_20251018_105116.json")
with open(report_path) as f:
    data = json.load(f)

dups = data["duplicate_code"]["duplicates"]

print("=== Duplicate Code Analysis ===\n")
print(f"Total duplicate groups: {len(dups)}")
print(f"Total duplicates: {data['duplicate_code']['total_duplicates']}")
print(f"Duplicate ratio: {data['duplicate_code']['duplicate_ratio']}%\n")

# Sort by occurrence count
sorted_dups = sorted(dups.items(), key=lambda x: len(x[1]), reverse=True)

print("=== Top 10 Most Duplicated Patterns ===\n")
for i, (_hash_key, files) in enumerate(sorted_dups[:10], 1):
    print(f"{i}. Pattern duplicated {len(files)} times:")
    print(f"   Code: {files[0]['content']}")
    print("   Example locations:")
    for j, file_info in enumerate(files[:5], 1):
        print(f"      {j}. {file_info['file']}:{file_info['line_no']}")
    if len(files) > 5:
        print(f"      ... and {len(files) - 5} more")
    print()

# Analyze by file pattern
print("\n=== Duplication by Category ===\n")
categories: dict[str, int] = {}
for _hash_key, files in dups.items():
    for file_info in files:
        filepath = file_info["file"]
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
        else:
            cat = "Other"

        categories[cat] = categories.get(cat, 0) + 1

for cat, count in sorted(categories.items(), key=lambda x: x[1], reverse=True):
    print(f"{cat}: {count} duplicates")
