"""
文件路径：tests/unit/test_zcore_interfaces_surface.py
文件名：test_zcore_interfaces_surface.py
主要功能/职责：约束 zcore/interfaces 只保留当前正式主链仍在消费的核心接口，防止历史空壳回流。
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from pathlib import Path
from typing import get_type_hints

from zcore.interfaces.i_data_download_service import IDataDownloadService, JsonMapping
from zcore.interfaces.i_data_integrity_service import (
    IDataIntegrityService,
    IntegrityIssue,
    IntegrityReport,
    JsonDict,
)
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
    ]
    for path in retired_paths:
        assert not Path(path).exists(), f"{path} 不应回流到 zcore/interfaces"


def _assert_public_signature_has_no_any(method: Callable[..., object]) -> None:
    signature = inspect.signature(method)
    annotations = [
        parameter.annotation for parameter in signature.parameters.values()
    ] + [signature.return_annotation]
    forbidden = "A" + "ny"
    assert all(forbidden not in repr(annotation) for annotation in annotations)


def test_strategy_service_interface_uses_explicit_json_boundary_types() -> None:
    generate_signature = inspect.signature(IStrategyService.generate_strategy_interface)
    assert generate_signature.parameters["parameters"].annotation == StrategyParameters
    assert generate_signature.return_annotation == dict[str, object]
    assert (
        inspect.signature(IStrategyService.run_generation_cycle).return_annotation
        == dict[str, object]
    )


def test_data_integrity_interface_uses_explicit_json_boundary_types() -> None:
    issue_hints = get_type_hints(IntegrityIssue)
    report_hints = get_type_hints(IntegrityReport)

    assert issue_hints["details"] == JsonDict | None
    assert report_hints["summary"] == JsonDict
    assert (
        inspect.signature(
            IDataIntegrityService.validate_before_display_no_download
        ).return_annotation
        == JsonDict
    )


def test_data_download_interface_uses_mapping_payload_boundaries() -> None:
    trigger_signature = inspect.signature(IDataDownloadService.trigger_unified_download)
    dry_run_signature = inspect.signature(IDataDownloadService.dry_run_analysis)
    progress_signature = inspect.signature(IDataDownloadService.get_download_progress)
    estimate_signature = inspect.signature(IDataDownloadService.estimate_download_resources)

    assert trigger_signature.return_annotation == JsonMapping
    assert trigger_signature.parameters["kwargs"].annotation is object
    assert dry_run_signature.return_annotation == JsonMapping
    assert dry_run_signature.parameters["kwargs"].annotation is object
    assert progress_signature.return_annotation == JsonMapping
    assert estimate_signature.parameters["date_range"].annotation != dict[str, str] | None

    _assert_public_signature_has_no_any(IDataDownloadService.trigger_unified_download)
    _assert_public_signature_has_no_any(IDataDownloadService.dry_run_analysis)
    _assert_public_signature_has_no_any(IDataDownloadService.get_download_progress)
