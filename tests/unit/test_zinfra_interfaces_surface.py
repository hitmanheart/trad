"""
文件路径：tests/unit/test_zinfra_interfaces_surface.py
文件名：test_zinfra_interfaces_surface.py
主要功能/职责：约束 zinfra/interfaces 只保留当前正式主链仍在消费的基础设施接口，防止历史空壳与迁移 shim 回流。
"""

from __future__ import annotations

from pathlib import Path

from zinfra.interfaces.i_cache_manager import ICacheManager
from zinfra.interfaces.data_catalog_service import IDataCatalogService
from zinfra.interfaces.i_data_download_service import IDataDownloadService
from zinfra.interfaces.i_data_integrity_service import IDataIntegrityService
from zinfra.interfaces.i_data_manager import IDataManager
from zinfra.interfaces.i_data_operation_service import IDataOperationService


def test_zinfra_interfaces_keep_current_formal_minimum_surfaces() -> None:
    assert ICacheManager is not None
    assert IDataCatalogService is not None
    assert IDataDownloadService is not None
    assert IDataIntegrityService is not None
    assert IDataManager is not None
    assert IDataOperationService is not None


def test_zinfra_interfaces_retired_zero_consumer_files_do_not_return() -> None:
    retired_paths = [
        "zinfra/interfaces/i_data_validation_framework.py",
        "zinfra/interfaces/i_news_data_service.py",
        "zinfra/interfaces/i_validation_service_provider.py",
    ]
    for path in retired_paths:
        assert not Path(path).exists(), f"{path} 不应回流到 zinfra/interfaces"
