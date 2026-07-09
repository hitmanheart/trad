"""UnifiedDataTypeManager annotation contract tests."""

# 文件路径：tests/unit/zinfra/test_unified_data_type_manager_annotations.py
# 文件名：test_unified_data_type_manager_annotations.py
# 文件职责：验证统一数据类型管理器补齐返回注解后不改变核心类型归一化契约。

import inspect
from collections.abc import Mapping

from share.types import DataType
from zinfra.config.unified_data_type_manager import CoreTypeInfo, JsonDict, UnifiedDataTypeManager


def test_unified_data_type_manager_public_returns_are_annotated() -> None:
    get_core_type_info_sig = inspect.signature(UnifiedDataTypeManager.get_core_type_info)
    get_config_sig = inspect.signature(UnifiedDataTypeManager.get_config)
    update_config_sig = inspect.signature(UnifiedDataTypeManager.update_config)
    validate_config_sig = inspect.signature(UnifiedDataTypeManager.validate_config)
    normalize_type_sig = inspect.signature(UnifiedDataTypeManager.normalize_type)
    export_configs_sig = inspect.signature(UnifiedDataTypeManager.export_configs)
    import_configs_sig = inspect.signature(UnifiedDataTypeManager.import_configs)
    type_summary_sig = inspect.signature(UnifiedDataTypeManager.get_type_mapping_summary)
    path_summary_sig = inspect.signature(UnifiedDataTypeManager.get_path_mapping_summary)

    assert get_core_type_info_sig.parameters["data_type"].annotation is object
    assert get_core_type_info_sig.return_annotation == (CoreTypeInfo | None)
    assert get_config_sig.parameters["data_type"].annotation is object
    assert update_config_sig.parameters["data_type"].annotation is object
    assert update_config_sig.parameters["updates"].annotation is object
    assert validate_config_sig.parameters["data_type"].annotation is object
    assert UnifiedDataTypeManager.register_config.__annotations__["return"] is None
    assert UnifiedDataTypeManager.update_config.__annotations__["return"] is None
    assert UnifiedDataTypeManager.import_configs.__annotations__["return"] is None
    assert export_configs_sig.return_annotation == dict[str, JsonDict]
    assert import_configs_sig.parameters["config_data"].annotation == Mapping[
        str, Mapping[str, object]
    ]
    assert type_summary_sig.return_annotation == JsonDict
    assert path_summary_sig.return_annotation == JsonDict
    assert normalize_type_sig.parameters["input_type"].annotation is object
    assert normalize_type_sig.return_annotation == object | None
    assert inspect.signature(UnifiedDataTypeManager.from_catalog_string).return_annotation is object
    assert inspect.signature(UnifiedDataTypeManager.get_path_manager).return_annotation is object


def test_unified_data_type_manager_path_and_display_inputs_remain_open() -> None:
    assert inspect.signature(UnifiedDataTypeManager.get_storage_key).parameters[
        "data_type"
    ].annotation is object
    assert inspect.signature(UnifiedDataTypeManager.get_display_name).parameters[
        "data_type"
    ].annotation is object
    assert inspect.signature(UnifiedDataTypeManager.get_catalog_string).parameters[
        "data_type"
    ].annotation is object
    assert inspect.signature(UnifiedDataTypeManager.get_data_path).parameters[
        "data_type"
    ].annotation is object
    assert inspect.signature(UnifiedDataTypeManager.get_processed_data_path).parameters[
        "data_type"
    ].annotation is object


def test_unified_data_type_manager_normalize_type_contract_still_works() -> None:
    manager = UnifiedDataTypeManager()

    assert manager.normalize_type("stock") == DataType.STOCK
    assert manager.normalize_type(DataType.FUND_DATA) == DataType.FUND_DATA
    assert manager.from_catalog_string(DataType.NEWS.value) == DataType.NEWS
