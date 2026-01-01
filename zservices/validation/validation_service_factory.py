"""统一数据验证服务工厂

提供验证服务实例的创建和配置功能，支持基于配置的动态规则注入，确保验证服务的一致性和可扩展性
"""

import logging
from typing import Any

from share.interfaces import IUnifiedDataValidationService
from zservices.validation.validation_service import UnifiedDataValidationService

# 规则类导入（按需导入避免循环依赖）
RequiredFieldsRule = None
DataTypeValidationRule = None
RangeValidationRule = None
NullValueRule = None
DataQualityRule = None
OutlierDetectionRule = None
TimeSeriesValidationRule = None
StockDataBusinessRule = None
FundDataBusinessRule = None
PriceConsistencyRule = None
LegacyStockValidationRule = None
LegacyFundValidationRule = None
LegacyIndexValidationRule = None
EnhancedStockValidationRule = None


class ValidationServiceFactory:
    """统一数据验证服务工厂

    特性：
    1. 创建和配置验证服务实例
    2. 支持基于配置的动态规则注入
    3. 提供默认规则和自定义规则的统一管理
    4. 支持多种数据类型的验证规则配置
    """

    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self._load_rule_classes()

    def _load_rule_classes(self):
        """延迟加载规则类以避免循环依赖"""
        global RequiredFieldsRule, DataTypeValidationRule, RangeValidationRule
        global NullValueRule, DataQualityRule, OutlierDetectionRule
        global TimeSeriesValidationRule, StockDataBusinessRule, FundDataBusinessRule
        global PriceConsistencyRule, LegacyStockValidationRule, LegacyFundValidationRule
        global LegacyIndexValidationRule, EnhancedStockValidationRule

        try:
            from zinfra.persistence.validation_rules.basic_validation_rules import (
                DataTypeValidationRule,
                NullValueRule,
                RangeValidationRule,
                RequiredFieldsRule,
            )
        except ImportError:
            self.logger.debug("无法导入基础验证规则（可选模块，测试环境允许缺失）")

        try:
            from zinfra.persistence.validation_rules.quality_validation_rules import (
                DataQualityRule,
                OutlierDetectionRule,
            )
        except ImportError:
            self.logger.debug("无法导入质量验证规则（可选模块，测试环境允许缺失）")

        try:
            from zinfra.persistence.validation_rules.time_series_validation_rules import (
                TimeSeriesValidationRule,
            )
        except ImportError:
            self.logger.debug("无法导入时间序列验证规则（可选模块，测试环境允许缺失）")

        try:
            from zinfra.persistence.validation_rules.business_validation_rules import (
                FundDataBusinessRule,
                PriceConsistencyRule,
                StockDataBusinessRule,
            )
        except ImportError:
            self.logger.debug("无法导入业务验证规则（可选模块，测试环境允许缺失）")

        try:
            from zinfra.persistence.validation_rules.legacy_validation_rules import (
                LegacyFundValidationRule,
                LegacyIndexValidationRule,
                LegacyStockValidationRule,
            )
        except ImportError:
            self.logger.debug("无法导入遗留验证规则（可选模块，测试环境允许缺失）")

        try:
            from zinfra.persistence.validation_rules.enhanced_validation_rules import (
                EnhancedStockValidationRule,
            )
        except ImportError:
            self.logger.debug("无法导入增强验证规则（可选模块，测试环境允许缺失）")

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

    def create_generic_service(self) -> IUnifiedDataValidationService:
        """创建通用验证服务实例（兼容入口）。"""
        return self.create_validation_service({})

    def create_stock_service(self) -> IUnifiedDataValidationService:
        """兼容入口：股票验证服务。"""
        return self.create_validation_service({})

    def create_fund_service(self) -> IUnifiedDataValidationService:
        """兼容入口：资金/基金验证服务。"""
        return self.create_validation_service({})

    def create_index_service(self) -> IUnifiedDataValidationService:
        """兼容入口：指数验证服务。"""
        return self.create_validation_service({})

    def _register_default_rules(self, service: IUnifiedDataValidationService) -> None:
        """注册默认验证规则"""
        # 基础验证规则
        if NullValueRule:
            service.register_validation_rule(
                NullValueRule(default_tolerance=0.1),
                ["stock", "fund", "index", "moneyflow", "margin", "block_trade", "hsgt_flow"],
                priority=10,
            )

        if DataQualityRule:
            service.register_validation_rule(
                DataQualityRule(),
                ["stock", "fund", "index", "moneyflow", "margin", "block_trade", "hsgt_flow"],
                priority=20,
            )

        # 时间序列验证 适用于有日期字段的数据类型
        if TimeSeriesValidationRule:
            service.register_validation_rule(
                TimeSeriesValidationRule(),
                ["stock", "fund", "index"],
                priority=40,
            )

        # 为指数数据遗留验证逻辑适配
        if LegacyIndexValidationRule:
            service.register_validation_rule(LegacyIndexValidationRule(), ["index"], priority=85)

        self.logger.debug("注册默认验证规则完成")

    def _register_stock_rules(self, service: IUnifiedDataValidationService) -> None:
        """注册股票数据专用规则"""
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
                OutlierDetectionRule(method="iqr", threshold=3.0),
                ["stock"],
                priority=80,
            )

        # 集成遗留股票验证逻辑适配
        if LegacyStockValidationRule:
            service.register_validation_rule(LegacyStockValidationRule(), ["stock"], priority=85)

        # 增强股票验证规则（适用于DataFrame级别验证）
        if EnhancedStockValidationRule:
            service.register_validation_rule(EnhancedStockValidationRule(), ["stock"], priority=90)

        self.logger.debug("注册股票数据专用规则完成")

    def _register_fund_rules(self, service: IUnifiedDataValidationService) -> None:
        """注册基金数据专用规则"""
        # 基金数据必要字段
        if RequiredFieldsRule:
            fund_required_fields = ["date"]
            service.register_validation_rule(
                RequiredFieldsRule(fund_required_fields),
                ["fund", "moneyflow", "margin", "block_trade", "hsgt_flow"],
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
                ["fund", "moneyflow", "margin", "block_trade", "hsgt_flow"],
                priority=15,
            )

        # 基金业务逻辑验证
        if FundDataBusinessRule:
            service.register_validation_rule(
                FundDataBusinessRule(),
                ["fund", "moneyflow", "margin", "block_trade", "hsgt_flow"],
                priority=50,
            )

        # 异常值检测（使用修正Z-score 适用于基金数据撮合）
        if OutlierDetectionRule:
            service.register_validation_rule(
                OutlierDetectionRule(method="modified_zscore", threshold=3.5),
                ["fund", "moneyflow", "margin", "block_trade", "hsgt_flow"],
                priority=80,
            )

        # 集成遗留基金数据验证逻辑适配
        if LegacyFundValidationRule:
            service.register_validation_rule(
                LegacyFundValidationRule(),
                ["fund", "moneyflow", "margin", "block_trade", "hsgt_flow"],
                priority=85,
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
                    self.logger.debug(f"从配置注册规则: {rule_name}")

            except Exception as e:
                self.logger.error(f"注册规则失败 {rule_name}: {e}")

    def _create_rule_instance(self, rule_name: str, params: dict[str, Any]):
        """根据规则名称和参数创建规则实例"""
        rule_classes = {
            "required_fields": RequiredFieldsRule,
            "data_type_validation": DataTypeValidationRule,
            "range_validation": RangeValidationRule,
            "null_value_check": NullValueRule,
            "data_quality": DataQualityRule,
            "outlier_detection": OutlierDetectionRule,
            "time_series_validation": TimeSeriesValidationRule,
            "stock_data_business": StockDataBusinessRule,
            "fund_data_business": FundDataBusinessRule,
            "price_consistency": PriceConsistencyRule,
            # 遗留验证逻辑适配
            "legacy_stock_validation": LegacyStockValidationRule,
            "legacy_fund_validation": LegacyFundValidationRule,
            "legacy_index_validation": LegacyIndexValidationRule,
            "enhanced_stock_validation": EnhancedStockValidationRule,
        }

        rule_class = rule_classes.get(rule_name)
        if rule_class and rule_class is not None:
            try:
                return rule_class(**params)
            except Exception as e:
                self.logger.error(f"创建规则实例失败 {rule_name}: {e}")
                return None
        else:
            self.logger.warning(f"未知规则类型: {rule_name}")
            return None


# 全局验证服务工厂实例
validation_service_factory = ValidationServiceFactory()
