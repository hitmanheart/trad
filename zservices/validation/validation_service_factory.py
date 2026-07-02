"""统一数据验证服务工厂

提供验证服务实例的创建和配置功能，支持基于配置的动态规则注入，确保验证服务的一致性和可扩展性
"""

from importlib import import_module
from typing import Any, Protocol, cast

from share.interfaces import IUnifiedDataValidationService
from share.interfaces.i_unified_data_validation_service import ValidationRule
from zinfra.logging import get_logger
from zservices.validation.validation_service import UnifiedDataValidationService

_RULE_IMPORT_SPECS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "zinfra.persistence.validation_rules.basic_validation_rules",
        ("DataTypeValidationRule", "NullValueRule", "RangeValidationRule", "RequiredFieldsRule"),
    ),
    (
        "zinfra.persistence.validation_rules.quality_validation_rules",
        ("DataQualityRule", "OutlierDetectionRule"),
    ),
    (
        "zinfra.persistence.validation_rules.time_series_validation_rules",
        ("TimeSeriesValidationRule",),
    ),
    (
        "zinfra.persistence.validation_rules.business_validation_rules",
        ("FundDataBusinessRule", "PriceConsistencyRule", "StockDataBusinessRule"),
    ),
    (
        "zinfra.persistence.validation_rules.enhanced_validation_rules",
        ("EnhancedStockValidationRule",),
    ),
)


class _ValidationRuleClass(Protocol):
    def __call__(self, *args: Any, **kwargs: Any) -> ValidationRule: ...


RequiredFieldsRule: _ValidationRuleClass | None = None
DataTypeValidationRule: _ValidationRuleClass | None = None
RangeValidationRule: _ValidationRuleClass | None = None
NullValueRule: _ValidationRuleClass | None = None
DataQualityRule: _ValidationRuleClass | None = None
OutlierDetectionRule: _ValidationRuleClass | None = None
TimeSeriesValidationRule: _ValidationRuleClass | None = None
StockDataBusinessRule: _ValidationRuleClass | None = None
FundDataBusinessRule: _ValidationRuleClass | None = None
PriceConsistencyRule: _ValidationRuleClass | None = None
EnhancedStockValidationRule: _ValidationRuleClass | None = None


