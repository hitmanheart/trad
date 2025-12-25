#!/usr/bin/env python3
"""Legacy Code Detection and Progress Tracker

This script analyzes the codebase to detect legacy code patterns,
track migration progress, and generate status reports.

Usage:
    python scripts/track_legacy_code.py              # Full scan
    python scripts/track_legacy_code.py --summary    # Summary only
    python scripts/track_legacy_code.py --phase 1    # Check Phase 1 status
"""

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class LegacyCodeItem:
    """Represents a single legacy code pattern"""

    file_path: str
    line_number: int
    pattern_type: str  # adapter, method, flag, test
    identifier: str
    phase: int  # Which migration phase
    status: str  # active, removed, migrated


class LegacyCodeScanner:
    """Scans codebase for legacy code patterns"""

    def __init__(self, root_dir: Path = None):
        self.root = root_dir or Path.cwd()
        self.findings: list[LegacyCodeItem] = []

        # Define detection patterns
        self.patterns = {
            "adapter": [
                r"class\s+Legacy\w+Adapter",
                r"class\s+\w+LegacyAdapter",
            ],
            "method": [
                r"def\s+\w*legacy\w*\(",
                r"def\s+_legacy_\w+\(",
            ],
            "flag": [
                r"legacy_mode\s*=",
                r"migration_mode\s*=",
                r"self\.legacy_mode",
            ],
            "deprecated": [
                r"@deprecated",
                r"DeprecationWarning",
                r"warnings\.warn.*deprecated",
            ],
        }

        # Phase mapping (file -> phase)
        self.phase_mapping = {
            # Phase 1: Safe to delete
            "strategies/moe/expert_models.py": 1,
            "zservices/data/news_data_downloader.py": 1,
            "zui/components/data_management": 1,
            "strategies/ai_traders/unified_training_evaluator.py": 1,
            # Phase 2: Config migration
            "config/unified_config.py": 2,
            "config/unified_config_v2.py": 2,
            # Phase 3: Orchestrator migration
            "strategies/training_manager.py": 3,
            "zservices/services/service_registry_manager.py": 3,
            "zservices/services/service_registry_adapters.py": 3,
            # Phase 4: Keep
            "zinfra/external/adapters/coverage_format_adapter.py": 4,
        }

    def scan(self) -> list[LegacyCodeItem]:
        """Scan entire codebase for legacy patterns"""
        print("🔍 Scanning codebase for legacy code patterns...")

        python_files = list(self.root.rglob("*.py"))
        print(f"   Found {len(python_files)} Python files to scan\n")

        for filepath in python_files:
            # Skip virtual environments and test directories
            if any(part.startswith(".") for part in filepath.parts):
                continue
            if "venv" in filepath.parts or "__pycache__" in filepath.parts:
                continue

            self._scan_file(filepath)

        print(f"✓ Scan complete: {len(self.findings)} legacy patterns found\n")
        return self.findings

    def _scan_file(self, filepath: Path) -> None:
        """Scan a single file for legacy patterns"""
        try:
            content = filepath.read_text(encoding="utf-8")
            lines = content.split("\n")

            for line_num, line in enumerate(lines, 1):
                for pattern_type, regexes in self.patterns.items():
                    for regex in regexes:
                        if re.search(regex, line):
                            self._add_finding(
                                filepath=filepath,
                                line_number=line_num,
                                pattern_type=pattern_type,
                                identifier=line.strip()[:80],
                            )
        except Exception as e:
            print(f"⚠️  Error scanning {filepath}: {e}")

    def _add_finding(
        self, filepath: Path, line_number: int, pattern_type: str, identifier: str
    ) -> None:
        """Add a finding to the results"""
        rel_path = str(filepath.relative_to(self.root))

        # Determine phase
        phase = self._get_phase(rel_path)

        # Determine status (check if still exists)
        status = "active" if filepath.exists() else "removed"

        item = LegacyCodeItem(
            file_path=rel_path,
            line_number=line_number,
            pattern_type=pattern_type,
            identifier=identifier,
            phase=phase,
            status=status,
        )
        self.findings.append(item)

    def _get_phase(self, file_path: str) -> int:
        """Determine which migration phase a file belongs to"""
        for path_pattern, phase in self.phase_mapping.items():
            if path_pattern in file_path:
                return phase
        return 0  # Unknown/unclassified

    def generate_report(self) -> dict:
        """Generate summary report"""
        report = {
            "scan_date": datetime.now().isoformat(),
            "total_findings": len(self.findings),
            "by_phase": defaultdict(int),
            "by_type": defaultdict(int),
            "by_status": defaultdict(int),
            "files_affected": len(set(f.file_path for f in self.findings)),
        }

        for finding in self.findings:
            report["by_phase"][f"phase_{finding.phase}"] += 1
            report["by_type"][finding.pattern_type] += 1
            report["by_status"][finding.status] += 1

        return dict(report)


