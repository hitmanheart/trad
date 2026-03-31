import logging
import json
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

# RL/训练侧依赖是可选项：在“只跑计划生成/治理/CI 单测”的环境里可能缺失。
# 约束（贴近赚钱/可回放）：
# - 缺失时：StableTrader 仍需可导入、可实例化，并能基于本地 OHLCV 产生确定性信号（不触网、不隐式下载）。
# - 真正进入 RL 训练/Env 仿真时：必须显式报错，避免“静默降级”导致训练结论不可控。
try:  # pragma: no cover - depends on optional external dependency
    import gymnasium as gym  # type: ignore
    from gymnasium import spaces  # type: ignore
except Exception:  # pragma: no cover
    gym = None  # type: ignore[assignment]
    spaces = None  # type: ignore[assignment]

import numpy as np
import pandas as pd

try:  # pragma: no cover - depends on optional external dependency
    from sklearn.preprocessing import StandardScaler  # type: ignore
except Exception:  # pragma: no cover
    StandardScaler = None  # type: ignore[assignment]

try:  # pragma: no cover - depends on optional external dependency
    from stable_baselines3 import PPO  # type: ignore
    from stable_baselines3.common.evaluation import evaluate_policy  # type: ignore
except Exception:  # pragma: no cover
    PPO = Any  # type: ignore[assignment]
    evaluate_policy = None  # type: ignore[assignment]

import talib as ta
from share.contracts.model_version_contracts import RL_REWARD_MODE_FORMAL, RL_REWARD_MODE_LEGACY
from share.interfaces import ICacheManager, INewsFeatureProvider
from strategies.ai_traders.ai_base_trader import BaseEnvTrader, apply_buy_side_seat_state, attach_named_seat_state_features, build_technical_feature_snapshot, compute_named_seat_current_position_ratio, extract_named_seat_state
from strategies.ai_traders.trader_stable_observation import (
    D1_CYQ_FEATURE_NAMES,
    D1_MARKET_ENV_FEATURE_NAMES,
    D1_MARKET_ENV_PROBE_FEATURE_NAMES,
    D1_SECTOR_FEATURE_NAMES,
    D1_STOCK_BEHAVIOR_FEATURE_NAMES,
    FUNDAMENTAL_FEATURE_NAMES,
    PORTFOLIO_FEATURE_NAMES,
    TECHNICAL_FEATURE_NAMES,
    TRADING_ENV_OBSERVATION_SCHEMA_VERSION,
    build_market_env_observation_features,
    build_portfolio_observation_features,
    build_trading_env_feature_names,
    build_trading_env_feature_set_id,
    build_trading_env_observation_contract,
)
from strategies.risk.risk_manager import RiskManager

logger = logging.getLogger(__name__)


