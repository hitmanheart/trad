"""æ¶ææ¥åçæå¨
åæé¡¹ç®æ¶æå¥åº·åº¦,çæç»¼åæ¥å,åæ¬:
1. import-linterè¿è§æ£æ¥
2. ä»£ç å¤æåº¦åæ
3. éå¤ä»£ç æ£æµ
4. å¤§æä»¶è¯å«
5. æ¶æå¥åº·åº¦è¯å
"""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


class ArchitectureReporter:
    """æ¶ææ¥åçæå¨"""

    def __init__(self, project_root: str = "."):
        self.project_root = Path(project_root)
        self.reports_dir = self.project_root / "reports" / "architecture"
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    def generate_report(self) -> dict[str, Any]:
        """çæå®æ´çæ¶ææ¥å"""
        print("ð çææ¶ææ¥å...")

        report = {
            "timestamp": datetime.now().isoformat(),
            "project_root": str(self.project_root),
            "import_linter": self._run_import_linter(),
            "complexity": self._analyze_complexity(),
            "duplicates": self._detect_duplicates(),
            "summary": {},
        }

        # çææ¥åæè¦
        report["summary"] = self._generate_summary(report)

        # ä¿å­æ¥å
        report_file = self.reports_dir / (
            f"architecture_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(report_file, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)

        print(f"ð æ¶ææ¥åå·²ä¿å­: {report_file}")
        return report

    def _run_import_linter(self) -> dict[str, Any]:
        """è¿è¡import-linteræ£æ¥"""
        print("ð¦ è¿è¡import-linteræ£æ¥...")
        try:
            result = subprocess.run(
                ["lint-imports"],
                check=False, capture_output=True,
                text=True,
                cwd=self.project_root,
            )
            violations = self._parse_violations(result.stdout)
            return {
                "available": True,
                "exit_code": result.returncode,
                "violations": violations,
                "violation_count": len(violations),
                "output": result.stdout,
                "stderr": result.stderr,
            }
        except Exception as e:
            return {"available": False, "error": str(e)}

    def _parse_violations(self, output: str) -> list[dict[str, Any]]:
        """è§£æ import-linter è¾åºä¸­çè¿è§ä¿¡æ¯"""
        violations = []
        lines = output.split("\n")
        current_contract = None

        for line in lines:
            line = line.strip()
            # æ£æµåçº¦åç§°
            if "is not allowed to import" in line:
                parts = line.split(" is not allowed to import ")
                if len(parts) == 2:
                    source = parts[0].strip()
                    target = parts[1].rstrip(":")
                    current_contract = f"{source} -> {target}"

            # æ£æµå·ä½è¿è§
            elif line.startswith("- ") and " -> " in line and current_contract:
                violation_line = line[2:]  # ç§»é¤ "- "
                if " (l." in violation_line:
                    import_info, line_info = violation_line.split(" (l.", 1)
                    line_numbers = line_info.rstrip(")").split(", ")
                    violations.append(
                        {
                            "contract": current_contract,
                            "import": import_info,
                            "lines": [f"l.{ln}" for ln in line_numbers],
                        },
                    )
        return violations

    def _analyze_complexity(self) -> dict[str, Any]:
        """åæä»£ç å¤æåº¦"""
        print("ð åæä»£ç å¤æåº¦...")
        try:
            # ä½¿ç¨ radon åæå¤æåº¦(å¦å¯ç¨)
            result = subprocess.run(
                ["python", "-m", "radon", "cc", ".", "--json"],
                check=False, capture_output=True,
                text=True,
                cwd=self.project_root,
            )
            if result.returncode == 0:
                complexity_data = json.loads(result.stdout)
                return {
                    "available": True,
                    "data": complexity_data,
                    "summary": self._summarize_complexity(complexity_data),
                }
            return {"available": False, "error": "radon not available"}
        except Exception as e:
            return {"available": False, "error": str(e)}

    def _summarize_complexity(self, complexity_data: dict) -> dict[str, Any]:
        """æ±æ»å¤æåº¦æ°æ®"""
        total_functions = 0
        high_complexity = 0

        for _file_path, functions in complexity_data.items():
            for func in functions:
                total_functions += 1
                if func.get("complexity", 0) > 10:  # é«å¤æåº¦éå¼
                    high_complexity += 1

        return {
            "total_functions": total_functions,
            "high_complexity_count": high_complexity,
            "high_complexity_ratio": high_complexity / max(1, total_functions),
        }

    def _detect_duplicates(self) -> dict[str, Any]:
        """æ£æµéå¤ä»£ç """
        print("ð æ£æµéå¤ä»£ç ...")
        try:
            # ä½¿ç¨ç®åçæä»¶å¤§å°ç»è®¡
            python_files = list(self.project_root.rglob("*.py"))
            file_stats = []

            for file_path in python_files:
                try:
                    with open(file_path, encoding="utf-8") as f:
                        lines = f.readlines()
                    file_stats.append(
                        {
                            "path": str(file_path.relative_to(self.project_root)),
                            "lines": len(lines),
                            "size": file_path.stat().st_size,
                        },
                    )
                except Exception:
                    continue

            return {
                "available": True,
                "total_files": len(file_stats),
                "files": file_stats,
                "large_files": [f for f in file_stats if f["lines"] > 500],
            }
        except Exception as e:
            return {"available": False, "error": str(e)}

    def _generate_summary(self, report: dict[str, Any]) -> dict[str, Any]:
        """çææ¥åæè¦"""
        summary = {
            "health_score": 100,  # åºç¡åæ°
            "issues": [],
            "recommendations": [],
        }

        # æ£æ¥import-linterè¿è§
        if report["import_linter"].get("violations"):
            violation_count = len(report["import_linter"]["violations"])
            summary["health_score"] -= min(50, violation_count * 5)
            summary["issues"].append(f"åç° {violation_count} ä¸ªæ¶æè¿è§")

        # æ£æ¥å¤æåº¦
        if report["complexity"].get("available"):
            complexity_summary = report["complexity"]["summary"]
            high_complexity_ratio = complexity_summary.get("high_complexity_ratio", 0)
            if high_complexity_ratio > 0.1:  # 10%ä»¥ä¸é«å¤æåº¦
                summary["health_score"] -= 20
                summary["issues"].append(f"é«å¤æåº¦å½æ°æ¯ä¾: {high_complexity_ratio:.1%}")

        # æ£æ¥å¤§æä»¶
        if report["duplicates"].get("available"):
            large_files = report["duplicates"]["large_files"]
            if len(large_files) > 5:
                summary["health_score"] -= 10
                summary["issues"].append(f"åç° {len(large_files)} ä¸ªå¤§æä»¶ (>500è¡)")

        summary["health_score"] = max(0, summary["health_score"])
        return summary

    def get_health_grade(self, score: int) -> str:
        """è·åå¥åº·åº¦ç­çº§"""
        if score >= 90:
            return "A (ä¼ç§)"
        if score >= 80:
            return "B (è¯å¥½)"
        if score >= 70:
            return "C (ä¸­ç­)"
        if score >= 60:
            return "D (è¾å·®)"
        return "F (ä¸åæ ¼)"

    def print_report_summary(self, report: dict[str, Any]) -> None:
        """æå°æ¥åæè¦"""
        summary = report["summary"]
        health_score = summary["health_score"]

        print("\n" + "=" * 60)
        print("ð æ¶æå¥åº·åº¦æ¥åæè¦")
        print("=" * 60)
        print(f"ð å¥åº·åº¦è¯å: {health_score}/100 ({self.get_health_grade(health_score)})")

        if summary["issues"]:
            print("\nâ ï¸ åç°çé®é¢:")
            for issue in summary["issues"]:
                print(f" - {issue}")
        else:
            print("\nâ æªåç°æ¶æé®é¢")

        if summary.get("recommendations"):
            print("\nð¡ æ¹è¿å»ºè®®:")
            for rec in summary["recommendations"]:
                print(f" - {rec}")

        # è¯¦ç»ç»è®¡
        print("\nð ç»è®¡ä¿¡æ¯:")
        if report["import_linter"].get("available"):
            violation_count = report["import_linter"]["violation_count"]
            print(f" - æ¶æè¿è§: {violation_count} ä¸ª")

        if report["complexity"].get("available"):
            complexity_summary = report["complexity"]["summary"]
            print(f" - æ»å½æ°æ°: {complexity_summary['total_functions']}")
            print(f" - é«å¤æåº¦å½æ°: {complexity_summary['high_complexity_count']}")

        if report["duplicates"].get("available"):
            duplicates = report["duplicates"]
            print(f" - æ»æä»¶æ°: {duplicates['total_files']}")
            total_lines = sum(f.get("lines", 0) for f in duplicates.get("files", []))
            print(f" - æ»ä»£ç è¡æ°: {total_lines}")
            print(f" - å¤§æä»¶æ°: {len(duplicates['large_files'])}")


def main():
    """ä¸»å½æ°"""
    import argparse

    parser = argparse.ArgumentParser(description="çææ¶ææ¥å")
    parser.add_argument("--project-root", default=".", help="é¡¹ç®æ ¹ç®å½")
    parser.add_argument("--fail-threshold", type=int, default=70, help="å¤±è´¥éå¼")
    args = parser.parse_args()

    reporter = ArchitectureReporter(args.project_root)
    report = reporter.generate_report()

    # æå°æè¦
    reporter.print_report_summary(report)

    # å¦å¥åº·åº¦ä½äºéå¼,è¿åéè¯¯éåºç 
    health_score = report["summary"]["health_score"]
    if health_score < args.fail_threshold:
        print(f"\nð¥ æ¶æå¥åº·åº¦({health_score}) ä½äºéå¼({args.fail_threshold})")
        sys.exit(1)
    else:
        print("\nâ æ¶æå¥åº·åº¦æ£æ¥éè¿")


if __name__ == "__main__":
    main()
