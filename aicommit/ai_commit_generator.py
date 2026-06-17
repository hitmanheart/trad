#!/usr/bin/env python3
"""AI提交信息生成器
分析Git暂存区变更，生成符合conventional commits规范的提交信息
"""

import json
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from zservices.utils.ai_assistant import GPTAssistant

AI_COMMIT_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    subprocess.SubprocessError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


@dataclass
class FileChange:
    """文件变更信息"""

    path: str
    status: str  # A(added), M(modified), D(deleted), R(renamed)
    additions: int = 0
    deletions: int = 0
    is_binary: bool = False

    @property
    def file_path(self) -> str:
        """兼容旧字段名，返回路径字符串"""
        return self.path


@dataclass
class CommitInfo:
    """提交信息结构"""

    type: str  # feat, fix, docs, style, refactor, test, chore
    scope: str | None = None
    description: str = ""
    body: str | None = None
    breaking_change: bool = False

    def format_message(self) -> str:
        """格式化为conventional commits格式"""
        scope_part = f"({self.scope})" if self.scope else ""
        breaking_part = "!" if self.breaking_change else ""

        header = f"{self.type}{scope_part}{breaking_part}: {self.description}"

        if self.body:
            return f"{header}\n\n{self.body}"
        return header


class AICommitGenerator:
    """AI提交信息生成器"""

    def __init__(self, config_path: str | None = None, prompt_config_path: str | None = None):
        """初始化生成器"""
        self.logger = logging.getLogger(__name__)
        self.config_path = config_path or "config/ai_assistant_config.json"
        self.prompt_config_path = prompt_config_path or "config/ai_commit_prompts.json"
        self.ai_assistant: Any | None = None
        self.prompt_config: dict[str, Any] | None = None
        self._init_ai_assistant()
        self._load_prompt_config()

    def _init_ai_assistant(self):
        """初始化AI助手"""
        try:
            config_file = Path(self.config_path)
            if config_file.exists():
                self.ai_assistant = GPTAssistant(str(config_file))
            else:
                self.logger.warning("AI配置文件不存在: %s", config_file)
        except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("初始化AI助手失败: %s", e)

    def _load_prompt_config(self):
        """加载提示模板配置"""
        try:
            config_file = Path(self.prompt_config_path)
            if config_file.exists():
                with open(config_file, encoding="utf-8") as f:
                    self.prompt_config = json.load(f)
            else:
                self.logger.warning("提示配置文件不存在: %s", config_file)
                self.prompt_config = {}
        except (OSError, json.JSONDecodeError) as e:
            self.logger.error("加载提示配置失败: %s", e)
            self.prompt_config = {}

    def analyze_staged_changes(self) -> list[FileChange]:
        """分析暂存区变更"""
        try:
            output = subprocess.check_output(
                ["git", "diff", "--cached", "--name-status"],
                text=True,
                encoding="utf-8",
            )

            changes = []
            for line in output.strip().split("\n"):
                if not line:
                    continue

                parts = line.split("\t")
                if len(parts) >= 2:
                    status = parts[0]
                    path = parts[1]

                    # 获取文件变更统计
                    stats = self._get_file_stats(path)

                    changes.append(
                        FileChange(
                            path=path,
                            status=status,
                            additions=stats[0],
                            deletions=stats[1],
                            is_binary=stats[2],
                        )
                    )

            return changes

        except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as e:
            self.logger.error("分析暂存区变更失败: %s", e)
            return []

    def _get_file_stats(self, file_path: str) -> tuple[int, int, bool]:
        """获取文件变更统计信息"""
        try:
            result = subprocess.run(
                ["git", "diff", "--cached", "--numstat", file_path],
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

        except (OSError, subprocess.SubprocessError, UnicodeDecodeError, ValueError):
            return 0, 0, False

    def _determine_commit_type(self, changes: list[FileChange]) -> str:
        """确定提交类型"""
        if not changes:
            return "chore"

        # 使用AI检测提交类型（如果可用）
        if self.ai_assistant and self.prompt_config:
            ai_type = self._detect_type_with_ai(changes)
            if ai_type:
                return ai_type

        # 备用规则检测
        new_files = sum(1 for c in changes if c.status == "A")
        deleted_files = sum(1 for c in changes if c.status == "D")
        modified_files = sum(1 for c in changes if c.status == "M")

        # 检查文件类型
        test_files = sum(1 for c in changes if "test" in c.file_path.lower())
        doc_extensions = [".md", ".rst", ".txt", "readme", "doc"]
        doc_files = sum(
            1 for c in changes if any(ext in c.file_path.lower() for ext in doc_extensions)
        )
        config_names = ["config", "setup", "requirements", "pyproject"]
        config_files = sum(
            1 for c in changes if any(name in c.file_path.lower() for name in config_names)
        )

        # 决策逻辑
        if test_files > 0 and test_files == len(changes):
            return "test"
        if doc_files > 0 and doc_files == len(changes):
            return "docs"
        if config_files > 0:
            return "chore"
        if new_files > 0 and deleted_files == 0:
            return "feat"
        if deleted_files > 0:
            return "refactor"
        if modified_files > 0:
            # 需要更细致的分析来区分fix和refactor
            return "fix"
        return "chore"

    def _detect_type_with_ai(self, changes: list[FileChange]) -> str | None:
        """使用AI检测提交类型"""
        if self.prompt_config is None or self.ai_assistant is None:
            return None
        try:
            type_config = self.prompt_config.get("commit_type_detection", {})
            system_prompt = type_config.get("system_prompt", "")
            user_template = type_config.get("user_prompt_template", "")

            if not user_template:
                return None

            # 构建文件变更描述
            file_changes = []
            for change in changes:
                status_desc = {"A": "新增", "M": "修改", "D": "删除"}.get(change.status, "变更")
                file_changes.append(f"- {status_desc}: {change.file_path}")

            user_prompt = user_template.format(file_changes="\n".join(file_changes))

            response = self.ai_assistant.chat_completion(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                max_tokens=20,
                temperature=0.1,
            )

            valid_types = ["feat", "fix", "docs", "style", "refactor", "test", "chore"]
            if response and response.strip() in valid_types:
                return response.strip()

        except AI_COMMIT_RECOVERABLE_EXCEPTIONS as e:
            self.logger.warning("AI类型检测失败: %s", e)

        return None

    def _extract_scope(self, changes: list[FileChange]) -> str | None:
        """提取变更范围"""
        if not changes:
            return None

        # 使用AI检测scope（如果可用）
        if self.ai_assistant and self.prompt_config:
            ai_scope = self._detect_scope_with_ai(changes)
            if ai_scope:
                return ai_scope

        # 备用规则检测
        paths = [change.file_path for change in changes]

        # 提取公共路径前缀
        if len(paths) == 1:
            # 单个文件，提取目录名
            path_parts = Path(paths[0]).parts
            if len(path_parts) > 1:
                return path_parts[0]  # 返回顶级目录
        else:
            # 多个文件，找公共前缀
            common_parts = []
            min_parts = min(len(Path(p).parts) for p in paths)

            for i in range(min_parts):
                parts_at_level = [Path(p).parts[i] for p in paths]
                if len(set(parts_at_level)) == 1:
                    common_parts.append(parts_at_level[0])
                else:
                    break

            if common_parts:
                return common_parts[0]  # 返回最顶级的公共目录

        return None

    def _detect_scope_with_ai(self, changes: list[FileChange]) -> str | None:
        """使用AI检测scope"""
        if self.prompt_config is None or self.ai_assistant is None:
            return None
        try:
            scope_config = self.prompt_config.get("scope_detection", {})
            system_prompt = scope_config.get("system_prompt", "")
            user_template = scope_config.get("user_prompt_template", "")

            if not user_template:
                return None

            file_paths = [change.file_path for change in changes]
            user_prompt = user_template.format(file_paths="\n".join(file_paths))

            response = self.ai_assistant.chat_completion(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                max_tokens=30,
                temperature=0.1,
            )

            if response and response.strip() and response.strip().lower() != "空":
                scope = response.strip()
                # 确保scope是合理的（不包含特殊字符，长度适中）
                if len(scope) <= 20 and scope.replace("_", "").replace("-", "").isalnum():
                    return scope

        except AI_COMMIT_RECOVERABLE_EXCEPTIONS as e:
            self.logger.warning("AI scope检测失败: %s", e)

        return None

    def _generate_description_with_ai(self, changes: list[FileChange]) -> str:
        """使用AI生成提交描述"""
        if self.ai_assistant is None or self.prompt_config is None:
            return self._generate_description_fallback(changes)

        try:
            # 构建变更摘要
            change_summary = self._build_change_summary(changes)

            # 获取提示模板配置
            commit_config = self.prompt_config.get("commit_message_generation", {})
            system_prompt = commit_config.get("system_prompt", "")
            user_template = commit_config.get("user_prompt_template", "")

            if not user_template:
                # 使用默认提示
                prompt = f"""
请根据以下Git变更信息，生成一个简洁的提交描述（不超过50个字符）：

变更摘要：
{change_summary}

要求：
1. 使用中文
2. 描述要简洁明了
3. 突出主要变更内容
4. 不需要包含文件路径
5. 只返回描述文本，不要其他内容
"""
                response = self.ai_assistant.code_completion(prompt)
            else:
                # 使用配置的提示模板
                user_prompt = user_template.format(change_summary=change_summary)
            response = self.ai_assistant.chat_completion(
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    max_tokens=100,
                    temperature=0.3,
                )

            if response and response.strip():
                description = response.strip()
                # 确保描述不超过50个字符
                if len(description) > 50:
                    description = description[:47] + "..."
                return description
            return self._generate_description_fallback(changes)

        except AI_COMMIT_RECOVERABLE_EXCEPTIONS as e:
            self.logger.warning("AI生成描述失败，使用备用方案: %s", e)
            return self._generate_description_fallback(changes)

    def _build_change_summary(self, changes: list[FileChange]) -> str:
        """构建变更摘要"""
        summary_lines = []

        for change in changes:
            status_desc = {
                "A": "新增",
                "M": "修改",
                "D": "删除",
                "R": "重命名",
            }.get(change.status, "变更")

            summary_lines.append(f"- {status_desc}: {change.path}")

            if change.additions > 0 or change.deletions > 0:
                summary_lines.append(f"  (+{change.additions}, -{change.deletions})")

        return "\n".join(summary_lines)

    def _generate_description_fallback(self, changes: list[FileChange]) -> str:
        """备用描述生成方案"""
        if not changes:
            return "更新代码"

        # 统计变更类型
        added_count = sum(1 for c in changes if c.status == "A")
        modified_count = sum(1 for c in changes if c.status == "M")
        deleted_count = sum(1 for c in changes if c.status == "D")

        # 生成描述
        parts = []
        if added_count > 0:
            parts.append(f"新增{added_count}个文件")
        if modified_count > 0:
            parts.append(f"修改{modified_count}个文件")
        if deleted_count > 0:
            parts.append(f"删除{deleted_count}个文件")

        if parts:
            return "，".join(parts)
        return "更新代码"

    def generate_commit_message(self) -> str | None:
        """生成提交信息"""
        try:
            # 分析暂存区变更
            changes = self.analyze_staged_changes()

            if not changes:
                self.logger.warning("暂存区没有变更")
                return None

            # 确定提交类型和范围
            commit_type = self._determine_commit_type(changes)
            scope = self._extract_scope(changes)

            # 生成描述
            description = self._generate_description_with_ai(changes)

            # 构建提交信息
            commit_info = CommitInfo(
                type=commit_type,
                scope=scope,
                description=description,
            )

            message = commit_info.format_message()
            self.logger.info("生成提交信息: %s", message)

            return message

        except AI_COMMIT_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("生成提交信息失败: %s", e)
            return None


def main() -> None:
    """测试函数"""
    logging.basicConfig(level=logging.INFO)

    generator = AICommitGenerator()
    message = generator.generate_commit_message()

    if message:
        logging.getLogger(__name__).info("生成的提交信息:\n%s", message)
    else:
        logging.getLogger(__name__).info("未能生成提交信息")


if __name__ == "__main__":
    main()
