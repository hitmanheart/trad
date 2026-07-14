"""
文件路径：tests/unit/test_zcore_interfaces_surface.py
文件名：test_zcore_interfaces_surface.py
主要功能/职责：约束 zcore/interfaces 只保留当前正式主链仍在消费的核心接口，防止历史空壳回流。
"""

from __future__ import annotations

import inspect
from pathlib import Path

from zcore.interfaces.i_strategy_service import (
    IStrategyService,
    StrategyParameters,
    StrategyType,
)
from zcore.kernel.interfaces.indicator_calculator import (
    IIndicatorCalculator,
)


def test_zcore_interfaces_keep_current_formal_minimum_surfaces() -> None:
    assert IStrategyService is not None
    assert StrategyType is not None
    assert IIndicatorCalculator is not None


def test_zcore_interfaces_retired_zero_consumer_files_do_not_return() -> None:
    retired_paths = [
        "zcore/interfaces/i_command_bus.py",
        "zcore/interfaces/i_dependency_container.py",
        "zcore/interfaces/i_indicator_calculator.py",
        "zcore/interfaces/i_news_data_service.py",
        "zcore/interfaces/i_unified_data_downloader.py",
        "zcore/interfaces/i_data_download_service.py",
        "zcore/interfaces/i_data_integrity_service.py",
    ]
    for path in retired_paths:
        assert not Path(path).exists(), f"{path} 不应回流到 zcore/interfaces"


def test_strategy_service_interface_uses_explicit_json_boundary_types() -> None:
    generate_signature = inspect.signature(IStrategyService.generate_strategy_interface)
    assert generate_signature.parameters["parameters"].annotation == StrategyParameters
    assert generate_signature.return_annotation == dict[str, object]
    assert (
        inspect.signature(IStrategyService.run_generation_cycle).return_annotation
        == dict[str, object]
    )
