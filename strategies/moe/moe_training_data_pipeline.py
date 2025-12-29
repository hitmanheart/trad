#!/usr/bin/env python3
"""MoE训练数据管道

复用现有特征工程，添加历史选股结果收集器和训练样本生成器
提供统一的MoE训练数据准备接口，支持特征缓存和增量更新

核心组件：
- HistoricalSelectionCollector: 历史选股结果收集器
- TrainingSampleGenerator: 训练样本生成器
- MoEDataPipeline: MoE数据管道主类
"""

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

import numpy as np
import pandas as pd

from strategies.moe.feature_builder import FeatureBuilder
from strategies.stock_selector_moe import StockSelector
from zcore.market_env.feature_engineering import UnifiedMarketFeatureEngineer
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class DataQuality(Enum):
    """数据质量等级"""

    HIGH = "high"  # 高质量：完整、准确、及时
    MEDIUM = "medium"  # 中等质量：基本完整，可能有少量缺失
    LOW = "low"  # 低质量：数据不完整或过时
    INVALID = "invalid"  # 无效数据：不可用


class LabelType(Enum):
    """标签类型"""

    RETURN = "return"  # 收益率标签
    RANKING = "ranking"  # 排名标签
    CLASSIFICATION = "classification"  # 分类标签
    REGRESSION = "regression"  # 回归标签


@dataclass
class SelectionRecord:
    """选股记录"""

    timestamp: datetime
    trader_type: str
    selected_stocks: list[str]
    market_env: dict[str, Any]
    selection_method: str  # 'moe' or 'traditional'
    trace_id: str

    # 性能数据（后续填充）
    returns_1d: dict[str, float] = field(default_factory=dict)
    returns_5d: dict[str, float] = field(default_factory=dict)
    returns_20d: dict[str, float] = field(default_factory=dict)

    # 元数据
    data_quality: DataQuality = DataQuality.MEDIUM
    created_at: datetime = field(default_factory=datetime.utcnow)


@dataclass
class TrainingSample:
    """训练样本"""

    sample_id: str
    features: dict[str, Any]
    labels: dict[str, Any]
    metadata: dict[str, Any]

    # 审计信息
    trace_id: str
    created_at: datetime = field(default_factory=datetime.utcnow)


