import logging
from typing import Any

import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

# 任务8：并行优化组件（已整合到DataLoader）
from cache.safe_parallel_feature_calculator import SafeParallelFeatureCalculator
from cache.training_data_cache import TrainingDataCache
from indicators import (
    DataPreprocessing,
    FeatureEngineering,
    TechnicalIndicators,
    log_execution_time,
    safe_divide,
)

from .unified_training_engine import (
    TrainingConfig,
    TrainingMode,
    TrainingResult,
    UnifiedTrainingEngine,
)

logger = logging.getLogger(__name__)


class FundFlowTransformer(nn.Module):
    """资金流向预测的Transformer模型
    专门用于处理多维度资金数据的时序特征
    """

    def __init__(
        self,
        input_dim: int = 64,
        hidden_dim: int = 128,
        num_heads: int = 8,
        num_layers: int = 4,
        output_dim: int = 3,
    ):
        super().__init__()
        self.input_dim = input_dim
        self.hidden_dim = hidden_dim

        # 输入嵌入层
        self.input_embedding = nn.Linear(input_dim, hidden_dim)
        self.positional_encoding = nn.Parameter(torch.randn(1000, hidden_dim))

        # Transformer编码器
        encoder_layer = nn.TransformerEncoderLayer(
            d_model=hidden_dim,
            nhead=num_heads,
            dim_feedforward=hidden_dim * 4,
            dropout=0.1,
            batch_first=True,
        )
        self.transformer = nn.TransformerEncoder(encoder_layer, num_layers=num_layers)

        # 输出层
        self.output_layer = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.ReLU(),
            nn.Dropout(0.1),
            nn.Linear(hidden_dim // 2, output_dim),  # 3个输出：买入概率、卖出概率、持有概率
        )

    def forward(self, x):
        # x shape: (batch_size, seq_len, input_dim)
        batch_size, seq_len, _ = x.shape

        # 输入嵌入和位置编码
        x = self.input_embedding(x)
        x = x + self.positional_encoding[:seq_len].unsqueeze(0)

        # Transformer编码
        x = self.transformer(x)

        # 取最后一个时间步的输出
        x = x[:, -1, :]

        # 输出预测
        output = self.output_layer(x)
        return torch.softmax(output, dim=-1)


