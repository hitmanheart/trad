"""
文件路径：tests/unit/test_path_manager_testing_detection.py
文件名：test_path_manager_testing_detection.py
主要职责：防回归测试：PathManager 不应因导入 unittest.mock 而误判为 testing 环境。
"""

from __future__ import annotations


def test_path_manager_not_testing_when_only_unittest_mock_imported(monkeypatch):
    # pytest 运行时会设置 PYTEST_CURRENT_TEST，且 sys.argv 往往包含 pytest，
    # 两者都会触发 PathManager 的 testing 判定。这里显式去除以验证“unittest.mock
    # 不应触发 testing”的契约。
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("TESTING", raising=False)

    monkeypatch.setattr("sys.argv", ["python"])

    # 生产/UI 导入链可能会引入 unittest.mock；该行为不应导致写入 test_unified。
    import unittest.mock  # noqa: F401

    from config.path_manager import PathManager

    pm = PathManager()
    assert pm.is_testing is False