_LEARNING_FIELDS_SHADOW_FILENAME = "learning_fields_shadow.json"
def _normalize_reward_mode(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return RL_REWARD_MODE_FORMAL
    low = raw.lower()
    if low in ("log_return", "logreturn", "a1"):
        return RL_REWARD_MODE_FORMAL
    if low in ("legacy_sharpe_like", "legacy", "sharpe_like", "sharpe"):
        return RL_REWARD_MODE_LEGACY
    raise ValueError(f"unsupported_reward_mode:{raw}")


def _try_load_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _safe_iso_sort_key(manifest: dict[str, Any]) -> str:
    as_of = ""
    finished = ""
    try:
        as_of = str(manifest.get("as_of_date") or "").strip()
    except Exception:
        as_of = ""
    try:
        finished = str(manifest.get("finished_at_utc") or "").strip()
    except Exception:
        finished = ""
    if as_of or finished:
        return f"{as_of}|{finished}"
    return ""


class TradingEnv(gym.Env if gym is not None else object):
    """交易环境类，用于模拟股票交易并提供强化学习所需的状态、动作和奖励
    支持A股T+1交易规则
    """

    metadata = {"render_modes": ["human"]}

    def __init__(
        self,
        data: pd.DataFrame,
        window_size: int,
        initial_balance: float,
        trader_id: str,
        risk_manager: RiskManager | None = None,
        # 训练域需要“允许探索”，否则动态风控会在早期把预算越缩越小，导致 RL 学成几乎不交易。
        # 默认 True 以保持生产/回测既有语义不变；训练域可显式关闭以冻结动态缩放。
        enable_dynamic_risk_scaling: bool = True,
        enable_fundamental: bool = False,
        # A5: sector features（同花顺板块；由上游预先合并到 data DataFrame，不在 Env 内隐式读盘/下载）
        enable_sector_features: bool = False,
        # D1: cyq features（筹码特征；由上游预先合并到 data DataFrame，不在 Env 内隐式读盘/下载）
        enable_cyq_features: bool = False,
        # D1: market env features（大盘事实型状态编码；由上游预先合并到 data DataFrame，不在 Env 内隐式读盘/下载）
        enable_market_env_features: bool = False,
        # fix-rl-6: market12 高价值四因子 probe（隔离实验，不改正式默认主链）
        enable_market_env_probe_features: bool = False,
        # D1: stock behavior features（股性特征；由上游正式 derived 层提供）
        enable_stock_behavior_features: bool = False,
        fundamental_analyzer: Any | None = None,
        fundamental_weight: float = 0.15,
        enable_valuation_deviation: bool = False,
        valuation_deviation_detector: Any | None = None,
        # Training reward shaping (does not change trading rules; only affects RL learning signal).
        reward_mode: str = RL_REWARD_MODE_FORMAL,
        turnover_penalty_coef: float = 0.0,
        invalid_action_penalty: float = 0.0,
        # Anti-peek: window=use only current window stats; global=legacy global scaler.
        state_standardization_mode: str = "window",
    ) -> None:
        # Training-only component: make missing deps a loud error at runtime (NOT at import time).
        if gym is None or spaces is None:
            raise RuntimeError(
                "TradingEnv requires optional dependency `gymnasium` (training-only). "
                "当前环境缺失 gymnasium；计划生成/回放不应依赖 TradingEnv。"
            )
        super().__init__()

        # 处理多股票数据格式：检测是否为带前缀的列名格式
        self.data = self._process_multi_stock_data(data)
        self.window_size = window_size
        self.initial_balance = initial_balance
        self.balance = initial_balance
        self.shares_held = 0.0
        self.current_step = 0
        self.max_steps = len(self.data) - window_size - 1
        self.trader_id = trader_id
        self.purchase_dates: list[tuple[pd.Timestamp, float]] = []
        self.risk_manager = risk_manager or RiskManager()
        self.risk_params = self.risk_manager.get_trader_risk_params(self.trader_id)
        self.enable_dynamic_risk_scaling = bool(enable_dynamic_risk_scaling)
        self.performance_history: list[float] = []
        self.action_space = spaces.Discrete(3)  # 0: Hold, 1: Buy, 2: Sell

        # Reward config (training-domain knobs).
        self.reward_mode = _normalize_reward_mode(reward_mode)
        self.turnover_penalty_coef = float(turnover_penalty_coef or 0.0)
        self.invalid_action_penalty = float(invalid_action_penalty or 0.0)
        self.state_standardization_mode = str(state_standardization_mode or "window").strip() or "window"

        # 基本面分析支持（可选启用，确保向后兼容）
        self.enable_fundamental = enable_fundamental
        # 板块特征（可选启用）：默认关闭以保持向后兼容；训练/选股链路可显式开启。
        self.enable_sector_features = bool(enable_sector_features)
        self.enable_cyq_features = bool(enable_cyq_features)
        self.enable_market_env_features = bool(enable_market_env_features)
        self.enable_market_env_probe_features = bool(enable_market_env_probe_features)
        self.enable_stock_behavior_features = bool(enable_stock_behavior_features)
        self.fundamental_analyzer = fundamental_analyzer
        # `data` 为 DataFrame 时，data.get("symbol") 会返回整列 Series，不能直接作为 symbol。
        # 这里仅用于基本面缓存 key/日志；训练域通常会禁用基本面。
        self.symbol = "000001.SZ"
        try:
            if isinstance(self.data, pd.DataFrame) and "symbol" in self.data.columns:
                s = self.data["symbol"].dropna()
                if not s.empty:
                    self.symbol = str(s.iloc[-1])
        except Exception:
            self.symbol = "000001.SZ"

        # 估值偏差分析支持（可选启用）
        self.enable_valuation_deviation = enable_valuation_deviation
        self.valuation_deviation_detector = valuation_deviation_detector
        if (
            self.enable_valuation_deviation
            and self.fundamental_analyzer
            and self.valuation_deviation_detector is None
        ):
            raise ValueError(
                "enable_valuation_deviation requires valuation_deviation_detector injected"
            )

        # 基本面权重配置（支持不同交易员类型使用不同权重）
        self.fundamental_weight = max(0.0, min(0.3, fundamental_weight))  # 限制权重范围[0.0, 0.3]

        # 基于交易员类型的默认权重调整
        if trader_id and "stable" in trader_id.lower():
            self.fundamental_weight = (
                fundamental_weight if fundamental_weight != 0.15 else 0.15
            )  # StableTrader默认0.15
        elif trader_id and "opportunistic" in trader_id.lower():
            self.fundamental_weight = (
                fundamental_weight if fundamental_weight != 0.15 else 0.05
            )  # OpportunisticTrader默认0.05
        elif trader_id and ("trend" in trader_id.lower() or "explorer" in trader_id.lower()):
            self.fundamental_weight = (
                fundamental_weight if fundamental_weight != 0.15 else 0.10
            )  # 其他交易员默认0.10

        # Define feature names（技术指标特征）
        self.technical_features = list(TECHNICAL_FEATURE_NAMES)

        # Ensure technical indicator columns exist for standard (non-prefixed) OHLCV inputs.
        # Upstream pipelines may already provide these columns; only compute when missing.
        indicator_cols = self.technical_features[5:]
        if any(col not in self.data.columns for col in indicator_cols):
            self.data = self._calculate_technical_indicators_for_env(self.data)

        # 基本面特征（可选）
        self.fundamental_features: list[str] = []
        if self.enable_fundamental and self.fundamental_analyzer:
            self.fundamental_features = list(FUNDAMENTAL_FEATURE_NAMES)
            # 如果启用估值偏差分析，添加估值偏差评分特征
            if self.enable_valuation_deviation and self.valuation_deviation_detector:
                self.fundamental_features.append("valuation_deviation_score")

        # 板块特征（可选，best-effort）：缺列时创建 NaN 列避免后续访问报错
        self.sector_features: list[str] = []
        if self.enable_sector_features:
            self.sector_features = list(D1_SECTOR_FEATURE_NAMES)
            for col in self.sector_features:
                if col not in self.data.columns:
                    self.data[col] = float("nan")

        self.cyq_features: list[str] = []
        if self.enable_cyq_features:
            self.cyq_features = list(D1_CYQ_FEATURE_NAMES)
            for col in self.cyq_features:
                if col not in self.data.columns:
                    self.data[col] = float("nan")

        self.market_env_features: list[str] = []
        if self.enable_market_env_features:
            self.market_env_features = list(D1_MARKET_ENV_FEATURE_NAMES)
            for col in self.market_env_features:
                if col not in self.data.columns:
                    self.data[col] = float("nan")

        self.market_env_probe_features: list[str] = []
        if self.enable_market_env_probe_features:
            self.market_env_probe_features = list(D1_MARKET_ENV_PROBE_FEATURE_NAMES)
            for col in self.market_env_probe_features:
                if col not in self.data.columns:
                    self.data[col] = float("nan")

        self.stock_behavior_features: list[str] = []
        if self.enable_stock_behavior_features:
            self.stock_behavior_features = list(D1_STOCK_BEHAVIOR_FEATURE_NAMES)
            for col in self.stock_behavior_features:
                if col not in self.data.columns:
                    self.data[col] = float("nan")

        # 组合状态特征（训练必需，避免模型“空仓也一直 SELL”）：
        # - 人话：告诉模型自己有没有仓位、仓位占比、现金占比。
        # - 这些不属于市场数据，不参与 scaler；保持原值即可（0/1 或 0~1）。
        self.portfolio_features = list(PORTFOLIO_FEATURE_NAMES)

        # 合并所有特征（注意：feature_names 是 observation_space 的契约口径）
        self.feature_names = build_trading_env_feature_names(
            fundamental_features=self.fundamental_features,
            enable_sector_features=self.enable_sector_features,
            enable_cyq_features=self.enable_cyq_features,
            enable_market_env_features=self.enable_market_env_features,
            enable_market_env_probe_features=self.enable_market_env_probe_features,
            enable_stock_behavior_features=self.enable_stock_behavior_features,
        )

        self.observation_space = spaces.Box(
            low=-np.inf,
            high=np.inf,
            shape=(len(self.feature_names),),
            dtype=np.float32,
        )

        if StandardScaler is None:
            raise RuntimeError(
                "TradingEnv requires optional dependency `scikit-learn` (StandardScaler) (training-only). "
                "当前环境缺失 sklearn；计划生成/回放不应依赖 TradingEnv。"
            )
        self.scaler = StandardScaler()
        self._fit_scaler(self.data)
        self._window_feature_buffers: dict[str, dict[str, np.ndarray]] = {}
        self._prepare_window_feature_buffers()
        self._runtime_fast_paths: dict[str, Any] = {}
        self._prepare_runtime_fast_paths()
        self.last_action = 0

    def _process_multi_stock_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """处理多股票数据格式，将带前缀的列名转换为标准列名
        如果检测到多股票格式（如000001_open），则选择第一个股票作为主要交易标的
        """
        # 若已是标准 OHLCV 列，直接使用（避免把 pre_close 等下划线列误判为“多股票前缀列”）。
        required = {"open", "high", "low", "close", "volume"}
        if required.issubset(set(data.columns)):
            return data

        # 检测是否为多股票格式
        columns = data.columns.tolist()
        prefixed_columns = [
            col
            for col in columns
            if "_" in col
            and any(
                col.endswith(suffix)
                for suffix in [
                    "_open",
                    "_high",
                    "_low",
                    "_close",
                    "_volume",
                ]
            )
        ]

        if not prefixed_columns:
            # 标准格式，直接返回
            return data

        # 多股票格式，提取第一个股票的数据
        # 获取所有股票代码前缀
        prefixes = set()
        for col in prefixed_columns:
            if "_" in col:
                prefix = col.split("_")[0]
                prefixes.add(prefix)

        if not prefixes:
            return data

        # 选择第一个股票代码作为主要交易标的
        primary_stock = sorted(list(prefixes))[0]
        logger.info(f"检测到多股票数据格式，选择 {primary_stock} 作为主要交易标的")

        # 创建标准格式的数据
        standard_data = data.copy()

        # 基础OHLCV列映射
        basic_mappings = {
            "open": f"{primary_stock}_open",
            "high": f"{primary_stock}_high",
            "low": f"{primary_stock}_low",
            "close": f"{primary_stock}_close",
            "volume": f"{primary_stock}_volume",
        }

        # 添加基础列（强约束：不得为 OHLCV 造假；缺列必须 fail-fast）
        for standard_col, prefixed_col in basic_mappings.items():
            if prefixed_col in data.columns:
                standard_data[standard_col] = data[prefixed_col]
            else:
                raise ValueError(f"missing_required_column:{prefixed_col}")

        # 计算技术指标
        standard_data = self._calculate_technical_indicators_for_env(standard_data)
        return standard_data

    def _calculate_technical_indicators_for_env(self, df: pd.DataFrame) -> pd.DataFrame:
        """为环境数据计算技术指标"""
        try:
            close = df["close"].to_numpy(dtype=float)
            high = df["high"].to_numpy(dtype=float)
            low = df["low"].to_numpy(dtype=float)
            volume = df["volume"].to_numpy(dtype=float)

            # 移动平均线
            df["ma5"] = ta.SMA(close, timeperiod=5)
            df["ma10"] = ta.SMA(close, timeperiod=10)
            df["ma20"] = ta.SMA(close, timeperiod=20)
            df["ma60"] = ta.SMA(close, timeperiod=60)

            # MACD
            df["macd"], df["macdsignal"], df["macdhist"] = ta.MACD(close)

            # RSI
            df["rsi14"] = ta.RSI(close, timeperiod=14)

            # KDJ
            df["slowk"], df["slowd"] = ta.STOCH(high, low, close)
            df["fastj"] = 3 * df["slowk"] - 2 * df["slowd"]

            # 布林带
            df["upperband"], df["middleband"], df["lowerband"] = ta.BBANDS(close)

            # 成交量移动平均
            df["volume_ma5"] = ta.SMA(volume, timeperiod=5)
            df["volume_ma10"] = ta.SMA(volume, timeperiod=10)

            # Anti-peek（防偷窥）：禁止 bfill（用未来值填过去），否则 RL 会“看起来很会赚”但实盘必然失效。
            # 训练域允许在 warmup 期用 0 兜底；上游会通过 min_rows_required/window_size 规避过早 step。
            df = df.ffill().fillna(0.0)

            return df

        except Exception as e:
            logger.error(f"技术指标计算失败: {e}")
            # 如果计算失败，为所有技术指标列填充默认值
            technical_cols = [
                "ma5",
                "ma10",
                "ma20",
                "ma60",
                "macd",
                "macdsignal",
                "macdhist",
                "rsi14",
                "slowk",
                "slowd",
                "fastj",
                "upperband",
                "middleband",
                "lowerband",
                "volume_ma5",
                "volume_ma10",
            ]
            for col in technical_cols:
                if col not in df.columns:
                    if "volume" in col:
                        df[col] = df.get("volume", 1000000)
                    else:
                        df[col] = df.get("close", 100.0)
            return df

    def _get_fundamental_features(self):
        """获取基本面特征向量（带缓存机制）"""
        if not self.enable_fundamental or not self.fundamental_analyzer:
            return np.zeros(len(self.fundamental_features))

        # 检查缓存（5分钟有效期）
        current_time = time.time()
        cache_key = f"fundamental_{self.symbol}"

        if hasattr(self, "_fundamental_cache") and cache_key in self._fundamental_cache:
            cached_data, cache_time = self._fundamental_cache[cache_key]
            if current_time - cache_time < 300:  # 5分钟缓存
                return cached_data

        try:
            # 获取基本面数据
            fundamental_data = self.fundamental_analyzer.get_fundamental_data(self.symbol)
            if fundamental_data is not None and not fundamental_data.empty:
                # 获取估值指标
                # NOTE: analyze_valuation 的第一个参数是 financial_data（DataFrame），不能把 symbol 字符串当作 positional 传入。
                # 否则会触发 `'str' object has no attribute 'empty'` 并导致训练噪声/错误奖励。
                valuation_result = self.fundamental_analyzer.analyze_valuation(
                    financial_data=fundamental_data,
                )
                fundamental_score_result = self.fundamental_analyzer.comprehensive_analysis(
                    self.symbol,
                )

                # 构建基本面特征向量
                pe_ratio = valuation_result.get("pe_ratio", 0.0) if valuation_result else 0.0
                pb_ratio = valuation_result.get("pb_ratio", 0.0) if valuation_result else 0.0
                ps_ratio = valuation_result.get("ps_ratio", 0.0) if valuation_result else 0.0
                # comprehensive_analysis 的主评分字段为 comprehensive_score（0~100）。
                # 兼容历史键 overall_score（若未来存在旧调用方/旧结构）。
                if fundamental_score_result and isinstance(fundamental_score_result, dict):
                    fundamental_score = float(
                        fundamental_score_result.get(
                            "comprehensive_score",
                            fundamental_score_result.get("overall_score", 0.0),
                        )
                        or 0.0
                    )
                else:
                    fundamental_score = 0.0

                # 基础特征向量
                features = [pe_ratio, pb_ratio, ps_ratio, fundamental_score]

                # 如果启用估值偏差分析，添加估值偏差评分
                if self.enable_valuation_deviation and self.valuation_deviation_detector:
                    try:
                        # 获取估值数据，使用交易数据作为估值数据源
                        valuation_data = self.data.copy()
                        # 确保包含必要的估值列
                        if "pe_ratio" not in valuation_data.columns:
                            valuation_data["pe_ratio"] = pe_ratio
                        if "pb_ratio" not in valuation_data.columns:
                            valuation_data["pb_ratio"] = pb_ratio
                        if "ps_ratio" not in valuation_data.columns:
                            valuation_data["ps_ratio"] = ps_ratio

                        deviation_result = (
                            self.valuation_deviation_detector.detect_valuation_deviation(
                                symbol=self.symbol,
                                valuation_data=valuation_data,
                            )
                        )
                        valuation_deviation_score = (
                            deviation_result.get("deviation_score", 0.0)
                            if deviation_result
                            else 0.0
                        )
                        features.append(valuation_deviation_score)
                    except Exception as e:
                        # 如果估值偏差分析失败，使用默认值0.0
                        features.append(0.0)
                        logger.warning(f"估值偏差分析失败: {e}")

                features = np.array(features)
            else:
                # 如果获取失败，使用零向量
                features = np.zeros(len(self.fundamental_features))

            # 更新缓存
            if not hasattr(self, "_fundamental_cache"):
                self._fundamental_cache = {}
            self._fundamental_cache[cache_key] = (features, current_time)

            return features

        except Exception as e:
            logger.warning(f"获取基本面特征失败: {e}，使用零向量")
            return np.zeros(len(self.fundamental_features))

    def _fit_scaler(self, data: pd.DataFrame):
        """拟合特征标准化器（包含技术指标和基本面特征）"""
        # 获取技术指标特征
        technical_features = (
            data[self.technical_features].replace([np.inf, -np.inf], np.nan).fillna(0.0)
        )

        sector_features_df: pd.DataFrame | None = None
        if self.enable_sector_features and len(self.sector_features) > 0:
            try:
                sector_features_df = (
                    data[self.sector_features].replace([np.inf, -np.inf], np.nan).fillna(0.0)
                )
            except Exception:
                sector_features_df = None

        cyq_features_df: pd.DataFrame | None = None
        if self.enable_cyq_features and len(self.cyq_features) > 0:
            try:
                cyq_features_df = (
                    data[self.cyq_features].replace([np.inf, -np.inf], np.nan).fillna(0.0)
                )
            except Exception:
                cyq_features_df = None

        market_env_features_df: pd.DataFrame | None = None
        if self.enable_market_env_features and len(self.market_env_features) > 0:
            try:
                market_env_features_df = (
                    data[self.market_env_features].replace([np.inf, -np.inf], np.nan).fillna(0.0)
                )
            except Exception:
                market_env_features_df = None

        market_env_probe_features_df: pd.DataFrame | None = None
        if self.enable_market_env_probe_features and len(self.market_env_probe_features) > 0:
            try:
                market_env_probe_features_df = (
                    data[self.market_env_probe_features].replace([np.inf, -np.inf], np.nan).fillna(0.0)
                )
            except Exception:
                market_env_probe_features_df = None

        stock_behavior_features_df: pd.DataFrame | None = None
        if self.enable_stock_behavior_features and len(self.stock_behavior_features) > 0:
            try:
                stock_behavior_features_df = (
                    data[self.stock_behavior_features].replace([np.inf, -np.inf], np.nan).fillna(0.0)
                )
            except Exception:
                stock_behavior_features_df = None

        # 如果启用基本面分析，需要构建包含基本面特征的完整特征矩阵
        if (
            self.enable_fundamental
            and self.fundamental_analyzer
            and len(self.fundamental_features) > 0
        ):
            try:
                # 获取基本面特征（所有时间点使用相同的基本面数据）
                fundamental_row = self._get_fundamental_features()

                # 创建基本面特征DataFrame（所有行相同）
                fundamental_data_list = [fundamental_row.tolist()] * len(data)
                fundamental_df = pd.DataFrame(
                    fundamental_data_list,
                    columns=self.fundamental_features,
                    index=data.index,
                )

                # 合并技术指标 + 基本面 + （可选）板块特征
                parts = [technical_features, fundamental_df]
                if sector_features_df is not None:
                    parts.append(sector_features_df)
                if cyq_features_df is not None:
                    parts.append(cyq_features_df)
                if market_env_features_df is not None:
                    parts.append(market_env_features_df)
                if market_env_probe_features_df is not None:
                    parts.append(market_env_probe_features_df)
                if stock_behavior_features_df is not None:
                    parts.append(stock_behavior_features_df)
                all_features = pd.concat(parts, axis=1)
                # 关键：避免 sklearn 的 “fitted with feature names” warning
                # - fit/transform 统一用 numpy array，避免 scaler 记录 feature_names_in_
                self.scaler.fit(np.asarray(all_features, dtype=float))

            except Exception as e:
                logger.error(f"基本面特征标准化器拟合失败: {e}，仅使用技术指标")
                # 如果基本面特征处理失败，回退到：技术指标 + （可选）板块特征
                parts = [technical_features]
                if sector_features_df is not None:
                    parts.append(sector_features_df)
                if cyq_features_df is not None:
                    parts.append(cyq_features_df)
                if market_env_features_df is not None:
                    parts.append(market_env_features_df)
                if market_env_probe_features_df is not None:
                    parts.append(market_env_probe_features_df)
                if stock_behavior_features_df is not None:
                    parts.append(stock_behavior_features_df)
                self.scaler.fit(np.asarray(pd.concat(parts, axis=1), dtype=float))
        else:
            # 技术指标 + （可选）板块特征
            parts = [technical_features]
            if sector_features_df is not None:
                parts.append(sector_features_df)
            if cyq_features_df is not None:
                parts.append(cyq_features_df)
            if market_env_features_df is not None:
                parts.append(market_env_features_df)
            if market_env_probe_features_df is not None:
                parts.append(market_env_probe_features_df)
            if stock_behavior_features_df is not None:
                parts.append(stock_behavior_features_df)
            self.scaler.fit(np.asarray(pd.concat(parts, axis=1), dtype=float))

    def _build_feature_buffer(self, cols: list[str] | tuple[str, ...]) -> dict[str, np.ndarray]:
        if not cols:
            empty = np.zeros((len(self.data), 0), dtype=float)
            return {"raw": empty, "window": empty}

        frame = self.data[list(cols)].replace([np.inf, -np.inf], np.nan).astype(float)
        raw = np.asarray(frame, dtype=float)
        out = {"raw": raw}

        if str(self.state_standardization_mode).lower() in ("window", "rolling", "per_window"):
            try:
                rolling_mean = frame.rolling(window=int(self.window_size), min_periods=1).mean()
                rolling_std = frame.rolling(window=int(self.window_size), min_periods=1).std(ddof=0)
                normalized = (frame - rolling_mean) / (rolling_std + 1e-6)
                out["window"] = np.asarray(normalized, dtype=float)
            except Exception:
                out["window"] = np.asarray(raw, dtype=float)
        else:
            out["window"] = np.asarray(raw, dtype=float)
        return out

    def _prepare_window_feature_buffers(self) -> None:
        self._window_feature_buffers = {
            "technical": self._build_feature_buffer(self.technical_features),
            "sector": self._build_feature_buffer(self.sector_features),
            "cyq": self._build_feature_buffer(self.cyq_features),
            "stock_behavior": self._build_feature_buffer(self.stock_behavior_features),
        }

    def _build_raw_feature_array(self, cols: list[str] | tuple[str, ...]) -> np.ndarray:
        if not cols:
            return np.zeros((len(self.data), 0), dtype=float)
        try:
            frame = (
                self.data[list(cols)]
                .replace([np.inf, -np.inf], np.nan)
                .fillna(0.0)
                .astype(float)
            )
            return np.asarray(frame, dtype=float)
        except Exception:
            return np.zeros((len(self.data), len(cols)), dtype=float)

    def _prepare_runtime_fast_paths(self) -> None:
        close_values = np.zeros(len(self.data), dtype=float)
        try:
            if "close" in self.data.columns:
                close_series = (
                    pd.to_numeric(self.data["close"], errors="coerce")
                    .replace([np.inf, -np.inf], np.nan)
                    .fillna(0.0)
                )
                close_values = np.asarray(close_series, dtype=float)
        except Exception:
            close_values = np.zeros(len(self.data), dtype=float)

        try:
            date_values = list(self.data.index)
        except Exception:
            date_values = [pd.Timestamp.min] * int(len(self.data))

        self._runtime_fast_paths = {
            "close": close_values,
            "dates": date_values,
            "market_env": self._build_raw_feature_array(self.market_env_features),
            "market_env_probe": self._build_raw_feature_array(self.market_env_probe_features),
        }

    def _get_buffered_feature_state(self, key: str, *, end: int) -> np.ndarray:
        buf = self._window_feature_buffers.get(str(key)) if isinstance(self._window_feature_buffers, dict) else None
        if not isinstance(buf, dict):
            return np.zeros(0, dtype=float)
        arr_key = "window" if str(self.state_standardization_mode).lower() in ("window", "rolling", "per_window") else "raw"
        arr = buf.get(arr_key)
        if not isinstance(arr, np.ndarray) or arr.size == 0:
            return np.zeros(0, dtype=float)
        row_idx = max(0, min(int(end) - 1, int(arr.shape[0]) - 1))
        row = np.asarray(arr[row_idx], dtype=float)
        return np.nan_to_num(row, nan=0.0, posinf=0.0, neginf=0.0)

    def _get_cached_raw_feature_state(self, key: str, *, row_idx: int) -> np.ndarray:
        cache = self._runtime_fast_paths.get(str(key)) if isinstance(self._runtime_fast_paths, dict) else None
        if not isinstance(cache, np.ndarray) or cache.size == 0:
            return np.zeros(0, dtype=float)
        idx = max(0, min(int(row_idx), int(cache.shape[0]) - 1))
        row = np.asarray(cache[idx], dtype=float)
        return np.nan_to_num(row, nan=0.0, posinf=0.0, neginf=0.0)

    def _get_cached_close(self, row_idx: int) -> float:
        cache = self._runtime_fast_paths.get("close") if isinstance(self._runtime_fast_paths, dict) else None
        if isinstance(cache, np.ndarray) and cache.size > 0:
            idx = max(0, min(int(row_idx), int(cache.shape[0]) - 1))
            try:
                return float(cache[idx])
            except Exception:
                return 0.0
        return 0.0

    def _get_cached_trade_date(self, row_idx: int) -> pd.Timestamp:
        cache = self._runtime_fast_paths.get("dates") if isinstance(self._runtime_fast_paths, dict) else None
        if isinstance(cache, list) and cache:
            idx = max(0, min(int(row_idx), int(len(cache)) - 1))
            try:
                return pd.Timestamp(cache[idx])
            except Exception:
                return pd.Timestamp.min
        return pd.Timestamp.min

    def _get_sector_features(self, window_data: pd.DataFrame) -> np.ndarray:
        """获取板块特征向量（训练/选股上游提供列；Env 内不做读盘/下载）。"""
        if not self.enable_sector_features or len(self.sector_features) == 0:
            return np.zeros(0, dtype=float)
        try:
            cols = self.sector_features
            v = window_data[cols].iloc[-1].values.astype(float)
            if str(self.state_standardization_mode).lower() in ("window", "rolling", "per_window"):
                try:
                    m = window_data[cols].astype(float).mean(axis=0).values.astype(float)
                    s = window_data[cols].astype(float).std(axis=0, ddof=0).values.astype(float)
                    v = (v - m) / (s + 1e-6)
                except Exception:
                    v = np.nan_to_num(v, nan=0.0, posinf=0.0, neginf=0.0)
            return np.nan_to_num(v, nan=0.0, posinf=0.0, neginf=0.0)
        except Exception:
            return np.zeros(len(self.sector_features), dtype=float)

    def _get_cyq_features(self, window_data: pd.DataFrame) -> np.ndarray:
        """获取筹码特征向量（训练/计划上游提供列；Env 内不做读盘/下载）。"""
        if not self.enable_cyq_features or len(self.cyq_features) == 0:
            return np.zeros(0, dtype=float)
        try:
            cols = self.cyq_features
            v = window_data[cols].iloc[-1].values.astype(float)
            if str(self.state_standardization_mode).lower() in ("window", "rolling", "per_window"):
                try:
                    m = window_data[cols].astype(float).mean(axis=0).values.astype(float)
                    s = window_data[cols].astype(float).std(axis=0, ddof=0).values.astype(float)
                    v = (v - m) / (s + 1e-6)
                except Exception:
                    v = np.nan_to_num(v, nan=0.0, posinf=0.0, neginf=0.0)
            return np.nan_to_num(v, nan=0.0, posinf=0.0, neginf=0.0)
        except Exception:
            return np.zeros(len(self.cyq_features), dtype=float)

    def _get_market_env_features(self, window_data: pd.DataFrame) -> np.ndarray:
        """获取市场环境事实编码（raw，避免窗口标准化抹掉稳定环境状态）。"""
        if not self.enable_market_env_features or len(self.market_env_features) == 0:
            return np.zeros(0, dtype=float)
        try:
            cols = self.market_env_features
            v = window_data[cols].iloc[-1].values.astype(float)
            return np.nan_to_num(v, nan=0.0, posinf=0.0, neginf=0.0)
        except Exception:
            return np.zeros(len(self.market_env_features), dtype=float)

    def _get_market_env_probe_features(self, window_data: pd.DataFrame) -> np.ndarray:
        """获取 market12 高价值四因子（raw，隔离 probe 专用）。"""
        if not self.enable_market_env_probe_features or len(self.market_env_probe_features) == 0:
            return np.zeros(0, dtype=float)
        try:
            cols = self.market_env_probe_features
            v = window_data[cols].iloc[-1].values.astype(float)
            return np.nan_to_num(v, nan=0.0, posinf=0.0, neginf=0.0)
        except Exception:
            return np.zeros(len(self.market_env_probe_features), dtype=float)

    def _get_stock_behavior_features(self, window_data: pd.DataFrame) -> np.ndarray:
        """获取股性特征向量（上游已准备好正式 derived 列；Env 内不做读盘/下载）。"""
        if not self.enable_stock_behavior_features or len(self.stock_behavior_features) == 0:
            return np.zeros(0, dtype=float)
        try:
            cols = self.stock_behavior_features
            v = window_data[cols].iloc[-1].values.astype(float)
            return np.nan_to_num(v, nan=0.0, posinf=0.0, neginf=0.0)
        except Exception:
            return np.zeros(len(self.stock_behavior_features), dtype=float)

    def _get_portfolio_features(
        self,
        *,
        window_data: pd.DataFrame | None = None,
        close0: float | None = None,
    ) -> np.ndarray:
        """组合状态特征（不参与 scaler）。

        语义（人话）：
        - has_position：当前是否有仓位（0/1）
        - position_ratio：持仓市值 / 组合总资产（0~1）
        - cash_ratio：现金 / 组合总资产（0~1）
        - max_position_size：仓位上限（0~1，来自 risk_params.max_position_size）
        - position_room_ratio：距离仓位上限还剩多少空间（0~1）

        注意：这里使用 window_data 的最后一个 close 作为“可观测估值价”，避免用未来价。
        """
        if close0 is None:
            if isinstance(window_data, pd.DataFrame):
                try:
                    close0 = float(window_data["close"].iloc[-1]) if "close" in window_data.columns else 0.0
                except Exception:
                    close0 = 0.0
            else:
                close0 = self._get_cached_close(int(self.current_step) + int(self.window_size) - 1)

        try:
            cash = float(self.balance or 0.0)
        except Exception:
            cash = 0.0
        try:
            sh = float(self.shares_held or 0.0)
        except Exception:
            sh = 0.0

        # 与 step() 的风险控制保持一致：默认 0.8，并夹紧到 0~1。
        try:
            max_position_size = float(self.risk_params.get("max_position_size", 0.8) or 0.8)
        except Exception:
            max_position_size = 0.8
        max_position_size = float(max(0.0, min(1.0, max_position_size)))
        return build_portfolio_observation_features(
            cash=float(cash),
            shares_held=float(sh),
            close0=float(close0),
            max_position_size=float(max_position_size),
        )

    def _get_state(self):
        """获取当前状态（包含技术指标和基本面特征）"""
        end = int(self.current_step) + int(self.window_size)
        row_idx = int(end) - 1

        # 获取技术指标特征（Anti-peek：window 标准化仅使用当前窗口统计量）
        technical_state = self._get_buffered_feature_state("technical", end=end)

        # 获取基本面特征（如果启用）
        fundamental_state = self._get_fundamental_features()
        # 获取板块特征（如果启用）
        sector_state = self._get_buffered_feature_state("sector", end=end)
        cyq_state = self._get_buffered_feature_state("cyq", end=end)
        market_env_state = self._get_cached_raw_feature_state("market_env", row_idx=row_idx)
        market_env_probe_state = self._get_cached_raw_feature_state("market_env_probe", row_idx=row_idx)
        stock_behavior_state = self._get_buffered_feature_state("stock_behavior", end=end)
        # 组合状态（仓位/现金）：训练必需，避免模型不知道自己是否空仓
        portfolio_state = self._get_portfolio_features(close0=self._get_cached_close(row_idx))

        # 合并技术指标和基本面特征
        parts: list[np.ndarray] = [technical_state]
        if len(fundamental_state) > 0:
            parts.append(fundamental_state)
        if len(sector_state) > 0:
            parts.append(sector_state)
        if len(cyq_state) > 0:
            parts.append(cyq_state)
        if len(market_env_state) > 0:
            parts.append(market_env_state)
        if len(market_env_probe_state) > 0:
            parts.append(market_env_probe_state)
        if len(stock_behavior_state) > 0:
            parts.append(stock_behavior_state)
        market_state = np.concatenate(parts) if len(parts) > 1 else parts[0]
        state = np.concatenate([market_state, portfolio_state])

        # Ensure state is a 1D array with the correct number of features
        if state.ndim > 1:
            state = state.flatten()

        # Pad if necessary (should not happen with correct windowing)
        if len(state) < len(self.feature_names):
            padding = np.zeros(len(self.feature_names) - len(state))
            state = np.concatenate([state, padding])
        elif len(state) > len(self.feature_names):
            # Truncate if too long
            state = state[: len(self.feature_names)]

        # 强化学习对 NaN/inf 极其敏感：确保输入到 scaler 的 state 全部是有限数值
        state = np.nan_to_num(state, nan=0.0, posinf=0.0, neginf=0.0)

        # Standardize the state
        if str(self.state_standardization_mode).lower() in ("global", "scaler", "global_scaler", "legacy"):
            try:
                standardized_market = self.scaler.transform([market_state])
                out = np.concatenate([standardized_market[0], portfolio_state])
                return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)
            except Exception as e:
                logger.error(f"Error standardizing state: {e}")
                # Return a zero vector if scaling fails
                return np.zeros(len(self.feature_names))

        # window-mode already standardized technical_state using current window stats; keep fundamental part as-is.
        return state

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self.balance = self.initial_balance
        self.shares_held = 0
        self.current_step = 0
        self.purchase_dates = []
        self.performance_history = []
        return self._get_state(), {}

    def step(self, action):
        self.current_step += 1
        row_idx = int(self.current_step) + int(self.window_size)
        current_price = self._get_cached_close(row_idx)
        current_date = self._get_cached_trade_date(row_idx)
        reward = 0.0
        done = self.current_step >= self.max_steps
        info: dict[str, Any] = {}
        trade: dict[str, Any] | None = None

        # Apply action
        if action == 1:  # Buy
            trade = {"action": "buy", "attempted": True, "executed": False}
            # Risk control: max position size
            max_position_size = self.risk_params.get("max_position_size", 0.8)
            portfolio_value = self.balance + self.shares_held * current_price
            position_ratio = (
                (self.shares_held * current_price) / portfolio_value if portfolio_value > 0 else 0
            )

            # 关键修复：buy_ratio 不能依赖不存在的 sector_boost，否则恒为 0 导致 RL 永远不买入。
            # 语义：每次 Buy 把仓位朝 max_position_size 推进一步（step），并使用可配置的步长。
            try:
                buy_step_ratio = float(self.risk_params.get("buy_step_ratio", 0.1) or 0.1)
            except Exception:
                buy_step_ratio = 0.1
            buy_step_ratio = float(max(0.0, min(1.0, buy_step_ratio)))

            remaining = float(max(0.0, float(max_position_size) - float(position_ratio)))
            buy_ratio = float(min(remaining, buy_step_ratio))
            if buy_ratio <= 0.0:
                logger.debug("风险控制: 已达最大仓位，无法买入")
                trade["reason"] = "max_position_reached"
            else:
                target_value_to_buy = float(portfolio_value) * float(buy_ratio)
                value_to_buy = float(min(self.balance, target_value_to_buy))
                if value_to_buy <= 0.0 or current_price <= 0:
                    if float(self.balance) <= 0.0:
                        trade["reason"] = "no_cash"
                    elif float(target_value_to_buy) <= 0.0 or float(value_to_buy) <= 0.0:
                        trade["reason"] = "buy_value_zero"
                    else:
                        trade["reason"] = "invalid_price"
                else:
                    shares_to_buy = value_to_buy / current_price
                    self.balance -= shares_to_buy * current_price
                    self.shares_held += shares_to_buy
                    self.purchase_dates.append((current_date, shares_to_buy))
                    trade["executed"] = True
                    trade["shares"] = float(shares_to_buy)
                    trade["price"] = float(current_price)
                    trade["value"] = float(shares_to_buy * current_price)
                    logger.debug(
                        f"买入: {shares_to_buy:.2f}股, 价格: {current_price:.2f}, "
                        f"余额: {self.balance:.2f}, 日期: {current_date}, "
                        f"buy_ratio: {buy_ratio:.3f}",
                    )
            info["trade"] = trade

        elif action == 2:  # Sell (attempted)
            trade = {"action": "sell", "attempted": True, "executed": False}
            if float(self.shares_held) <= 0.0:
                trade["reason"] = "no_position"
            else:
                # 检查T+1规则
                earliest_purchase_date = (
                    min(d[0] for d in self.purchase_dates) if self.purchase_dates else None
                )
                if earliest_purchase_date and (current_date - earliest_purchase_date).days >= 1:
                    # 业务语义修订（fix-jiangli-1 / 123.txt）：SELL 不能被“止盈/止损命中”硬门槛拦截。
                    # 人话：真实交易里你随时可以卖出；止盈止损最多是“自动兜底卖出”，而不是禁止你主动卖。
                    #
                    # 训练语义收益：
                    # - RL 能学到完整的 BUY->HOLD->SELL 链条，避免 SELL 变成“伪动作”导致策略崩塌为无效 SELL。
                    self.balance += self.shares_held * current_price
                    trade["executed"] = True
                    trade["shares"] = float(self.shares_held)
                    trade["price"] = float(current_price)
                    trade["value"] = float(self.shares_held * current_price)
                    logger.debug(
                        f"卖出: {self.shares_held:.2f}股, 价格: {current_price:.2f}, "
                        f"余额: {self.balance:.2f}, 日期: {current_date}",
                    )
                    self.shares_held = 0
                    self.purchase_dates = []
                else:
                    trade["reason"] = "t_plus_1_blocked"
                    logger.debug(
                        f"T+1规则限制: 无法卖出，最早买入日期: {earliest_purchase_date}, "
                        f"当前日期: {current_date}",
                    )
            info["trade"] = trade

        # Update portfolio value and history
        portfolio_value = self.balance + self.shares_held * current_price
        self.performance_history.append(portfolio_value)

        # ── Reward shaping (training-domain only) ─────────────────────────────
        # Phase 0 (fix-jiangli-1): prefer "赚到钱" first; avoid step-level Sharpe that induces HOLD collapse.
        pv_prev = (
            float(self.performance_history[-2])
            if len(self.performance_history) > 1
            else float(self.initial_balance)
        )
        pv_curr = float(portfolio_value)

        mode = _normalize_reward_mode(self.reward_mode)
        if mode == RL_REWARD_MODE_FORMAL:
            eps = 1e-12
            base_reward = float(np.log(max(pv_curr, eps) / max(pv_prev, eps)))
        else:
            # Legacy: simplified Sharpe-like reward (kept for backwards compatibility / baselines).
            daily_return = (pv_curr / (pv_prev if pv_prev != 0.0 else 1.0)) - 1.0
            volatility = float(np.std(self.performance_history)) if len(self.performance_history) > 1 else 0.0
            base_reward = float(daily_return / (volatility + 1e-6))

        turnover_proxy = 1.0 if (isinstance(trade, dict) and bool(trade.get("executed"))) else 0.0
        # 无效动作（人话：点了买/卖，但被规则拦截没成交）给一个可控的小惩罚，避免模型刷“伪动作”。
        # 这属于训练域 shaping，不改变真实交易规则，只是让 RL 更快学会别做无意义动作。
        invalid_action_flag = (
            1.0
            if (
                isinstance(trade, dict)
                and bool(trade.get("attempted"))
                and (not bool(trade.get("executed")))
            )
            else 0.0
        )

        reward = (
            float(base_reward)
            - float(self.turnover_penalty_coef) * float(turnover_proxy)
            - float(self.invalid_action_penalty) * float(invalid_action_flag)
        )

        # 添加基本面因素到奖励函数（如果启用）
        if self.enable_fundamental and self.fundamental_analyzer:
            try:
                # 获取基本面评分
                fundamental_result = self.fundamental_analyzer.comprehensive_analysis(self.symbol)
                if fundamental_result:
                    # comprehensive_analysis 的主评分字段为 comprehensive_score（0~100）。
                    # 兼容历史键 overall_score（若未来存在旧调用方/旧结构）。
                    fundamental_score = float(
                        (fundamental_result.get("comprehensive_score") if isinstance(fundamental_result, dict) else None)
                        or (fundamental_result.get("overall_score") if isinstance(fundamental_result, dict) else None)
                        or 0.0
                    )
                    # 使用配置的基本面权重（支持不同交易员类型）
                    fundamental_weight = self.fundamental_weight

                    # 将基本面评分标准化到[-1, 1]范围
                    normalized_fundamental = (fundamental_score - 50) / 50  # 假设评分范围0-100

                    # 根据动作调整基本面奖励
                    # NOTE: 仅当交易真正执行（executed）时才给奖励，避免“卖出无仓位/被拦截”这类无效动作拿到正向激励。
                    executed = bool(isinstance(trade, dict) and bool(trade.get("executed")))
                    if not executed:
                        fundamental_reward = 0.0
                    elif action == 1:  # 买入动作
                        # 基本面好时买入给予正奖励，基本面差时买入给予负奖励
                        fundamental_reward = normalized_fundamental * fundamental_weight
                    elif action == 2:  # 卖出动作
                        # 基本面差时卖出给予正奖励，基本面好时卖出给予负奖励
                        fundamental_reward = -normalized_fundamental * fundamental_weight
                    else:  # 持有动作
                        # 持有时基本面影响较小
                        fundamental_reward = 0.0

                    reward += fundamental_reward

                    # 记录基本面奖励（用于调试）
                    if abs(fundamental_reward) > 0.01:  # 只记录显著的基本面奖励
                        logger.debug(
                            f"基本面奖励: {fundamental_reward:.4f}, "
                            f"基本面评分: {fundamental_score:.2f}, 动作: {action}",
                        )

            except Exception as e:
                logger.warning(f"计算基本面奖励时出错: {e}")
                # 基本面计算失败不影响主要奖励

        # Update risk manager
        if self.enable_dynamic_risk_scaling and self.current_step % 10 == 0:
            # 最小落地（T6）：把 env 的真实表现指标回灌 RiskManager，让其动态调整 max_position_size 等阈值，
            # 并刷新 self.risk_params 影响后续仓位演化。
            try:
                metrics = self.get_performance_metrics() or {}
                sharpe = float(metrics.get("risk_adjusted_return") or 0.0)
                # env 的 max_drawdown 为负数（从峰值回撤），RiskManager 口径用正数阈值比较。
                mdd = float(metrics.get("max_drawdown") or 0.0)
                self.risk_manager.update_trader_performance(
                    self.trader_id,
                    {"sharpe_ratio": sharpe, "max_drawdown": abs(mdd)},
                )
                self.risk_params = self.risk_manager.get_trader_risk_params(self.trader_id)
            except Exception as exc:  # noqa: BLE001
                logger.debug(f"风险管理更新失败（不影响训练主链路）: {exc!s}")

        if done:
            self.balance += self.shares_held * current_price
            self.shares_held = 0
            logger.info(
                f"交易结束, 最终余额: {self.balance:.2f}, "
                f"收益率: {(self.balance / self.initial_balance - 1) * 100:.2f}%",
            )

        return self._get_state(), reward, done, False, info

    def get_performance_metrics(self):
        """计算并返回关键性能指标。"""
        if not self.performance_history:
            return {
                "max_drawdown": 0.0,
                "profitability": 0.0,
                "sharpe_ratio": 0.0,
                "win_rate": 0.0,
            }

        returns = pd.Series(self.performance_history).pct_change().dropna()
        profitability = (self.performance_history[-1] / self.initial_balance) - 1
        sharpe_ratio = (
            returns.mean() / (returns.std() + 1e-6) * np.sqrt(252) if returns.std() > 0 else 0
        )

        cumulative = pd.Series(self.performance_history)
        peak = cumulative.cummax()
        drawdown = (cumulative - peak) / peak
        max_drawdown = drawdown.min()

        win_rate = (returns > 0).sum() / len(returns) if len(returns) > 0 else 0

        return {
            "profitability": profitability,
            "risk_adjusted_return": sharpe_ratio,
            "max_drawdown": max_drawdown,
            "win_rate": win_rate,
        }


