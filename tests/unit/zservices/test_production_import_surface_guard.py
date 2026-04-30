"""
文件路径：tests/unit/zservices/test_production_import_surface_guard.py
文件名：test_production_import_surface_guard.py
主要功能/职责：防回归——生产计划生成入口不得导入“随机/假数污染源”模块。
"""

from __future__ import annotations

import subprocess
import sys
from importlib.util import find_spec


def test_trading_plan_generation_does_not_import_experimental_modules() -> None:
    forbidden = [
        "strategies.ai_traders.reinforcement_learning",
        "strategies.hyperparameter_optimizer",
        "autogen.generator",
        "zservices.autogen.generator",
        "zservices.autogen.enhanced_evolutionary_optimizer",
    ]
    code = (
        "import sys\n"
        "import zservices.trading.trading_plan_generation_service\n"
        f"for name in {forbidden!r}:\n"
        "    if name in sys.modules:\n"
        "        print(name)\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        capture_output=True,
        text=True,
    )
    assert proc.stdout.strip() == ""


def test_retired_reinforcement_learning_module_stays_removed() -> None:
    assert find_spec("strategies.ai_traders.reinforcement_learning") is None
