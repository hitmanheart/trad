"""
文件路径：tools/architecture/architecture_report.py
文件名：architecture_report.py
功能：生成架构报告（import-linter 汇总 + 可选复杂度/大文件统计）。

变更说明：
- 默认输出目录调整为 `temp/reports/governance/`（临时产物集中到 temp/，避免在根目录生成杂散目录）。
- 新增 `--no-write`：不落盘，仅输出 JSON（stdout），
  日志输出到 stderr，便于被治理运行器汇总到单文件。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from typing import Any


class ArchitectureReporter:
    """架构报告生成器。"""

    _ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")

    def __init__(self, project_root: str = ".", *, output_dir: str | None = None):
        self.project_root = Path(project_root)
        if not self.project_root.exists() or not self.project_root.is_dir():
            # Fail-fast: never create new directories for invalid project_root (e.g. "--help").
            raise ValueError(f"invalid project_root: {project_root!r} (must be an existing directory)")
        self.reports_dir = (
            Path(output_dir)
            if output_dir is not None
            else (self.project_root / "temp" / "reports" / "governance")
        )

    def generate_report(self, *, quick: bool = False) -> dict[str, Any]:
        duplicates = {"available": False, "skipped": True} if quick else self._detect_duplicates()
        report: dict[str, Any] = {
            "timestamp": datetime.now().isoformat(),
            "project_root": str(self.project_root),
            "import_linter": self._run_import_linter(),
            "complexity": {"available": False, "skipped": True}
            if quick
            else self._analyze_complexity(),
            "duplicates": duplicates,
            "large_file_governance": {"available": False, "skipped": True}
            if quick
            else self._build_large_file_governance(duplicates),
            "summary": {},
        }

        report["summary"] = self._generate_summary(report)
        return report

    def write_report(self, report: dict[str, Any]) -> Path:
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        report_file = (
            self.reports_dir
            / f"architecture_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        report_file.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
            newline="\n",
        )
        print(f"架构报告已保存: {report_file}", file=sys.stderr)
        return report_file

    def _run_import_linter(self) -> dict[str, Any]:
        try:
            result = subprocess.run(
                ["lint-imports", "--config", "pyproject.toml"],
                check=False,
                capture_output=True,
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
                "stderr": result.stderr or "",
            }
        except (OSError, subprocess.SubprocessError) as exc:
            return {"available": False, "error": str(exc)}

    def _strip_ansi(self, text: str) -> str:
        return self._ANSI_ESCAPE_RE.sub("", text or "")

    def _parse_line_numbers(self, raw: str) -> list[str]:
        if not raw:
            return []
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        numbers: list[str] = []
        for p in parts:
            if p.startswith("l."):
                p = p[2:]
            p = p.strip()
            if not p:
                continue
            m = re.match(r"(\d+)", p)
            if not m:
                continue
            numbers.append(f"l.{m.group(1)}")
        return numbers

    def _parse_violations(self, output: str) -> list[dict[str, Any]]:
        violations: list[dict[str, Any]] = []
        cleaned = self._strip_ansi(output)
        lines = cleaned.splitlines()
        current_contract: str | None = None

        for line in lines:
            line = line.strip()
            if "is not allowed to import" in line:
                parts = line.split(" is not allowed to import ")
                if len(parts) == 2:
                    source = parts[0].strip()
                    target = parts[1].rstrip(":")
                    current_contract = f"{source} -> {target}"
                continue

            if current_contract and "->" in line:
                # 支持两种输出形式：
                # 1) 单行链路：- a -> b (l.1)
                # 2) 换行链路：
                #    - a ->
                #      b (l.1)
                normalized = line
                if normalized.startswith("- "):
                    normalized = normalized[2:].strip()
                if normalized.startswith("&"):
                    normalized = normalized[1:].strip()

                segments = [s.strip() for s in normalized.split("&") if s.strip()]
                for seg in segments:
                    # 形式 1：同一行包含行号
                    if " (l." in seg:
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
                        continue

                    # 形式 2：链路被换行拆成两行（本行以 "->" 结尾，行号在下一行）
                    if seg.endswith("->"):
                        # 下一行预期形如：target.module (l.123)
                        # 这里不在循环内前看，因此用一个轻量状态机：
                        # 把当前 seg 暂存到 current_contract 的后续解析逻辑中
                        # 会在下一行匹配 " (l." 后补齐。
                        # 简化实现：临时把 seg 放入 current_contract 的 import 前缀缓存。
                        # 为避免引入更多状态，这里用一个局部变量挂在闭包外部。
                        pass

        # 二次扫描：处理"换行链路"模式（- a -> \n b (l.123)）
        # 使用 cleaned lines 的原始顺序，避免错配。
        current_contract = None
        pending_prefix: str | None = None
        for raw_line in cleaned.splitlines():
            line = raw_line.strip()
            if "is not allowed to import" in line:
                parts = line.split(" is not allowed to import ")
                if len(parts) == 2:
                    source = parts[0].strip()
                    target = parts[1].rstrip(":")
                    current_contract = f"{source} -> {target}"
                    pending_prefix = None
                continue

            if current_contract is None:
                continue

            if line.startswith("- "):
                candidate = line[2:].strip()
                if candidate.endswith("->"):
                    pending_prefix = candidate[:-2].strip() + " ->"
                    continue
                pending_prefix = None
                continue

            if pending_prefix and " (l." in line:
                import_info, line_info = (pending_prefix + " " + line).split(" (l.", 1)
                line_numbers = self._parse_line_numbers(line_info.rstrip(")"))
                violations.append(
                    {
                        "contract": current_contract,
                        "import": import_info.strip(),
                        "lines": line_numbers,
                        "raw": (pending_prefix + " " + line).strip(),
                    },
                )
                pending_prefix = None

        return violations

    def _analyze_complexity(self) -> dict[str, Any]:
        try:
            result = subprocess.run(
                ["python", "-m", "radon", "cc", ".", "--json"],
                check=False,
                capture_output=True,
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
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError, TypeError, ValueError) as exc:
            return {"available": False, "error": str(exc)}

    def _summarize_complexity(self, complexity_data: dict[str, Any]) -> dict[str, Any]:
        total_functions = 0
        high_complexity = 0

        for _file_path, functions in complexity_data.items():
            for func in functions:
                total_functions += 1
                if func.get("complexity", 0) > 10:
                    high_complexity += 1

        return {
            "total_functions": total_functions,
            "high_complexity_count": high_complexity,
            "high_complexity_ratio": high_complexity / max(1, total_functions),
        }

    def _detect_duplicates(self) -> dict[str, Any]:
        try:
            python_files = list(self.project_root.rglob("*.py"))
            file_stats: list[dict[str, Any]] = []

            for file_path in python_files:
                try:
                    lines = file_path.read_text(encoding="utf-8", errors="ignore").splitlines()
                    file_stats.append(
                        {
                            "path": str(file_path.relative_to(self.project_root)),
                            "lines": len(lines),
                            "physical_lines": len(lines),
                            "nonblank_lines": sum(1 for line in lines if line.strip()),
                            "size": file_path.stat().st_size,
                        },
                    )
                except (OSError, RuntimeError, ValueError):
                    continue

            return {
                "available": True,
                "total_files": len(file_stats),
                "files": file_stats,
                "huge_files": [f for f in file_stats if f["lines"] > 800],
            }
        except (OSError, RuntimeError) as exc:
            return {"available": False, "error": str(exc)}

    def _build_large_file_governance(self, duplicates: dict[str, Any]) -> dict[str, Any]:
        """Report zcore/zservices large-file baselines without changing health scoring."""
        try:
            if not duplicates.get("available"):
                return {"available": False, "error": "duplicate scan unavailable"}
            scoped_file_stats = {
                scope: [
                    item
                    for item in duplicates.get("files", [])
                    if Path(str(item.get("path", ""))).parts[:1] == (scope,)
                ]
                for scope in ("zcore", "zservices")
            }
            return self._format_large_file_governance(scoped_file_stats)
        except (OSError, RuntimeError, ValueError) as exc:
            return {"available": False, "error": str(exc)}

    def _detect_scoped_large_file_governance(self) -> dict[str, Any]:
        """Scan only governed packages for the lightweight CLI mode."""
        try:
            scoped_file_stats: dict[str, list[dict[str, Any]]] = {}
            for scope in ("zcore", "zservices"):
                file_stats: list[dict[str, Any]] = []
                scope_root = self.project_root / scope
                if scope_root.is_dir():
                    for file_path in scope_root.rglob("*.py"):
                        try:
                            lines = file_path.read_text(encoding="utf-8", errors="ignore").splitlines()
                            file_stats.append(
                                {
                                    "path": str(file_path.relative_to(self.project_root)),
                                    "physical_lines": len(lines),
                                    "nonblank_lines": sum(1 for line in lines if line.strip()),
                                },
                            )
                        except (OSError, RuntimeError, ValueError):
                            continue
                scoped_file_stats[scope] = file_stats
            return self._format_large_file_governance(scoped_file_stats)
        except (OSError, RuntimeError, ValueError) as exc:
            return {"available": False, "error": str(exc)}

    def _format_large_file_governance(
        self,
        scoped_file_stats: dict[str, list[dict[str, Any]]],
    ) -> dict[str, Any]:
        thresholds = (1500, 2000)
        scopes: dict[str, dict[str, Any]] = {}
        for scope, file_stats in scoped_file_stats.items():

            scopes[scope] = {
                "python_file_count": len(file_stats),
                "max_physical_lines": max(
                    (item["physical_lines"] for item in file_stats),
                    default=0,
                ),
                "candidates_over_1500": [
                    item for item in file_stats if item["physical_lines"] > thresholds[0]
                ],
                "oversized_over_2000": [
                    item for item in file_stats if item["physical_lines"] > thresholds[1]
                ],
            }

        return {
            "available": True,
            "line_count_basis": "utf-8 splitlines; physical_lines includes blank lines",
            "thresholds": {"classification": thresholds[0], "governance_candidate": thresholds[1]},
            "scopes": scopes,
        }

    def _generate_summary(self, report: dict[str, Any]) -> dict[str, Any]:
        summary: dict[str, Any] = {
            "health_score": 100,
            "issues": [],
            "recommendations": [],
        }

        import_linter = report.get("import_linter") or {}
        exit_code = import_linter.get("exit_code", 0)
        parsed_violations = import_linter.get("violations") or []

        if parsed_violations:
            violation_count = len(parsed_violations)
            summary["health_score"] -= min(50, violation_count * 5)
            summary["issues"].append(f"发现 {violation_count} 个架构违规")
        elif exit_code != 0:
            summary["health_score"] -= 50
            if import_linter.get("parse_failed"):
                summary["issues"].append("import-linter 检测到违规，但报告脚本解析失败")
            else:
                summary["issues"].append("import-linter 检测到架构违规")

        if report.get("complexity", {}).get("available"):
            complexity_summary = report["complexity"].get("summary") or {}
            high_ratio = complexity_summary.get("high_complexity_ratio", 0) or 0
            if high_ratio > 0.1:
                summary["health_score"] -= 20
                summary["issues"].append(f"高复杂度函数比例: {high_ratio:.1%}")

        if report.get("duplicates", {}).get("available"):
            huge_files = report["duplicates"].get("huge_files") or []
            if len(huge_files) > 0:
                summary["health_score"] -= 10
                top5 = sorted(
                    huge_files,
                    key=lambda x: x.get("lines", 0),
                    reverse=True,
                )[:5]
                top5_text = ", ".join(
                    [f"{x.get('path')}({x.get('lines')})" for x in top5],
                )
                summary["issues"].append(
                    f"发现 {len(huge_files)} 个超大文件（>800行），TOP5: {top5_text}",
                )

        summary["health_score"] = max(0, int(summary["health_score"]))
        return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="生成架构报告")
    parser.add_argument("--project-root", default=".", help="项目根目录")
    parser.add_argument(
        "--output-dir",
        default=None,
        help="报告输出目录（默认：<project_root>/temp/reports/governance）",
    )
    parser.add_argument("--fail-threshold", type=int, default=70, help="失败阈值")
    parser.add_argument(
        "--fail-on-import-violations",
        action="store_true",
        help="出现 import-linter 违规时直接失败（fail-fast）",
    )
    parser.add_argument("--quick", action="store_true", help="快速模式：只运行 import-linter")
    parser.add_argument(
        "--governance-only",
        action="store_true",
        help="只输出大文件治理基线，跳过 import-linter、复杂度与重复分析",
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="不落盘报告文件；仅输出 JSON 到 stdout（用于被治理运行器汇总）",
    )
    args = parser.parse_args()

    reporter = ArchitectureReporter(args.project_root, output_dir=args.output_dir)

    report: dict[str, Any]
    if args.governance_only:
        report = {
            "timestamp": datetime.now().isoformat(),
            "project_root": str(reporter.project_root),
            "large_file_governance": reporter._detect_scoped_large_file_governance(),
        }
        print(json.dumps(report, ensure_ascii=False))
    elif args.no_write:
        # stdout 只输出纯 JSON；其余信息转到 stderr。
        with redirect_stdout(sys.stderr):
            report = reporter.generate_report(quick=bool(args.quick))
        print(json.dumps(report, ensure_ascii=False))
        # exit code 仍按阈值/违规策略处理：在 no-write 模式下保持一致。
    else:
        report = reporter.generate_report(quick=bool(args.quick))
        reporter.write_report(report)

    if args.governance_only:
        return

    health_score = report.get("summary", {}).get("health_score", 0)
    if args.fail_on_import_violations and report.get("import_linter", {}).get("exit_code", 0) != 0:
        sys.exit(1)

    if int(health_score) < int(args.fail_threshold):
        sys.exit(1)


if __name__ == "__main__":
    main()