class FundDataTrainingEngine(UnifiedTrainingEngine):
    """资金数据训练引擎

    实现混合训练模式：
    1. 监督学习预训练：使用历史资金数据训练Transformer模型
    2. 强化学习微调：使用PPO在模拟环境中优化交易策略

    特点：
    - 深度集成FundBehaviorAnalyzer的专业分析能力
    - 支持多维度资金数据特征工程
    - 实现资金行为特有的评估指标
    - 提供向后兼容性
    """

    def __init__(
        self,
        config: TrainingConfig,
        trader_id: str | None = None,
        *,
        fund_analyzer: Any = None,
        data_manager: Any = None,
        trad_data_loader: Any = None,
    ):
        super().__init__(config, trader_id)

        # 训练域禁止直接依赖 trad_data/zinfra/config/news 等实现层。
        # 因此这些能力必须由上层（zservices/zinfra/consumer）在构造时注入；
        # 缺失时应 fail-fast，避免静默降级。
        if fund_analyzer is None:
            raise RuntimeError(
                "fund_analyzer is required; inject a concrete FundBehaviorAnalyzer "
                "from service layer.",
            )
        if data_manager is None:
            raise RuntimeError(
                "data_manager is required; inject a unified data manager from service layer.",
            )
        if trad_data_loader is None:
            raise RuntimeError(
                "trad_data_loader is required; inject a trad_data DataLoader from service layer.",
            )

        self.fund_analyzer = fund_analyzer
        self.data_manager = data_manager
        self.trad_data_loader = trad_data_loader
        logger.info("FundDataTrainingEngine 已接收外部注入的数据/分析依赖（训练域不直接创建实现）")

        self.parallel_feature_calc = SafeParallelFeatureCalculator()
        logger.info("已初始化并行特征计算器（2进程，loky后端，稳健模式）")

        self.data_cache = TrainingDataCache()
        logger.info("已初始化训练数据缓存（2GB上限，500项，TTL=1天，LRU策略）")

        # 模型相关
        self.transformer_model: FundFlowTransformer | None = None
        self.rl_model = None

        # 特征工程参数
        self.sequence_length = 20  # 时序长度
        self.feature_dim = 64  # 特征维度

        # 动态评估目标配置
        self.base_info_ratio = 0.32  # 基础信息比率目标（最低阈值）
        self.target_info_ratio = 0.5  # 目标信息比率（能力目标）
        self.base_win_rate = 0.52  # 基础胜率目标

        # 简化的IR评估参数（最低0.32，目标0.5）
        self.market_env_ir_map = {
            "stable": 0.45,  # 平稳市场
            "volatile": 0.32,  # 大波动市场（最低阈值）
            "trending": 0.40,  # 趋势市场
            "sideways": 0.50,  # 震荡市场
        }

        self.strategy_maturity_ir_map = {
            "mature": 0.55,  # 成熟策略
            "developing": 0.40,  # 发展中策略
            "experimental": 0.32,  # 实验性策略（最低阈值）
        }

        self.position_size_ir_map = {
            "large": 0.60,  # 高资金体量
            "medium": 0.45,  # 中等资金体量
            "small": 0.35,  # 小资金体量
        }

        logger.info(f"初始化资金数据训练引擎: {self.trader_id}")
        logger.info(
            f"评估目标: 信息比率最低{self.base_info_ratio}，"
            f"能力>{self.target_info_ratio}, 胜率>{self.base_win_rate}",
        )
        logger.info("支持动态IR评估，根据市场环境、策略成熟度、仓位体量动态调整目标")

    def prepare_training_data(
        self,
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        use_parallel: bool = True,
        use_parallel_feature: bool = True,
        **kwargs,
) -> pd.DataFrame | tuple[DataLoader, DataLoader] | tuple[tuple[DataLoader, DataLoader], pd.DataFrame]:
        """准备训练数据（任务8优化版）

        根据训练模式返回不同格式的数据：
        - 监督学习：返回(train_loader, val_loader)
        - 强化学习：返回DataFrame用于创建环境
        - 混合模式：返回两种格式的元组

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            use_parallel: 是否使用并行数据加载（默认True）
            use_parallel_feature: 是否使用并行特征计算（默认True）
        """
        logger.info(
            f"准备训练数据，模式: {self.config.mode.value}，"
            f"并行加载: {use_parallel}，并行特征: {use_parallel_feature}"
        )

        # 获取资金数据
        if symbols is None:
            symbols = ["000001", "000002", "600000", "600036"]  # 默认测试股票

        # 任务8整合：使用DataLoader的batch_load_stock_data（支持资源监控和自动降级）
        if use_parallel:
            logger.info(f"使用并行加载器加载{len(symbols)}只股票数据（DataLoader，稳健模式）")
            try:
                # 使用DataLoader的批量加载功能（2线程，资源监控，自动降级）
                load_results = self.trad_data_loader.batch_load_stock_data(
                    symbols=symbols,
                    start_date=start_date,
                    end_date=end_date,
                    max_workers=2,  # 稳健模式：2线程
                    enable_resource_monitor=True,
                    resource_threshold={"cpu": 70, "memory": 80},
                    auto_downgrade=True,
                )

                # 检查加载结果
                if load_results["success_count"] == 0:
                    raise ValueError("并行加载未获取到任何数据")

                logger.info(
                    f"并行加载完成（{load_results['mode']}模式）：成功{load_results['success_count']}只，"
                    f"失败{load_results['failed_count']}只，共{load_results['total_symbols']}只"
                )

                # 从data_manager获取合并后的数据
                combined_data = self._merge_loaded_data(symbols, start_date, end_date)

            except Exception as e:
                logger.error(f"并行加载失败: {e}，回退到顺序加载")
                combined_data = self._load_data_sequential(symbols, start_date, end_date)
        else:
            logger.info(f"使用顺序加载器加载{len(symbols)}只股票数据")
            combined_data = self._load_data_sequential(symbols, start_date, end_date)

        # 任务8：特征工程（可选并行）
        if use_parallel_feature and hasattr(self, "parallel_feature_calc"):
            logger.info("使用并行特征计算")
            try:
                processed_data = self._feature_engineering_parallel(combined_data)
            except Exception as e:
                logger.error(f"并行特征计算失败: {e}，回退到顺序计算")
                processed_data = self._feature_engineering(combined_data)
        else:
            logger.info("使用顺序特征计算")
            processed_data = self._feature_engineering(combined_data)

        if self.config.mode == TrainingMode.SUPERVISED_LEARNING:
            return self._prepare_supervised_data(processed_data)
        if self.config.mode == TrainingMode.REINFORCEMENT_LEARNING:
            return processed_data
        if self.config.mode == TrainingMode.HYBRID:
            # 混合模式：返回两种格式
            sl_data = self._prepare_supervised_data(processed_data)
            return (sl_data, processed_data)
        raise ValueError(f"不支持的训练模式: {self.config.mode}")

    def _load_data_sequential(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        """顺序加载数据（降级方案）"""
        all_fund_data = []
        for symbol in symbols:
            try:
                fund_data = self.data_manager.get_fund_data(
                    symbol=symbol, start_date=start_date, end_date=end_date
                )
                if not fund_data.empty:
                    fund_data["symbol"] = symbol
                    all_fund_data.append(fund_data)
            except Exception as e:
                logger.warning(f"获取{symbol}资金数据失败: {e}")
                continue

        if not all_fund_data:
            raise ValueError("未能获取到任何资金数据")

        combined_data = pd.concat(all_fund_data, ignore_index=True)
        logger.info(f"顺序加载完成：成功{len(all_fund_data)}只，共{len(combined_data)}条记录")
        return combined_data

    def _merge_loaded_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        """合并已加载的数据（从data_manager获取）

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            合并后的DataFrame
        """
        all_fund_data = []
        for symbol in symbols:
            try:
                fund_data = self.data_manager.get_fund_data(
                    symbol=symbol, start_date=start_date, end_date=end_date
                )
                if not fund_data.empty:
                    fund_data["symbol"] = symbol
                    all_fund_data.append(fund_data)
            except Exception as e:
                logger.warning(f"获取{symbol}资金数据失败: {e}")
                continue

        if not all_fund_data:
            raise ValueError("未能获取到任何资金数据")

        combined_data = pd.concat(all_fund_data, ignore_index=True)
        logger.info(f"数据合并完成：{len(all_fund_data)}只股票，共{len(combined_data)}条记录")
        return combined_data

    @log_execution_time
    def _feature_engineering_parallel(self, data: pd.DataFrame) -> pd.DataFrame:
        """并行特征工程（稳健版，2进程）

        将数据按symbol分组，对每只股票并行计算特征，然后合并结果。

        Args:
            data: 合并后的资金数据DataFrame

        Returns:
            计算完特征的DataFrame
        """
        logger.info("开始并行特征工程")

        # 确保数据按时间排序
        if "date" in data.columns:
            data = data.sort_values(["symbol", "date"]).reset_index(drop=True)

        # 按symbol分组
        if "symbol" not in data.columns:
            logger.warning("数据中缺少symbol列，回退到顺序计算")
            return self._feature_engineering(data)

        symbols = data["symbol"].unique()
        logger.info(f"将数据分组：{len(symbols)}只股票")

        # 检查缓存并分组
        cached_results = []
        need_calc_data = []
        need_calc_symbols = []

        for symbol in symbols:
            symbol_data = data[data["symbol"] == symbol].copy()

            # 尝试从缓存获取（基于symbol和日期范围）
            if hasattr(self, "data_cache") and self.data_cache.enabled:
                if "date" in symbol_data.columns and not symbol_data.empty:
                    start_date = str(symbol_data["date"].min())
                    end_date = str(symbol_data["date"].max())

                    cached = self.data_cache.get(
                        symbol=symbol,
                        start_date=start_date,
                        end_date=end_date,
                        feature_config={"version": "v1"},  # 简化的配置标识
                    )

                    if cached is not None and not cached.empty:
                        cached_results.append(cached)
                        logger.debug(f"缓存命中: {symbol}")
                        continue

            # 未命中缓存，需要计算
            need_calc_data.append(symbol_data)
            need_calc_symbols.append(symbol)

        logger.info(f"缓存命中: {len(cached_results)}只，需要计算: {len(need_calc_data)}只")

        # 并行计算未缓存的数据
        try:
            calculated_results = []
            if need_calc_data:
                calculated_results = self.parallel_feature_calc.calculate_features_parallel(
                    data_list=need_calc_data,
                    feature_configs=[],
                    feature_func=self._calculate_features_single_stock,
                )

                # 保存计算结果到缓存
                if hasattr(self, "data_cache") and self.data_cache.enabled:
                    for i, result in enumerate(calculated_results):
                        if i < len(need_calc_symbols) and not result.empty:
                            symbol = need_calc_symbols[i]
                            if "date" in result.columns:
                                start_date = str(result["date"].min())
                                end_date = str(result["date"].max())

                                self.data_cache.set(
                                    symbol=symbol,
                                    start_date=start_date,
                                    end_date=end_date,
                                    feature_config={"version": "v1"},
                                    data=result,
                                )

            # 合并缓存结果和计算结果
            processed_groups = cached_results + calculated_results

            # 合并结果
            if processed_groups:
                processed_data = pd.concat(processed_groups, ignore_index=True)
                logger.info(f"并行特征工程完成，特征维度: {processed_data.shape[1]}")

                # 打印缓存统计
                if hasattr(self, "data_cache"):
                    stats = self.data_cache.get_stats()
                    logger.info(
                        f"缓存统计: 命中率{stats['hit_rate']:.2%}，"
                        f"{stats['cache_items']}项，{stats['cache_size_mb']:.1f}MB"
                    )

                return processed_data
            else:
                logger.warning("并行特征计算无结果，回退到顺序计算")
                return self._feature_engineering(data)

        except Exception as e:
            logger.error(f"并行特征工程失败: {e}，回退到顺序计算")
            return self._feature_engineering(data)

    def _calculate_features_single_stock(
        self,
        data: pd.DataFrame,
        feature_configs: list[Any] | None = None,
    ) -> pd.DataFrame:
        """为单只股票计算特征（在子进程中执行）

        这个方法复制了_feature_engineering的逻辑，但针对单只股票。

        Args:
            data: 单只股票的DataFrame
            feature_configs: 特征配置（未使用，保持接口兼容）

        Returns:
            计算完特征的DataFrame
        """
        # 确保数据按时间排序
        if "date" in data.columns:
            data = data.sort_values("date").reset_index(drop=True)

        # 1. 基础资金流向特征
        if "net_flow" in data.columns:
            rolling_features = FeatureEngineering.create_rolling_features(
                data["net_flow"], windows=[5, 10, 20], features=["mean", "std", "sum"]
            )
            for col in rolling_features.columns:
                data[f"flow_{col}"] = rolling_features[col]

        # 2. 融资融券特征
        if "margin_balance" in data.columns:
            rolling_features = FeatureEngineering.create_rolling_features(
                data["margin_balance"],
                windows=[10],
            )
            data["margin_ma10"] = rolling_features.get(
                "ma_10", pd.Series(index=data.index, dtype=float)
            )

        # 3. 大宗交易特征
        if "block_trade_volume" in data.columns:
            rolling_features = FeatureEngineering.create_rolling_features(
                data["block_trade_volume"],
                windows=[5],
            )
            data["block_ma5"] = rolling_features.get(
                "ma_5", pd.Series(index=data.index, dtype=float)
            )

        # 4. 股东户数变化
        if "shareholder_count" in data.columns:
            data["shareholder_change"] = data["shareholder_count"].pct_change()

        # 5. 技术指标（如果有收盘价）
        if "close" in data.columns:
            data["rsi"] = TechnicalIndicators.calculate_rsi(data["close"], period=14)
            macd_line, signal_line, histogram = TechnicalIndicators.calculate_macd(data["close"])
            data["macd"] = macd_line
            data["macd_signal"] = signal_line
            data["macd_hist"] = histogram

            upper_band, middle_band, lower_band = TechnicalIndicators.calculate_bollinger_bands(
                data["close"], window=20, num_std=2
            )
            data["bb_upper"] = upper_band
            data["bb_middle"] = middle_band
            data["bb_lower"] = lower_band
            data["bb_width"] = safe_divide(upper_band - lower_band, middle_band)
            data["bb_position"] = safe_divide(data["close"] - lower_band, upper_band - lower_band)

        # 6. 波动率特征
        if "close" in data.columns:
            data["volatility_10"] = data["close"].pct_change().rolling(10).std()
            data["volatility_20"] = data["close"].pct_change().rolling(20).std()

        # 7. 成交量特征
        if "volume" in data.columns:
            volume_features = FeatureEngineering.create_rolling_features(
                data["volume"],
                windows=[5, 10, 20],
            )
            for col in volume_features.columns:
                data[f"volume_{col}"] = volume_features[col]

        # 8. 资金流向强度
        if "net_flow" in data.columns and "volume" in data.columns:
            data["flow_intensity"] = safe_divide(data["net_flow"], data["volume"])

        # 9. 清理NaN
        data = data.fillna(0)

        return data

    @log_execution_time
    def _feature_engineering(self, data: pd.DataFrame) -> pd.DataFrame:
        """资金数据特征工程

        使用共享工具函数进行特征工程，包括：
        1. 基础资金流向特征
        2. 技术指标特征
        3. 行为模式特征
        4. 时序统计特征
        """
        logger.info("开始资金数据特征工程")

        # 确保数据按时间排序
        if "date" in data.columns:
            data = data.sort_values(["symbol", "date"]).reset_index(drop=True)

        # 1. 基础资金流向特征 - 使用共享工具函数
        if "net_flow" in data.columns:
            # 使用FeatureEngineering创建滚动特征
            rolling_features = FeatureEngineering.create_rolling_features(
                data,
                columns=["net_flow"],
                windows=[5, 20],
                functions=["mean", "std"],
            )
            # 合并滚动特征
            for col in rolling_features.columns:
                if col not in data.columns and "net_flow" in col:
                    data[col] = rolling_features[col]

        # 2. 融资融券特征 - 使用共享工具函数
        if "margin_balance" in data.columns:
            # 计算变化率
            data["margin_change"] = data.groupby("symbol")["margin_balance"].pct_change()

            # 使用共享工具函数创建移动平均
            ma_features = TechnicalIndicators.calculate_moving_averages(
                data["margin_balance"],
                windows=[10],
            )
            data["margin_ma10"] = ma_features.get("ma_10", pd.Series(index=data.index, dtype=float))

        # 3. 大宗交易特征 - 使用安全除法
        if "block_trade_volume" in data.columns:
            data["block_trade_ratio"] = safe_divide(
                data["block_trade_volume"],
                data.get("total_volume", pd.Series(1, index=data.index)) + 1e-8,
            )

            # 使用共享工具函数创建滚动特征
            block_rolling = FeatureEngineering.create_rolling_features(
                data,
                columns=["block_trade_volume"],
                windows=[5],
                functions=["mean"],
            )
            data["block_trade_ma5"] = block_rolling.get(
                "block_trade_volume_rolling_5_mean",
                pd.Series(index=data.index, dtype=float),
            )

        # 4. 北向资金特征 - 使用共享工具函数
        if "north_flow" in data.columns:
            # 创建滚动平均和动量特征
            north_rolling = FeatureEngineering.create_rolling_features(
                data,
                columns=["north_flow"],
                windows=[3],
                functions=["mean"],
            )
            data["north_flow_ma3"] = north_rolling.get(
                "north_flow_rolling_3_mean",
                pd.Series(index=data.index, dtype=float),
            )

            # 创建滞后特征（动量）
            lag_features = FeatureEngineering.create_lag_features(
                data,
                columns=["north_flow"],
                lags=[1],
            )
            data["north_flow_momentum"] = data["north_flow"] - lag_features.get(
                "north_flow_lag_1",
                pd.Series(index=data.index, dtype=float),
            )

        # 5. 技术指标特征 - 使用共享工具函数
        if "close" in data.columns:
            # 计算RSI
            data["rsi"] = TechnicalIndicators.calculate_rsi(data["close"], period=14)

            # 计算MACD
            macd_line, signal_line, histogram = TechnicalIndicators.calculate_macd(data["close"])
            data["macd"] = macd_line
            data["macd_signal"] = signal_line
            data["macd_histogram"] = histogram

            # 计算布林带
            upper_band, middle_band, lower_band = TechnicalIndicators.calculate_bollinger_bands(
                data["close"],
            )
            data["bb_upper"] = upper_band
            data["bb_middle"] = middle_band
            data["bb_lower"] = lower_band
            data["bb_width"] = safe_divide(upper_band - lower_band, middle_band)
            data["bb_position"] = safe_divide(data["close"] - lower_band, upper_band - lower_band)

        # 6. 波动率特征 - 使用共享工具函数
        if "close" in data.columns:
            volatility_features = TechnicalIndicators.calculate_volatility(
                data["close"],
                windows=[5, 20],
                method="std",
            )
            for vol_col, vol_series in volatility_features.items():
                data[vol_col] = vol_series

        # 7. 比率特征 - 使用共享工具函数
        ratio_features = FeatureEngineering.create_ratio_features(
            data,
            numerator_cols=["net_flow", "north_flow"],
            denominator_cols=["total_volume"] if "total_volume" in data.columns else ["close"],
            suffix="ratio",
        )
        for ratio_col in ratio_features.columns:
            if ratio_col not in data.columns and "ratio" in ratio_col:
                data[ratio_col] = ratio_features[ratio_col]

        # 8. 异常值检测 - 使用共享工具函数
        if "net_flow" in data.columns:
            data["net_flow_anomaly"] = FeatureEngineering.detect_anomalies(
                data["net_flow"],
                method="zscore",
                threshold=3.0,
                window=20,
            )

        # 9. 生成标签（用于监督学习）
        data = self._generate_labels(data)

        # 10. 数据预处理 - 使用共享工具函数
        data = DataPreprocessing.handle_missing_values(data, method="forward_fill")

        logger.info(f"特征工程完成，特征维度: {data.shape[1]}")
        return data

    def _generate_labels(self, data: pd.DataFrame) -> pd.DataFrame:
        """生成训练标签

        基于未来收益率生成三分类标签：
        0: 卖出信号（未来收益率 < -2%）
        1: 持有信号（-2% <= 未来收益率 <= 2%）
        2: 买入信号（未来收益率 > 2%）
        """
        if "close" not in data.columns:
            # 如果没有价格数据，使用资金流向作为代理
            data["future_return"] = data.groupby("symbol")["net_flow"].shift(-5)  # 未来5日资金流向
        else:
            # 计算未来5日收益率
            data["future_price"] = data.groupby("symbol")["close"].shift(-5)
            data["future_return"] = (data["future_price"] - data["close"]) / data["close"]

        # 生成三分类标签
        data["label"] = 1  # 默认持有
        data.loc[data["future_return"] < -0.02, "label"] = 0  # 卖出
        data.loc[data["future_return"] > 0.02, "label"] = 2  # 买入

        return data

    def _prepare_supervised_data(self, data: pd.DataFrame) -> tuple[DataLoader, DataLoader]:
        """准备监督学习数据

        将数据转换为时序格式，创建训练和验证数据加载器
        """
        # 选择特征列
        feature_cols = [
            col
            for col in data.columns
            if col not in ["symbol", "date", "label", "future_return", "future_price"]
        ]

        X_list, y_list = [], []

        # 按股票分组创建时序数据
        for symbol in data["symbol"].unique():
            symbol_data = data[data["symbol"] == symbol].reset_index(drop=True)

            if len(symbol_data) < self.sequence_length + 5:  # 确保有足够的数据
                continue

            features = symbol_data[feature_cols].values
            labels = symbol_data["label"].values

            # 创建滑动窗口
            for i in range(len(features) - self.sequence_length - 5):
                X_list.append(features[i : i + self.sequence_length])
                y_list.append(labels[i + self.sequence_length])

        if not X_list:
            raise ValueError("无法创建时序训练数据")

        X = np.array(X_list, dtype=np.float32)
        y = np.array(y_list, dtype=np.long)

        # 调整特征维度
        if X.shape[-1] != self.feature_dim:
            # 简单的维度调整，未来可扩展
            if X.shape[-1] > self.feature_dim:
                X = X[:, :, : self.feature_dim]
            else:
                padding = np.zeros((X.shape[0], X.shape[1], self.feature_dim - X.shape[-1]))
                X = np.concatenate([X, padding], axis=-1)

        # 分割训练和验证集
        split_idx = int(len(X) * (1 - self.config.validation_split))
        X_train, X_val = X[:split_idx], X[split_idx:]
        y_train, y_val = y[:split_idx], y[split_idx:]

        # 创建数据加载器
        train_dataset = TensorDataset(torch.FloatTensor(X_train), torch.LongTensor(y_train))
        val_dataset = TensorDataset(torch.FloatTensor(X_val), torch.LongTensor(y_val))

        train_loader = DataLoader(train_dataset, batch_size=self.config.batch_size, shuffle=True)
        val_loader = DataLoader(val_dataset, batch_size=self.config.batch_size, shuffle=False)

        logger.info(f"创建监督学习数据: 训练集{len(X_train)}, 验证集{len(X_val)}")
        return train_loader, val_loader

    def create_model(self, **kwargs) -> nn.Module | Any:
        """创建模型实例

        根据训练模式创建相应的模型：
        - 监督学习：Transformer模型
        - 强化学习：PPO模型
        - 混合模式：两个模型都创建
        """
        if self.config.mode == TrainingMode.SUPERVISED_LEARNING:
            self.transformer_model = FundFlowTransformer(
                input_dim=self.feature_dim,
                hidden_dim=128,
                num_heads=8,
                num_layers=4,
                output_dim=3,
            )
            return self.transformer_model

        if self.config.mode == TrainingMode.REINFORCEMENT_LEARNING:
            # PPO模型将在环境创建后初始化
            return None

        if self.config.mode == TrainingMode.HYBRID:
            # 混合模式：创建Transformer模型，PPO模型后续创建
            self.transformer_model = FundFlowTransformer(
                input_dim=self.feature_dim,
                hidden_dim=128,
                num_heads=8,
                num_layers=4,
                output_dim=3,
            )
            return self.transformer_model

        raise ValueError(f"不支持的训练模式: {self.config.mode}")

    def _create_rl_environment(self, data: pd.DataFrame, **kwargs):
        """创建强化学习环境

        基于资金数据创建交易环境
        """
        # 这里需要实现具体的交易环境
        # 暂时返回None，后续可以扩展
        logger.info("强化学习环境创建功能待实现")

    def _execute_sl_training(
        self,
        train_loader: DataLoader[Any] | pd.DataFrame,
        val_loader: DataLoader[Any] | pd.DataFrame,
        **kwargs,
    ) -> TrainingResult:
        """执行监督学习训练

        训练Transformer模型进行资金流向预测
        """
        logger.info("开始监督学习训练")

        # 兼容：上层可能直接传入 DataFrame（满足 UnifiedTrainingEngine 契约）
        if isinstance(train_loader, pd.DataFrame) and isinstance(val_loader, pd.DataFrame):
            train_loader, val_loader = self._prepare_supervised_data(train_loader)

        if self.transformer_model is None:
            return TrainingResult(success=False, error_message="Transformer模型未初始化")

        # 设置优化器和损失函数
        optimizer = torch.optim.Adam(
            self.transformer_model.parameters(),
            lr=self.config.learning_rate,
        )
        criterion = nn.CrossEntropyLoss()

        # 训练历史
        train_losses, val_losses = [], []
        train_accs, val_accs = [], []

        best_val_acc = 0.0
        patience_counter = 0

        for epoch in range(self.config.epochs):
            # 训练阶段
            self.transformer_model.train()
            train_loss, train_correct, train_total = 0.0, 0, 0

            for batch_x, batch_y in train_loader:
                optimizer.zero_grad()
                outputs = self.transformer_model(batch_x)
                loss = criterion(outputs, batch_y)
                loss.backward()
                optimizer.step()

                train_loss += loss.item()
                _, predicted = torch.max(outputs.data, 1)
                train_total += batch_y.size(0)
                train_correct += (predicted == batch_y).sum().item()

            # 验证阶段
            self.transformer_model.eval()
            val_loss, val_correct, val_total = 0.0, 0, 0

            with torch.no_grad():
                for batch_x, batch_y in val_loader:
                    outputs = self.transformer_model(batch_x)
                    loss = criterion(outputs, batch_y)

                    val_loss += loss.item()
                    _, predicted = torch.max(outputs.data, 1)
                    val_total += batch_y.size(0)
                    val_correct += (predicted == batch_y).sum().item()

            # 计算指标
            train_acc = train_correct / train_total
            val_acc = val_correct / val_total

            train_losses.append(train_loss / len(train_loader))
            val_losses.append(val_loss / len(val_loader))
            train_accs.append(train_acc)
            val_accs.append(val_acc)

            # 早停检查
            if val_acc > best_val_acc:
                best_val_acc = val_acc
                patience_counter = 0
                if self.config.save_best_model:
                    # 保存最佳模型
                    pass
            else:
                patience_counter += 1

            if patience_counter >= self.config.early_stopping_patience:
                logger.info(f"早停触发，epoch {epoch + 1}")
                break

            if (epoch + 1) % 10 == 0:
                logger.info(
                    f"Epoch {epoch + 1}/{self.config.epochs}: "
                    f"Train Acc: {train_acc:.4f}, Val Acc: {val_acc:.4f}",
                )

        # 评估最终性能
        final_metrics: dict[str, float | str] = {
            "train_accuracy": train_accs[-1],
            "val_accuracy": val_accs[-1],
            "best_val_accuracy": best_val_acc,
            "final_train_loss": train_losses[-1],
            "final_val_loss": val_losses[-1],
        }

        training_history = {
            "train_loss": train_losses,
            "val_loss": val_losses,
            "train_accuracy": train_accs,
            "val_accuracy": val_accs,
        }

        # 动态评估指标
        market_env = self.get_market_environment_assessment()
        strategy_maturity = self.assess_strategy_maturity()
        # 假设中等仓位体量，实际使用时应该传入真实参数
        position_size = "medium"

        dynamic_ir_target = self.calculate_dynamic_ir_target(
            market_env=market_env,
            strategy_maturity=strategy_maturity,
            position_size=position_size,
            current_win_rate=best_val_acc,
        )

        # 成功标准：验证准确率达到基础胜率要求
        success = best_val_acc >= self.base_win_rate

        # 记录动态评估信息
        final_metrics["dynamic_ir_target"] = dynamic_ir_target
        final_metrics["market_environment"] = market_env
        final_metrics["strategy_maturity"] = strategy_maturity
        final_metrics["position_size_category"] = position_size

        logger.info(f"监督学习训练完成，最佳验证准确率: {best_val_acc:.4f}")

        return TrainingResult(
            success=success,
            model=self.transformer_model,
            metrics=final_metrics,
            history=training_history,
            metadata={"best_epoch": len(train_accs) - patience_counter},
        )

    def _execute_rl_training(self, **kwargs) -> TrainingResult:
        """执行强化学习训练

        使用PPO算法在交易环境中训练
        """
        logger.info("强化学习训练功能待实现")

        return TrainingResult(success=False, error_message="强化学习训练功能待实现")

    def get_market_environment_assessment(self) -> str:
        """评估当前市场环境

        返回市场环境类型：stable, volatile, trending, sideways
        """
        # 简化实现，实际应该基于市场数据分析
        return "stable"

    def assess_strategy_maturity(self) -> str:
        """评估策略成熟度

        返回策略成熟度：mature, developing, experimental
        """
        # 简化实现，实际应该基于策略历史表现
        return "developing"

    def calculate_dynamic_ir_target(
        self,
        market_env: str,
        strategy_maturity: str,
        position_size: str,
        current_win_rate: float,
    ) -> float:
        """计算动态信息比率目标

        基于市场环境、策略成熟度、仓位体量动态调整IR目标
        """
        base_ir = self.market_env_ir_map.get(market_env, 0.40)
        maturity_ir = self.strategy_maturity_ir_map.get(strategy_maturity, 0.40)
        position_ir = self.position_size_ir_map.get(position_size, 0.40)

        # 加权平均计算动态目标
        dynamic_target = base_ir * 0.4 + maturity_ir * 0.3 + position_ir * 0.3

        # 确保不低于最低阈值
        dynamic_target = max(dynamic_target, self.base_info_ratio)

        # 如果当前胜率很高，可以适当提高目标
        if current_win_rate > 0.6:
            dynamic_target = min(dynamic_target * 1.1, self.target_info_ratio)

        return round(dynamic_target, 3)

    def evaluate_model_performance(self, test_data: Any, **kwargs) -> dict[str, Any]:
        """评估模型性能

        使用资金行为特有的评估指标
        """
        if self.transformer_model is None:
            return {"error": "模型未训练"}

        # 基础评估指标
        base_metrics: dict[str, Any] = {}

        # 资金行为特有指标
        fund_specific_metrics = {
            "fund_flow_prediction_accuracy": 0.0,  # 资金流向预测准确率
            "large_flow_capture_rate": 0.0,  # 大额资金流向捕获率
            "timing_precision": 0.0,  # 时机把握精度
        }

        # 合并指标
        base_metrics.update(fund_specific_metrics)
        return base_metrics

    def save_model(self, model_path: str, **kwargs) -> bool:
        """保存模型

        保存Transformer模型和相关配置
        """
        try:
            if self.transformer_model is not None:
                torch.save(
                    {
                        "model_state_dict": self.transformer_model.state_dict(),
                        "config": self.config.__dict__,
                        "feature_dim": self.feature_dim,
                        "sequence_length": self.sequence_length,
                    },
                    model_path,
                )
                logger.info(f"模型已保存到: {model_path}")
                return True
            logger.warning("没有可保存的模型")
            return False
        except Exception as e:
            logger.error(f"保存模型失败: {e}")
            return False

    def load_model(self, model_path: str, **kwargs) -> bool:
        """加载模型

        加载预训练的Transformer模型
        """
        try:
            checkpoint = torch.load(model_path, map_location="cpu")

            # 重建模型
            self.transformer_model = FundFlowTransformer(
                input_dim=checkpoint.get("feature_dim", self.feature_dim),
                hidden_dim=128,
                num_heads=8,
                num_layers=4,
                output_dim=3,
            )

            # 加载权重
            self.transformer_model.load_state_dict(checkpoint["model_state_dict"])

            # 更新配置
            self.feature_dim = checkpoint.get("feature_dim", self.feature_dim)
            self.sequence_length = checkpoint.get("sequence_length", self.sequence_length)

            logger.info(f"模型已从 {model_path} 加载")
            return True

        except Exception as e:
            logger.error(f"加载模型失败: {e}")
            return False
