"""zinfra interface object contract tests."""

# 文件路径：tests/unit/zinfra/test_interfaces_object_contract.py
# 文件名：test_interfaces_object_contract.py
# 文件职责：验证 zinfra 接口层开放数据载荷类型收窄为 object 后保持契约清晰。

import inspect
from typing import cast

from zinfra.interfaces.i_data_integrity_service import IntegrityReport
from zinfra.interfaces.i_data_manager import IDataManager


def test_i_data_manager_open_data_methods_use_object_contract() -> None:
    method_names = ("get_stock_data", "get_index_data", "get_financial_data")

    for method_name in method_names:
        signature = inspect.signature(getattr(IDataManager, method_name))
        kwargs_param = signature.parameters["kwargs"]

        assert kwargs_param.kind is inspect.Parameter.VAR_KEYWORD
        assert kwargs_param.annotation is object
        assert signature.return_annotation == object | None


def test_i_data_manager_validation_contract_is_explicit() -> None:
    assert inspect.signature(IDataManager.validate_data).parameters["data"].annotation is object
    assert inspect.signature(IDataManager.get_validation_service).return_annotation == object | None


def test_integrity_report_validation_results_uses_object_contract() -> None:
    validation_results = cast(property, IntegrityReport.validation_results)

    assert validation_results.fget is not None
    assert inspect.signature(validation_results.fget).return_annotation is object
