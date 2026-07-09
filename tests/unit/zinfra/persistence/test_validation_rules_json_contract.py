"""
文件路径：tests/unit/zinfra/persistence/test_validation_rules_json_contract.py
文件名：test_validation_rules_json_contract.py
文件职责：覆盖 zinfra persistence validation rules 的 JsonDict 接口边界，防止规则实现退回开放类型。
"""

from __future__ import annotations

from typing import get_type_hints

from share.interfaces.i_unified_data_validation_service import JsonDict
from zinfra.persistence.data_types import HealthStatus, IndicatorResult
from zinfra.persistence.validation_rules.basic_validation_rules import (
    DataTypeValidationRule,
    RequiredFieldsRule,
)
from zinfra.persistence.validation_rules.business_validation_rules import (
    PriceConsistencyRule,
    VolumeValidationRule,
)
from zinfra.persistence.validation_rules.quality_validation_rules import (
    DuplicateRecordRule,
    OutlierDetectionRule,
)


def test_validation_rule_annotations_do_not_regress() -> None:
    for rule_cls in (
        RequiredFieldsRule,
        DataTypeValidationRule,
        DuplicateRecordRule,
        OutlierDetectionRule,
        PriceConsistencyRule,
        VolumeValidationRule,
    ):
        assert get_type_hints(rule_cls.validate)["data"] == JsonDict

    assert get_type_hints(IndicatorResult)["details"] == JsonDict


def test_business_validation_rules_keep_numeric_semantics() -> None:
    price_result = PriceConsistencyRule().validate(
        {"open": 10.0, "high": 9.0, "low": 8.0, "close": 10.0},
    )
    assert not price_result.is_valid
    assert price_result.errors == ["最高价不能低于开盘价或收盘价"]

    volume_result = VolumeValidationRule().validate({"volume": -1})
    assert not volume_result.is_valid
    assert volume_result.errors == ["成交量不能为负数"]


def test_indicator_result_details_are_json_like() -> None:
    result = IndicatorResult(
        status=HealthStatus.HEALTHY,
        timestamp="2026-07-09T07:49:00",
        details={"rows": 1},
        recommendations=[],
    )

    assert result.details == {"rows": 1}
