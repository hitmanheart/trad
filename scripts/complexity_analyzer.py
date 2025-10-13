"""代码复杂度分析器
分析代码复杂度和重复代码，包括：
1. 圈复杂度分析
2. 认知复杂度分析
3. 重复代码检测
4. 大函数类检测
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
    """代码复杂度分析器"""

    def __init__(self, project_root: str = "."):
        self.project_root = Path(project_root)
        self.report_dir = self.project_root / "reports" / "complexity"
        self.report_dir.mkdir(parents=True, exist_ok=True)

    def analyze_project(self) -> dict[str, Any]:
        """分析整个项目的复杂度"""
        print("🚀 开始复杂度分析...")

        report = {
            "timestamp": datetime.now().isoformat(),
            "project_root": str(self.project_root),
            "cyclomatic_complexity": self._analyze_cyclomatic_complexity(),
            "cognitive_complexity": self._analyze_cognitive_complexity(),
            "duplicate_code": self._detect_duplicate_code(),
            "large_functions": self._detect_large_functions(),
            "summary": {},
        }

        # 生成摘要
        report["summary"] = self._generate_summary(report)

        # 保存报告
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_file = self.report_dir / f"complexity_report_{timestamp}.json"
        with open(report_file, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)

        print(f"✅ 复杂度报告已生成: {report_file}")
        return report

    def _analyze_cyclomatic_complexity(self) -> dict[str, Any]:
        """分析圈复杂度"""
        print("📊 分析圈复杂度...")

        try:
            # 尝试使用radon
            result = subprocess.run(
                ["python", "-m", "radon", "cc", ".", "--json", "--total-average"],
                check=False, capture_output=True,
                text=True,
                cwd=self.project_root,
            )  # 折叠 58 行
            if result.returncode == 0:
                data = json.loads(result.stdout)
                return {
                    "available": True,
                    "tool": "radon",
                    "data": data,
                    "high_complexity": self._find_high_complexity_functions(data),
                }
            # 退回到手动分析
            return self._manual_complexity_analysis()
        except Exception as e:
            return {"available": False, "error": str(e)}

    def _manual_complexity_analysis(self) -> dict[str, Any]:
        """手动分析圈复杂度"""
        print("🔧 使用手动方式分析圈复杂度...")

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
                            "lineno": node.lineno,
                            "complexity": complexity,
                            "type": "function",
                        }
                        file_complexity.append(func_info)

                        if complexity > 10:  # 高复杂度阈值
                            high_complexity.append(
                                {
                                    "file": str(file_path.relative_to(self.project_root)),
                                    "function": node.name,
                                    "line": node.lineno,
                                    "complexity": complexity,
                                },
                            )

                if file_complexity:
                    complexity_data[str(file_path.relative_to(self.project_root))] = file_complexity

            except Exception as e:
                print(f"分析文件 {file_path} 出错: {e}")
                continue

        return {
            "available": True,
            "tool": "manual",
            "data": complexity_data,
            "high_complexity": high_complexity,
        }

    def _calculate_cyclomatic_complexity(self, node: ast.AST) -> int:
        """计算节点的圈复杂度"""
        complexity = 1  # 基础复杂度

        for child in ast.walk(node):
            if isinstance(child, (ast.If, ast.While, ast.For, ast.AsyncFor)) or isinstance(child, ast.ExceptHandler) or isinstance(child, (ast.With, ast.AsyncWith)):
                complexity += 1
            elif isinstance(child, ast.BoolOp):
                complexity += len(child.values) - 1

        return complexity

    def _find_high_complexity_functions(self, radon_data: dict) -> list[dict[str, Any]]:
        """从radon数据中找出高复杂度函数"""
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
        """分析认知复杂度（简化版）"""
        print("🧠 分析认知复杂度...")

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
                            "lineno": node.lineno,
                            "cognitive_complexity": cognitive_score,
                        }
                        file_cognitive.append(func_info)

                        if cognitive_score > 15:  # 高认知复杂度阈值
                            high_cognitive.append(
                                {
                                    "file": str(file_path.relative_to(self.project_root)),
                                    "function": node.name,
                                    "line": node.lineno,
                                    "cognitive_complexity": cognitive_score,
                                },
                            )

                if file_cognitive:
                    cognitive_data[str(file_path.relative_to(self.project_root))] = file_cognitive

            except Exception:
                continue

        return {"available": True, "data": cognitive_data, "high_cognitive": high_cognitive}

    def _calculate_cognitive_complexity(self, node: ast.AST) -> int:
        """计算认知复杂度（简化算法）"""
        complexity = 0
        nesting_level = 0

        for child in ast.walk(node):
            # 控制结构增加复杂度
            if isinstance(child, (ast.If, ast.While, ast.For)):
                complexity += 1 + nesting_level
            elif isinstance(child, ast.Try) or isinstance(child, ast.ExceptHandler):
                complexity += 1
            # 嵌套增加额外复杂度
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if child != node:  # 不计算自身
                    nesting_level += 1

        return complexity

    def _detect_duplicate_code(self) -> dict[str, Any]:
        """检测重复代码（基于行哈希）"""
        print("🔍 检测重复代码...")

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
                    # 忽略空行和注释
                    clean_line = line.strip()
                    if not clean_line or clean_line.startswith("#"):
                        continue

                    # 计算哈希
                    line_hash = hashlib.md5(clean_line.encode()).hexdigest()
                    line_hashes[line_hash].append(
                        {
                            "file": str(file_path.relative_to(self.project_root)),
                            "line_no": line_no,
                            "content": clean_line[:100],  # 限制长度
                        },
                    )

            except Exception:
                continue

        # 找出重复的行
        duplicates = {
            hash_val: locations for hash_val, locations in line_hashes.items() if len(locations) > 1
        }

        # 计算重复行数
        for locations in duplicates.values():
            duplicate_lines += len(locations)

        return {
            "available": True,
            "total_lines": total_lines,
            "duplicate_lines": duplicate_lines,
            "total_duplicates": len(duplicates),
            "duplicate_ratio": duplicate_lines / max(total_lines, 1),
            "duplicates": dict(list(duplicates.items())[:20]),  # 只保留前20个
        }

    def _detect_large_functions(self) -> dict[str, Any]:
        """检测大函数"""
        print("📏 检测大函数...")

        large_functions = []
        python_files = list(self.project_root.rglob("*.py"))

        for file_path in python_files:
            try:
                with open(file_path, encoding="utf-8") as f:
                    content = f.read()

                tree = ast.parse(content)

                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        # 计算函数行数
                        start_line = node.lineno
                        end_line = max(
                            (n.lineno for n in ast.walk(node) if hasattr(n, "lineno")),
                            default=start_line,
                        )
                        function_lines = end_line - start_line + 1

                        if function_lines > 50:  # 大函数阈值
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
        """生成摘要信息"""
        summary = {
            "total_files_analyzed": len(list(self.project_root.rglob("*.py"))),
            "analysis_timestamp": report["timestamp"],
        }

        # 圈复杂度摘要
        if report["cyclomatic_complexity"]["available"]:
            cc_data = report["cyclomatic_complexity"]
            summary["high_complexity_functions"] = len(cc_data.get("high_complexity", []))

        # 认知复杂度摘要
        if report["cognitive_complexity"]["available"]:
            cog_data = report["cognitive_complexity"]
            summary["high_cognitive_functions"] = len(cog_data.get("high_cognitive", []))

        # 重复代码摘要
        if report["duplicate_code"]["available"]:
            dup_data = report["duplicate_code"]
            summary["duplicate_ratio"] = round(dup_data["duplicate_ratio"] * 100, 2)
            summary["total_duplicates"] = dup_data["total_duplicates"]

        # 大函数摘要
        if report["large_functions"]["available"]:
            lf_data = report["large_functions"]
            summary["large_functions"] = lf_data["total_large_functions"]

        return summary


def main():
    """主函数"""
    if len(sys.argv) > 1:
        project_root = sys.argv[1]
    else:
        project_root = "."

    analyzer = ComplexityAnalyzer(project_root)
    report = analyzer.analyze_project()

    # 打印摘要
    summary = report["summary"]
    print("\n" + "="*50)
    print("📋 分析摘要")
    print("="*50)
    print(f"分析文件数: {summary.get('total_files_analyzed', 0)}")
    print(f"高圈复杂度函数: {summary.get('high_complexity_functions', 0)}")
    print(f"高认知复杂度函数: {summary.get('high_cognitive_functions', 0)}")
    print(f"重复代码比例: {summary.get('duplicate_ratio', 0)}%")
    print(f"大函数数量: {summary.get('large_functions', 0)}")
    print("="*50)


if __name__ == "__main__":
    main()
