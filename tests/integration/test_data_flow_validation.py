#!/usr/bin/env python3
"""数据流端到端验证测试（手工开关）

说明：
- 该用例在 RUN_E2E_DATA_FLOW_TESTS=1 时才会运行，可能触发真实下载/写盘。
- SSOT（下载侧）：share.types.DataType + zservices.data.unified_download_service.UnifiedDataDownloadService。

历史背景：
- 旧下载实现 zservices.data.data_download_service_impl 已移除；本用例同步迁移到新下载管线。
"""

import os
from datetime import datetime

import pytest

from config.path_manager import get_path_manager
from share.types import DataType
from zservices.data.core.download_types import DownloadStatus
from zservices.data.gap_analysis_service import (
    GapAnalysisService,
    clear_configured_gap_analysis_service_for_tests,
    configure_gap_analysis_service,
)
from zservices.data.unified_download_service import UnifiedDataDownloadService

_REAL_DOWNLOAD_SKIP = pytest.mark.skipif(
    os.environ.get("RUN_E2E_DATA_FLOW_TESTS") != "1",
    reason=(
        "该用例会触发真实下载/写盘，默认跳过以避免污染生产数据目录；"
        "如需手工验证请设置 RUN_E2E_DATA_FLOW_TESTS=1"
    ),
)


@pytest.fixture(autouse=True)
def _configure_gap_analysis_provider() -> object:
    configure_gap_analysis_service(GapAnalysisService)
    yield
    clear_configured_gap_analysis_service_for_tests()


@pytest.fixture
def download_service() -> UnifiedDataDownloadService:
    return UnifiedDataDownloadService()


@pytest.fixture
def trade_date_yyyymmdd() -> str:
    # 手工验证：默认用“今天”作为 trade_date；如遇非交易日/无数据，允许返回空结果。
    return datetime.now().strftime("%Y%m%d")


def test_data_type_enum_smoke() -> None:
    # DataType 的权威枚举必须包含龙虎榜/机构流等增量数据类型。
    assert DataType.DRAGON_TIGER_LIST in DataType
    assert DataType.INSTITUTIONAL_FLOW in DataType


def test_core_snapshot_path_mapping_smoke(
    download_service: UnifiedDataDownloadService, trade_date_yyyymmdd: str
) -> None:
    rel = download_service.core._get_snapshot_rel_path(
        data_type=DataType.DRAGON_TIGER_LIST,
        trade_date=trade_date_yyyymmdd,
    )
    assert rel.startswith("dragon_tiger/")
    assert rel.endswith("_dragon_tiger.csv")


@_REAL_DOWNLOAD_SKIP
def test_download_dragon_tiger_no_crash(
    download_service: UnifiedDataDownloadService, trade_date_yyyymmdd: str
) -> None:
    # 龙虎榜数据为 date-based：trade_date 是必要入参。
    # symbols 仅作为下载循环的占位符（当前 Core 的 API 仍以 symbols 为统一入口）。
    result = download_service.download_data(
        data_type=DataType.DRAGON_TIGER_LIST,
        symbols=["__all__"],
        trade_date=trade_date_yyyymmdd,
    )

    assert result is not None
    assert result.data_type == DataType.DRAGON_TIGER_LIST.value
    assert result.status in {DownloadStatus.COMPLETED, DownloadStatus.FAILED}

    # 若写盘成功，校验落盘路径存在（允许因非交易日/无数据而不存在）。
    pm = get_path_manager()
    expected_rel = download_service.core._get_snapshot_rel_path(
        data_type=DataType.DRAGON_TIGER_LIST,
        trade_date=trade_date_yyyymmdd,
    )
    expected_path = pm.get_data_dir("raw") / expected_rel
    if expected_path.exists():
        assert expected_path.stat().st_size > 0


def test_ai_role_data_access_smoke() -> None:
    # 验证至少有一个 AI 角色声明了对龙虎榜数据的需求（纯配置/契约检查）。
    from zservices.ai.ai_role_manager import get_ai_role_manager

    role_manager = get_ai_role_manager()
    roles_with_dragon_tiger = []

    for role_name in role_manager.get_available_roles():
        role_config = role_manager.get_role_config(role_name)
        if role_config and "data_requirements" in role_config:
            data_reqs = role_config["data_requirements"]
            if DataType.DRAGON_TIGER_LIST.value in data_reqs:
                roles_with_dragon_tiger.append(role_name)

    assert roles_with_dragon_tiger, "没有AI角色配置使用龙虎榜数据"
