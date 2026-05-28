#!/usr/bin/env python3
"""Architecture CI Integration Script
Run architecture checks in CI pipeline, including:
1. import-linter architecture constraint checks
2. Complexity analysis
3. Architecture health assessment
4. Generate CI-friendly report format
5. Set appropriate exit codes
"""

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, TypedDict


class ArchitectureCIIntegration:
    """Architecture CI Integration"""

    def __init__(self, project_root: str = "."):
        self.project_root = Path(project_root)
        self.reports_dir = self.project_root / "reports"
        self.ci_dir = self.reports_dir / "ci"
        self.ci_dir.mkdir(parents=True, exist_ok=True)

        # CI configuration
        class CIConfig(TypedDict):
            fail_on_violations: bool
            max_violations: int
            min_health_score: int
            fail_on_complexity: bool
            max_complexity_functions: int

        self.config: CIConfig = {
            "fail_on_violations": os.getenv("ARCH_FAIL_ON_VIOLATIONS", "false").lower() == "true",
            "max_violations": int(os.getenv("ARCH_MAX_VIOLATIONS", "0")),
            "min_health_score": int(os.getenv("ARCH_MIN_HEALTH_SCORE", "70")),
            "fail_on_complexity": os.getenv("ARCH_FAIL_ON_COMPLEXITY", "false").lower() == "true",
            "max_complexity_functions": int(os.getenv("ARCH_MAX_COMPLEXITY_FUNCTIONS", "100")),
        }

    def run_ci_checks(self) -> dict[str, Any]:
        """Run CI architecture checks"""
        print("🚀 Starting architecture CI checks...")
        results: dict[str, Any] = {
            "timestamp": datetime.now().isoformat(),
            "ci_config": self.config,
            "checks": {
                "import_linter": self._run_import_linter_check(),
                "complexity": self._run_complexity_check(),
                "health_assessment": {},
            },
            "summary": {},
            "ci_status": "unknown",
            "exit_code": 0,
        }

        # Health assessment
        health = self._assess_health(results)
        results["checks"]["health_assessment"] = health

        # Generate summary
        results["summary"] = self._generate_summary(results)

        # Determine CI status
        ci_status, exit_code = self._determine_ci_status(results)
        results["ci_status"] = ci_status
        results["exit_code"] = exit_code

        # Save CI report
        ci_report_file = self.ci_dir / f"ci_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(ci_report_file, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False)

        # Output CI check results
        self._output_ci_results(results)
        return results

    def _run_import_linter_check(self) -> dict[str, Any]:
        """Run import-linter check"""
        print("📋 Running import-linter check...")
        try:
            result = subprocess.run(
                ["lint-imports"],
                check=False,
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )
            violation_count = self._count_violations(result.stdout)
            check_result = {
                "exit_code": result.returncode,
                "success": result.returncode == 0,
                "violation_count": violation_count,
                "output": result.stdout,
                "stderr": result.stderr,
                "violations": self._parse_violations(result.stdout),
            }

            if check_result["success"]:
                print("✅ import-linter check passed (0 violations)")
            else:
                print(f"❌ import-linter check failed ({violation_count} violations)")

            return check_result
        except (OSError, subprocess.SubprocessError) as e:
            print(f"⚠️ import-linter check exception: {e}")
            return {"exit_code": -1, "success": False, "error": str(e), "violation_count": 0}

    def _count_violations(self, output: str) -> int:
        """Count violations"""
        violation_count = 0
        lines = output.split("\n")
        for line in lines:
            if "imports" in line and "->" in line:
                violation_count += 1
        return violation_count

    def _parse_violations(self, output: str) -> list[dict[str, Any]]:
        """Parse violation details"""
        violations = []
        lines = output.split("\n")
        current_contract = None

        for line in lines:
            line = line.strip()
            # Detect contract name
            if line.startswith("Contract") and "was broken" in line:
                current_contract = line.split("'")[1] if "'" in line else "Unknown"
            # Detect violations
            elif "imports" in line and "->" in line:
                violations.append(
                    {
                        "contract": current_contract or "Unknown",
                        "violation": line,
                        "source": line.split(" imports ")[0] if " imports " in line else "",
                        "target": line.split(" -> ")[1] if " -> " in line else "",
                    },
                )
        return violations

    def _run_complexity_check(self) -> dict[str, Any]:
        """Run complexity check"""
        print("📊 Running complexity analysis...")
        try:
            result = subprocess.run(
                [sys.executable, "tools/checks/complexity_analyzer.py"],
                check=False,
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )

            # Try to load complexity report
            complexity_data = None
            # Prefer current default output (temp/), keep legacy fallbacks.
            candidate_dirs = [
                self.project_root / "temp" / "reports" / "governance",
                self.project_root / "reports" / "governance",
                self.reports_dir / "complexity",  # legacy
            ]
            for complexity_dir in candidate_dirs:
                if not complexity_dir.exists():
                    continue
                reports = list(complexity_dir.glob("complexity_report_*.json"))
                if not reports:
                    continue
                latest_report = max(reports, key=lambda x: x.stat().st_mtime)
                try:
                    with open(latest_report, encoding="utf-8") as f:
                        complexity_data = json.load(f)
                except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
                    complexity_data = None
                break

            check_result = {
                "exit_code": result.returncode,
                "success": result.returncode == 0,
                "output": result.stdout,
                "stderr": result.stderr,
                "report_data": complexity_data,
            }

            if complexity_data:
                high_complexity = len(
                    complexity_data.get("cyclomatic_complexity", {}).get("high_complexity", []),
                )
                duplicates = complexity_data.get("duplicate_code", {}).get("total_duplicates", 0)
                print("✅ Complexity analysis completed")
                print(f"   - High complexity functions: {high_complexity}")
                print(f"   - Duplicate code blocks: {duplicates}")
                check_result.update(
                    {"high_complexity_count": high_complexity, "duplicate_code_count": duplicates},
                )
            else:
                print("⚠️ Complexity analysis data not available")

            return check_result
        except (OSError, subprocess.SubprocessError) as e:
            print(f"⚠️ Complexity analysis exception: {e}")
            return {"exit_code": -1, "success": False, "error": str(e)}

    def _assess_health(self, results: dict[str, Any]) -> dict[str, Any]:
        """Assess architecture health"""
        print("🏥 Assessing architecture health...")
        health_score = 100
        issues = []

        # import-linter scoring
        import_linter = results["checks"]["import_linter"]
        violation_count = import_linter.get("violation_count", 0)
        if violation_count > 0:
            penalty = min(violation_count * 2, 40)  # 2 points per violation, max 40 points
            health_score -= penalty
            issues.append(f"Architecture violations {violation_count} (-{penalty} points)")

        # Complexity scoring
        complexity = results["checks"]["complexity"]
        if complexity.get("report_data"):
            report_data = complexity["report_data"]
            high_complexity = len(
                report_data.get("cyclomatic_complexity", {}).get("high_complexity", []),
            )
            if high_complexity > 0:
                # 1 point per high complexity function, max 20 points
                penalty = min(high_complexity, 20)
                health_score -= penalty
                issues.append(f"High complexity functions {high_complexity} (-{penalty} points)")

            # Duplicate code
            duplicates = report_data.get("duplicate_code", {}).get("total_duplicates", 0)
            if duplicates > 100:
                # 1 point per 100 duplicates, max 20 points
                penalty = min(duplicates // 100, 20)
                health_score -= penalty
                issues.append(f"Duplicate code {duplicates} lines (-{penalty} points)")

        health_score = max(0, health_score)
        assessment = {
            "health_score": health_score,
            "grade": self._get_health_grade(health_score),
            "issues": issues,
            "recommendations": self._get_health_recommendations(health_score, results),
        }

        print(f"📊 Architecture health assessment: {health_score}/100 ({assessment['grade']})")
        if issues:
            print("   - Issues:")
            for issue in issues:
                print(f"     • {issue}")

        return assessment

    def _get_health_grade(self, score: int) -> str:
        """Get health grade"""
        if score >= 90:
            return "A (Excellent)"
        if score >= 80:
            return "B (Good)"
        if score >= 70:
            return "C (Average)"
        if score >= 60:
            return "D (Poor)"
        return "F (Fail)"

    def _get_health_recommendations(self, score: int, results: dict[str, Any]) -> list[str]:
        """Get health improvement recommendations"""
        recommendations = []

        if score < 70:
            recommendations.append("Architecture health is low, immediate improvement recommended")

        # Recommendations based on violations
        violation_count = results["checks"]["import_linter"].get("violation_count", 0)
        if violation_count > 0:
            recommendations.append(
                f"Fix {violation_count} architecture violations, "
                f"follow layered architecture principles"
            )

        # Recommendations based on complexity
        complexity = results["checks"]["complexity"]
        if complexity.get("report_data"):
            report_data = complexity["report_data"]
            high_complexity = len(
                report_data.get("cyclomatic_complexity", {}).get("high_complexity", []),
            )
            if high_complexity > 50:
                recommendations.append(
                    "Refactor high complexity functions to reduce cyclomatic complexity"
                )

            duplicates = report_data.get("duplicate_code", {}).get("total_duplicates", 0)
            if duplicates > 1000:
                recommendations.append("Extract duplicate code into shared functions or modules")

        if not recommendations:
            recommendations.append("Architecture quality is good, keep it up")

        return recommendations

    def _generate_summary(self, results: dict[str, Any]) -> dict[str, Any]:
        """Generate check summary"""
        import_linter = results["checks"]["import_linter"]
        complexity = results["checks"]["complexity"]
        health = results["checks"]["health_assessment"]

        return {
            "total_checks": 3,
            "passed_checks": sum(
                [
                    import_linter.get("success", False),
                    complexity.get("success", False),
                    health.get("health_score", 0) >= self.config["min_health_score"],
                ],
            ),
            "violation_count": import_linter.get("violation_count", 0),
            "health_score": health.get("health_score", 0),
            "health_grade": health.get("grade", "Unknown"),
            "critical_issues": len(
                [
                    issue
                    for issue in health.get("issues", [])
                    if "violations" in issue or "complexity" in issue
                ],
            ),
        }

    def _determine_ci_status(self, results: dict[str, Any]) -> tuple[str, int]:
        """Determine CI status and exit code"""
        import_linter = results["checks"]["import_linter"]
        complexity = results["checks"]["complexity"]
        health = results["checks"]["health_assessment"]

        # Check for serious errors
        if not import_linter.get("success") and import_linter.get("exit_code", 0) < 0:
            return "error", 2
        if not complexity.get("success") and complexity.get("exit_code", 0) < 0:
            return "error", 2

        # Check if CI configuration is violated
        violation_count = import_linter.get("violation_count", 0)
        health_score = health.get("health_score", 100)
        failures = []

        # Check violation count
        if self.config["fail_on_violations"] and violation_count > self.config["max_violations"]:
            failures.append(
                f"Architecture violations exceed limit "
                f"({violation_count} > {self.config['max_violations']})"
            )

        # Check health score
        if health_score < self.config["min_health_score"]:
            failures.append(
                f"Health score below requirement "
                f"({health_score} < {self.config['min_health_score']})"
            )

        # Check complexity
        if (
            self.config["fail_on_complexity"]
            and complexity.get("high_complexity_count", 0) > self.config["max_complexity_functions"]
        ):
            high_count = complexity.get("high_complexity_count", 0)
            failures.append(
                f"High complexity functions exceed limit "
                f"({high_count} > {self.config['max_complexity_functions']})"
            )

        if failures:
            return "failed", 1
        if violation_count > 0 or health_score < 90:
            return "warning", 0  # Warning but not failing
        return "passed", 0

    def _output_ci_results(self, results: dict[str, Any]) -> None:
        """Output CI check results"""
        summary = results["summary"]
        ci_status = results["ci_status"]
        health = results["checks"]["health_assessment"]

        print("\n" + "=" * 60)
        print("📊 Architecture CI Check Results")
        print("=" * 60)

        # Status icon
        status_icon = {"passed": "✅", "warning": "⚠️", "failed": "❌", "error": "💥"}.get(
            ci_status, "❓"
        )
        print(f"{status_icon} Overall status: {ci_status.upper()}")
        print(f"📊 Health score: {summary['health_score']}/100 ({summary['health_grade']})")
        print(f"📋 Architecture violations: {summary['violation_count']}")
        print(f"🚨 Critical issues: {summary['critical_issues']}")

        # Show recommendations
        recommendations = health.get("recommendations", [])
        if recommendations:
            print("\n💡 Recommendations:")
            for i, rec in enumerate(recommendations, 1):
                print(f"   {i}. {rec}")

        # CI configuration info
        if ci_status in ["failed", "warning"]:
            print("\n⚙️ CI Configuration:")
            print(f"   - Violation failure threshold: {self.config['max_violations']}")
            print(f"   - Health score requirement: {self.config['min_health_score']}")
            print(f"   - Fail on violations: {self.config['fail_on_violations']}")

        print("=" * 60)


def main() -> None:
    """Main function"""
    ci_integration = ArchitectureCIIntegration()
    results = ci_integration.run_ci_checks()
    # Return appropriate exit code
    sys.exit(results["exit_code"])


if __name__ == "__main__":
    main()
