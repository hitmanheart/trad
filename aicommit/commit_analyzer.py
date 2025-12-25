#!/usr/bin/env python3
"""提交分析器
分析Git变更，生成详细的变更报告和统计信息
"""

import logging
import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class FileAnalysis:
    """文件分析结果"""

    path: str
    status: str  # A, M, D, R
    file_type: str
    module: str
    additions: int = 0
    deletions: int = 0
    is_binary: bool = False
    complexity_change: int = 0  # 复杂度变化估算


@dataclass
class CommitAnalysis:
    """提交分析结果"""

    total_files: int = 0
    files_by_type: dict[str, int] = field(default_factory=dict)
    files_by_status: dict[str, int] = field(default_factory=dict)
    modules_affected: set[str] = field(default_factory=set)
    total_additions: int = 0
    total_deletions: int = 0
    complexity_impact: str = "low"  # low, medium, high
    risk_level: str = "low"  # low, medium, high
    suggested_type: str = "chore"
    suggested_scope: str | None = None
    breaking_changes: list[str] = field(default_factory=list)


class CommitAnalyzer:
    """提交分析器"""

    def __init__(self):
        """初始化分析器"""
        self.logger = logging.getLogger(__name__)

        # 文件类型映射
        self.file_type_map = {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".json": "config",
            ".yml": "config",
            ".yaml": "config",
            ".toml": "config",
            ".ini": "config",
            ".md": "docs",
            ".txt": "docs",
            ".sql": "database",
            ".sh": "script",
            ".ps1": "script",
            ".bat": "script",
            ".html": "web",
            ".css": "web",
            ".dockerfile": "infra",
        }

        # 高风险文件模式
        self.high_risk_patterns = [
            r".*config.*",
            r".*database.*",
            r".*migration.*",
            r".*security.*",
            r".*auth.*",
            r".*core.*",
            r".*kernel.*",
            r".*base.*",
        ]

        # 破坏性变更模式
        self.breaking_change_patterns = [
            r"remove.*function",
            r"delete.*method",
            r"rename.*class",
            r"change.*interface",
            r"modify.*api",
        ]

    def analyze_staged_changes(self) -> CommitAnalysis:
        """分析暂存区变更"""
        try:
            # 获取文件变更信息
            file_analyses = self._analyze_files()

            # 生成整体分析
            analysis = self._generate_commit_analysis(file_analyses)

            return analysis

        except Exception as e:
            self.logger.error(f"分析暂存区变更失败: {e}")
            return CommitAnalysis()

    def _analyze_files(self) -> list[FileAnalysis]:
        """分析文件变更"""
        analyses = []

        try:
            # 获取文件状态
            result = subprocess.run(
                ["git", "diff", "--cached", "--name-status"],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )

            if result.returncode != 0:
                return analyses

            for line in result.stdout.strip().split("\n"):
                if not line:
                    continue

                parts = line.split("\t")
                if len(parts) >= 2:
                    status = parts[0]
                    path = parts[1]

                    analysis = self._analyze_single_file(path, status)
                    if analysis:
                        analyses.append(analysis)

            return analyses

        except Exception as e:
            self.logger.error(f"分析文件变更失败: {e}")
            return analyses

    def _analyze_single_file(self, path: str, status: str) -> FileAnalysis | None:
        """分析单个文件"""
        try:
            file_path = Path(path)

            # 确定文件类型
            file_type = self._get_file_type(file_path)

            # 确定模块
            module = self._get_module(file_path)

            # 获取变更统计
            additions, deletions, is_binary = self._get_change_stats(path)

            # 估算复杂度变化
            complexity_change = self._estimate_complexity_change(path, additions, deletions)

            return FileAnalysis(
                path=path,
                status=status,
                file_type=file_type,
                module=module,
                additions=additions,
                deletions=deletions,
                is_binary=is_binary,
                complexity_change=complexity_change,
            )

        except Exception as e:
            self.logger.error(f"分析文件失败 {path}: {e}")
            return None

    def _get_file_type(self, file_path: Path) -> str:
        """获取文件类型"""
        suffix = file_path.suffix.lower()
        return self.file_type_map.get(suffix, "other")

    def _get_module(self, file_path: Path) -> str:
        """获取模块名"""
        parts = file_path.parts

        # 跳过常见的顶级目录
        skip_dirs = {"tests", "test", "docs", "config", "scripts"}

        for part in parts:
            if part not in skip_dirs and not part.startswith("."):
                return part

        return "root"

    def _get_change_stats(self, path: str) -> tuple[int, int, bool]:
        """获取变更统计"""
        try:
            result = subprocess.run(
                ["git", "diff", "--cached", "--numstat", path],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )

            if result.returncode == 0 and result.stdout.strip():
                parts = result.stdout.strip().split("\t")
                if len(parts) >= 2:
                    additions = int(parts[0]) if parts[0] != "-" else 0
                    deletions = int(parts[1]) if parts[1] != "-" else 0
                    is_binary = parts[0] == "-" and parts[1] == "-"
                    return additions, deletions, is_binary

            return 0, 0, False

        except Exception:
            return 0, 0, False

    def _estimate_complexity_change(self, path: str, additions: int, deletions: int) -> int:
        """估算复杂度变化"""
        # 简单的复杂度估算
        net_change = additions - deletions

        # 根据文件类型调整权重
        if path.endswith(".py"):
            # Python文件，每行代码权重更高
            return net_change
        if path.endswith((".json", ".yml", ".yaml")):
            # 配置文件，权重较低
            return net_change // 2
        return net_change

    def _generate_commit_analysis(self, file_analyses: list[FileAnalysis]) -> CommitAnalysis:
        """生成整体提交分析"""
        analysis = CommitAnalysis()

        if not file_analyses:
            return analysis

        # 基础统计
        analysis.total_files = len(file_analyses)

        # 按类型和状态统计
        for file_analysis in file_analyses:
            # 文件类型统计
            file_type = file_analysis.file_type
            analysis.files_by_type[file_type] = analysis.files_by_type.get(file_type, 0) + 1

            # 状态统计
            status = file_analysis.status
            analysis.files_by_status[status] = analysis.files_by_status.get(status, 0) + 1

            # 模块统计
            analysis.modules_affected.add(file_analysis.module)

            # 变更统计
            analysis.total_additions += file_analysis.additions
            analysis.total_deletions += file_analysis.deletions

        # 复杂度影响评估
        analysis.complexity_impact = self._assess_complexity_impact(file_analyses)

        # 风险等级评估
        analysis.risk_level = self._assess_risk_level(file_analyses)

        # 建议的提交类型
        analysis.suggested_type = self._suggest_commit_type(file_analyses)

        # 建议的范围
        analysis.suggested_scope = self._suggest_scope(analysis.modules_affected)

        # 检测破坏性变更
        analysis.breaking_changes = self._detect_breaking_changes(file_analyses)

        return analysis

    def _assess_complexity_impact(self, file_analyses: list[FileAnalysis]) -> str:
        """评估复杂度影响"""
        total_complexity_change = sum(f.complexity_change for f in file_analyses)

        if abs(total_complexity_change) > 100:
            return "high"
        if abs(total_complexity_change) > 50:
            return "medium"
        return "low"

    def _assess_risk_level(self, file_analyses: list[FileAnalysis]) -> str:
        """评估风险等级"""
        risk_score = 0

        for file_analysis in file_analyses:
            # 高风险文件
            if any(
                re.match(pattern, file_analysis.path, re.IGNORECASE)
                for pattern in self.high_risk_patterns
            ):
                risk_score += 3

            # 核心模块
            if file_analysis.module in ["core", "kernel", "base"]:
                risk_score += 2

            # 大量变更
            if file_analysis.additions + file_analysis.deletions > 100:
                risk_score += 2

            # 删除文件
            if file_analysis.status == "D":
                risk_score += 1

        if risk_score > 10:
            return "high"
        if risk_score > 5:
            return "medium"
        return "low"

    def _suggest_commit_type(self, file_analyses: list[FileAnalysis]) -> str:
        """建议提交类型"""
        type_scores = defaultdict(int)

        for file_analysis in file_analyses:
            path_lower = file_analysis.path.lower()

            # 根据文件路径和状态评分
            if "test" in path_lower:
                type_scores["test"] += 2
            elif file_analysis.file_type == "docs":
                type_scores["docs"] += 2
            elif file_analysis.file_type == "config":
                type_scores["chore"] += 1
            elif "fix" in path_lower or "bug" in path_lower:
                type_scores["fix"] += 3
            elif file_analysis.status == "A":  # 新增文件
                type_scores["feat"] += 2
            elif "refactor" in path_lower:
                type_scores["refactor"] += 2
            else:
                type_scores["refactor"] += 1

        # 返回得分最高的类型
        if type_scores:
            return max(type_scores.items(), key=lambda x: x[1])[0]
        return "chore"

    def _suggest_scope(self, modules: set[str]) -> str | None:
        """建议范围"""
        if len(modules) == 1:
            module = modules.pop()
            return module if module != "root" else None
        return None

    def _detect_breaking_changes(self, file_analyses: list[FileAnalysis]) -> list[str]:
        """检测破坏性变更"""
        breaking_changes = []

        for file_analysis in file_analyses:
            # 检查删除的重要文件
            if file_analysis.status == "D":
                if any(
                    pattern in file_analysis.path.lower()
                    for pattern in ["api", "interface", "contract"]
                ):
                    breaking_changes.append(f"删除重要文件: {file_analysis.path}")

            # 检查大量删除
            if file_analysis.deletions > 50:
                msg = f"大量代码删除: {file_analysis.path} (-{file_analysis.deletions})"
                breaking_changes.append(msg)

        return breaking_changes

    def generate_summary_report(self, analysis: CommitAnalysis) -> str:
        """生成摘要报告"""
        lines = []

        lines.append("=== 提交变更分析报告 ===")
        lines.append(f"总文件数: {analysis.total_files}")
        lines.append(f"新增行数: +{analysis.total_additions}")
        lines.append(f"删除行数: -{analysis.total_deletions}")
        lines.append(f"影响模块: {', '.join(analysis.modules_affected)}")

        lines.append("\n文件类型分布:")
        for file_type, count in analysis.files_by_type.items():
            lines.append(f"  {file_type}: {count}")

        lines.append("\n变更类型分布:")
        for status, count in analysis.files_by_status.items():
            status_name = {"A": "新增", "M": "修改", "D": "删除", "R": "重命名"}.get(status, status)
            lines.append(f"  {status_name}: {count}")

        lines.append(f"\n复杂度影响: {analysis.complexity_impact}")
        lines.append(f"风险等级: {analysis.risk_level}")
        lines.append(f"建议类型: {analysis.suggested_type}")

        if analysis.suggested_scope:
            lines.append(f"建议范围: {analysis.suggested_scope}")

        if analysis.breaking_changes:
            lines.append("\n⚠️ 潜在破坏性变更:")
            for change in analysis.breaking_changes:
                lines.append(f"  - {change}")

        return "\n".join(lines)


def main():
    """测试函数"""
    logging.basicConfig(level=logging.INFO)

    analyzer = CommitAnalyzer()
    analysis = analyzer.analyze_staged_changes()

    report = analyzer.generate_summary_report(analysis)
    print(report)


if __name__ == "__main__":
    main()