class _DictCacheManager(ICacheManager):
    """最小可用的内存缓存实现（仅用于训练域隔离）。"""

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._hits = 0
        self._misses = 0

    def get(self, key: str, default: Any = None) -> Any:
        if key in self._data:
            self._hits += 1
            return self._data[key]
        self._misses += 1
        return default

    def set(
        self, key: str, value: Any, ttl: int | timedelta | None = None
    ) -> bool:
        _ = ttl  # Dict cache ignores TTL; it is for training isolation only.
        self._data[key] = value
        return True

    def delete(self, key: str) -> bool:
        return self._data.pop(key, None) is not None

    def exists(self, key: str) -> bool:
        return key in self._data

    def clear(self, pattern: str | None = None) -> int:
        if pattern is None:
            count = len(self._data)
            self._data.clear()
            return count
        return self.clear_pattern(pattern)

    def get_many(self, keys: list[str]) -> dict[str, Any]:
        return {k: self.get(k) for k in keys}

    def set_many(self, mapping: dict[str, Any], ttl: int | timedelta | None = None) -> bool:
        _ = ttl
        for k, v in mapping.items():
            self._data[k] = v
        return True

    def delete_many(self, keys: list[str]) -> int:
        deleted = 0
        for k in keys:
            if self.delete(k):
                deleted += 1
        return deleted

    def get_ttl(self, key: str) -> int | None:
        if key not in self._data:
            return None
        return -1  # never expires

    def set_ttl(self, key: str, ttl: int | timedelta) -> bool:
        _ = ttl
        return key in self._data

    def get_stats(self) -> dict[str, Any]:
        total = self._hits + self._misses
        hit_rate = (self._hits / total) if total > 0 else 0.0
        return {
            "hits": int(self._hits),
            "misses": int(self._misses),
            "hit_rate": float(hit_rate),
            "total_keys": int(len(self._data)),
            "memory_usage": 0,
            "evictions": 0,
        }

    def get_size(self) -> int:
        return int(len(self._data))

    def health_check(self) -> dict[str, Any]:
        return {"status": "healthy", "total_keys": int(len(self._data))}

    def clear_pattern(self, pattern: str) -> int:
        import fnmatch

        keys = [k for k in self._data.keys() if fnmatch.fnmatch(k, pattern)]
        for k in keys:
            self._data.pop(k, None)
        return int(len(keys))

    def get_keys(self) -> list[str]:
        return list(self._data.keys())

