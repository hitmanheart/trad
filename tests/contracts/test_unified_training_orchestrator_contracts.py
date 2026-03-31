"""
路径：tests/contracts/test_unified_training_orchestrator_contracts.py
文件：test_unified_training_orchestrator_contracts.py
职责：遗留统一训练编排器退役占位测试，防止后续误以为该层仍是正式主链。
"""

import pytest


def test_legacy_training_orchestrator_retired_placeholder() -> None:
    with pytest.raises(ModuleNotFoundError):
        __import__("strategies.training_orchestrator")
