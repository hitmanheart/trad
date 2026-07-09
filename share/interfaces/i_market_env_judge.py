#!/usr/bin/env python3
"""市场环境判断器抽象接口 - Share层接口定义
提供MarketEnvJudge的统一抽象接口，确保跨模块接口一致性
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Protocol

import pandas as pd

from share.types.market_environment_types import (
    MarketEnvironment,
    MarketEnvironmentScore,
    MarketEnvTraderStyle,
    MarketStateFeatures,
    SectorHeatInfo,
    TraderEnvironmentAdaptation,
)

JsonDict = dict[str, object]


class IMarketEnvJudge(Protocol):
    """市场环境判断器协议接口"""

    def judge_market_state(
        self,
        index_data: pd.DataFrame,
        *,
        sector_daily_data: pd.DataFrame | None = None,
        sector_index: pd.DataFrame | None = None,
        sector_member: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        timestamp: datetime | None = None,
    ) -> MarketEnvironmentScore:
        """判断市场状态（板块统一口径，SSOT：ths_daily/ths_index/ths_member）。"""
        ...

    def get_trader_environment_score(
        self,
        trader_type: MarketEnvTraderStyle,
        environment: MarketEnvironment | None = None,
        timestamp: datetime | None = None,
    ) -> TraderEnvironmentAdaptation:
        """获取交易员环境适应性评分

        Args:
            trader_type: 交易员类型
            environment: 市场环境（可选，不提供则使用当前环境）
            timestamp: 时间戳

        Returns:
            交易员环境适应性评分

        """
        ...

    def analyze_sector_heat(
        self,
        sector_daily_data: pd.DataFrame,
        lookback_period: int = 20,
    ) -> list[SectorHeatInfo]:
        """分析板块热度（ths_daily 口径）。"""
        ...

    def extract_market_features(
        self,
        index_data: pd.DataFrame,
        sector_daily_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        sector_index: pd.DataFrame | None = None,
    ) -> MarketStateFeatures:
        """提取市场状态特征

        Args:
            index_data: 指数数据
            sector_daily_data: 板块日行情数据（ths_daily）
            macro_data: 宏观数据
            sector_index: 板块列表（ths_index，可用于类型/名称映射）

        Returns:
            市场状态特征

        """
        ...

    def train(
        self,
        training_data: pd.DataFrame,
        features: list[str] | None = None,
        **kwargs: object,
    ) -> bool:
        """训练市场环境分类模型

        Args:
            training_data: 训练数据
            features: 特征列表
            **kwargs: 其他训练参数

        Returns:
            训练是否成功

        """
        ...

    def save_model(self, model_path: str, version: str | None = None) -> bool:
        """保存模型

        Args:
            model_path: 模型保存路径
            version: 模型版本

        Returns:
            保存是否成功

        """
        ...

    def load_model(self, model_path: str, version: str | None = None) -> bool:
        """加载模型

        Args:
            model_path: 模型路径
            version: 模型版本

        Returns:
            加载是否成功

        """
        ...

    def get_model_info(self) -> JsonDict:
        """获取模型信息

        Returns:
            模型信息字典

        """
        ...

    def is_model_trained(self) -> bool:
        """检查模型是否已训练

        Returns:
            模型是否已训练

        """
        ...


class IMarketEnvJudgeFactory(Protocol):
    """市场环境判断器工厂接口"""

    def create_market_env_judge(
        self,
        config: Mapping[str, object] | None = None,
        news_loader: object | None = None,
        entity_extractor: object | None = None,
    ) -> IMarketEnvJudge:
        """创建市场环境判断器实例

        Args:
            config: 配置参数
            news_loader: 新闻加载器
            entity_extractor: 实体提取器

        Returns:
            市场环境判断器实例

        """
        ...


class IMarketStateProvider(Protocol):
    """市场状态提供者接口"""

    def get_current_market_state(
        self,
        symbol: str | None = None,
        timestamp: datetime | None = None,
    ) -> MarketEnvironmentScore:
        """获取当前市场状态

        Args:
            symbol: 股票代码（可选）
            timestamp: 时间戳

        Returns:
            市场环境评分

        """
        ...

    def get_market_state_history(
        self,
        start_date: datetime,
        end_date: datetime,
        symbol: str | None = None,
    ) -> list[MarketEnvironmentScore]:
        """获取历史市场状态

        Args:
            start_date: 开始日期
            end_date: 结束日期
            symbol: 股票代码（可选）

        Returns:
            历史市场环境评分列表

        """
        ...

    # NOTE(SSOT): legacy "concept heat ranking / MarketEnvJudgeBase" 已移除，避免旧口径继续流入新链路。
