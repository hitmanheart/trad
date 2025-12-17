"""架构报告生成器。

用于分析项目架构健康度并生成综合报告，包含：
1) import-linter 合约检查（lint-imports）
2) 复杂度分析（radon，如可用）
3) 大文件识别（简单统计）

注意：
- 本脚本只负责“报告生成”，不负责修复。
- 生成的报告写入 `reports/architecture/`。
"""
import re
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


class ArchitectureReporter:
    """架构报告生成器。"""

    def __init__(self, project_root: str = "."):
        self.project_root = Path(project_root)
        self.reports_dir = self.project_root / "reports" / "architecture"
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    def generate_report(self, *, quick: bool = False) -> dict[str, Any]:
        """生成完整的架构报告。

        Args:
            quick: True 时只运行 import-linter，跳过复杂度与大文件扫描。
        """
        print("生成架构报告...")

        report = {
            "timestamp": datetime.now().isoformat(),
            "project_root": str(self.project_root),
            "import_linter": self._run_import_linter(),
            "complexity": {"available": False, "skipped": True} if quick else self._analyze_complexity(),
            "duplicates": {"available": False, "skipped": True} if quick else self._detect_duplicates(),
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

        print(f"架构报告已保存: {report_file}")
        return report

    def _run_import_linter(self) -> dict[str, Any]:
        """运行 import-linter 检查。"""
        print("运行 import-linter 检查...")
        try:
            result = subprocess.run(
                ["lint-imports", "--config", "pyproject.toml"],
                check=False, capture_output=True,
                text=True,
                cwd=self.project_root,
            )
            raw_output = result.stdout or ""
            violations = self._parse_violations(raw_output)
            parse_failed = bool(result.returncode != 0 and not violations and raw_output.strip())
            return {
                "available": True,
                "exit_code": result.returncode,
                "violations": violations,
                "violation_count": len(violations),
                "parse_failed": parse_failed,
                "output": raw_output,
                "stderr": result.stderr,
            }
        except Exception as e:
            return {"available": False, "error": str(e)}

    _ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")

    def _strip_ansi(self, text: str) -> str:
        return self._ANSI_ESCAPE_RE.sub("", text or "")

    def _parse_line_numbers(self, raw: str) -> list[str]:
        if not raw:
            return []
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        numbers: list[str] = []
        for p in parts:
            p = p.strip()
            if p.startswith("l."):
                p = p[2:]
            p = p.strip()
            if not p:
                continue
            # 只保留数字部分，避免出现 l.l.470 之类格式
            m = re.match(r"(\d+)", p)
            if not m:
                continue
            numbers.append(f"l.{m.group(1)}")
        return numbers

    def _parse_violations(self, output: str) -> list[dict[str, Any]]:
        """解析 import-linter 输出中的违规信息。"""
        violations: list[dict[str, Any]] = []
        cleaned = self._strip_ansi(output)
        lines = cleaned.splitlines()
        current_contract: str | None = None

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
            elif current_contract and "->" in line and " (l." in line:
                # 支持多行链路输出：
                # - a -> b (l.1)
                #   & c -> d (l.2)
                #   e -> f (l.3, l.4)
                normalized = line
                if normalized.startswith("- "):
                    normalized = normalized[2:].strip()
                if normalized.startswith("&"):
                    normalized = normalized[1:].strip()

                # 有些行包含多段（用 & 连接）；拆分后逐段记录
                segments = [s.strip() for s in normalized.split("&") if s.strip()]
                for seg in segments:
                    if " (l." not in seg:
                        continue
                    import_info, line_info = seg.split(" (l.", 1)
                    line_numbers = self._parse_line_numbers(line_info.rstrip(")"))
                    violations.append(
                        {
                            "contract": current_contract,
                            "import": import_info.strip(),
                            "lines": line_numbers,
                            "raw": seg.strip(),
                        },
                    )
        return violations

    def _analyze_complexity(self) -> dict[str, Any]:
        """分析代码复杂度。"""
        print("分析代码复杂度...")
        try:
            # 使用 radon 分析复杂度（如可用）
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
        """汇总复杂度数据。"""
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
        """检测重复代码（简化实现：大文件统计）。"""
        print("检测重复代码（简化统计）...")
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
        """生成报告摘要。"""
        summary = {
            "health_score": 100,  # 基础分数
            "issues": [],
            "recommendations": [],
        }

        # 检查 import-linter 违规
        import_linter = report.get("import_linter") or {}
        exit_code = import_linter.get("exit_code", 0)
        parsed_violations = import_linter.get("violations") or []
        if parsed_violations:
            violation_count = len(parsed_violations)
            summary["health_score"] -= min(50, violation_count * 5)
            summary["issues"].append(f"发现 {violation_count} 个架构违规")
        elif exit_code != 0:
            # fail-fast：即使解析失败，也必须把门禁失败显式反映在摘要中
            summary["health_score"] -= 50
            if import_linter.get("parse_failed"):
                summary["issues"].append("import-linter 检测到违规，但报告脚本解析失败（需修复解析器）")
            else:
                summary["issues"].append("import-linter 检测到架构违规")

        # 检查复杂度
        if report["complexity"].get("available"):
            complexity_summary = report["complexity"]["summary"]
            high_complexity_ratio = complexity_summary.get("high_complexity_ratio", 0)
            if high_complexity_ratio > 0.1:  # 10% 以上高复杂度
                summary["health_score"] -= 20
                summary["issues"].append(f"高复杂度函数比例: {high_complexity_ratio:.1%}")

        # 检查大文件
        if report["duplicates"].get("available"):
            large_files = report["duplicates"]["large_files"]
            if len(large_files) > 5:
                summary["health_score"] -= 10
                summary["issues"].append(f"发现 {len(large_files)} 个大文件（>500 行）")

        summary["health_score"] = max(0, summary["health_score"])
        return summary

    def get_health_grade(self, score: int) -> str:
        """获取健康度等级。"""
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
        """打印报告摘要。"""
        summary = report["summary"]
        health_score = summary["health_score"]

        print("\n" + "=" * 60)
        print("架构健康度报告摘要")
        print("=" * 60)
        print(f"健康度评分: {health_score}/100 ({self.get_health_grade(health_score)})")

        if summary["issues"]:
            print("\n发现的问题:")
            for issue in summary["issues"]:
                print(f" - {issue}")
        else:
            print("\n未发现架构问题")

        if summary.get("recommendations"):
            print("\n改进建议:")
            for rec in summary["recommendations"]:
                print(f" - {rec}")

        # 详细统计
        print("\n统计信息:")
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
    """脚本主入口。"""
    import argparse

    parser = argparse.ArgumentParser(description="生成架构报告")
    parser.add_argument("--project-root", default=".", help="项目根目录")
    parser.add_argument("--fail-threshold", type=int, default=70, help="失败阈值")
    parser.add_argument(
        "--fail-on-import-violations",
        action="store_true",
        help="出现 import-linter 违规时直接失败（fail-fast）",
    )
    parser.add_argument("--quick", action="store_true", help="快速模式：只运行 import-linter")
    args = parser.parse_args()

    reporter = ArchitectureReporter(args.project_root)
    report = reporter.generate_report(quick=bool(args.quick))

    # 打印摘要
    reporter.print_report_summary(report)

    # 如健康度低于阈值，返回错误退出码
    health_score = report["summary"]["health_score"]
    if args.fail_on_import_violations and report["import_linter"].get("exit_code", 0) != 0:
        print("\nimport-linter 检测到架构违规（fail-fast）")
        sys.exit(1)

    if health_score < args.fail_threshold:
        print(f"\n架构健康度({health_score}) 低于阈值({args.fail_threshold})")
        sys.exit(1)
    else:
        print("\n架构健康度检查通过")


if __name__ == "__main__":
    main()
