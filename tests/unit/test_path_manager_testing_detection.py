"""
文件路径：tests/unit/test_path_manager_testing_detection.py
文件名：test_path_manager_testing_detection.py
主要职责：防回归测试：PathManager 不应因导入 unittest.mock 而误判为 testing 环境。
"""

from __future__ import annotations

from typing import Any, cast

import pytest


def test_path_manager_not_testing_when_only_unittest_mock_imported(monkeypatch: pytest.MonkeyPatch) -> None:
    # pytest 运行时会设置 PYTEST_CURRENT_TEST，且 sys.argv 往往包含 pytest，
    # 两者都会触发 PathManager 的 testing 判定。这里显式去除以验证"unittest.mock
    # 不应触发 testing"的契约。
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("TESTING", raising=False)

    monkeypatch.setattr("sys.argv", ["python"])

    # 生产/UI 导入链可能会引入 unittest.mock；该行为不应导致写入 test_unified。
    import unittest.mock  # noqa: F401

    from config.path_manager import PathManager

    pm = cast(Any, PathManager)()
    assert pm.is_testing is False


def test_path_manager_runtime_dir_isolated_under_pytest(monkeypatch: pytest.MonkeyPatch) -> None:
    # 赚钱语义风险：跑测如果覆盖 runtime_data/*_last.json，会让你误判"生产快照变差"。
    # 合约：pytest 环境下必须写入 runtime_data/test/*
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "dummy::case (call)")
    monkeypatch.delenv("TESTING", raising=False)
    monkeypatch.setattr("sys.argv", ["pytest", "-q"])

    from config.path_manager import PathManager

    pm = cast(Any, PathManager)()
    assert pm.is_testing is True
    runtime_dir = pm.get_runtime_dir()
    s = str(runtime_dir).replace("\\", "/")
    assert "/runtime_data/test" in s


def test_path_manager_model_dir_isolated_under_runtime_test(monkeypatch: pytest.MonkeyPatch) -> None:
    # 赚钱语义风险：测试模型如果落到 models/test/models，会再次混入模型资产治理区。
    # 合约：pytest 环境下模型持久化默认根必须写入 runtime_data/test/model_artifacts/*。
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "dummy::case (call)")
    monkeypatch.delenv("TESTING", raising=False)
    monkeypatch.setattr("sys.argv", ["pytest", "-q"])

    from config.path_manager import PathManager

    pm = cast(Any, PathManager)()
    assert pm.is_testing is True
    model_dir = pm.get_model_dir()
    s = str(model_dir).replace("\\", "/")
    assert "/runtime_data/test/model_artifacts" in s
    assert "/models/test" not in s