class MigrationProgressTracker:
    """Track migration progress across phases"""

    # Define expected counts per phase (from assessment report)
    PHASE_TARGETS = {
        1: {"files": 4, "loc": 400, "description": "Safe deletions"},
        2: {"files": 23, "loc": 350, "description": "Config migration"},
        3: {"files": 8, "loc": 1550, "description": "Orchestrator refactoring"},
        4: {"files": 3, "loc": 300, "description": "Keep for compatibility"},
    }

    def __init__(self, findings: list[LegacyCodeItem]):
        self.findings = findings

    def get_phase_progress(self, phase: int) -> dict:
        """Calculate progress for a specific phase"""
        phase_findings = [f for f in self.findings if f.phase == phase]
        removed_findings = [f for f in phase_findings if f.status == "removed"]

        total = len(phase_findings)
        removed = len(removed_findings)
        remaining = total - removed

        target = self.PHASE_TARGETS.get(phase, {})

        progress = {
            "phase": phase,
            "description": target.get("description", "Unknown"),
            "total_items": total,
            "removed_items": removed,
            "remaining_items": remaining,
            "progress_percentage": round((removed / total * 100) if total > 0 else 0, 1),
            "target_files": target.get("files", 0),
            "target_loc": target.get("loc", 0),
            "status": self._get_phase_status(removed, total),
        }

        return progress

    def _get_phase_status(self, removed: int, total: int) -> str:
        """Determine phase status"""
        if total == 0:
            return "not_started"
        if removed == total:
            return "completed"
        if removed > 0:
            return "in_progress"
        return "not_started"

    def get_overall_progress(self) -> dict:
        """Calculate overall migration progress"""
        phases = [self.get_phase_progress(p) for p in range(1, 5)]

        total_items = sum(p["total_items"] for p in phases)
        removed_items = sum(p["removed_items"] for p in phases)

        return {
            "phases": phases,
            "overall": {
                "total_items": total_items,
                "removed_items": removed_items,
                "remaining_items": total_items - removed_items,
                "progress_percentage": round(
                    (removed_items / total_items * 100) if total_items > 0 else 0, 1
                ),
                "completed_phases": len([p for p in phases if p["status"] == "completed"]),
            },
        }


def print_summary(report: dict, progress: dict):
    """Print colorful summary to console"""
    print("=" * 70)
    print("📊 LEGACY CODE MIGRATION PROGRESS REPORT")
    print("=" * 70)
    print()

    # Overall stats
    overall = progress["overall"]
    print(f"Overall Progress: {overall['progress_percentage']}% complete")
    print(f"  ✓ Removed: {overall['removed_items']} items")
    print(f"  ⚠ Remaining: {overall['remaining_items']} items")
    print(f"  📁 Files affected: {report['files_affected']}")
    print()

    # Phase-by-phase breakdown
    print("Phase Breakdown:")
    print("-" * 70)

    for phase_data in progress["phases"]:
        phase = phase_data["phase"]
        status_emoji = {
            "completed": "✅",
            "in_progress": "🔄",
            "not_started": "⏳",
        }.get(phase_data["status"], "❓")

        print(f"{status_emoji} Phase {phase}: {phase_data['description']}")
        print(
            f"   Progress: {phase_data['progress_percentage']}% "
            f"({phase_data['removed_items']}/{phase_data['total_items']} items)"
        )
        print(f"   Target: {phase_data['target_files']} files, {phase_data['target_loc']} LOC")
        print()

    # Pattern type breakdown
    print("Pattern Type Distribution:")
    print("-" * 70)
    for pattern_type, count in sorted(report["by_type"].items()):
        print(f"  {pattern_type:15} {count:4} occurrences")
    print()

    print("=" * 70)


def print_detailed_findings(findings: list[LegacyCodeItem], phase: int = None):
    """Print detailed findings, optionally filtered by phase"""
    filtered = findings if phase is None else [f for f in findings if f.phase == phase]

    print(f"\n📋 Detailed Findings ({len(filtered)} items):")
    print("-" * 100)

    by_file = defaultdict(list)
    for finding in filtered:
        by_file[finding.file_path].append(finding)

    for file_path in sorted(by_file.keys()):
        file_findings = by_file[file_path]
        print(f"\n📄 {file_path} ({len(file_findings)} patterns)")

        for finding in file_findings:
            status_emoji = "✓" if finding.status == "removed" else "⚠"
            print(
                f"   {status_emoji} Line {finding.line_number:4}: "
                f"[{finding.pattern_type}] {finding.identifier}"
            )


def save_report(report: dict, progress: dict, output_file: Path):
    """Save detailed report to JSON file"""
    full_report = {
        "metadata": {
            "generated_at": datetime.now().isoformat(),
            "report_version": "1.0",
        },
        "summary": report,
        "progress": progress,
    }

    output_file.write_text(json.dumps(full_report, indent=2))
    print(f"\n💾 Detailed report saved to: {output_file}")


def main():
    parser = argparse.ArgumentParser(description="Legacy Code Detection and Progress Tracker")
    parser.add_argument(
        "--summary",
        action="store_true",
        help="Show summary only (no detailed findings)",
    )
    parser.add_argument(
        "--phase",
        type=int,
        choices=[1, 2, 3, 4],
        help="Show details for specific phase only",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("docs/legacy_code_progress.json"),
        help="Output file for detailed JSON report",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Root directory to scan",
    )

    args = parser.parse_args()

    # Scan codebase
    scanner = LegacyCodeScanner(root_dir=args.root)
    findings = scanner.scan()

    if not findings:
        print("✨ No legacy code found! Migration complete!")
        return 0

    # Generate reports
    report = scanner.generate_report()
    tracker = MigrationProgressTracker(findings)
    progress = tracker.get_overall_progress()

    # Print results
    print_summary(report, progress)

    if not args.summary:
        print_detailed_findings(findings, phase=args.phase)

    # Save detailed report
    save_report(report, progress, args.output)

    # Return non-zero if migration not complete
    if progress["overall"]["remaining_items"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