class StableTrader(BaseEnvTrader):
    """保守型AI交易员，优先考虑风险控制和资本保值。
    - 利用多种模型（PPO, SAC）进行训练，选择表现最稳健的模型。
    - 结合新闻和政策分析，避免在高风险时期进行交易。
    - 采用保守的止损策略，严格控制回撤。

    边界说明：
    - 当前正式 RL 夜跑主链不通过 `StableTrader` 这条历史自训练路径接入 `FundamentalAnalyzer`；
    - 本类保留的基本面相关逻辑只应视为历史研究/兼容路径，不代表当前正式 observation 口径。
    """

    def __init__(
        self,
        config: dict,
        *,
        news_feature_provider: INewsFeatureProvider | None = None,
        cache_manager: ICacheManager | None = None,
        data_loader: Any | None = None,
    ):
        """初始化保守型交易员。"""
        super().__init__(config)
        self.logger = logger
        self.cache_manager: ICacheManager = cache_manager or _DictCacheManager()
        self._data_loader = data_loader
        self.risk_manager = RiskManager()
        self.news_feature_provider = news_feature_provider
        self.enable_news_policy_features = bool(
            self.config.get("enable_news_policy_features", False)
        )
        if self.enable_news_policy_features and self.news_feature_provider is None:
            raise ValueError(
                "StableTrader requires news_feature_provider when "
                "enable_news_policy_features is True"
            )

        self.cache_dir = (self.config.get("cache", {}) or {}).get("dir", "cache")

        self.window_size = self.config.get("window_size", 30)
        self.total_timesteps = self.config.get("total_timesteps", 100000)
        self.improve_timesteps = self.config.get("improve_timesteps", 50000)
        self.risk_aversion = self.config.get("risk_aversion", 1.5)

        self.models: dict[str, PPO] = {}
        self.best_model: PPO | None = None
        self.env: TradingEnv | None = None
        self.is_trained = False
        self.stock_limit = 10

    # Alias for the production-facing contract used by trading_plan_generation_service.
    def generate_signals(self, ohlcv: pd.DataFrame, **kwargs: Any) -> dict[str, Any]:
        return self.generate_trading_signals(ohlcv, **kwargs)

    def _extract_symbol_from_ohlcv(self, ohlcv: pd.DataFrame | None) -> str | None:
        try:
            if isinstance(ohlcv, pd.DataFrame) and "symbol" in ohlcv.columns:
                s = ohlcv["symbol"].dropna()
                if not s.empty:
                    sym = str(s.iloc[-1]).strip()
                    return sym or None
        except Exception:
            return None
        return None

    def _resolve_learning_fields_candidate(self) -> dict[str, Any] | None:
        cached = getattr(self, "_learning_fields_candidate_cache", None)
        if isinstance(cached, dict):
            return dict(cached)

        runtime_dir = Path.cwd() / "runtime_data"
        runs_dir = runtime_dir / "training_runs"
        if not runs_dir.exists():
            setattr(self, "_learning_fields_candidate_cache", {})
            return None

        best: dict[str, Any] | None = None
        best_key = ""
        for manifest_path in runs_dir.glob("*/manifest.json"):
            manifest = _try_load_json_dict(manifest_path)
            if not isinstance(manifest, dict):
                continue
            if str(manifest.get("status") or "") != "completed":
                continue
            if str(manifest.get("trader_type") or "") != "stable":
                continue
            metrics = manifest.get("metrics") if isinstance(manifest.get("metrics"), dict) else {}
            quality_gate = metrics.get("quality_gate") if isinstance(metrics.get("quality_gate"), dict) else {}
            evidence_gate = metrics.get("evidence_gate") if isinstance(metrics.get("evidence_gate"), dict) else {}
            if not bool(quality_gate.get("passed")):
                continue
            if not bool(evidence_gate.get("passed")):
                continue

            meta = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
            artifact_hint = str(meta.get("learned_fields_artifact_path") or "").strip() if isinstance(meta, dict) else ""
            artifact_path = Path(artifact_hint) if artifact_hint else (manifest_path.parent / _LEARNING_FIELDS_SHADOW_FILENAME)
            if artifact_hint.startswith("/") and not artifact_path.exists():
                fallback_path = manifest_path.parent / _LEARNING_FIELDS_SHADOW_FILENAME
                if fallback_path.exists():
                    artifact_path = fallback_path
            elif artifact_path.is_absolute() and not artifact_path.exists():
                fallback_path = manifest_path.parent / _LEARNING_FIELDS_SHADOW_FILENAME
                if fallback_path.exists():
                    artifact_path = fallback_path
            if not artifact_path.is_absolute():
                artifact_path = Path.cwd() / artifact_path
            if not artifact_path.exists():
                continue

            sort_key = _safe_iso_sort_key(manifest)
            if best is None or sort_key > best_key:
                best = {
                    "run_id": str(manifest.get("run_id") or "").strip(),
                    "manifest_path": str(manifest_path.as_posix()),
                    "artifact_path": str(artifact_path.as_posix()),
                }
                best_key = sort_key

        setattr(self, "_learning_fields_candidate_cache", dict(best or {}))
        return dict(best) if isinstance(best, dict) else None

    def generate_learning_fields(self, ohlcv: pd.DataFrame, prediction: dict[str, Any] | None = None, portfolio_context: dict[str, Any] | None = None) -> dict[str, Any]:
        """读取训练产物提供的 shadow 学习建议（Phase 2.5 Train 最小读取器）。

        说明：
        - 这里只读训练 run 目录下的 `learning_fields_shadow.json`（或 manifest.metadata 指定路径）；
        - 只有 manifest 已 completed 且 `quality_gate/evidence_gate` 均通过，才允许输出学习字段；
        - 同时统一补充一份 facts-only `technical_feature_snapshot`，供训练/回放/诊断复用；
        - 若缺文件、缺 symbol、门禁未过、或字段非法，shadow 部分 fail-closed，但技术特征快照仍可 best-effort 输出。
        """
        _ = prediction
        out: dict[str, Any] = {}
        tech_snapshot = build_technical_feature_snapshot(ohlcv, portfolio_context=portfolio_context, trader_id="stable")
        if tech_snapshot:
            out["technical_feature_snapshot"] = dict(tech_snapshot)

        symbol = self._extract_symbol_from_ohlcv(ohlcv)
        if not symbol:
            return out

        cand = self._resolve_learning_fields_candidate()
        if not isinstance(cand, dict) or not cand:
            return out

        artifact_path = Path(str(cand.get("artifact_path") or ""))
        artifact = _try_load_json_dict(artifact_path)
        if not isinstance(artifact, dict):
            return out
        if str(artifact.get("mode") or "") != "shadow":
            return out
        if str(artifact.get("trader_type") or "") not in {"", "stable"}:
            return out

        by_symbol = artifact.get("symbols") if isinstance(artifact.get("symbols"), dict) else {}
        row = by_symbol.get(str(symbol)) if isinstance(by_symbol, dict) else None
        if not isinstance(row, dict):
            return out

        try:
            intended = row.get("trader_intended_target_position")
            if intended is not None:
                out["trader_intended_target_position"] = float(max(0.0, float(intended)))
        except Exception:
            pass
        try:
            urgency = row.get("urgency")
            if urgency is not None:
                out["urgency"] = float(min(1.0, max(0.0, float(urgency))))
        except Exception:
            pass

        run_id = str(cand.get("run_id") or "").strip()
        manifest_path = str(cand.get("manifest_path") or "").strip()
        if run_id:
            out["training_run_id"] = run_id
        if manifest_path:
            out["training_manifest_path"] = manifest_path
        return out

    def _extract_stable_seat_state(self, portfolio_context: dict[str, Any] | None) -> dict[str, Any] | None:
        seat_state = extract_named_seat_state(portfolio_context, "stable")
        return dict(seat_state) if isinstance(seat_state, dict) and seat_state else None

    def _apply_seat_state_to_signal(self, signal: dict[str, Any], *, portfolio_context: dict[str, Any] | None) -> dict[str, Any]:
        return apply_buy_side_seat_state(signal, portfolio_context=portfolio_context, seat_id="stable")

    def generate_trading_signals(self, data: pd.DataFrame, **kwargs: Any) -> dict[str, Any]:
        """生成交易信号（生产可用：纯本地 OHLCV、确定性、A股 long-only）。

        说明：
        - 当前实现用于 Phase B3-2 的“团队式交易计划”主链路：StableTrader 必须能基于本地
          OHLCV 产生可解释、可回放的 buy/hold 决策。
        - 不引入 NEWS/POLICY（已按业务约束设为非必要项）。
        """
        portfolio_context = kwargs.get("portfolio_context") if isinstance(kwargs.get("portfolio_context"), dict) else {}
        current_symbol_position = portfolio_context.get("current_symbol_position") if isinstance(portfolio_context.get("current_symbol_position"), dict) else {}
        if data is None or getattr(data, "empty", True):
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reasoning": "no_ohlcv"}

        if "close" not in data.columns:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reasoning": "missing_close"}

        try:
            close = data["close"].astype(float)
        except Exception:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reasoning": "close_cast_failed"}

        if len(close) < 30:
            return {"action": "hold", "position": 0.0, "confidence": 0.0, "reasoning": "insufficient_history"}

        # 简单稳定信号：偏向低波动、向上趋势。该规则必须保持确定性，供离线对照验证。
        ma_short = float(close.rolling(window=5).mean().iloc[-1])
        ma_long = float(close.rolling(window=20).mean().iloc[-1])
        last = float(close.iloc[-1])

        ret = close.pct_change().dropna()
        vol = float(ret.tail(20).std()) if len(ret) >= 20 else float(ret.std() or 0.0)
        vol = 0.0 if vol != vol else float(max(0.0, vol))  # NaN-safe

        trend_ok = bool(last > ma_long and ma_short > ma_long)
        low_vol = bool(vol <= 0.03)
        trend_strength = (ma_short / ma_long - 1.0) if ma_long > 0 else 0.0

        has_position = bool(float(current_symbol_position.get("shares_total") or 0.0) > 0.0) if isinstance(current_symbol_position, dict) else False
        shares_total = float(current_symbol_position.get("shares_total") or 0.0) if isinstance(current_symbol_position, dict) else 0.0
        sellable_shares = float(current_symbol_position.get("sellable_shares") or 0.0) if isinstance(current_symbol_position, dict) else 0.0
        locked_shares_today = float(current_symbol_position.get("locked_shares_today") or 0.0) if isinstance(current_symbol_position, dict) else 0.0
        avg_cost = float(current_symbol_position.get("avg_cost") or 0.0) if isinstance(current_symbol_position, dict) else 0.0
        seat_state = self._extract_stable_seat_state(portfolio_context)

        def _seat_num(value: Any, default: float = 0.0) -> float:
            try:
                if value is None or value == "":
                    return float(default)
                return float(value)
            except Exception:
                return float(default)

        approved_buying_power = float(max(0.0, _seat_num((seat_state or {}).get("approved_buying_power"), 0.0))) if isinstance(seat_state, dict) else 0.0
        deployable_cash = float(max(0.0, _seat_num((seat_state or {}).get("deployable_cash"), 0.0))) if isinstance(seat_state, dict) else 0.0
        reserved_cash = float(max(0.0, _seat_num((seat_state or {}).get("reserved_cash"), 0.0))) if isinstance(seat_state, dict) else 0.0
        committed_capital = float(max(0.0, _seat_num((seat_state or {}).get("committed_capital"), 0.0))) if isinstance(seat_state, dict) else 0.0
        current_market_value = float(max(0.0, shares_total * last))
        total_seat_capital = float(max(1.0, committed_capital + deployable_cash + reserved_cash, approved_buying_power, current_market_value))
        current_position_ratio = compute_named_seat_current_position_ratio(
            current_symbol_position=dict(current_symbol_position),
            seat_state=dict(seat_state or {}),
            last_price=float(last),
        )

        if has_position:
            trend_gap = float(max(0.0, (ma_long - last) / ma_long)) if ma_long > 0.0 else 0.0
            sell_conf = float(min(1.0, max(0.0, (vol - 0.02) * 12.0 + trend_gap * 18.0)))
            severe_exit = bool((not trend_ok and not low_vol) or vol >= 0.045 or trend_gap >= 0.03)
            reduce_target = float(max(0.0, min(current_position_ratio * 0.5, current_position_ratio - 0.01)))
            if sellable_shares > 0.0 and (not trend_ok or not low_vol):
                if not severe_exit and reduce_target > 0.0:
                    return attach_named_seat_state_features({
                        "action": "sell",
                        "position": float(reduce_target),
                        "confidence": float(max(0.30, sell_conf)),
                        "trader_intended_target_position": float(reduce_target),
                        "source": "stable.generate_signals",
                        "current_symbol_position": dict(current_symbol_position),
                        "seat_state_applied": True,
                        "seat_action_mode": "held_reduce",
                        "reasoning": f"held_reduce_minimal(trend_ok={trend_ok},low_vol={low_vol},vol={vol:.4f},trend_gap={trend_gap:.4f},sellable={sellable_shares:.0f},locked={locked_shares_today:.0f},current_position_ratio={current_position_ratio:.4f},reduce_target={reduce_target:.4f},avg_cost={avg_cost:.4f})",
                    }, portfolio_context=portfolio_context, seat_id="stable")
                return attach_named_seat_state_features({
                    "action": "sell",
                    "position": 0.0,
                    "confidence": float(max(0.35, sell_conf)),
                    "trader_intended_target_position": 0.0,
                    "source": "stable.generate_signals",
                    "current_symbol_position": dict(current_symbol_position),
                    "seat_state_applied": True,
                    "seat_action_mode": "held_exit",
                    "reasoning": f"held_exit_minimal(trend_ok={trend_ok},low_vol={low_vol},vol={vol:.4f},trend_gap={trend_gap:.4f},sellable={sellable_shares:.0f},locked={locked_shares_today:.0f},current_position_ratio={current_position_ratio:.4f},avg_cost={avg_cost:.4f})",
                }, portfolio_context=portfolio_context, seat_id="stable")

            base_target = float(min(0.08, float(self.config.get("position_size", 0.08))))
            add_step = float(min(0.02, max(0.01, base_target * 0.25)))
            max_additional_ratio = float(min(1.0, max(0.0, approved_buying_power / total_seat_capital))) if total_seat_capital > 0.0 else 0.0
            max_affordable_target = float(min(1.0, current_position_ratio + max_additional_ratio))
            desired_add_target = float(min(base_target, current_position_ratio + add_step, max_affordable_target))
            add_conf = float(min(1.0, max(0.0, trend_strength * 18.0 + (0.03 - vol) * 8.0)))
            if (
                trend_ok
                and low_vol
                and trend_strength >= 0.01
                and deployable_cash > 0.0
                and approved_buying_power > 0.0
                and current_position_ratio <= base_target * 0.75
                and desired_add_target > current_position_ratio + 0.01
            ):
                add_signal = self._apply_seat_state_to_signal(
                    {
                        "action": "buy",
                        "position": float(desired_add_target),
                        "confidence": float(max(0.35, add_conf)),
                        "trader_intended_target_position": float(desired_add_target),
                        "source": "stable.generate_signals",
                        "current_symbol_position": dict(current_symbol_position),
                        "last_price": float(last),
                        "reasoning": (
                            f"held_add_minimal(trend_ok={trend_ok},low_vol={low_vol},trend_strength={trend_strength:.4f},"
                            f"vol={vol:.4f},sellable={sellable_shares:.0f},locked={locked_shares_today:.0f},"
                            f"current_position_ratio={current_position_ratio:.4f},desired_target={desired_add_target:.4f},"
                            f"approved_buying_power={approved_buying_power:.2f},deployable_cash={deployable_cash:.2f},avg_cost={avg_cost:.4f})"
                        ),
                    },
                    portfolio_context=portfolio_context,
                )
                add_signal.pop("last_price", None)
                return add_signal

            return attach_named_seat_state_features({
                "action": "hold",
                "position": 0.0,
                "confidence": float(min(1.0, max(0.0, trend_strength * 10.0 + 0.3))),
                "trader_intended_target_position": float(current_position_ratio),
                "source": "stable.generate_signals",
                "current_symbol_position": dict(current_symbol_position),
                "seat_state_applied": True,
                "seat_action_mode": "held_keep",
                "reasoning": f"held_keep_minimal(trend_ok={trend_ok},low_vol={low_vol},sellable={sellable_shares:.0f},locked={locked_shares_today:.0f})",
            }, portfolio_context=portfolio_context, seat_id="stable")

        if not (trend_ok and low_vol):
            return {
                "action": "hold",
                "position": 0.0,
                "confidence": 0.0,
                "reasoning": f"filter_out(trend_ok={trend_ok},low_vol={low_vol},vol={vol:.4f})",
            }

        # 置信度：趋势强度越高、波动越低 -> 更高
        conf = float(min(1.0, max(0.0, trend_strength * 20.0 + (0.03 - vol) * 10.0)))

        # 仓位：稳定型保守配置
        pos = float(min(0.08, float(self.config.get("position_size", 0.08))))
        signal = {
            "action": "buy",
            "position": float(max(0.0, pos)),
            "confidence": float(conf),
            "expected_return": float(trend_strength),
            "risk_score": float(min(1.0, max(0.0, vol / 0.03))) if 0.03 > 0 else 0.5,
            "source": "stable.generate_signals",
            "reasoning": f"trend_up_low_vol(trend_strength={trend_strength:.4f},vol={vol:.4f})",
        }
        return self._apply_seat_state_to_signal(signal, portfolio_context=portfolio_context)

    def prepare_data(self, *args: Any, **kwargs: Any) -> pd.DataFrame:
        """准备训练数据，包括获取、计算指标和集成分析，并进行缓存。"""
        stock_code = kwargs.get("stock_code") or kwargs.get("symbol")
        start_date = kwargs.get("start_date")
        end_date = kwargs.get("end_date")
        if len(args) >= 3:
            stock_code = args[0]
            start_date = args[1]
            end_date = args[2]

        if (
            not isinstance(stock_code, str)
            or not isinstance(start_date, str)
            or not isinstance(end_date, str)
        ):
            raise ValueError("StableTrader.prepare_data requires stock_code/start_date/end_date")

        self.logger.info(f"为股票 {stock_code} 准备数据，时间范围: {start_date} 到 {end_date}")

        # 检查是否启用基本面分析来调整缓存键
        enable_fundamental = self.config.get("enable_fundamental", False)
        cache_suffix = "_with_fundamental" if enable_fundamental else "_no_fundamental"
        cache_key = f"stable_trader_data_{stock_code}_{start_date}_{end_date}{cache_suffix}"

        cached_df = self.cache_manager.get(cache_key)
        if cached_df is not None:
            self.logger.info(f"成功从缓存加载股票 {stock_code} 的数据。")
            return cached_df

        self.logger.info(f"缓存未命中，开始从 DataLoader 获取股票 {stock_code} 的数据。")
        if self._data_loader is None:
            raise ValueError("StableTrader.prepare_data requires injected data_loader (no random/mock OHLCV allowed)")

        df = None
        # Prefer common loader method names, but do not import zinfra here.
        if hasattr(self._data_loader, "load_stock_data"):
            try:
                df = self._data_loader.load_stock_data(stock_code, start_date, end_date)
            except TypeError:
                df = self._data_loader.load_stock_data(symbol=stock_code, start_date=start_date, end_date=end_date)
        elif hasattr(self._data_loader, "get_stock_data"):
            try:
                df = self._data_loader.get_stock_data(stock_code, start_date, end_date)
            except TypeError:
                df = self._data_loader.get_stock_data(symbol=stock_code, start_date=start_date, end_date=end_date)

        if df is None:
            raise ValueError("StableTrader.prepare_data data_loader returned None")

        if df.empty:
            self.logger.error(f"无法获取股票 {stock_code} 的数据。")
            raise ValueError(f"无法获取股票数据: {stock_code}")

        df = self._calculate_technical_indicators(df)
        df = self._integrate_news_policy_analysis(df, stock_code)

        # 集成基本面分析（如果启用）
        if enable_fundamental and self.fundamental_analyzer:
            df = self._integrate_fundamental_analysis(df, stock_code)
            self.logger.info(f"已为股票 {stock_code} 集成基本面分析特征")

        self.cache_manager.set(cache_key, df)
        self.logger.info(f"已将股票 {stock_code} 的处理后数据存入缓存。")
        return df

    def _calculate_technical_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算技术指标。"""
        df_copy = df.copy()
        close = df_copy["close"].to_numpy(dtype=float)
        high = df_copy["high"].to_numpy(dtype=float)
        low = df_copy["low"].to_numpy(dtype=float)
        volume = df_copy["volume"].to_numpy(dtype=float)

        df_copy["ma5"] = ta.SMA(close, timeperiod=5)
        df_copy["ma10"] = ta.SMA(close, timeperiod=10)
        df_copy["ma20"] = ta.SMA(close, timeperiod=20)
        df_copy["ma60"] = ta.SMA(close, timeperiod=60)
        df_copy["macd"], df_copy["macdsignal"], df_copy["macdhist"] = ta.MACD(
            close,
            fastperiod=12,
            slowperiod=26,
            signalperiod=9,
        )
        df_copy["rsi14"] = ta.RSI(close, timeperiod=14)
        df_copy["slowk"], df_copy["slowd"] = ta.STOCH(
            high,
            low,
            close,
        )
        df_copy["upperband"], df_copy["middleband"], df_copy["lowerband"] = ta.BBANDS(close)
        df_copy["fastj"] = 3 * df_copy["slowk"] - 2 * df_copy["slowd"]
        df_copy["volume_ma5"] = ta.SMA(volume, timeperiod=5)
        df_copy["volume_ma10"] = ta.SMA(volume, timeperiod=10)
        return df_copy.dropna()

    def _integrate_news_policy_analysis(self, df: pd.DataFrame, stock_code: str) -> pd.DataFrame:
        """集成新闻和政策分析。"""
        if not self.enable_news_policy_features:
            # 业务约束：新闻/政策暂不参与股票分析。禁用时不生成占位字段，避免误导下游。
            return df

        provider = self.news_feature_provider
        if provider is None:
            raise RuntimeError("news_feature_provider is required but missing")

        df_copy = df.copy()
        df_copy["news_impact"] = 0.0
        df_copy["policy_impact"] = 0.0

        # fail-fast：若 provider 侧未接入真实数据/计算口径，应显式失败并暴露问题。
        start = df_copy.index.min().strftime("%Y-%m-%d")
        end = df_copy.index.max().strftime("%Y-%m-%d")
        impacts = provider.get_news_policy_impact(stock_code, start, end) or {}

        for date in df_copy.index:
            key = date.strftime("%Y-%m-%d")
            row = impacts.get(key) or {}
            df_copy.at[date, "news_impact"] = float(row.get("news_impact", 0.0) or 0.0)
            df_copy.at[date, "policy_impact"] = float(row.get("policy_impact", 0.0) or 0.0)
        return df_copy

    def _integrate_fundamental_analysis(self, df: pd.DataFrame, stock_code: str) -> pd.DataFrame:
        """Optionally enrich df with fundamental features."""
        enable_fundamental = bool(self.config.get("enable_fundamental", False))
        if not enable_fundamental or self.fundamental_analyzer is None:
            return df

        df_copy = df.copy()

        fundamental_features = [
            "pe_ratio",
            "pb_ratio",
            "ps_ratio",
            "roe",
            "roa",
            "debt_ratio",
            "current_ratio",
            "quick_ratio",
            "gross_margin",
            "net_margin",
            "revenue_growth",
            "profit_growth",
            "overall_score",
        ]

        for feature in fundamental_features:
            if feature not in df_copy.columns:
                df_copy[feature] = 0.0

        for date in df_copy.index:
            try:
                fundamental_data = self.fundamental_analyzer.comprehensive_analysis(
                    stock_code,
                    date.strftime("%Y-%m-%d"),
                )
                if not fundamental_data:
                    continue

                valuation = fundamental_data.get("valuation", {})
                df_copy.at[date, "pe_ratio"] = float(valuation.get("pe_ratio", 0.0) or 0.0)
                df_copy.at[date, "pb_ratio"] = float(valuation.get("pb_ratio", 0.0) or 0.0)
                df_copy.at[date, "ps_ratio"] = float(valuation.get("ps_ratio", 0.0) or 0.0)

                financial = fundamental_data.get("financial_health", {})
                df_copy.at[date, "roe"] = float(financial.get("roe", 0.0) or 0.0)
                df_copy.at[date, "roa"] = float(financial.get("roa", 0.0) or 0.0)
                df_copy.at[date, "debt_ratio"] = float(financial.get("debt_ratio", 0.0) or 0.0)
                df_copy.at[date, "current_ratio"] = float(
                    financial.get("current_ratio", 0.0) or 0.0
                )
                df_copy.at[date, "quick_ratio"] = float(financial.get("quick_ratio", 0.0) or 0.0)

                profitability = fundamental_data.get("profitability", {})
                df_copy.at[date, "gross_margin"] = float(
                    profitability.get("gross_margin", 0.0) or 0.0
                )
                df_copy.at[date, "net_margin"] = float(profitability.get("net_margin", 0.0) or 0.0)

                growth = fundamental_data.get("growth", {})
                df_copy.at[date, "revenue_growth"] = float(growth.get("revenue_growth", 0.0) or 0.0)
                df_copy.at[date, "profit_growth"] = float(growth.get("profit_growth", 0.0) or 0.0)

                df_copy.at[date, "overall_score"] = float(
                    fundamental_data.get("overall_score", 0.0) or 0.0
                )
            except Exception as exc:  # noqa: BLE001
                self.logger.warning(f"fundamental analyzer failed for {stock_code} @ {date}: {exc}")
                pos = int(df_copy.index.get_indexer(pd.Index([date]))[0])
                if pos > 0:
                    prev_date = df_copy.index.to_list()[pos - 1]
                    for feature in fundamental_features:
                        df_copy.at[date, feature] = df_copy.at[prev_date, feature]

        self.logger.info(
            f"fundamental features added for {stock_code}: {len(fundamental_features)}"
        )
        return df_copy

    def create_environment(self, data: pd.DataFrame, **kwargs: Any) -> Any:
        """根据提供的数据创建交易环境（支持基本面分析）。"""
        symbol = kwargs.get("symbol") or kwargs.get("stock_code")
        # 获取基本面分析配置
        enable_fundamental = self.config.get(
            "enable_fundamental",
            False,
        )  # 历史自训练路径默认关闭基本面，避免误读为正式 RL 主链配置
        fundamental_weight = self.config.get(
            "fundamental_weight",
            0.15,
        )  # StableTrader默认权重0.15

        # 创建交易环境，传入基本面分析支持
        env = TradingEnv(
            data=data,
            window_size=self.window_size,
            initial_balance=self.config.get("initial_balance", 1000000),
            trader_id=self.config.get("trader_id", "stable_trader_01"),
            risk_manager=self.risk_manager,
            enable_fundamental=enable_fundamental,
            fundamental_analyzer=self.fundamental_analyzer if enable_fundamental else None,
            fundamental_weight=fundamental_weight,
        )
        self.env = env

        if enable_fundamental and self.fundamental_analyzer:
            self.logger.info(f"交易环境创建成功（已启用基本面分析，股票代码: {symbol}）。")
        else:
            self.logger.info("交易环境创建成功（未启用基本面分析）。")

        return env

    def train_model(self, data: pd.DataFrame, **kwargs: Any) -> PPO | None:
        """训练模型，并选择最佳模型（针对基本面特征优化）。"""
        symbol = kwargs.get("symbol") or kwargs.get("stock_code")
        if self.env is None:
            self.create_environment(data, symbol=symbol)
        assert self.env is not None

        # 检查是否启用基本面分析来调整训练参数
        enable_fundamental = self.config.get("enable_fundamental", False)

        # 基于基本面特征调整训练参数
        if enable_fundamental:
            # 基本面特征需要更多训练步数来学习复杂模式
            base_timesteps = self.config.get("total_timesteps", 150000)  # 增加到15万步
            learning_rate = 3e-4  # 稍微降低学习率以更好学习基本面特征
            self.logger.info(
                f"启用基本面分析，使用增强训练参数: {base_timesteps} 步数, 学习率 {learning_rate}",
            )
        else:
            base_timesteps = self.config.get("total_timesteps", 100000)  # 标准10万步
            learning_rate = 3e-4
            self.logger.info(
                f"未启用基本面分析，使用标准训练参数: {base_timesteps} 步数",
            )

        self.logger.info("开始训练 PPO 模型...")
        ppo_model = PPO(
            "MlpPolicy",
            self.env,
            verbose=0,
            learning_rate=learning_rate,
            n_steps=2048,  # 保守型交易员使用较大的批次
            batch_size=64,
            n_epochs=10,
            gamma=0.99,  # 重视长期回报
            gae_lambda=0.95,
            clip_range=0.2,
            ent_coef=0.01,  # 适度探索
        )
        ppo_model.learn(total_timesteps=base_timesteps)
        self.models["ppo"] = ppo_model

        self.logger.info("开始训练第二个PPO模型作为备选...")
        ppo2_model = PPO(
            "MlpPolicy",
            self.env,
            verbose=0,
            learning_rate=learning_rate * 0.8,  # 稍微不同的学习率
            n_steps=2048,
            batch_size=64,
            n_epochs=10,
            gamma=0.99,
            gae_lambda=0.95,
            clip_range=0.2,
            ent_coef=0.005,  # 更保守的探索
        )
        ppo2_model.learn(total_timesteps=base_timesteps)
        self.models["ppo2"] = ppo2_model

        self.logger.info("评估模型以选择最佳模型...")
        # 增加评估轮数以更准确评估基本面模型
        eval_episodes = 10 if enable_fundamental else 5
        ppo_mean_reward, ppo_std_reward = evaluate_policy(
            self.models["ppo"],
            self.env,
            n_eval_episodes=eval_episodes,
            return_episode_rewards=False,
        )
        ppo2_mean_reward, ppo2_std_reward = evaluate_policy(
            self.models["ppo2"],
            self.env,
            n_eval_episodes=eval_episodes,
            return_episode_rewards=False,
        )

        self.logger.info(f"PPO 模型平均奖励: {ppo_mean_reward:.2f} ± {ppo_std_reward:.2f}")
        self.logger.info(f"PPO2 模型平均奖励: {ppo2_mean_reward:.2f} ± {ppo2_std_reward:.2f}")

        # 选择最佳模型，考虑稳定性（标准差）
        if ppo_mean_reward > ppo2_mean_reward or (
            abs(ppo_mean_reward - ppo2_mean_reward) < 0.01 and ppo_std_reward < ppo2_std_reward
        ):
            self.best_model = self.models["ppo"]
            self.model = self.best_model  # 同步到BaseEnvTrader的model属性
            self.logger.info("选择 PPO 作为最佳模型。")
        else:
            self.best_model = self.models["ppo2"]
            self.model = self.best_model  # 同步到BaseEnvTrader的model属性
            self.logger.info("选择 PPO2 作为最佳模型。")

        # 记录训练完成信息
        if enable_fundamental:
            self.logger.info(
                f"基本面增强的StableTrader训练完成，"
                f"最佳模型平均奖励: {max(ppo_mean_reward, ppo2_mean_reward):.2f}",
            )

        self.is_trained = True
        return self.best_model

    def predict_action(self, observation: np.ndarray) -> np.ndarray:
        """使用训练好的模型对 observation 预测动作。"""
        if not self.is_trained or self.model is None:
            self.logger.warning("模型尚未训练，无法进行决策。返回默认动作（持有）。")
            return np.array([0])

        # 兼容性：历史 RL 模型的 observation_space 维度可能与当前推理侧特征拼接不一致。
        # 为避免 MoE shadow 被“形状不匹配”直接打断，这里做最小的 pad/truncate 适配。
        try:
            exp_shape = getattr(getattr(self.model, "observation_space", None), "shape", None)
            if isinstance(exp_shape, tuple) and len(exp_shape) == 1 and isinstance(exp_shape[0], int):
                exp_n = int(exp_shape[0])
                obs = np.asarray(observation, dtype=float).reshape(-1)
                if obs.size != exp_n:
                    if not getattr(self, "_warned_obs_shape_mismatch", False):
                        self.logger.warning(
                            "observation shape mismatch: got=%s expected=(%s,), applying pad/truncate once",
                            tuple(obs.shape),
                            exp_n,
                        )
                        setattr(self, "_warned_obs_shape_mismatch", True)
                    if obs.size < exp_n:
                        obs = np.pad(obs, (0, exp_n - obs.size), mode="constant")
                    else:
                        obs = obs[:exp_n]
                observation = obs
        except Exception:
            # 失败时不影响主流程，交由 SB3 报错或继续运行
            pass

        action, _ = self.model.predict(observation, deterministic=True)
        # SB3 在不同 action space/输入形态下可能返回 int / 0-d array / 1-d array。
        # 统一成 shape=(1,) 的 np.ndarray，避免上层 action[0] 崩溃。
        try:
            a = np.asarray(action).reshape(-1)
            if a.size <= 0:
                return np.array([0])
            return a
        except Exception:
            return np.array([0])

        return action

    # 注意：save_model 和 load_model 方法已迁移到 BaseEnvTrader
    # 使用统一的持久化接口，支持多种存储后端（文件系统、MongoDB等）