class ValidationServiceFactory:
    """统一数据验证服务工厂

    特性：
    1. 创建和配置验证服务实例
    2. 支持基于配置的动态规则注入
    3. 提供默认规则和自定义规则的统一管理
    4. 支持多种数据类型的验证规则配置
    """

    def __init__(self) -> None:
        self.logger = get_logger(__name__)
        self.optional_rule_classes_missing: dict[str, list[str]] = {}
        self._rule_classes: dict[str, Any] = {}
        self._load_rule_classes()

    def _load_rule_classes(self) -> None:
        """按需加载可选规则类，并区分模块缺失与真实导入错误。"""
        loaded: dict[str, Any] = {}
        self.optional_rule_classes_missing = {}
        for module_name, class_names in _RULE_IMPORT_SPECS:
            try:
                module = import_module(module_name)
            except ModuleNotFoundError as exc:
                if exc.name == module_name:
                    self.optional_rule_classes_missing[module_name] = list(class_names)
                    self.logger.debug("可选验证规则模块不存在：%s", module_name)
                    continue
                raise

            missing_names: list[str] = []
            for class_name in class_names:
                rule_class = getattr(module, class_name, None)
                if rule_class is None:
                    missing_names.append(class_name)
                    continue
                abstract_methods: set[str] = set(getattr(rule_class, "__abstractmethods__", set()) or set())
                if abstract_methods:
                    missing_names.append(f"{class_name}(abstract:{','.join(sorted(abstract_methods))})")
                    continue
                loaded[class_name] = rule_class
            if missing_names:
                self.optional_rule_classes_missing[module_name] = missing_names
                self.logger.debug(
                    "可选验证规则类不存在：%s -> %s",
                    module_name,
                    ", ".join(missing_names),
                )

        self._rule_classes = loaded
        self._sync_module_rule_aliases()

    def _sync_module_rule_aliases(self) -> None:
        global DataQualityRule
        global DataTypeValidationRule
        global EnhancedStockValidationRule
        global FundDataBusinessRule
        global NullValueRule
        global OutlierDetectionRule
        global PriceConsistencyRule
        global RangeValidationRule
        global RequiredFieldsRule
        global StockDataBusinessRule
        global TimeSeriesValidationRule

        RequiredFieldsRule = self._rule_class("RequiredFieldsRule")
        DataTypeValidationRule = self._rule_class("DataTypeValidationRule")
        RangeValidationRule = self._rule_class("RangeValidationRule")
        NullValueRule = self._rule_class("NullValueRule")
        DataQualityRule = self._rule_class("DataQualityRule")
        OutlierDetectionRule = self._rule_class("OutlierDetectionRule")
        TimeSeriesValidationRule = self._rule_class("TimeSeriesValidationRule")
        StockDataBusinessRule = self._rule_class("StockDataBusinessRule")
        FundDataBusinessRule = self._rule_class("FundDataBusinessRule")
        PriceConsistencyRule = self._rule_class("PriceConsistencyRule")
        EnhancedStockValidationRule = self._rule_class("EnhancedStockValidationRule")

    def _rule_class(self, name: str) -> _ValidationRuleClass | None:
        rule_class = self._rule_classes.get(name)
        if rule_class is None:
            return None
        return cast(_ValidationRuleClass, rule_class)

    def create_validation_service(
        self,
        config: dict[str, Any] | None = None,
    ) -> IUnifiedDataValidationService:
        """创建配置好的验证服务实例

        Args:
            config: 验证服务配置

        Returns:
            配置好的验证服务实例

        """
        if config is None:
            config = {}

        # 创建验证服务实例
        service = UnifiedDataValidationService()

        # 注册默认规则
        self._register_default_rules(service)

        # 注册特定数据类型规则
        self._register_stock_rules(service)
        self._register_fund_rules(service)

        # 根据配置注册自定义规则
        rules_config = config.get("rules", {})
        self._register_rules_from_config(service, rules_config)

        self.logger.info("创建自定义验证服务实例")
        return service

    def create_default_service(self) -> IUnifiedDataValidationService:
        """创建默认验证服务实例（兼容入口）。"""
        return self.create_validation_service({})

    def _register_default_rules(self, service: IUnifiedDataValidationService) -> None:
        """注册默认验证规则"""
        # 基础验证规则
        NullValueRule = self._rule_class("NullValueRule")
        DataQualityRule = self._rule_class("DataQualityRule")
        TimeSeriesValidationRule = self._rule_class("TimeSeriesValidationRule")
        if NullValueRule:
            service.register_validation_rule(
                NullValueRule(default_tolerance=0.1),
                ["stock", "fund", "index", "moneyflow", "margin", "block_trade"],
                priority=10,
            )

        if DataQualityRule:
            service.register_validation_rule(
                DataQualityRule(),
                ["stock", "fund", "index", "moneyflow", "margin", "block_trade"],
                priority=20,
            )

        # 时间序列验证 适用于有日期字段的数据类型
        if TimeSeriesValidationRule:
            service.register_validation_rule(
                TimeSeriesValidationRule(),
                ["stock", "fund", "index"],
                priority=40,
            )

        self.logger.debug("注册默认验证规则完成")

    def _register_stock_rules(self, service: IUnifiedDataValidationService) -> None:
        """注册股票数据专用规则"""
        DataTypeValidationRule = self._rule_class("DataTypeValidationRule")
        EnhancedStockValidationRule = self._rule_class("EnhancedStockValidationRule")
        OutlierDetectionRule = self._rule_class("OutlierDetectionRule")
        PriceConsistencyRule = self._rule_class("PriceConsistencyRule")
        RangeValidationRule = self._rule_class("RangeValidationRule")
        RequiredFieldsRule = self._rule_class("RequiredFieldsRule")
        StockDataBusinessRule = self._rule_class("StockDataBusinessRule")
        # 股票数据必要字段
        if RequiredFieldsRule:
            stock_required_fields = ["date", "open", "high", "low", "close"]
            service.register_validation_rule(
                RequiredFieldsRule(stock_required_fields),
                ["stock"],
                priority=5,
            )

        # 股票数据类型验证
        if DataTypeValidationRule:
            stock_field_types = {
                "date": "datetime",
                "open": "numeric",
                "high": "numeric",
                "low": "numeric",
                "close": "numeric",
                "volume": "numeric",
                "amount": "numeric",
            }
            service.register_validation_rule(
                DataTypeValidationRule(stock_field_types),
                ["stock"],
                priority=15,
            )

        # 股票价格范围验证
        if RangeValidationRule:
            stock_price_ranges = {
                "open": (0.0, float("inf")),
                "high": (0.0, float("inf")),
                "low": (0.0, float("inf")),
                "close": (0.0, float("inf")),
                "volume": (0.0, float("inf")),
                "amount": (0.0, float("inf")),
            }
            service.register_validation_rule(
                RangeValidationRule(stock_price_ranges),
                ["stock"],
                priority=25,
            )

        # 股票业务逻辑验证
        if StockDataBusinessRule:
            service.register_validation_rule(StockDataBusinessRule(), ["stock"], priority=50)

        # 价格一致性验证
        if PriceConsistencyRule:
            service.register_validation_rule(PriceConsistencyRule(), ["stock"], priority=60)

        # 异常值检测
        if OutlierDetectionRule:
            service.register_validation_rule(
                OutlierDetectionRule(field="close", threshold=3.0),
                ["stock"],
                priority=80,
            )

        # 增强股票验证规则（适用于DataFrame级别验证）
        if EnhancedStockValidationRule:
            service.register_validation_rule(EnhancedStockValidationRule(), ["stock"], priority=90)

        self.logger.debug("注册股票数据专用规则完成")

    def _register_fund_rules(self, service: IUnifiedDataValidationService) -> None:
        """注册基金数据专用规则"""
        DataTypeValidationRule = self._rule_class("DataTypeValidationRule")
        FundDataBusinessRule = self._rule_class("FundDataBusinessRule")
        OutlierDetectionRule = self._rule_class("OutlierDetectionRule")
        RequiredFieldsRule = self._rule_class("RequiredFieldsRule")
        # 基金数据必要字段
        if RequiredFieldsRule:
            fund_required_fields = ["date"]
            service.register_validation_rule(
                RequiredFieldsRule(fund_required_fields),
                ["fund", "moneyflow", "margin", "block_trade"],
                priority=5,
            )

        # 基金数据类型验证
        if DataTypeValidationRule:
            fund_field_types = {
                "date": "datetime",
                "buy_amount": "numeric",
                "sell_amount": "numeric",
                "net_amount": "numeric",
            }
            service.register_validation_rule(
                DataTypeValidationRule(fund_field_types),
                ["fund", "moneyflow", "margin", "block_trade"],
                priority=15,
            )

        # 基金业务逻辑验证
        if FundDataBusinessRule:
            service.register_validation_rule(
                FundDataBusinessRule(),
                ["fund", "moneyflow", "margin", "block_trade"],
                priority=50,
            )

        # 异常值检测（使用修正Z-score 适用于基金数据撮合）
        if OutlierDetectionRule:
            service.register_validation_rule(
                OutlierDetectionRule(field="net_amount", threshold=3.5),
                ["fund", "moneyflow", "margin", "block_trade"],
                priority=80,
            )

        self.logger.debug("注册基金数据专用规则完成")

    def _register_rules_from_config(
        self,
        service: IUnifiedDataValidationService,
        rules_config: dict[str, Any],
    ) -> None:
        """根据配置注册验证规则"""
        for rule_name, rule_config in rules_config.items():
            try:
                if not rule_config.get("enabled", True):
                    continue

                data_types = rule_config.get("data_types", [])
                priority = rule_config.get("priority", 100)
                params = rule_config.get("params", {})

                # 根据规则名称创建规则实例
                rule_instance = self._create_rule_instance(rule_name, params)

                if rule_instance:
                    service.register_validation_rule(rule_instance, data_types, priority)
                    self.logger.debug("从配置注册规则: %s", rule_name)

            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.error("注册规则失败 %s: %s", rule_name, e)

    def _create_rule_instance(self, rule_name: str, params: dict[str, Any]) -> ValidationRule | None:
        """根据规则名称和参数创建规则实例"""
        rule_classes = {
            "required_fields": self._rule_class("RequiredFieldsRule"),
            "data_type_validation": self._rule_class("DataTypeValidationRule"),
            "range_validation": self._rule_class("RangeValidationRule"),
            "null_value_check": self._rule_class("NullValueRule"),
            "data_quality": self._rule_class("DataQualityRule"),
            "outlier_detection": self._rule_class("OutlierDetectionRule"),
            "time_series_validation": self._rule_class("TimeSeriesValidationRule"),
            "stock_data_business": self._rule_class("StockDataBusinessRule"),
            "fund_data_business": self._rule_class("FundDataBusinessRule"),
            "price_consistency": self._rule_class("PriceConsistencyRule"),
            "enhanced_stock_validation": self._rule_class("EnhancedStockValidationRule"),
        }

        rule_class = rule_classes.get(rule_name)
        if rule_class and rule_class is not None:
            try:
                return rule_class(**params)
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.error("创建规则实例失败 %s: %s", rule_name, e)
                return None
        else:
            self.logger.warning("未知规则类型: %s", rule_name)
            return None


# 全局验证服务工厂实例
validation_service_factory = ValidationServiceFactory()
