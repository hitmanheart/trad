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

import pandas as pd

from strategies.moe.feature_builder import FeatureBuilder
from strategies.stock_selector_moe import StockSelector
from zcore.market_env.feature_engineering import UnifiedMarketFeatureEngineer
from zinfra.logging.log_config import get_logger
from zinfra.persistence.unified_data_manager import get_unified_data_manager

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
        market_data: Any | None = None,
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
                returns_1d = self._calculate_returns(
                    record.selected_stocks,
                    record.timestamp,
                    1,
                    market_data=market_data,
                )
                returns_5d = self._calculate_returns(
                    record.selected_stocks,
                    record.timestamp,
                    5,
                    market_data=market_data,
                )
                returns_20d = self._calculate_returns(
                    record.selected_stocks,
                    record.timestamp,
                    20,
                    market_data=market_data,
                )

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
        *,
        market_data: Any | None = None,
    ) -> dict[str, float]:
        """计算股票收益率（真实行情，禁止模拟/随机兜底）。

        约束：
        - 缺行情/缺交易日 => 丢弃该股票的收益率，不填默认值；
        - 返回 dict 只包含“可计算”的股票，供上游质量评估与样本丢弃逻辑使用。
        """
        out: dict[str, float] = {}
        if not stock_codes:
            return out

        mgr = get_unified_data_manager()
        base_ts = pd.Timestamp(base_date).normalize()

        def _normalise_df(df: pd.DataFrame) -> pd.DataFrame:
            if df is None or not isinstance(df, pd.DataFrame) or df.empty:
                return pd.DataFrame()
            work = df.copy()
            if "date" in work.columns:
                work["date"] = pd.to_datetime(work["date"], errors="coerce")
                work = work.dropna(subset=["date"]).set_index("date")
            elif "trade_date" in work.columns:
                work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce")
                work = work.dropna(subset=["trade_date"]).set_index("trade_date")
            elif "timestamp" in work.columns:
                work["timestamp"] = pd.to_datetime(work["timestamp"], errors="coerce")
                work = work.dropna(subset=["timestamp"]).set_index("timestamp")
            else:
                if not isinstance(work.index, pd.DatetimeIndex):
                    return pd.DataFrame()

            try:
                work.index = pd.to_datetime(work.index, errors="coerce").normalize()
                work = work[~work.index.isna()]
            except Exception:
                return pd.DataFrame()

            if "close" not in work.columns:
                return pd.DataFrame()
            work["close"] = pd.to_numeric(work["close"], errors="coerce")
            work = work.dropna(subset=["close"]).sort_index()
            return work

        def _load_history(symbol: str) -> pd.DataFrame:
            # 向后/向前取更宽窗口，避免节假日导致的 offset 不足
            start = (base_ts - pd.Timedelta(days=60)).strftime("%Y-%m-%d")
            end = (base_ts + pd.Timedelta(days=max(7, int(days) + 20))).strftime("%Y-%m-%d")
            try:
                raw = mgr.get_stock_data(symbol=str(symbol), start_date=start, end_date=end)
            except Exception:
                return pd.DataFrame()
            if not isinstance(raw, pd.DataFrame):
                return pd.DataFrame()
            return _normalise_df(raw)

        for code in stock_codes:
            symbol = str(code).strip()
            if not symbol:
                continue

            df = pd.DataFrame()
            if isinstance(market_data, dict) and symbol in market_data and isinstance(
                market_data.get(symbol), pd.DataFrame
            ):
                df = _normalise_df(market_data[symbol])  # type: ignore[index]

            if df.empty:
                df = _load_history(symbol)

            if df.empty:
                continue

            try:
                pos0 = int(df.index.searchsorted(base_ts, side="left"))
            except Exception:
                continue
            if pos0 < 0 or pos0 >= len(df.index):
                continue
            pos1 = pos0 + int(days)
            if pos1 <= pos0 or pos1 >= len(df.index):
                continue

            c0 = float(df.iloc[pos0]["close"])
            c1 = float(df.iloc[pos1]["close"])
            if c0 <= 0.0:
                continue

            out[symbol] = (c1 / c0) - 1.0

        return out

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
        market_data: Any,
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
                # 跳过低质量数据（禁止用缺标签/缺行情的数据训练）
                if record.data_quality in (DataQuality.INVALID, DataQuality.LOW):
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
        market_data: Any,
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
            if not features:
                return None

            # 生成标签
            labels = self._generate_labels(stock_code, record)
            if not labels:
                return None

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
        market_data: Any,
        stock_code: str,
        timestamp: datetime,
    ) -> pd.DataFrame:
        """提取股票数据"""
        symbol = str(stock_code).strip()
        if not symbol:
            return pd.DataFrame()

        # 兼容 scheduler/服务侧注入的 dict[symbol, DataFrame] 快照形态
        if isinstance(market_data, dict) and symbol in market_data:
            df = market_data.get(symbol)
            return df if isinstance(df, pd.DataFrame) else pd.DataFrame()

        # 兼容 DataFrame：按 index 或 symbol 列过滤
        if isinstance(market_data, pd.DataFrame) and not market_data.empty:
            if symbol in market_data.index:
                try:
                    return market_data.loc[[symbol]].copy()
                except Exception:
                    return pd.DataFrame()
            if "symbol" in market_data.columns:
                try:
                    return market_data[market_data["symbol"].astype(str) == symbol].copy()
                except Exception:
                    return pd.DataFrame()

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
            # 禁止返回“看似可用”的伪特征：异常即返回空，由上游丢弃样本。
            return {}

        return features

    def _generate_labels(self, stock_code: str, record: SelectionRecord) -> dict[str, Any]:
        """生成标签（仅基于真实可计算收益；缺失则不生成该标签）。"""
        labels: dict[str, Any] = {}
        symbol = str(stock_code).strip()
        if not symbol:
            return labels

        # 收益率标签
        if LabelType.RETURN in self.label_types:
            for horizon in self.return_horizons:
                if horizon == 1 and symbol in record.returns_1d:
                    labels[f"return_{horizon}d"] = float(record.returns_1d[symbol])
                elif horizon == 5 and symbol in record.returns_5d:
                    labels[f"return_{horizon}d"] = float(record.returns_5d[symbol])
                elif horizon == 20 and symbol in record.returns_20d:
                    labels[f"return_{horizon}d"] = float(record.returns_20d[symbol])

        # 排名标签
        if LabelType.RANKING in self.label_types:
            if record.selected_stocks and symbol in record.returns_5d:
                returns_list = [
                    float(record.returns_5d[code])
                    for code in record.selected_stocks
                    if code in record.returns_5d
                ]
                if returns_list:
                    stock_return = float(record.returns_5d[symbol])
                    rank = sorted(returns_list, reverse=True).index(stock_return) + 1
                    labels["rank_in_selection"] = rank / max(1, len(returns_list))

        # 分类标签
        if LabelType.CLASSIFICATION in self.label_types:
            if symbol in record.returns_5d:
                return_5d = float(record.returns_5d[symbol])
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
        market_data: Any,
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
