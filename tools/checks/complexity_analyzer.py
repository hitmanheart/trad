"""
文件路径：tools/checks/complexity_analyzer.py
文件名：complexity_analyzer.py
功能：代码复杂度与重复度分析工具。

设计要点：
- 支持 `--no-write`：不落盘，只输出 JSON 到 stdout（用于被治理运行器汇总）。
- 默认输出目录：<project_root>/temp/reports/governance（临时产物集中到 temp/，避免在根目录生成杂散目录）。
- 性能：仅遍历一次 Python 文件列表，并对明显非源码目录做剪枝。
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import subprocess
import sys
from collections import defaultdict
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from typing import Any

_SKIP_DIR_NAMES = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".import_linter_cache",
    "data",
    "trad_data",
    "runtime_data",
    "docker_data",
    "logs",
    "backups",
    "cache",
    "results",
    "reports",
    "hpo_results",
    "test-results",
    "tests",
    "tools",
    "scripts",
    "docs",
}


class ComplexityAnalyzer:
    def __init__(self, project_root: str = ".", *, output_dir: str | None = None):
        self.project_root = Path(project_root)
        if not self.project_root.exists() or not self.project_root.is_dir():
            # Fail-fast: never create new directories for invalid project_root (e.g. "--help").
            raise ValueError(f"invalid project_root: {project_root!r} (must be an existing directory)")
        self.report_dir = (
            Path(output_dir)
            if output_dir is not None
            else (self.project_root / "temp" / "reports" / "governance")
        )
        # AST-based diagnostics reuse the same parsed tree within one report.
        # The cache is process-local and never persisted as a project artifact.
        self._ast_cache: dict[Path, ast.AST | None] = {}

    def _iter_python_files(self) -> list[Path]:
        files: list[Path] = []
        root = str(self.project_root)
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in _SKIP_DIR_NAMES]
            for name in filenames:
                if not name.endswith(".py"):
                    continue
                files.append(Path(dirpath) / name)
        return files

    def build_report(self) -> dict[str, Any]:
        print("Starting complexity analysis...")

        # A single analyzer may be reused by callers; never reuse ASTs across
        # separate reports after source files have changed.
        self._ast_cache.clear()
        python_files = self._iter_python_files()

        report: dict[str, Any] = {
            "timestamp": datetime.now().isoformat(),
            "project_root": str(self.project_root),
            "files_count": len(python_files),
            "cyclomatic_complexity": self._analyze_cyclomatic_complexity(python_files),
            "cognitive_complexity": self._analyze_cognitive_complexity(python_files),
            "duplicate_code": self._detect_duplicate_code(python_files),
            "large_functions": self._detect_large_functions(python_files),
            "summary": {},
        }

        report["summary"] = self._generate_summary(report)
        return report

    def _parse_tree(self, file_path: Path) -> ast.AST | None:
        """Parse one file once per report while preserving skip-on-error behavior."""
        if file_path in self._ast_cache:
            return self._ast_cache[file_path]
        try:
            content = file_path.read_text(encoding="utf-8", errors="ignore")
            tree: ast.AST | None = ast.parse(content)
        except (OSError, SyntaxError, ValueError):
            tree = None
        self._ast_cache[file_path] = tree
        return tree

    def write_report(self, report: dict[str, Any]) -> Path:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_file = self.report_dir / f"complexity_report_{timestamp}.json"
        self.report_dir.mkdir(parents=True, exist_ok=True)
        report_file.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
            newline="\n",
        )
        print(f"Complexity report generated: {report_file}")
        return report_file

    def _analyze_cyclomatic_complexity(self, python_files: list[Path]) -> dict[str, Any]:
        print("Analyzing cyclomatic complexity...")

        try:
            ignore_arg = ",".join(sorted(_SKIP_DIR_NAMES))
            result = subprocess.run(
                [
                    "python",
                    "-m",
                    "radon",
                    "cc",
                    ".",
                    "--json",
                    "--total-average",
                    "--ignore",
                    ignore_arg,
                ],
                check=False,
                capture_output=True,
                text=True,
                cwd=self.project_root,
                timeout=120,
            )
            if result.returncode == 0:
                data = json.loads(result.stdout)
                return {
                    "available": True,
                    "tool": "radon",
                    "data": data,
                    "high_complexity": self._find_high_complexity_functions(data),
                }
            return self._manual_complexity_analysis(python_files)
        except subprocess.TimeoutExpired:
            return self._manual_complexity_analysis(python_files)
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            return {"available": False, "error": str(exc)}

    def _manual_complexity_analysis(self, python_files: list[Path]) -> dict[str, Any]:
        print("Using manual method to analyze cyclomatic complexity...")

        complexity_data: dict[str, list[dict[str, Any]]] = {}
        high_complexity: list[dict[str, Any]] = []

        for file_path in python_files:
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                tree = ast.parse(content)

                file_complexity: list[dict[str, Any]] = []
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        complexity = self._calculate_cyclomatic_complexity(node)
                        file_complexity.append(
                            {
                                "name": node.name,
                                "lineno": getattr(node, "lineno", 0),
                                "complexity": complexity,
                                "type": "function",
                            },
                        )

                        if complexity > 10:
                            high_complexity.append(
                                {
                                    "file": str(file_path.relative_to(self.project_root)),
                                    "function": node.name,
                                    "line": getattr(node, "lineno", 0),
                                    "complexity": complexity,
                                },
                            )

                if file_complexity:
                    complexity_data[str(file_path.relative_to(self.project_root))] = file_complexity

            except (OSError, SyntaxError, ValueError):
                continue

        return {
            "available": True,
            "tool": "manual",
            "data": complexity_data,
            "high_complexity": high_complexity,
        }

    def _calculate_cyclomatic_complexity(self, node: ast.AST) -> int:
        complexity = 1
        for child in ast.walk(node):
            is_control_structure = (
                isinstance(child, (ast.If, ast.While, ast.For, ast.AsyncFor))
                or isinstance(child, ast.ExceptHandler)
                or isinstance(child, (ast.With, ast.AsyncWith))
            )
            if is_control_structure:
                complexity += 1
            elif isinstance(child, ast.BoolOp):
                complexity += len(child.values) - 1
        return complexity

    def _find_high_complexity_functions(self, radon_data: dict[str, Any]) -> list[dict[str, Any]]:
        high_complexity: list[dict[str, Any]] = []
        for file_path, functions in radon_data.items():
            for func in functions:
                if func.get("complexity", 0) > 10:
                    high_complexity.append(
                        {
                            "file": file_path,
                            "function": func.get("name", "unknown"),
                            "line": func.get("lineno", 0),
                            "complexity": func.get("complexity", 0),
                        },
                    )
        return high_complexity

    def _analyze_cognitive_complexity(self, python_files: list[Path]) -> dict[str, Any]:
        print("Analyzing cognitive complexity...")

        cognitive_data: dict[str, list[dict[str, Any]]] = {}
        high_cognitive: list[dict[str, Any]] = []

        for file_path in python_files:
            tree = self._parse_tree(file_path)
            if tree is None:
                continue

            file_cognitive: list[dict[str, Any]] = []
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    cognitive_score = self._calculate_cognitive_complexity(node)
                    file_cognitive.append(
                        {
                            "name": node.name,
                            "lineno": getattr(node, "lineno", 0),
                            "cognitive_complexity": cognitive_score,
                        },
                    )

                    if cognitive_score > 15:
                        high_cognitive.append(
                            {
                                "file": str(file_path.relative_to(self.project_root)),
                                "function": node.name,
                                "line": getattr(node, "lineno", 0),
                                "cognitive_complexity": cognitive_score,
                            },
                        )

            if file_cognitive:
                cognitive_data[str(file_path.relative_to(self.project_root))] = file_cognitive

        return {"available": True, "data": cognitive_data, "high_cognitive": high_cognitive}

    def _calculate_cognitive_complexity(self, node: ast.AST) -> int:
        complexity = 0
        nesting_level = 0

        for child in ast.walk(node):
            if isinstance(child, (ast.If, ast.While, ast.For)):
                complexity += 1 + nesting_level
            elif isinstance(child, ast.Try) or isinstance(child, ast.ExceptHandler):
                complexity += 1
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if child is not node:
                    nesting_level += 1

        return complexity

    def _detect_duplicate_code(self, python_files: list[Path]) -> dict[str, Any]:
        print("Detecting duplicate code...")

        line_hashes: dict[str, list[dict[str, Any]]] = defaultdict(list)
        total_lines = 0
        duplicate_lines = 0

        for file_path in python_files:
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                lines = content.split("\n")
                total_lines += len(lines)

                for line_no, line in enumerate(lines, 1):
                    clean_line = line.strip()
                    if not clean_line or clean_line.startswith("#"):
                        continue

                    line_hash = hashlib.md5(clean_line.encode()).hexdigest()
                    line_hashes[line_hash].append(
                        {
                            "file": str(file_path.relative_to(self.project_root)),
                            "line_no": line_no,
                            "content": clean_line[:100],
                        },
                    )

            except (OSError, UnicodeError, ValueError):
                continue

        duplicates = {h: locs for h, locs in line_hashes.items() if len(locs) > 1}
        for locations in duplicates.values():
            duplicate_lines += len(locations)

        return {
            "available": True,
            "total_lines": total_lines,
            "duplicate_lines": duplicate_lines,
            "total_duplicates": len(duplicates),
            "duplicate_ratio": duplicate_lines / max(total_lines, 1),
            "duplicates": dict(list(duplicates.items())[:20]),
        }

    def _detect_large_functions(self, python_files: list[Path]) -> dict[str, Any]:
        print("Detecting large functions...")

        large_functions: list[dict[str, Any]] = []

        for file_path in python_files:
            tree = self._parse_tree(file_path)
            if tree is None:
                continue

            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    start_line = getattr(node, "lineno", 0)
                    end_line = start_line
                    for n in ast.walk(node):
                        if hasattr(n, "lineno") and getattr(n, "lineno", 0) > end_line:
                            end_line = getattr(n, "lineno", 0)
                    function_lines = end_line - start_line + 1

                    if function_lines > 50:
                        large_functions.append(
                            {
                                "file": str(file_path.relative_to(self.project_root)),
                                "function": node.name,
                                "line": start_line,
                                "lines": function_lines,
                            },
                        )

        return {
            "available": True,
            "large_functions": large_functions,
            "total_large_functions": len(large_functions),
        }

    def _generate_summary(self, report: dict[str, Any]) -> dict[str, Any]:
        summary: dict[str, Any] = {
            "total_files_analyzed": report.get("files_count", 0),
            "analysis_timestamp": report["timestamp"],
        }

        if report["cyclomatic_complexity"].get("available"):
            cc_data = report["cyclomatic_complexity"]
            summary["high_complexity_functions"] = len(cc_data.get("high_complexity", []))

        if report["cognitive_complexity"].get("available"):
            cog_data = report["cognitive_complexity"]
            summary["high_cognitive_functions"] = len(cog_data.get("high_cognitive", []))

        if report["duplicate_code"].get("available"):
            dup_data = report["duplicate_code"]
            summary["duplicate_ratio"] = round(dup_data["duplicate_ratio"] * 100, 2)
            summary["total_duplicates"] = dup_data["total_duplicates"]

        if report["large_functions"].get("available"):
            lf_data = report["large_functions"]
            summary["large_functions"] = lf_data["total_large_functions"]

        return summary


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="复杂度/重复度分析（默认输出到 temp/reports/governance；支持 --no-write）",
    )
    parser.add_argument("project_root", nargs="?", default=".", help="项目根目录（默认：.）")
    parser.add_argument(
        "--output-dir",
        default=None,
        help="报告输出目录（默认：<project_root>/temp/reports/governance）",
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="不落盘报告文件；仅输出 JSON 到 stdout（用于被治理运行器汇总）",
    )
    return parser.parse_args(argv)


def main() -> None:
    args = _parse_args(sys.argv[1:])

    analyzer = ComplexityAnalyzer(args.project_root, output_dir=args.output_dir)
    if args.no_write:
        # 保证 stdout 为纯 JSON（便于被治理运行器解析）；分析过程日志转到 stderr。
        with redirect_stdout(sys.stderr):
            report = analyzer.build_report()
        print(json.dumps(report, ensure_ascii=False))
        return

    report = analyzer.build_report()

    analyzer.write_report(report)


if __name__ == "__main__":
    main()
