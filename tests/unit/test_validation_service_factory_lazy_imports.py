"""
文件路径：tests/unit/test_validation_service_factory_lazy_imports.py
文件名：test_validation_service_factory_lazy_imports.py
文件职责：保护验证服务工厂的可选规则加载语义，避免延迟导入吞掉真实可用规则或抽象残留。
"""

from __future__ import annotations

from typing import Any, cast

import zservices.validation.validation_service_factory as factory_mod


def test_validation_factory_partially_loads_available_optional_rule_classes() -> None:
    factory = cast(Any, factory_mod.ValidationServiceFactory)()

    assert factory._rule_class("RequiredFieldsRule") is not None
    assert factory._rule_class("DataTypeValidationRule") is not None
    assert factory._rule_class("RangeValidationRule") is None
    assert factory._rule_class("DataQualityRule") is None
    assert "RangeValidationRule" in factory.optional_rule_classes_missing[
        "zinfra.persistence.validation_rules.basic_validation_rules"
    ]
    assert "DataQualityRule" in factory.optional_rule_classes_missing[
        "zinfra.persistence.validation_rules.quality_validation_rules"
    ]


def test_validation_factory_loads_concrete_optional_rules_and_records_missing_rules() -> None:
    factory = cast(Any, factory_mod.ValidationServiceFactory)()

    business_missing = factory.optional_rule_classes_missing[
        "zinfra.persistence.validation_rules.business_validation_rules"
    ]
    quality_missing = factory.optional_rule_classes_missing[
        "zinfra.persistence.validation_rules.quality_validation_rules"
    ]

    assert factory._rule_class("PriceConsistencyRule") is not None
    assert factory._rule_class("OutlierDetectionRule") is not None
    assert "StockDataBusinessRule" in business_missing
    assert "FundDataBusinessRule" in business_missing
    assert "DataQualityRule" in quality_missing


def test_validation_factory_create_service_keeps_basic_rules_registered() -> None:
    factory = cast(Any, factory_mod.ValidationServiceFactory)()
    service = factory.create_default_service()

    health = service.health_check()

    assert health["status"] == "healthy"
    assert int(health["rules"]) >= 2
