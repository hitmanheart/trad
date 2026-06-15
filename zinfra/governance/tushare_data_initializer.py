#!/usr/bin/env python3
"""Tushare数据初始化器

预定义核心数据类型的Tushare接口信息和治理策略，
为数据治理系统提供开箱即用的配置。
核心功能：
- 预定义股票、指数、基金等核心数据类型的Tushare API映射
- 提供标准化的字段映射和质量规则
- 支持数据治理策略的批量初始化
"""

from __future__ import annotations

import logging

from share.types import DataType
from zinfra.governance.data_governance_registry import (
    DataFrequency,
    DataGovernanceManager,
    DataPriority,
    DataRegistryEntry,
    TushareApiInfo,
)

logger = logging.getLogger(__name__)


class TushareDataInitializer:
    """Tushare数据初始化器"""

    def __init__(self, governance_manager: DataGovernanceManager) -> None:
        self._governance_manager = governance_manager
        self._registry_definitions = self._build_registry_definitions()

    @property
    def governance_manager(self) -> DataGovernanceManager:
        """对外暴露的 governance_manager（SSOT：内部字段为 _governance_manager）。"""
        return self._governance_manager

    def _build_registry_definitions(self) -> dict[DataType, DataRegistryEntry]:
        """构建预定义的注册表定义"""
        definitions = {}

        # 股票日线数据
        definitions[DataType.STOCK] = DataRegistryEntry(
            data_type=DataType.STOCK,
            api_info=TushareApiInfo(
                api_name="daily",
                description="股票日线行情数据",
                required_params=["ts_code", "trade_date"],
                optional_params=["start_date", "end_date"],
                output_fields=[
                    "ts_code",
                    "trade_date",
                    "open",
                    "high",
                    "low",
                    "close",
                    "pre_close",
                    "change",
                    "pct_chg",
                    "vol",
                    "amount",
                ],
                field_descriptions={
                    "ts_code": "股票代码",
                    "trade_date": "交易日期",
                    "open": "开盘价",
                    "high": "最高价",
                    "low": "最低价",
                    "close": "收盘价",
                    "pre_close": "前收盘价",
                    "change": "涨跌额",
                    "pct_chg": "涨跌幅",
                    "vol": "成交量(手)",
                    "amount": "成交额(千元)",
                },
                rate_limit=500,  # 每分钟500次                points_cost=1
            ),
            standard_fields=[
                "symbol",
                "date",
                "open",
                "high",
                "low",
                "close",
                "pre_close",
                "change",
                "pct_chg",
                "volume",
                "amount",
            ],
            field_mapping={
                "ts_code": "symbol",
                "trade_date": "date",
                "open": "open",
                "high": "high",
                "low": "low",
                "close": "close",
                "pre_close": "pre_close",
                "change": "change",
                "pct_chg": "pct_chg",
                "vol": "volume",
                "amount": "amount",
            },
            priority=DataPriority.HIGH,
            frequency=DataFrequency.DAILY,
            quality_rules={
                "required_fields": ["symbol", "date", "open", "high", "low", "close"],
                "price_validation": {
                    "min_price": 0.01,
                    "max_price": 10000,
                    "price_consistency": True,  # high >= low, close >= 0
                },
                "volume_validation": {
                    "min_volume": 0,
                    "volume_type": "integer",
                },
                "date_validation": {
                    "format": "YYYYMMDD",
                    "business_day_only": True,
                },
            },
        )

        # 股票基本信息
        definitions[DataType.STOCK_BASIC] = DataRegistryEntry(
            data_type=DataType.STOCK_BASIC,
            api_info=TushareApiInfo(
                api_name="stock_basic",
                description="股票基本信息",
                required_params=[],
                optional_params=["is_hs", "list_status", "exchange"],
                output_fields=[
                    "ts_code",
                    "symbol",
                    "name",
                    "area",
                    "industry",
                    "market",
                    "list_date",
                    "is_hs",
                ],
                field_descriptions={
                    "ts_code": "TS股票代码",
                    "symbol": "股票代码",
                    "name": "股票名称",
                    "area": "地域",
                    "industry": "所属行业",
                    "market": "市场类型",
                    "list_date": "上市日期",
                    "is_hs": "是否沪深港通标的",
                },
                rate_limit=100,
                points_cost=1,
            ),
            standard_fields=[
                "symbol",
                "ts_code",
                "name",
                "area",
                "industry",
                "market",
                "list_date",
                "is_hs",
            ],
            field_mapping={
                "ts_code": "ts_code",
                "symbol": "symbol",
                "name": "name",
                "area": "area",
                "industry": "industry",
                "market": "market",
                "list_date": "list_date",
                "is_hs": "is_hs",
            },
            priority=DataPriority.MEDIUM,
            frequency=DataFrequency.WEEKLY,
            quality_rules={
                "required_fields": ["symbol", "ts_code", "name"],
                "name_validation": {
                    "max_length": 20,
                    "no_special_chars": True,
                },
                "date_validation": {
                    "list_date_format": "YYYYMMDD",
                },
            },
        )

        # 指数日线数据
        definitions[DataType.INDEX_DAILY] = DataRegistryEntry(
            data_type=DataType.INDEX_DAILY,
            api_info=TushareApiInfo(
                api_name="index_daily",
                description="指数日线行情",
                required_params=["ts_code", "trade_date"],
                optional_params=["start_date", "end_date"],
                output_fields=[
                    "ts_code",
                    "trade_date",
                    "close",
                    "open",
                    "high",
                    "low",
                    "pre_close",
                    "change",
                    "pct_chg",
                    "vol",
                    "amount",
                ],
                field_descriptions={
                    "ts_code": "指数代码",
                    "trade_date": "交易日期",
                    "close": "收盘点位",
                    "open": "开盘点位",
                    "high": "最高点位",
                    "low": "最低点位",
                    "pre_close": "前收盘点位",
                    "change": "涨跌额",
                    "pct_chg": "涨跌幅",
                    "vol": "成交量(手)",
                    "amount": "成交额(千元)",
                },
                rate_limit=500,
                points_cost=1,
            ),
            standard_fields=[
                "symbol",
                "date",
                "open",
                "high",
                "low",
                "close",
                "pre_close",
                "change",
                "pct_chg",
                "volume",
                "amount",
            ],
            field_mapping={
                "ts_code": "symbol",
                "trade_date": "date",
                "open": "open",
                "high": "high",
                "low": "low",
                "close": "close",
                "pre_close": "pre_close",
                "change": "change",
                "pct_chg": "pct_chg",
                "vol": "volume",
                "amount": "amount",
            },
            priority=DataPriority.HIGH,
            frequency=DataFrequency.DAILY,
            quality_rules={
                "required_fields": ["symbol", "date", "close"],
                "point_validation": {
                    "min_points": 0,
                    "max_points": 50000,
                    "point_consistency": True,
                },
                "date_validation": {
                    "format": "YYYYMMDD",
                    "business_day_only": True,
                },
            },
        )

        # 同花顺板块：板块列表（ths_index）
        definitions[DataType.THS_INDEX] = DataRegistryEntry(
            data_type=DataType.THS_INDEX,
            api_info=TushareApiInfo(
                api_name="ths_index",
                description="同花顺板块列表（概念/行业/主题等）",
                required_params=["exchange"],
                optional_params=[],
                output_fields=[
                    "ts_code",
                    "name",
                    "count",
                    "exchange",
                    "list_date",
                    "type",
                ],
                field_descriptions={
                    "ts_code": "板块代码（如 885760.TI）",
                    "name": "板块名称",
                    "count": "成分股数量",
                    "exchange": "市场（A/HK/US）",
                    "list_date": "上市日期",
                    "type": "板块类型（N/I/TH/BB 等）",
                },
                rate_limit=500,
                points_cost=1,
            ),
            standard_fields=["ts_code", "name", "count", "exchange", "list_date", "type"],
            field_mapping={  # SSOT: 保持原始字段名
                "ts_code": "ts_code",
                "name": "name",
                "count": "count",
                "exchange": "exchange",
                "list_date": "list_date",
                "type": "type",
            },
            priority=DataPriority.MEDIUM,
            frequency=DataFrequency.MONTHLY,
            quality_rules={
                "required_fields": ["ts_code", "name"],
                "date_validation": {"list_date_format": "YYYYMMDD"},
            },
        )

        # 同花顺板块：板块成分股映射（ths_member）
        definitions[DataType.THS_MEMBER] = DataRegistryEntry(
            data_type=DataType.THS_MEMBER,
            api_info=TushareApiInfo(
                api_name="ths_member",
                description="同花顺板块成分股映射（板块↔股票）",
                required_params=["ts_code"],
                optional_params=[],
                output_fields=[
                    "ts_code",
                    "con_code",
                    "con_name",
                    "weight",
                    "in_date",
                    "out_date",
                    "is_new",
                ],
                field_descriptions={
                    "ts_code": "板块代码",
                    "con_code": "成分股代码（如 000001.SZ）",
                    "con_name": "成分股名称",
                    "weight": "权重（当前可能不可用）",
                    "in_date": "纳入日期（当前可能不可用）",
                    "out_date": "剔除日期（当前可能不可用）",
                    "is_new": "是否最新（Y/N）",
                },
                rate_limit=200,
                points_cost=1,
            ),
            standard_fields=[
                "ts_code",
                "con_code",
                "con_name",
                "weight",
                "in_date",
                "out_date",
                "is_new",
            ],
            field_mapping={
                "ts_code": "ts_code",
                "con_code": "con_code",
                "con_name": "con_name",
                "weight": "weight",
                "in_date": "in_date",
                "out_date": "out_date",
                "is_new": "is_new",
            },
            priority=DataPriority.MEDIUM,
            frequency=DataFrequency.MONTHLY,
            quality_rules={
                "required_fields": ["ts_code", "con_code"],
            },
        )

        # 同花顺板块：板块日行情（ths_daily）
        definitions[DataType.THS_DAILY] = DataRegistryEntry(
            data_type=DataType.THS_DAILY,
            api_info=TushareApiInfo(
                api_name="ths_daily",
                description="同花顺板块日行情（按交易日快照）",
                required_params=["trade_date"],
                optional_params=["ts_code", "start_date", "end_date"],
                output_fields=[
                    "ts_code",
                    "trade_date",
                    "open",
                    "high",
                    "low",
                    "close",
                    "pre_close",
                    "avg_price",
                    "change",
                    "pct_change",
                    "vol",
                    "turnover_rate",
                    "total_mv",
                    "float_mv",
                ],
                field_descriptions={
                    "ts_code": "板块代码",
                    "trade_date": "交易日期",
                    "open": "开盘点位",
                    "high": "最高点位",
                    "low": "最低点位",
                    "close": "收盘点位",
                    "pre_close": "昨收点位",
                    "avg_price": "平均价",
                    "change": "涨跌点位",
                    "pct_change": "涨跌幅（%）",
                    "vol": "成交量",
                    "turnover_rate": "换手率",
                    "total_mv": "总市值",
                    "float_mv": "流通市值",
                },
                rate_limit=500,
                points_cost=1,
            ),
            standard_fields=[
                "ts_code",
                "trade_date",
                "open",
                "high",
                "low",
                "close",
                "pre_close",
                "avg_price",
                "change",
                "pct_change",
                "vol",
                "turnover_rate",
                "total_mv",
                "float_mv",
            ],
            field_mapping={  # SSOT: 保持原始字段名
                "ts_code": "ts_code",
                "trade_date": "trade_date",
                "open": "open",
                "high": "high",
                "low": "low",
                "close": "close",
                "pre_close": "pre_close",
                "avg_price": "avg_price",
                "change": "change",
                "pct_change": "pct_change",
                "vol": "vol",
                "turnover_rate": "turnover_rate",
                "total_mv": "total_mv",
                "float_mv": "float_mv",
            },
            priority=DataPriority.MEDIUM,
            frequency=DataFrequency.DAILY,
            quality_rules={
                "required_fields": ["ts_code", "trade_date", "close"],
                "date_validation": {"format": "YYYYMMDD", "business_day_only": True},
            },
        )

        # 基金数据
        definitions[DataType.FUND_DATA] = DataRegistryEntry(
            data_type=DataType.FUND_DATA,
            api_info=TushareApiInfo(
                api_name="fund_nav",
                description="公募基金净值数据",
                required_params=["ts_code"],
                optional_params=["nav_date", "start_date", "end_date"],
                output_fields=[
                    "ts_code",
                    "ann_date",
                    "nav_date",
                    "unit_nav",
                    "accum_nav",
                ],
                field_descriptions={
                    "ts_code": "基金代码",
                    "ann_date": "公告日期",
                    "nav_date": "净值日期",
                    "unit_nav": "单位净值",
                    "accum_nav": "累计净值",
                },
                rate_limit=200,
                points_cost=1,
            ),
            standard_fields=[
                "symbol",
                "ann_date",
                "nav_date",
                "unit_nav",
                "accum_nav",
            ],
            field_mapping={
                "ts_code": "symbol",
                "ann_date": "ann_date",
                "nav_date": "nav_date",
                "unit_nav": "unit_nav",
                "accum_nav": "accum_nav",
            },
            priority=DataPriority.MEDIUM,
            frequency=DataFrequency.DAILY,
            quality_rules={
                "required_fields": ["symbol", "nav_date", "unit_nav"],
                "nav_validation": {
                    "min_nav": 0.01,
                    "max_nav": 1000,
                    "nav_consistency": True,  # accum_nav >= unit_nav
                },
                "date_validation": {
                    "format": "YYYYMMDD",
                },
            },
        )

        # 新闻数据
        definitions[DataType.NEWS] = DataRegistryEntry(
            data_type=DataType.NEWS,
            api_info=TushareApiInfo(
                api_name="news",
                description="财经新闻数据",
                required_params=["src"],
                optional_params=["start_date", "end_date", "limit"],
                output_fields=[
                    "datetime",
                    "content",
                    "title",
                    "channels",
                ],
                field_descriptions={
                    "datetime": "发布时间",
                    "content": "新闻内容",
                    "title": "新闻标题",
                    "channels": "新闻渠道",
                },
                rate_limit=100,
                points_cost=2,
            ),
            standard_fields=[
                "datetime",
                "title",
                "content",
                "channels",
            ],
            field_mapping={
                "datetime": "datetime",
                "title": "title",
                "content": "content",
                "channels": "channels",
            },
            priority=DataPriority.LOW,
            frequency=DataFrequency.DAILY,
            quality_rules={
                "required_fields": ["datetime", "title"],
                "content_validation": {
                    "min_title_length": 5,
                    "max_title_length": 200,
                    "min_content_length": 10,
                },
                "datetime_validation": {
                    "format": "YYYY-MM-DD HH:MM:SS",
                },
            },
        )

        return definitions

    def initialize_all_data_types(self) -> None:
        """初始化所有预定义的数据类型"""
        logger.info("开始初始化Tushare数据类型注册表")

        initialized_count = 0
        for data_type, registry_entry in self._registry_definitions.items():
            try:
                self._governance_manager.register_tushare_data_type(registry_entry)
                initialized_count += 1
                logger.info("成功初始化数据类型 %s", data_type.value)
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                logger.error("初始化数据类型%s 失败: %s", data_type.value, e)

        logger.info(
            "Tushare数据类型初始化完成，共初始化 %s/%s 个数据类型",
            initialized_count,
            len(self._registry_definitions),
        )

    def initialize_data_type(self, data_type: DataType) -> bool:
        """初始化指定的数据类型

        Args:
            data_type: 要初始化的数据类型

        Returns:
            初始化是否成功

        """
        if data_type not in self._registry_definitions:
            logger.warning("数据类型 %s 没有预定义的注册信息", data_type.value)
            return False

        try:
            registry_entry = self._registry_definitions[data_type]
            self.governance_manager.register_tushare_data_type(registry_entry)
            logger.info("成功初始化数据类型 %s", data_type.value)
            return True
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error("初始化数据类型%s 失败: %s", data_type.value, e)
            return False

    def get_available_data_types(self) -> list[DataType]:
        """获取可用的预定义数据类型列表"""
        return list(self._registry_definitions.keys())

    def get_registry_definition(self, data_type: DataType) -> DataRegistryEntry | None:
        """获取指定数据类型的注册定义

        Args:
            data_type: 数据类型

        Returns:
            注册定义，如果不存在则返回None

        """
        return self._registry_definitions.get(data_type)