class HistoricalSelectionCollector:
    """历史选股结果收集器

    从StockSelector的选股历史中收集数据，
    并补充性能标签用于训练
    """

    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or {}
        self.lookback_days = self.config.get("lookback_days", 90)
        self.min_samples = self.config.get("min_samples", 100)

        # 数据缓存
        self._selection_cache: dict[str, SelectionRecord] = {}
        self._performance_cache: dict[str, dict[str, float]] = {}

        logger.info(f"历史选股结果收集器初始化完成 [回看天数: {self.lookback_days}]")

    def collect_from_selector(
        self,
        stock_selector: StockSelector,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> list[SelectionRecord]:
        """从StockSelector收集历史选股记录

        Args:
            stock_selector: 股票选择器实例
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            历史选股记录列表

        """
        logger.info("开始收集历史选股记录")

        # 设置默认时间范围
        if end_date is None:
            end_date = datetime.now()
        if start_date is None:
            start_date = end_date - timedelta(days=self.lookback_days)

        records = []

        # 从StockSelector的selection_history获取数据
        for history_item in stock_selector.selection_history:
            try:
                timestamp = datetime.fromisoformat(history_item["timestamp"])

                # 时间范围过滤
                if not (start_date <= timestamp <= end_date):
                    continue

                # 构建选股记录
                record = SelectionRecord(
                    timestamp=timestamp,
                    trader_type=history_item["trader_type"],
                    selected_stocks=history_item["selections"],
                    market_env={},  # 需要从其他源补充
                    selection_method=(
                        "moe" if history_item.get("used_moe", False) else "traditional"
                    ),
                    trace_id=history_item["trace_id"],
                )

                records.append(record)

            except Exception as e:
                logger.warning(f"处理选股历史记录失败: {e}")
                continue

        logger.info(f"收集到 {len(records)} 条历史选股记录")
        return records

    def enrich_with_performance(
        self,
        records: list[SelectionRecord],
        market_data: pd.DataFrame | None = None,
    ) -> list[SelectionRecord]:
        """为选股记录补充性能数据

        Args:
            records: 选股记录列表
            market_data: 市场数据（可选）

        Returns:
            补充了性能数据的记录列表

        """
        logger.info("开始补充选股记录的性能数据")

        enriched_records = []

        for record in records:
            try:
                # 计算选股后的收益率
                returns_1d = self._calculate_returns(record.selected_stocks, record.timestamp, 1)
                returns_5d = self._calculate_returns(record.selected_stocks, record.timestamp, 5)
                returns_20d = self._calculate_returns(record.selected_stocks, record.timestamp, 20)

                # 更新记录
                record.returns_1d = returns_1d
                record.returns_5d = returns_5d
                record.returns_20d = returns_20d

                # 评估数据质量
                record.data_quality = self._assess_data_quality(record)

                enriched_records.append(record)

            except Exception as e:
                logger.warning(f"补充性能数据失败 [trace_id={record.trace_id}]: {e}")
                # 保留原记录，但标记为低质量
                record.data_quality = DataQuality.LOW
                enriched_records.append(record)

        logger.info(f"完成 {len(enriched_records)} 条记录的性能数据补充")
        return enriched_records

    def _calculate_returns(
        self,
        stock_codes: list[str],
        base_date: datetime,
        days: int,
    ) -> dict[str, float]:
        """计算股票收益率"""
        returns = {}

        # 临时实现：生成模拟收益率
        # 实际实现需要从市场数据计算真实收益率
        for stock_code in stock_codes:
            # 使用股票代码和日期生成确定性的模拟收益率
            seed = hash(f"{stock_code}_{base_date.date()}_{days}") % 1000
            np.random.seed(seed)

            # 模拟收益率：均值0，标准差根据天数调整
            std_dev = 0.02 * np.sqrt(days)  # 年化20%波动率
            returns[stock_code] = np.random.normal(0, std_dev)

        return returns

    def _assess_data_quality(self, record: SelectionRecord) -> DataQuality:
        """评估数据质量"""
        # 检查数据完整性
        if not record.selected_stocks:
            return DataQuality.INVALID

        # 检查性能数据完整性
        if not record.returns_1d or not record.returns_5d:
            return DataQuality.LOW

        # 检查时间新鲜度
        age_days = (datetime.now() - record.timestamp).days
        if age_days > self.lookback_days * 2:
            return DataQuality.LOW

        return DataQuality.HIGH


class TrainingSampleGenerator:
    """训练样本生成器

    基于历史选股记录和特征数据生成训练样本
    支持多种标签类型和特征组合
    """

    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or {}
        self.feature_builder = FeatureBuilder(self.config.get("feature_config"))
        self.market_feature_engineer = UnifiedMarketFeatureEngineer()

        # 标签配置
        self.label_types = self.config.get("label_types", [LabelType.RETURN, LabelType.RANKING])
        self.return_horizons = self.config.get("return_horizons", [1, 5, 20])

        logger.info(f"训练样本生成器初始化完成 [标签类型: {len(self.label_types)}]")

    def generate_samples(
        self,
        selection_records: list[SelectionRecord],
        market_data: pd.DataFrame,
        trace_id: str | None = None,
    ) -> list[TrainingSample]:
        """生成训练样本

        Args:
            selection_records: 选股记录列表
            market_data: 市场数据
            trace_id: 追踪ID

        Returns:
            训练样本列表

        """
        if trace_id is None:
            trace_id = self._generate_trace_id()

        logger.info(f"开始生成训练样本 [记录数: {len(selection_records)}, trace_id: {trace_id}]")

        samples = []

        for record in selection_records:
            try:
                # 跳过低质量数据
                if record.data_quality == DataQuality.INVALID:
                    continue

                # 为每只选中的股票生成样本
                for stock_code in record.selected_stocks:
                    sample = self._generate_stock_sample(
                        stock_code,
                        record,
                        market_data,
                        trace_id,
                    )
                    if sample:
                        samples.append(sample)

            except Exception as e:
                logger.warning(f"生成样本失败 [trace_id={record.trace_id}]: {e}")
                continue

        logger.info(f"生成 {len(samples)} 个训练样本 [trace_id: {trace_id}]")
        return samples

    def _generate_stock_sample(
        self,
        stock_code: str,
        record: SelectionRecord,
        market_data: pd.DataFrame,
        trace_id: str,
    ) -> TrainingSample | None:
        """为单只股票生成训练样本"""
        try:
            # 提取股票特征
            stock_data = self._extract_stock_data(market_data, stock_code, record.timestamp)
            if stock_data.empty:
                return None

            # 构建特征
            features = self._build_features(stock_code, stock_data, record)

            # 生成标签
            labels = self._generate_labels(stock_code, record)

            # 构建元数据
            metadata = {
                "stock_code": stock_code,
                "timestamp": record.timestamp.isoformat(),
                "trader_type": record.trader_type,
                "selection_method": record.selection_method,
                "data_quality": record.data_quality.value,
                "feature_count": len(features),
                "label_count": len(labels),
            }

            # 创建训练样本
            sample = TrainingSample(
                sample_id=self._generate_sample_id(stock_code, record),
                features=features,
                labels=labels,
                metadata=metadata,
                trace_id=trace_id,
            )

            return sample

        except Exception as e:
            logger.warning(f"生成股票样本失败 [stock: {stock_code}]: {e}")
            return None

    def _extract_stock_data(
        self,
        market_data: pd.DataFrame,
        stock_code: str,
        timestamp: datetime,
    ) -> pd.DataFrame:
        """提取股票数据"""
        # 简化实现：返回股票在指定时间点的数据
        if stock_code in market_data.index:
            return market_data.loc[[stock_code]]
        return pd.DataFrame()

    def _build_features(
        self,
        stock_code: str,
        stock_data: pd.DataFrame,
        record: SelectionRecord,
    ) -> dict[str, Any]:
        """构建特征"""
        features = {}

        try:
            # 使用FeatureBuilder构建股票特征
            feature_set = self.feature_builder.build_features(
                market_data=stock_data,
                stock_code=stock_code,
                market_env=record.market_env,
                trace_id=record.trace_id,
            )

            # 转换为字典格式
            for name, value in feature_set.features.items():
                features[name] = value

            # 添加上下文特征
            features.update(
                {
                    "trader_type": record.trader_type,
                    "selection_method": record.selection_method,
                    "timestamp_hour": record.timestamp.hour,
                    "timestamp_weekday": record.timestamp.weekday(),
                }
            )

        except Exception as e:
            logger.warning(f"构建特征失败 [stock: {stock_code}]: {e}")
            # 返回基础特征
            features = {
                "stock_code_hash": hash(stock_code) % 1000,
                "trader_type": record.trader_type,
                "selection_method": record.selection_method,
            }

        return features

    def _generate_labels(self, stock_code: str, record: SelectionRecord) -> dict[str, Any]:
        """生成标签"""
        labels: dict[str, Any] = {}

        # 收益率标签
        if LabelType.RETURN in self.label_types:
            for horizon in self.return_horizons:
                if horizon == 1 and record.returns_1d:
                    labels[f"return_{horizon}d"] = record.returns_1d.get(stock_code, 0.0)
                elif horizon == 5 and record.returns_5d:
                    labels[f"return_{horizon}d"] = record.returns_5d.get(stock_code, 0.0)
                elif horizon == 20 and record.returns_20d:
                    labels[f"return_{horizon}d"] = record.returns_20d.get(stock_code, 0.0)

        # 排名标签
        if LabelType.RANKING in self.label_types:
            # 计算在选中股票中的收益率排名
            if record.returns_5d:
                returns_list = [record.returns_5d.get(code, 0.0) for code in record.selected_stocks]
                stock_return = record.returns_5d.get(stock_code, 0.0)
                rank = sorted(returns_list, reverse=True).index(stock_return) + 1
                labels["rank_in_selection"] = rank / len(record.selected_stocks)

        # 分类标签
        if LabelType.CLASSIFICATION in self.label_types:
            # 基于收益率的分类标签
            if record.returns_5d and stock_code in record.returns_5d:
                return_5d = record.returns_5d[stock_code]
                if return_5d > 0.05:  # 5%以上
                    labels["performance_class"] = "excellent"
                elif return_5d > 0.02:  # 2%-5%
                    labels["performance_class"] = "good"
                elif return_5d > -0.02:  # -2%-2%
                    labels["performance_class"] = "neutral"
                else:  # -2%以下
                    labels["performance_class"] = "poor"

        return labels

    def _generate_sample_id(self, stock_code: str, record: SelectionRecord) -> str:
        """生成样本ID"""
        content = f"{stock_code}_{record.timestamp.isoformat()}_{record.trace_id}"
        return hashlib.md5(content.encode()).hexdigest()[:16]

    def _generate_trace_id(self) -> str:
        """生成追踪ID"""
        return str(uuid.uuid4())[:8]


class MoEDataPipeline:
    """MoE数据管道主类

    整合历史选股结果收集器和训练样本生成器，
    提供统一的MoE训练数据准备接口
    """

    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or {}

        # 初始化组件
        self.selection_collector = HistoricalSelectionCollector(
            self.config.get("collector_config", {}),
        )
        self.sample_generator = TrainingSampleGenerator(
            self.config.get("generator_config", {}),
        )

        # 数据缓存
        self._pipeline_cache: dict[str, Any] = {}

        logger.info("MoE数据管道初始化完成")

    def prepare_training_data(
        self,
        stock_selector: StockSelector,
        market_data: pd.DataFrame,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        trace_id: str | None = None,
    ) -> tuple[list[TrainingSample], dict[str, Any]]:
        """准备MoE训练数据

        Args:
            stock_selector: 股票选择器实例
            market_data: 市场数据
            start_date: 开始日期
            end_date: 结束日期
            trace_id: 追踪ID

        Returns:
            (训练样本列表, 统计信息)

        """
        if trace_id is None:
            trace_id = self._generate_trace_id()

        logger.info(f"开始准备MoE训练数据 [trace_id: {trace_id}]")

        try:
            # 1. 收集历史选股记录
            selection_records = self.selection_collector.collect_from_selector(
                stock_selector,
                start_date,
                end_date,
            )

            if not selection_records:
                logger.warning("未找到历史选股记录")
                return [], {"error": "no_historical_data"}

            # 2. 补充性能数据
            enriched_records = self.selection_collector.enrich_with_performance(
                selection_records,
                market_data,
            )

            # 3. 生成训练样本
            training_samples = self.sample_generator.generate_samples(
                enriched_records,
                market_data,
                trace_id,
            )

            # 4. 生成统计信息
            stats = self._generate_statistics(enriched_records, training_samples, trace_id)

            logger.info(
                f"MoE训练数据准备完成 [样本数: {len(training_samples)}, trace_id: {trace_id}]",
            )

            return training_samples, stats

        except Exception as e:
            logger.error(f"准备MoE训练数据失败 [trace_id: {trace_id}]: {e}")
            return [], {"error": str(e), "trace_id": trace_id}

    def _generate_statistics(
        self,
        records: list[SelectionRecord],
        samples: list[TrainingSample],
        trace_id: str,
    ) -> dict[str, Any]:
        """生成统计信息"""
        records_by_method: dict[str, int] = {}
        records_by_trader_type: dict[str, int] = {}
        records_by_quality: dict[str, int] = {}
        samples_by_stock: dict[str, int] = {}
        feature_count_stats: dict[str, Any] = {}
        label_count_stats: dict[str, Any] = {}

        stats: dict[str, Any] = {
            "trace_id": trace_id,
            "timestamp": datetime.utcnow().isoformat(),
            # 记录统计
            "total_records": len(records),
            "records_by_method": records_by_method,
            "records_by_trader_type": records_by_trader_type,
            "records_by_quality": records_by_quality,
            # 样本统计
            "total_samples": len(samples),
            "samples_by_stock": samples_by_stock,
            "feature_count_stats": feature_count_stats,
            "label_count_stats": label_count_stats,
            # 时间范围
            "date_range": {
                "start": min(r.timestamp for r in records).isoformat() if records else None,
                "end": max(r.timestamp for r in records).isoformat() if records else None,
            },
        }

        # 记录统计
        for record in records:
            # 按方法统计
            method = record.selection_method
            records_by_method[method] = records_by_method.get(method, 0) + 1

            # 按交易员类型统计
            trader_type = record.trader_type
            records_by_trader_type[trader_type] = records_by_trader_type.get(trader_type, 0) + 1

            # 按质量统计
            quality = record.data_quality.value
            records_by_quality[quality] = records_by_quality.get(quality, 0) + 1

        # 样本统计
        for sample in samples:
            stock_code = sample.metadata.get("stock_code", "unknown")
            samples_by_stock[stock_code] = samples_by_stock.get(stock_code, 0) + 1

        return stats

    def _generate_trace_id(self) -> str:
        """生成追踪ID"""
        return str(uuid.uuid4())[:8]


# 工厂函数
def create_moe_data_pipeline(config: dict[str, Any] | None = None) -> MoEDataPipeline:
    """创建MoE数据管道实例"""
    return MoEDataPipeline(config)


def create_historical_selection_collector(
    config: dict[str, Any] | None = None,
) -> HistoricalSelectionCollector:
    """创建历史选股结果收集器实例"""
    return HistoricalSelectionCollector(config)


def create_training_sample_generator(
    config: dict[str, Any] | None = None,
) -> TrainingSampleGenerator:
    """创建训练样本生成器实例"""
    return TrainingSampleGenerator(config)
