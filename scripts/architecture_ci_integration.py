#!/usr/bin/env python3
"""架构CI集成脚本
在CI流程中运行架构检查，包括：
1. import-linter 架构约束检查
2. 复杂度分析
3. 架构健康度评估
4. 生成CI友好报告格式
5. 设置适当的退出码
"""
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


class ArchitectureCIIntegration:
    """架构CI集成"""

    def __init__(self, project_root: str = "."):
        self.project_root = Path(project_root)
        self.reports_dir = self.project_root / "reports"
        self.ci_dir = self.reports_dir / "ci"
        self.ci_dir.mkdir(parents=True, exist_ok=True)

        # CI配置
        self.config = {
            "fail_on_violations": os.getenv("ARCH_FAIL_ON_VIOLATIONS", "false").lower() == "true",
            "max_violations": int(os.getenv("ARCH_MAX_VIOLATIONS", "0")),
            "min_health_score": int(os.getenv("ARCH_MIN_HEALTH_SCORE", "70")),
            "fail_on_complexity": os.getenv("ARCH_FAIL_ON_COMPLEXITY", "false").lower() == "true",
            "max_complexity_functions": int(os.getenv("ARCH_MAX_COMPLEXITY_FUNCTIONS", "100")),
        }

    def run_ci_checks(self) -> dict[str, Any]:
        """运行CI架构检查"""
        print("🚀 开始架构CI检查...")
        results = {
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

        # 健康度评估
        results["checks"]["health_assessment"] = self._assess_health(results)

        # 生成摘要
        results["summary"] = self._generate_summary(results)

        # 确定CI状态
        results["ci_status"], results["exit_code"] = self._determine_ci_status(results)

        # 保存CI报告
        ci_report_file = self.ci_dir / f"ci_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(ci_report_file, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False)

        # 输出CI检查结果
        self._output_ci_results(results)
        return results

    def _run_import_linter_check(self) -> dict[str, Any]:
        """运行import-linter检查"""
        print("📋 正在运行import-linter检查...")
        try:
            result = subprocess.run(
                ["lint-imports"], check=False, capture_output=True, text=True, cwd=self.project_root,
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
                print("✅ import-linter检查通过(0个违规)")
            else:
                print(f"❌ import-linter检查失败({violation_count}个违规)")

            return check_result
        except Exception as e:
            print(f"⚠️ import-linter检查异常: {e}")
            return {"exit_code": -1, "success": False, "error": str(e), "violation_count": 0}

    def _count_violations(self, output: str) -> int:
        """统计违规数量"""
        violation_count = 0
        lines = output.split("\n")
        for line in lines:
            if "imports" in line and "->" in line:
                violation_count += 1
        return violation_count

    def _parse_violations(self, output: str) -> list[dict[str, Any]]:
        """解析违规详情"""
        violations = []
        lines = output.split("\n")
        current_contract = None

        for line in lines:
            line = line.strip()
            # 检测合约名称
            if line.startswith("Contract") and "was broken" in line:
                current_contract = line.split("'")[1] if "'" in line else "Unknown"
            # 检测违规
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
        """运行复杂度检查"""
        print("📊 正在运行复杂度分析...")
        try:
            result = subprocess.run(
                [sys.executable, "scripts/complexity_analyzer.py"],
                check=False, capture_output=True,
                text=True,
                cwd=self.project_root,
            )

            # 尝试加载复杂度报告
            complexity_data = None
            complexity_dir = self.reports_dir / "complexity"
            if complexity_dir.exists():
                reports = list(complexity_dir.glob("complexity_report_*.json"))
                if reports:
                    latest_report = max(reports, key=lambda x: x.stat().st_mtime)
                    try:
                        with open(latest_report, encoding="utf-8") as f:
                            complexity_data = json.load(f)
                    except Exception:
                        pass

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
                print("✅ 复杂度分析完成")
                print(f"   - 高复杂度函数: {high_complexity} 个")
                print(f"   - 重复代码块: {duplicates} 个")
                check_result.update(
                    {"high_complexity_count": high_complexity, "duplicate_code_count": duplicates},
                )
            else:
                print("⚠️ 复杂度分析数据不可用")

            return check_result
        except Exception as e:
            print(f"⚠️ 复杂度分析异常: {e}")
            return {"exit_code": -1, "success": False, "error": str(e)}

    def _assess_health(self, results: dict[str, Any]) -> dict[str, Any]:
        """评估架构健康度"""
        print("🏥 评估架构健康度...")
        health_score = 100
        issues = []

        # import-linter 评分
        import_linter = results["checks"]["import_linter"]
        violation_count = import_linter.get("violation_count", 0)
        if violation_count > 0:
            penalty = min(violation_count * 2, 40)  # 每个违规扣2分，最多扣40分
            health_score -= penalty
            issues.append(f"架构违规 {violation_count} 个 (-{penalty}分)")

        # 复杂度评分
        complexity = results["checks"]["complexity"]
        if complexity.get("report_data"):
            report_data = complexity["report_data"]
            high_complexity = len(
                report_data.get("cyclomatic_complexity", {}).get("high_complexity", []),
            )
            if high_complexity > 0:
                # 每个高复杂度函数扣1分，最多扣20分
                penalty = min(high_complexity, 20)
                health_score -= penalty
                issues.append(f"高复杂度函数 {high_complexity} 个 (-{penalty}分)")

            # 重复代码
            duplicates = report_data.get("duplicate_code", {}).get("total_duplicates", 0)
            if duplicates > 100:
                # 每100个重复扣1分，最多扣20分
                penalty = min(duplicates // 100, 20)
                health_score -= penalty
                issues.append(f"重复代码 {duplicates} 行 (-{penalty}分)")

        health_score = max(0, health_score)
        assessment = {
            "health_score": health_score,
            "grade": self._get_health_grade(health_score),
            "issues": issues,
            "recommendations": self._get_health_recommendations(health_score, results),
        }

        print(f"📊 架构健康度评估: {health_score}/100 ({assessment['grade']})")
        if issues:
            print("   - 问题:")
            for issue in issues:
                print(f"     • {issue}")

        return assessment

    def _get_health_grade(self, score: int) -> str:
        """获取健康度等级"""
        if score >= 90:
            return "A (优秀)"
        if score >= 80:
            return "B (良好)"
        if score >= 70:
            return "C (中等)"
        if score >= 60:
            return "D (较差)"
        return "F (不及格)"

    def _get_health_recommendations(self, score: int, results: dict[str, Any]) -> list[str]:
        """获取健康度改进建议"""
        recommendations = []

        if score < 70:
            recommendations.append("架构健康度偏低，建议立即采取改进措施")

        # 关于违规情况的建议
        violation_count = results["checks"]["import_linter"].get("violation_count", 0)
        if violation_count > 0:
            recommendations.append(f"修复 {violation_count} 个架构违规，遵循分层架构原则")

        # 关于复杂度的建议
        complexity = results["checks"]["complexity"]
        if complexity.get("report_data"):
            report_data = complexity["report_data"]
            high_complexity = len(
                report_data.get("cyclomatic_complexity", {}).get("high_complexity", []),
            )
            if high_complexity > 50:
                recommendations.append("重构高复杂度函数以降低圈复杂度")

            duplicates = report_data.get("duplicate_code", {}).get("total_duplicates", 0)
            if duplicates > 1000:
                recommendations.append("提取重复代码为共享函数或模块")

        if not recommendations:
            recommendations.append("架构质量良好，继续保持")

        return recommendations

    def _generate_summary(self, results: dict[str, Any]) -> dict[str, Any]:
        """生成检查摘要"""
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
                    if "违规" in issue or "复杂度" in issue
                ],
            ),
        }

    def _determine_ci_status(self, results: dict[str, Any]) -> tuple[str, int]:
        """确定CI状态和退出码"""
        import_linter = results["checks"]["import_linter"]
        complexity = results["checks"]["complexity"]
        health = results["checks"]["health_assessment"]

        # 检查是否有严重错误
        if not import_linter.get("success") and import_linter.get("exit_code", 0) < 0:
            return "error", 2
        if not complexity.get("success") and complexity.get("exit_code", 0) < 0:
            return "error", 2

        # 检查是否违反CI配置
        violation_count = import_linter.get("violation_count", 0)
        health_score = health.get("health_score", 100)
        failures = []

        # 检查违规数量
        if self.config["fail_on_violations"] and violation_count > self.config["max_violations"]:
            failures.append(
                f"架构违规超过限制({violation_count} > {self.config['max_violations']})",
            )

        # 检查健康度评分
        if health_score < self.config["min_health_score"]:
            failures.append(
                f"健康度评分低于要求({health_score} < {self.config['min_health_score']})",
            )

        # 检查复杂度
        if (
            self.config["fail_on_complexity"]
            and complexity.get("high_complexity_count", 0) > self.config["max_complexity_functions"]
        ):
            high_count = complexity.get("high_complexity_count", 0)
            failures.append(
                f"高复杂度函数超过限制({high_count} > {self.config['max_complexity_functions']})",
            )

        if failures:
            return "failed", 1
        if violation_count > 0 or health_score < 90:
            return "warning", 0  # 警告但不失败
        return "passed", 0

    def _output_ci_results(self, results: dict[str, Any]):
        """输出CI检查结果"""
        summary = results["summary"]
        ci_status = results["ci_status"]
        health = results["checks"]["health_assessment"]

        print("\n" + "=" * 60)
        print("📊 架构CI检查结果")
        print("=" * 60)

        # 状态图标
        status_icon = {"passed": "✅", "warning": "⚠️", "failed": "❌", "error": "💥"}.get(
            ci_status, "❓",
        )
        print(f"{status_icon} 总体状态: {ci_status.upper()}")
        print(f"📊 健康度评分: {summary['health_score']}/100 ({summary['health_grade']})")
        print(f"📋 架构违规: {summary['violation_count']} 个")
        print(f"🚨 关键问题: {summary['critical_issues']} 个")

        # 显示建议
        recommendations = health.get("recommendations", [])
        if recommendations:
            print("\n💡 改进建议:")
            for i, rec in enumerate(recommendations, 1):
                print(f"   {i}. {rec}")

        # CI配置信息
        if ci_status in ["failed", "warning"]:
            print("\n⚙️ CI配置:")
            print(f"   - 违规失败阈值: {self.config['max_violations']}")
            print(f"   - 健康度要求: {self.config['min_health_score']}")
            print(f"   - 违规即失败: {self.config['fail_on_violations']}")

        print("=" * 60)


def main():
    """主函数"""
    ci_integration = ArchitectureCIIntegration()
    results = ci_integration.run_ci_checks()
    # 返回适当的退出码
    sys.exit(results["exit_code"])


if __name__ == "__main__":
    main()
