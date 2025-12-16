"""Code Complexity Analyzer
Analyze code complexity and duplicate code, including:
1. Cyclomatic complexity analysis
2. Cognitive complexity analysis
3. Duplicate code detection
4. Large function/class detection
"""

import ast
import hashlib
import json
import subprocess
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


class ComplexityAnalyzer:
    """Code Complexity Analyzer"""

    def __init__(self, project_root: str = "."):
        self.project_root = Path(project_root)
        self.report_dir = self.project_root / "reports" / "complexity"
        self.report_dir.mkdir(parents=True, exist_ok=True)

    def analyze_project(self) -> dict[str, Any]:
        """Analyze project complexity"""
        print("ð Starting complexity analysis...")

        report = {
            "timestamp": datetime.now().isoformat(),
            "project_root": str(self.project_root),
            "cyclomatic_complexity": self._analyze_cyclomatic_complexity(),
            "cognitive_complexity": self._analyze_cognitive_complexity(),
            "duplicate_code": self._detect_duplicate_code(),
            "large_functions": self._detect_large_functions(),
            "summary": {},
        }

        # Generate summary
        report["summary"] = self._generate_summary(report)

        # Save report
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_file = self.report_dir / f"complexity_report_{timestamp}.json"
        with open(report_file, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)

        print(f"â Complexity report generated: {report_file}")
        return report

    def _analyze_cyclomatic_complexity(self) -> dict[str, Any]:
        """Analyze cyclomatic complexity"""
        print("ð Analyzing cyclomatic complexity...")

        try:
            # Try to use radon
            result = subprocess.run(
                ["python", "-m", "radon", "cc", ".", "--json", "--total-average"],
                check=False,
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )
            if result.returncode == 0:
                data = json.loads(result.stdout)
                return {
                    "available": True,
                    "tool": "radon",
                    "data": data,
                    "high_complexity": self._find_high_complexity_functions(data),
                }
            # Fall back to manual analysis
            return self._manual_complexity_analysis()
        except Exception as e:
            return {"available": False, "error": str(e)}

    def _manual_complexity_analysis(self) -> dict[str, Any]:
        """Manual cyclomatic complexity analysis"""
        print("ð§ Using manual method to analyze cyclomatic complexity...")

        complexity_data = {}
        high_complexity = []
        python_files = list(self.project_root.rglob("*.py"))

        for file_path in python_files:
            try:
                with open(file_path, encoding="utf-8") as f:
                    content = f.read()

                tree = ast.parse(content)
                file_complexity = []

                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        complexity = self._calculate_cyclomatic_complexity(node)
                        func_info = {
                            "name": node.name,
                            "lineno": getattr(node, "lineno", 0),
                            "complexity": complexity,
                            "type": "function",
                        }
                        file_complexity.append(func_info)

                        if complexity > 10:  # High complexity threshold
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

            except Exception as e:
                print(f"Error analyzing file {file_path}: {e}")
                continue

        return {
            "available": True,
            "tool": "manual",
            "data": complexity_data,
            "high_complexity": high_complexity,
        }

    def _calculate_cyclomatic_complexity(self, node: ast.AST) -> int:
        """Calculate cyclomatic complexity of a node"""
        complexity = 1  # Base complexity

        for child in ast.walk(node):
            # æåé¿æ¡ä»¶å¤æ­ä»¥é¿åè¡è¶é¿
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

    def _find_high_complexity_functions(self, radon_data: dict) -> list[dict[str, Any]]:
        """Find high complexity functions from radon data"""
        high_complexity = []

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

    def _analyze_cognitive_complexity(self) -> dict[str, Any]:
        """Analyze cognitive complexity (simplified version)"""
        print("ð§  Analyzing cognitive complexity...")

        cognitive_data = {}
        high_cognitive = []
        python_files = list(self.project_root.rglob("*.py"))

        for file_path in python_files:
            try:
                with open(file_path, encoding="utf-8") as f:
                    content = f.read()

                tree = ast.parse(content)
                file_cognitive = []

                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        cognitive_score = self._calculate_cognitive_complexity(node)
                        func_info = {
                            "name": node.name,
                            "lineno": getattr(node, "lineno", 0),
                            "cognitive_complexity": cognitive_score,
                        }
                        file_cognitive.append(func_info)

                        if cognitive_score > 15:  # High cognitive complexity threshold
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

            except Exception:
                continue

        return {"available": True, "data": cognitive_data, "high_cognitive": high_cognitive}

    def _calculate_cognitive_complexity(self, node: ast.AST) -> int:
        """Calculate cognitive complexity (simplified algorithm)"""
        complexity = 0
        nesting_level = 0

        for child in ast.walk(node):
            # Control structures increase complexity
            if isinstance(child, (ast.If, ast.While, ast.For)):
                complexity += 1 + nesting_level
            elif isinstance(child, ast.Try) or isinstance(child, ast.ExceptHandler):
                complexity += 1
            # Nesting adds extra complexity
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if child != node:  # Don't count self
                    nesting_level += 1

        return complexity

    def _detect_duplicate_code(self) -> dict[str, Any]:
        """Detect duplicate code (based on line hash)"""
        print("ð Detecting duplicate code...")

        line_hashes = defaultdict(list)
        python_files = list(self.project_root.rglob("*.py"))
        total_lines = 0
        duplicate_lines = 0

        for file_path in python_files:
            try:
                with open(file_path, encoding="utf-8") as f:
                    content = f.read()
                    lines = content.split("\n")

                total_lines += len(lines)

                for line_no, line in enumerate(lines, 1):
                    # Ignore empty lines and comments
                    clean_line = line.strip()
                    if not clean_line or clean_line.startswith("#"):
                        continue

                    # Calculate hash
                    line_hash = hashlib.md5(clean_line.encode()).hexdigest()
                    line_hashes[line_hash].append(
                        {
                            "file": str(file_path.relative_to(self.project_root)),
                            "line_no": line_no,
                            "content": clean_line[:100],  # Limit length
                        },
                    )

            except Exception:
                continue

        # Find duplicate lines
        duplicates = {
            hash_val: locations for hash_val, locations in line_hashes.items() if len(locations) > 1
        }

        # Calculate duplicate lines
        for locations in duplicates.values():
            duplicate_lines += len(locations)

        return {
            "available": True,
            "total_lines": total_lines,
            "duplicate_lines": duplicate_lines,
            "total_duplicates": len(duplicates),
            "duplicate_ratio": duplicate_lines / max(total_lines, 1),
            "duplicates": dict(list(duplicates.items())[:20]),  # Keep only first 20
        }

    def _detect_large_functions(self) -> dict[str, Any]:
        """Detect large functions"""
        print("ð Detecting large functions...")

        large_functions = []
        python_files = list(self.project_root.rglob("*.py"))

        for file_path in python_files:
            try:
                with open(file_path, encoding="utf-8") as f:
                    content = f.read()

                tree = ast.parse(content)

                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        # Calculate function lines
                        start_line = getattr(node, "lineno", 0)
                        # Use a safer approach to get end line
                        end_line = start_line
                        for n in ast.walk(node):
                            if hasattr(n, "lineno") and getattr(n, "lineno", 0) > end_line:
                                end_line = getattr(n, "lineno", 0)
                        function_lines = end_line - start_line + 1

                        if function_lines > 50:  # Large function threshold
                            large_functions.append(
                                {
                                    "file": str(file_path.relative_to(self.project_root)),
                                    "function": node.name,
                                    "line": start_line,
                                    "lines": function_lines,
                                },
                            )

            except Exception:
                continue

        return {
            "available": True,
            "large_functions": large_functions,
            "total_large_functions": len(large_functions),
        }

    def _generate_summary(self, report: dict[str, Any]) -> dict[str, Any]:
        """Generate summary information"""
        summary = {
            "total_files_analyzed": len(list(self.project_root.rglob("*.py"))),
            "analysis_timestamp": report["timestamp"],
        }

        # Cyclomatic complexity summary
        if report["cyclomatic_complexity"]["available"]:
            cc_data = report["cyclomatic_complexity"]
            summary["high_complexity_functions"] = len(cc_data.get("high_complexity", []))

        # Cognitive complexity summary
        if report["cognitive_complexity"]["available"]:
            cog_data = report["cognitive_complexity"]
            summary["high_cognitive_functions"] = len(cog_data.get("high_cognitive", []))

        # Duplicate code summary
        if report["duplicate_code"]["available"]:
            dup_data = report["duplicate_code"]
            summary["duplicate_ratio"] = round(dup_data["duplicate_ratio"] * 100, 2)
            summary["total_duplicates"] = dup_data["total_duplicates"]

        # Large functions summary
        if report["large_functions"]["available"]:
            lf_data = report["large_functions"]
            summary["large_functions"] = lf_data["total_large_functions"]

        return summary


def main():
    """Main function"""
    if len(sys.argv) > 1:
        project_root = sys.argv[1]
    else:
        project_root = "."

    analyzer = ComplexityAnalyzer(project_root)
    report = analyzer.analyze_project()

    # Print summary
    summary = report["summary"]
    print("\n" + "=" * 50)
    print("ð Analysis Summary")
    print("=" * 50)
    print(f"Files analyzed: {summary.get('total_files_analyzed', 0)}")
    print(f"High cyclomatic complexity functions: {summary.get('high_complexity_functions', 0)}")
    print(f"High cognitive complexity functions: {summary.get('high_cognitive_functions', 0)}")
    print(f"Duplicate code ratio: {summary.get('duplicate_ratio', 0)}%")
    print(f"Large functions: {summary.get('large_functions', 0)}")
    print("=" * 50)


if __name__ == "__main__":
    main()
