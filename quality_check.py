#!/usr/bin/env python
"""
个性化代码质量检查工具
技术军师 + 严格审稿人 + 高质量开发者 模式

此脚本实现严格的代码质量检查，包括：
1. 架构合理性检查
2. 性能潜在问题识别
3. 安全风险扫描
4. 代码可维护性评估
5. 量化交易特定检查
"""

import argparse
import ast
import json
import re
import sys

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class QualityIssue:
    """代码质量问题"""
    file_path: str
    line_number: int
    issue_type: str
    severity: str  # "critical", "major", "minor", "info"
    message: str
    suggestion: Optional[str] = None


class PersonalQualityChecker:
    """个性化代码质量检查器"""

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.issues: List[QualityIssue] = []
        self.stats = defaultdict(int)

        # 加载配置
        self._load_banned_patterns()
        self._load_architectural_rules()

    def _load_banned_patterns(self):
        """加载禁用模式"""
        self.banned_patterns = {
            # 危险模式
            r'\beval\s*\(': "使用 eval() 存在安全风险，考虑使用 ast.literal_eval() 或其他安全替代方案",
            r'\bexec\s*\(': "使用 exec() 存在安全风险，重新设计代码逻辑",
            r'except\s*:': "裸露的 except 会掩盖错误，请指定具体异常类型",
            r'print\s*\((?!.*#.*debug)': "生产代码中应使用 logger 而非 print，除非明确标记为调试",

            # 性能问题
            r'\.append\s*\([^)]*\)\s*$': "在循环中使用 append 可能效率低下，考虑列表推导式或预分配",
            r'pandas\.DataFrame\(\{\s*[^}]*\}\)': "频繁创建 DataFrame 效率低下，考虑批量操作",

            # 代码异味
            r'TODO|FIXME|HACK': "代码中存在待办事项，应当在发布前解决",
            r'def\s+\w*test\w*.*\):\s*pass': "空测试函数应当实现或删除",
        }

    def _load_architectural_rules(self):
        """加载架构规则"""
        self.architectural_rules = {
            "max_function_length": 50,
            "max_class_length": 300,
            "max_file_length": 800,
            "max_complexity": 8,
            "min_docstring_coverage": 80,
        }

    def check_file(self, file_path: Path) -> List[QualityIssue]:
        """检查单个文件"""
        if not file_path.suffix == '.py':
            return []

        issues = []
        content = file_path.read_text(encoding='utf-8', errors='ignore')

        # 基础模式检查
        issues.extend(self._check_patterns(file_path, content))

        # AST 分析
        try:
            tree = ast.parse(content)
            issues.extend(self._check_ast(file_path, tree, content))
        except SyntaxError as e:
            issues.append(QualityIssue(
                file_path=str(file_path),
                line_number=e.lineno or 1,
                issue_type="syntax_error",
                severity="critical",
                message=f"语法错误: {e.msg}",
                suggestion="修复语法错误"
            ))

        return issues

    def _check_patterns(self, file_path: Path, content: str) -> List[QualityIssue]:
        """检查代码模式"""
        issues = []
        lines = content.split('\n')

        for line_num, line in enumerate(lines, 1):
            for pattern, message in self.banned_patterns.items():
                if re.search(pattern, line):
                    issues.append(QualityIssue(
                        file_path=str(file_path),
                        line_number=line_num,
                        issue_type="pattern_violation",
                        severity="major",
                        message=f"代码模式问题: {message}",
                        suggestion="参考建议修改代码"
                    ))

        return issues

    def _check_ast(self, file_path: Path, tree: ast.AST, content: str) -> List[QualityIssue]:
        """AST 深度分析"""
        issues = []

        # 检查函数和类的长度
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                issues.extend(self._check_function(file_path, node, content))
            elif isinstance(node, ast.ClassDef):
                issues.extend(self._check_class(file_path, node, content))

        # 检查复杂度
        issues.extend(self._check_complexity(file_path, tree))

        # 检查文档字符串
        issues.extend(self._check_docstrings(file_path, tree))

        # 量化交易特定检查
        if self._is_trading_file(file_path):
            issues.extend(self._check_trading_patterns(file_path, tree, content))

        return issues

    def _check_function(self, file_path: Path, node: ast.FunctionDef, content: str) -> List[QualityIssue]:
        """检查函数质量"""
        issues = []

        # 函数长度检查
        func_lines = node.end_lineno - node.lineno + 1
        if func_lines > self.architectural_rules["max_function_length"]:
            issues.append(QualityIssue(
                file_path=str(file_path),
                line_number=node.lineno,
                issue_type="function_too_long",
                severity="major",
                message=f"函数 '{node.name}' 过长 ({func_lines} 行)，建议拆分",
                suggestion="将函数拆分为更小的、职责单一的函数"
            ))

        # 参数数量检查
        num_args = len(node.args.args)
        if num_args > 5:
            issues.append(QualityIssue(
                file_path=str(file_path),
                line_number=node.lineno,
                issue_type="too_many_parameters",
                severity="minor",
                message=f"函数 '{node.name}' 参数过多 ({num_args} 个)",
                suggestion="考虑使用数据类或配置对象来减少参数数量"
            ))

        return issues

    def _check_class(self, file_path: Path, node: ast.ClassDef, content: str) -> List[QualityIssue]:
        """检查类质量"""
        issues = []

        # 类长度检查
        class_lines = node.end_lineno - node.lineno + 1
        if class_lines > self.architectural_rules["max_class_length"]:
            issues.append(QualityIssue(
                file_path=str(file_path),
                line_number=node.lineno,
                issue_type="class_too_long",
                severity="major",
                message=f"类 '{node.name}' 过长 ({class_lines} 行)，可能违反单一职责原则",
                suggestion="考虑将类拆分为多个更小的类，每个类负责单一职责"
            ))

        # 方法数量检查
        methods = [n for n in node.body if isinstance(n, ast.FunctionDef)]
        if len(methods) > 15:
            issues.append(QualityIssue(
                file_path=str(file_path),
                line_number=node.lineno,
                issue_type="too_many_methods",
                severity="minor",
                message=f"类 '{node.name}' 方法过多 ({len(methods)} 个)",
                suggestion="考虑使用组合模式或将部分功能提取到辅助类中"
            ))

        return issues

    def _check_complexity(self, file_path: Path, tree: ast.AST) -> List[QualityIssue]:
        """检查代码复杂度"""
        issues = []

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                complexity = self._calculate_complexity(node)
                if complexity > self.architectural_rules["max_complexity"]:
                    issues.append(QualityIssue(
                        file_path=str(file_path),
                        line_number=node.lineno,
                        issue_type="high_complexity",
                        severity="major",
                        message=f"函数 '{node.name}' 复杂度过高 (McCabe: {complexity})",
                        suggestion="简化条件逻辑，提取子函数，使用多态替代条件判断"
                    ))

        return issues

    def _calculate_complexity(self, node: ast.FunctionDef) -> int:
        """计算 McCabe 复杂度"""
        complexity = 1  # 基础复杂度

        for child in ast.walk(node):
            if isinstance(child, (ast.If, ast.While, ast.For, ast.ExceptHandler)):
                complexity += 1
            elif isinstance(child, ast.BoolOp):
                complexity += len(child.values) - 1

        return complexity

    def _check_docstrings(self, file_path: Path, tree: ast.AST) -> List[QualityIssue]:
        """检查文档字符串覆盖率"""
        issues = []

        functions_without_docs = []
        classes_without_docs = []

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                if not self._has_docstring(node):
                    functions_without_docs.append(node.name)
            elif isinstance(node, ast.ClassDef):
                if not self._has_docstring(node):
                    classes_without_docs.append(node.name)

        if functions_without_docs:
            issues.append(QualityIssue(
                file_path=str(file_path),
                line_number=1,
                issue_type="missing_docstrings",
                severity="minor",
                message=f"以下函数缺少文档字符串: {', '.join(functions_without_docs)}",
                suggestion="为所有公共函数添加详细的文档字符串"
            ))

        if classes_without_docs:
            issues.append(QualityIssue(
                file_path=str(file_path),
                line_number=1,
                issue_type="missing_docstrings",
                severity="minor",
                message=f"以下类缺少文档字符串: {', '.join(classes_without_docs)}",
                suggestion="为所有公共类添加详细的文档字符串"
            ))

        return issues

    def _has_docstring(self, node) -> bool:
        """检查节点是否有文档字符串"""
        return (node.body and
                isinstance(node.body[0], ast.Expr) and
                isinstance(node.body[0].value, ast.Str))

    def _is_trading_file(self, file_path: Path) -> bool:
        """判断是否为交易相关文件"""
        trading_keywords = ['trader', 'strategy', 'backtest', 'risk', 'portfolio']
        return any(keyword in str(file_path).lower() for keyword in trading_keywords)

    def _check_trading_patterns(self, file_path: Path, tree: ast.AST, content: str) -> List[QualityIssue]:
        """检查量化交易特定模式"""
        issues = []

        # 检查是否有风险管理
        has_risk_check = 'risk' in content.lower() or 'position' in content.lower()
        if not has_risk_check:
            issues.append(QualityIssue(
                file_path=str(file_path),
                line_number=1,
                issue_type="missing_risk_management",
                severity="critical",
                message="交易策略文件缺少风险管理机制",
                suggestion="添加仓位限制、止损、风险度量等风险管理功能"
            ))

        # 检查数据验证
        has_data_validation = any(re.search(r'(isna|isnull|dropna|fillna)', content))
        if not has_data_validation:
            issues.append(QualityIssue(
                file_path=str(file_path),
                line_number=1,
                issue_type="missing_data_validation",
                severity="major",
                message="缺少数据质量验证",
                suggestion="添加数据完整性检查、异常值处理等数据验证逻辑"
            ))

        return issues

    def run_checks(self, target_path: Optional[Path] = None) -> Dict:
        """运行所有检查"""
        if target_path is None:
            target_path = self.project_root

        if target_path.is_file():
            files_to_check = [target_path]
        else:
            files_to_check = list(target_path.rglob('*.py'))
            # 排除虚拟环境和缓存目录
            files_to_check = [f for f in files_to_check
                            if not any(part.startswith('.') or part in ['venv', '__pycache__', 'node_modules']
                                     for part in f.parts)]

        print(f"🔍 开始检查 {len(files_to_check)} 个 Python 文件...")

        for file_path in files_to_check:
            file_issues = self.check_file(file_path)
            self.issues.extend(file_issues)

            # 更新统计
            for issue in file_issues:
                self.stats[issue.severity] += 1
                self.stats[issue.issue_type] += 1

        return self.generate_report()

    def generate_report(self) -> Dict:
        """生成检查报告"""
        # 按严重程度排序
        severity_order = {"critical": 0, "major": 1, "minor": 2, "info": 3}
        self.issues.sort(key=lambda x: (severity_order.get(x.severity, 4), x.file_path, x.line_number))

        report = {
            "summary": {
                "total_issues": len(self.issues),
                "critical": self.stats["critical"],
                "major": self.stats["major"],
                "minor": self.stats["minor"],
                "info": self.stats["info"],
            },
            "issues": [
                {
                    "file": issue.file_path,
                    "line": issue.line_number,
                    "type": issue.issue_type,
                    "severity": issue.severity,
                    "message": issue.message,
                    "suggestion": issue.suggestion,
                }
                for issue in self.issues
            ],
            "recommendations": self._generate_recommendations(),
        }

        return report

    def _generate_recommendations(self) -> List[str]:
        """生成改进建议"""
        recommendations = []

        if self.stats["critical"] > 0:
            recommendations.append("🚨 发现关键问题，需要立即修复")

        if self.stats["function_too_long"] > 3:
            recommendations.append("📏 多个函数过长，考虑重构以提高可维护性")

        if self.stats["high_complexity"] > 2:
            recommendations.append("🧠 代码复杂度较高，建议简化逻辑")

        if self.stats["missing_docstrings"] > 0:
            recommendations.append("📝 补充文档字符串以提高代码可读性")

        if self.stats["missing_risk_management"] > 0:
            recommendations.append("⚠️ 交易策略缺少风险管理，这是关键的安全问题")

        return recommendations

    def print_report(self, report: Dict):
        """打印检查报告"""
        print("\n" + "="*80)
        print("🎯 个性化代码质量检查报告")
        print("="*80)

        # 摘要
        summary = report["summary"]
        print("\n📊 问题摘要:")
        print(f"   总计: {summary['total_issues']} 个问题")
        print(f"   🚨 关键: {summary['critical']}")
        print(f"   ⚠️  重要: {summary['major']}")
        print(f"   ℹ️  一般: {summary['minor']}")
        print(f"   💡 信息: {summary['info']}")

        # 建议
        if report["recommendations"]:
            print("\n💡 改进建议:")
            for rec in report["recommendations"]:
                print(f"   {rec}")

        # 详细问题列表
        if report["issues"]:
            print("\n📋 详细问题列表:")
            current_file = None

            for issue in report["issues"]:
                if issue["file"] != current_file:
                    current_file = issue["file"]
                    relative_path = Path(issue["file"]).relative_to(self.project_root)
                    print(f"\n📁 {relative_path}")

                severity_emoji = {
                    "critical": "🚨",
                    "major": "⚠️",
                    "minor": "ℹ️",
                    "info": "💡"
                }

                emoji = severity_emoji.get(issue["severity"], "❓")
                print(f"   {emoji} 行 {issue['line']:3d}: {issue['message']}")

                if issue["suggestion"]:
                    print(f"      💡 建议: {issue['suggestion']}")

        print("\n" + "="*80)

        # 评分
        score = self._calculate_score(summary)
        print(f"🏆 代码质量评分: {score}/100")

        if score >= 90:
            print("🌟 优秀！代码质量很高")
        elif score >= 75:
            print("👍 良好，有一些改进空间")
        elif score >= 60:
            print("⚠️ 一般，需要重点改进")
        else:
            print("🚨 需要大幅改进代码质量")

    def _calculate_score(self, summary: Dict) -> int:
        """计算代码质量评分"""
        total_issues = summary["total_issues"]
        if total_issues == 0:
            return 100

        # 权重计算
        penalty = (
            summary["critical"] * 20 +
            summary["major"] * 10 +
            summary["minor"] * 5 +
            summary["info"] * 1
        )

        score = max(0, 100 - penalty)
        return score


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="个性化代码质量检查工具")
    parser.add_argument("path", nargs="?", default=".", help="要检查的路径")
    parser.add_argument("--output", "-o", help="输出报告到文件")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="输出格式")
    parser.add_argument("--severity", choices=["critical", "major", "minor", "info"],
                       help="只显示指定严重程度及以上的问题")

    args = parser.parse_args()

    project_root = Path.cwd()
    target_path = Path(args.path).resolve()

    if not target_path.exists():
        print(f"❌ 路径不存在: {target_path}")
        sys.exit(1)

    checker = PersonalQualityChecker(project_root)

    try:
        report = checker.run_checks(target_path)

        # 过滤严重程度
        if args.severity:
            severity_levels = {"critical": 0, "major": 1, "minor": 2, "info": 3}
            min_level = severity_levels[args.severity]

            filtered_issues = [
                issue for issue in report["issues"]
                if severity_levels.get(issue["severity"], 4) <= min_level
            ]
            report["issues"] = filtered_issues

            # 重新计算摘要
            summary = {"total_issues": len(filtered_issues)}
            for severity in ["critical", "major", "minor", "info"]:
                summary[severity] = len([i for i in filtered_issues if i["severity"] == severity])
            report["summary"] = summary

        if args.format == "json":
            output = json.dumps(report, indent=2, ensure_ascii=False)
            if args.output:
                Path(args.output).write_text(output, encoding='utf-8')
                print(f"✅ 报告已保存到: {args.output}")
            else:
                print(output)
        else:
            checker.print_report(report)
            if args.output:
                # 保存文本格式报告
                import contextlib
                import io

                f = io.StringIO()
                with contextlib.redirect_stdout(f):
                    checker.print_report(report)

                Path(args.output).write_text(f.getvalue(), encoding='utf-8')
                print(f"\n✅ 报告已保存到: {args.output}")

        # 返回错误码
        if report["summary"]["critical"] > 0:
            sys.exit(3)
        elif report["summary"]["major"] > 0:
            sys.exit(2)
        elif report["summary"]["minor"] > 0:
            sys.exit(1)
        else:
            sys.exit(0)

    except Exception as e:
        print(f"❌ 检查过程中出现错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
