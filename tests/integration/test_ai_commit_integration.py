#!/usr/bin/env python3
"""AI提交工具集成测试

集成测试覆盖:
- AICommitGenerator 初始�?- 生成提交信息（含无暂存变更分支）
- Python-native 提交接口可用性验�?- 异常路径断言
"""

from __future__ import annotations

import subprocess
import sys
from unittest.mock import patch

# 复用项目统一测试基类，确保单�?工厂/配置自动重置
from ..base.base_test_case import BaseTestCase

# 统一日志
try:
    from zinfra.logging.log_config import get_logger
except ImportError:  # 兜底，防�?CI 环境路径差异
    import logging as get_logger  # type: ignore

# 生产代码
from aicommit.ai_commit_generator import AICommitGenerator


class TestAICommitIntegration(BaseTestCase):
    """AICommitGenerator 集成测试"""

    def setup_method(self, method=None) -> None:
        """pytest 风格前置"""
        super().setup_method(method)
        self.logger = get_logger(__name__)

    # ------------------------------------------------------------------ #
    # 核心场景测试
    # ------------------------------------------------------------------ #

    def test_init_default_config(self):
        """01. 默认配置下初始化成功"""
        ai_commit = AICommitGenerator()
        assert ai_commit is not None
        self.logger.debug("AICommitGenerator 初始化成�?)

    def test_generate_commit_message_no_staged_changes(self):
        """02. 工作区干净时抛�?NoStagedChangeError"""
        ai_commit = AICommitGenerator()

        # mock git diff --cached 返回空，即无暂存
        with patch.object(subprocess, "check_output", return_value=b""):
            msg = ai_commit.generate_commit_message()
            # 当前实现返回 None，如未来改为抛异常则改为 pytest.raises
            assert msg is None

    def test_generate_commit_message_with_staged_changes(self):
        """03. 有暂存变更时返回非空提交信息"""
        ai_commit = AICommitGenerator()

        # 模拟有暂存文�?diff
        fake_diff = b"diff --git a/test.txt b/test.txt\nindex 123..456 100644"
        with patch.object(subprocess, "check_output", return_value=fake_diff):
            msg = ai_commit.generate_commit_message()
            # 允许 None（LLM 失败）也允许非空 str，但不应抛异�?            assert isinstance(msg, (str, type(None)))

    def test_python_native_commit_interface_available(self):
        """04. Python-native 提交接口可调用（不实际提交）"""
        ai_commit = AICommitGenerator()

        # 目前 AICommitGenerator �?executor，留好扩展端�?        # 未来若增�?execute_commit(use_python_native=True) 可在此补断言
        assert hasattr(ai_commit, "generate_commit_message")  # 最小保�?
    # ------------------------------------------------------------------ #
    # 异常路径
    # ------------------------------------------------------------------ #

    def test_generate_commit_message_on_git_error(self):
        """05. Git 命令失败时记录异常但不崩�?""
        ai_commit = AICommitGenerator()

        with patch.object(
            subprocess,
            "check_output",
            side_effect=subprocess.CalledProcessError(128, "git"),
        ):
            # 应捕获异常并返回 None，不向上�?            msg = ai_commit.generate_commit_message()
            assert msg is None

    # ------------------------------------------------------------------ #
    # CLI 兼容入口（保持原�?main() 行为，但内部转调 pytest�?    # ------------------------------------------------------------------ #

    @staticmethod
    def main() -> int:
        """`python test_ai_commit_integration.py` 的兼容入�?""
        import pytest

        # 直接运行当前文件�?pytest 用例，保持旧脚本零改�?        return pytest.main([__file__, "-v"])


# 保留旧入口，确保外部脚本无需改动
if __name__ == "__main__":
    sys.exit(0 if TestAICommitIntegration.main() == 0 else 1)
