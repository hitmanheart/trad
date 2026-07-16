"""
文件路径：tests/zservices/training/conftest.py
文件名：conftest.py
文件职责：隔离 RL 训练测试的默认股票池读取，避免测试触碰真实运行态数据。
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolate_training_tests_from_formal_stock_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must provide their own universe; formal-stock-pool cases override this locally."""
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_universe_symbols_from_stock_pool",
        lambda: [],
    )
