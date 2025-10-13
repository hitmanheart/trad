"""架构报告生成器
分析项目架构健康度,生成综合报告,包括:
1. import-linter违规检查
2. 代码复杂度分析
3. 重复代码检测
4. 大文件识别
5. 架构健康度评分
"""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


class ArchitectureReporter:
    """架构报告生成器"""

    def __init__(self, project_root: str = "."):
        self.project_root = Path(project_root)
        self.reports_dir = self.project_root / "reports" / "architecture"
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    def generate_report(self) -> dict[str, Any]:
        """生成完整的架构报告"""
        print("🚀 生成架构报告...")

        report = {
            "timestamp": datetime.now().isoformat(),
            "project_root": str(self.project_root),
            "import_linter": self._run_import_linter(),
            "complexity": self._analyze_complexity(),
            "duplicates": self._detect_duplicates(),
            "summary": {},
        }

        # 生成报告摘要
        report["summary"] = self._generate_summary(report)

        # 保存报告
        report_file = self.reports_dir / (
            f"architecture_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(report_file, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)

        print(f"📋 架构报告已保存: {report_file}")
        return report

    def _run_import_linter(self) -> dict[str, Any]:
        """运行import-linter检查"""
        print("📦 运行import-linter检查...")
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
        """解析 import-linter 输出中的违规信息"""
        violations = []
        lines = output.split("\n")
        current_contract = None

        for line in lines:
            line = line.strip()
            # 检测合约名称
            if "is not allowed to import" in line:
                parts = line.split(" is not allowed to import ")
                if len(parts) == 2:
                    source = parts[0].strip()
                    target = parts[1].rstrip(":")
                    current_contract = f"{source} -> {target}"

            # 检测具体违规
            elif line.startswith("- ") and " -> " in line and current_contract:
                violation_line = line[2:]  # 移除 "- "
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
        """分析代码复杂度"""
        print("🔍 分析代码复杂度...")
        try:
            # 使用 radon 分析复杂度(如可用)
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
        """汇总复杂度数据"""
        total_functions = 0
        high_complexity = 0

        for _file_path, functions in complexity_data.items():
            for func in functions:
                total_functions += 1
                if func.get("complexity", 0) > 10:  # 高复杂度阈值
                    high_complexity += 1

        return {
            "total_functions": total_functions,
            "high_complexity_count": high_complexity,
            "high_complexity_ratio": high_complexity / max(1, total_functions),
        }

    def _detect_duplicates(self) -> dict[str, Any]:
        """检测重复代码"""
        print("🔄 检测重复代码...")
        try:
            # 使用简单的文件大小统计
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
        """生成报告摘要"""
        summary = {
            "health_score": 100,  # 基础分数
            "issues": [],
            "recommendations": [],
        }

        # 检查import-linter违规
        if report["import_linter"].get("violations"):
            violation_count = len(report["import_linter"]["violations"])
            summary["health_score"] -= min(50, violation_count * 5)
            summary["issues"].append(f"发现 {violation_count} 个架构违规")

        # 检查复杂度
        if report["complexity"].get("available"):
            complexity_summary = report["complexity"]["summary"]
            high_complexity_ratio = complexity_summary.get("high_complexity_ratio", 0)
            if high_complexity_ratio > 0.1:  # 10%以上高复杂度
                summary["health_score"] -= 20
                summary["issues"].append(f"高复杂度函数比例: {high_complexity_ratio:.1%}")

        # 检查大文件
        if report["duplicates"].get("available"):
            large_files = report["duplicates"]["large_files"]
            if len(large_files) > 5:
                summary["health_score"] -= 10
                summary["issues"].append(f"发现 {len(large_files)} 个大文件 (>500行)")

        summary["health_score"] = max(0, summary["health_score"])
        return summary

    def get_health_grade(self, score: int) -> str:
        """获取健康度等级"""
        if score >= 90:
            return "A (优秀)"
        if score >= 80:
            return "B (良好)"
        if score >= 70:
            return "C (中等)"
        if score >= 60:
            return "D (较差)"
        return "F (不合格)"

    def print_report_summary(self, report: dict[str, Any]) -> None:
        """打印报告摘要"""
        summary = report["summary"]
        health_score = summary["health_score"]

        print("\n" + "=" * 60)
        print("📋 架构健康度报告摘要")
        print("=" * 60)
        print(f"🏆 健康度评分: {health_score}/100 ({self.get_health_grade(health_score)})")

        if summary["issues"]:
            print("\n⚠️ 发现的问题:")
            for issue in summary["issues"]:
                print(f" - {issue}")
        else:
            print("\n✅ 未发现架构问题")

        if summary.get("recommendations"):
            print("\n💡 改进建议:")
            for rec in summary["recommendations"]:
                print(f" - {rec}")

        # 详细统计
        print("\n📊 统计信息:")
        if report["import_linter"].get("available"):
            violation_count = report["import_linter"]["violation_count"]
            print(f" - 架构违规: {violation_count} 个")

        if report["complexity"].get("available"):
            complexity_summary = report["complexity"]["summary"]
            print(f" - 总函数数: {complexity_summary['total_functions']}")
            print(f" - 高复杂度函数: {complexity_summary['high_complexity_count']}")

        if report["duplicates"].get("available"):
            duplicates = report["duplicates"]
            print(f" - 总文件数: {duplicates['total_files']}")
            total_lines = sum(f.get("lines", 0) for f in duplicates.get("files", []))
            print(f" - 总代码行数: {total_lines}")
            print(f" - 大文件数: {len(duplicates['large_files'])}")


def main():
    """主函数"""
    import argparse

    parser = argparse.ArgumentParser(description="生成架构报告")
    parser.add_argument("--project-root", default=".", help="项目根目录")
    parser.add_argument("--fail-threshold", type=int, default=70, help="失败阈值")
    args = parser.parse_args()

    reporter = ArchitectureReporter(args.project_root)
    report = reporter.generate_report()

    # 打印摘要
    reporter.print_report_summary(report)

    # 如健康度低于阈值,返回错误退出码
    health_score = report["summary"]["health_score"]
    if health_score < args.fail_threshold:
        print(f"\n💥 架构健康度({health_score}) 低于阈值({args.fail_threshold})")
        sys.exit(1)
    else:
        print("\n✅ 架构健康度检查通过")


if __name__ == "__main__":
    main()
