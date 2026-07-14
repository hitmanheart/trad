"""zinfra interface object contract tests."""

# 文件路径：tests/unit/zinfra/test_interfaces_object_contract.py
# 文件名：test_interfaces_object_contract.py
# 文件职责：验证 zinfra 接口层开放数据载荷类型收窄为 object 后保持契约清晰。

import inspect
from collections.abc import Mapping
from typing import cast

from zinfra.interfaces.data_catalog_service import IDataCatalogService
from zinfra.interfaces.i_data_download_service import IDataDownloadService
from zinfra.interfaces.i_data_integrity_service import (
    IntegrityIssue,
    IntegrityReport,
    _summary_int,
)
from zinfra.interfaces.i_data_operation_service import IDataOperationService


def test_download_and_operation_interfaces_use_json_dict_contract() -> None:
    assert (
        inspect.signature(IDataDownloadService.trigger_unified_download).return_annotation
        == Mapping[str, object]
    )
    assert (
        inspect.signature(IDataDownloadService.dry_run_analysis).return_annotation
        == Mapping[str, object]
    )
    assert (
        inspect.signature(IDataDownloadService.get_download_progress).return_annotation
        == Mapping[str, object]
    )
    assert (
        inspect.signature(IDataDownloadService.estimate_download_resources)
        .parameters["date_range"]
        .annotation
        == Mapping[str, str] | None
    )
    assert (
        inspect.signature(IDataOperationService.check_data_status).return_annotation
        == Mapping[str, object]
    )
    assert (
        inspect.signature(IDataOperationService.trigger_unified_download).return_annotation
        == Mapping[str, object]
    )
    assert (
        inspect.signature(IDataOperationService.check_task_status).return_annotation
        == Mapping[str, object]
    )


def test_catalog_interface_metadata_uses_mapping_contract() -> None:
    assert inspect.signature(IDataCatalogService.get_catalog).return_annotation == (
        Mapping[str, object] | None
    )
    assert (
        inspect.signature(IDataCatalogService.create_catalog).parameters["metadata"].annotation
        == Mapping[str, object]
    )


def test_integrity_report_validation_results_uses_object_contract() -> None:
    validation_results = cast(property, IntegrityReport.validation_results)

    assert validation_results.fget is not None
    assert inspect.signature(validation_results.fget).return_annotation is object
    assert inspect.signature(_summary_int).parameters["summary"].annotation == Mapping[str, object]
    assert inspect.signature(IntegrityIssue).parameters["details"].annotation == (
        Mapping[str, object] | None
    )
    assert inspect.signature(IntegrityReport).parameters["summary"].annotation == Mapping[str, object]
