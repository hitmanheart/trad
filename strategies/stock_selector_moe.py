#!/usr/bin/env python3
"""股票选择器模块

基于多种因子和策略选择合适的股票进行投资
支持传统规则选股和MoE智能选股两种模式
"""

import math
import pickle
import uuid
import zlib
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from share.utils.stock_selection_supervised_features import (
    build_supervised_features,
    parse_date_ymd,
)
from strategies.fundamental_analyzer import FundamentalAnalyzer
from zcore.indicators.technical_indicator_calculator import TechnicalIndicatorCalculator
from zinfra.logging.log_config import get_logger
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService

# MoE组件导入
try:
    from .moe.moe_coordinator import MoECoordinator, MoEDecision

    MOE_AVAILABLE = True
except ImportError:
    MOE_AVAILABLE = False

# 审计追踪
try:
    from zinfra.base.audit import AuditLogger

    AUDIT_AVAILABLE = True
except ImportError:
    AUDIT_AVAILABLE = False

logger = get_logger(__name__)


class StockSelector:
    """股票选择器类

    支持传统规则选股和MoE智能选股两种模式
    MoE模式下使用专家模型和门控网络进行智能选股
    """

    def __init__(self, config: dict[str, Any] | None = None, *, data_manager: Any | None = None):
        """初始化股票选择器

        Args:
            config: 配置参数字典

        """
        self.config = config or {}
        self.min_market_cap = self.config.get("min_market_cap", 1000000000)  # 10亿
        self.max_pe_ratio = self.config.get("max_pe_ratio", 30)
        self.min_roe = self.config.get("min_roe", 0.1)  # 10%
        self.min_dividend_yield = self.config.get("min_dividend_yield", 0.02)  # 2%

        # 初始化分析器
        self.fundamental_analyzer = FundamentalAnalyzer()
        # 技术指标计算器可选注入数据管理器（用于复用上层已加载的数据/缓存策略）。
        # 不强制依赖具体接口，避免在选股模块引入跨层耦合；如果不兼容则退化为默认行为。
        self.tech_calculator = TechnicalIndicatorCalculator()
        if data_manager is not None and hasattr(self.tech_calculator, "set_data_manager"):
            try:
                # TechnicalIndicatorCalculator.set_data_manager 期望 IDataManager；
                # 这里允许上游传入 IUnifiedDataManager 等兼容实现，运行时由实现方兜底。
                self.tech_calculator.set_data_manager(data_manager)
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"技术指标计算器注入 data_manager 失败，将使用默认数据源: {exc}")
        self.market_judge = MarketEnvJudgeService()
        self.data_manager = data_manager
        self._as_of_date: str | None = None
        self._supervised_model_cache: dict[str, dict[str, Any] | None] = {}
        self._last_selection_payload: dict[str, Any] | None = None
        self._pending_scores: list[float] | None = None
        self._pending_diagnostics: dict[str, Any] | None = None
        self._pending_used_supervised: bool = False
        self._daily_basic_snapshot_cache: dict[str, pd.DataFrame] = {}

        # MoE配置
        self.use_moe = self.config.get("use_moe", False) and MOE_AVAILABLE
        self.moe_coordinator: Any | None = None
        self.moe_rollout_percentage = self.config.get(
            "moe_rollout_percentage",
            0.0,
        )  # 灰度发布百分比

        # 初始化MoE协调器
        if self.use_moe:
            self._initialize_moe_coordinator()

        # 审计日志
        self.audit_logger = None
        if AUDIT_AVAILABLE:
            try:
                self.audit_logger = AuditLogger()
            except Exception as e:
                logger.warning(f"审计日志初始化失败: {e}")

        # 股票池
        self.stock_pool: list[str] | None = None

        # 选股历史和性能统计
        self.selection_history: list[dict[str, Any]] = []
        self.performance_stats = {
            "total_selections": 0,
            "moe_selections": 0,
            "traditional_selections": 0,
            "total_duration": 0.0,
            "avg_duration": 0.0,
            "error_count": 0,
            "last_selection_count": 0,
        }

        logger.info(f"股票选择器初始化完成 [MoE模式: {self.use_moe}]")

    def _initialize_moe_coordinator(self):
        """初始化MoE协调器"""
        try:
            if not MOE_AVAILABLE:
                logger.warning("MoE模块不可用，无法初始化MoE协调器")
                return

            moe_config = self.config.get("moe_config", {})
            moe_config.update(
                {
                    "expert_types": ["stable", "trend", "opportunistic"],
                    "gating_strategy": self.config.get("gating_strategy", "attention"),
                    "enable_audit": True,
                    "model_version": "1.0",
                }
            )

            self.moe_coordinator = MoECoordinator(moe_config)
            logger.info("MoE协调器初始化成功")

        except Exception as e:
            logger.error(f"MoE协调器初始化失败: {e}")
            self.moe_coordinator = None
            self.use_moe = False

    def _get_basic_technical_indicators(self, symbol: str) -> dict[str, Any]:
        """获取轻量技术指标（用于选股过滤）。

        说明：
        - 该方法是对 TechnicalIndicatorCalculator 契约变更后的薄适配；
        - 若未注入 data_manager 或数据不可用，则抛异常让调用方走降级/跳过路径。
        """
        from datetime import datetime, timedelta

        import pandas as pd

        from indicators import TechnicalIndicators

        data_manager = getattr(self.tech_calculator, "data_manager", None)
        if data_manager is None:
            raise RuntimeError("TechnicalIndicatorCalculator.data_manager 未设置")

        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=200)).strftime("%Y-%m-%d")
        df = data_manager.get_stock_data(symbol, start_date=start_date, end_date=end_date)
        if not isinstance(df, pd.DataFrame) or df.empty or "close" not in df.columns:
            raise RuntimeError(f"无法获取 {symbol} 的有效行情数据")

        close = df["close"].astype(float)
        rsi_series = TechnicalIndicators.calculate_rsi(close, period=14)
        rsi = float(rsi_series.iloc[-1]) if not rsi_series.empty else 50.0

        _macd_line, signal_line, _hist = TechnicalIndicators.calculate_macd(close)
        macd_signal = float(signal_line.iloc[-1]) if not signal_line.empty else 0.0

        ma20 = close.rolling(window=20).mean()
        ma60 = close.rolling(window=60).mean()
        ma_trend = "up" if (not ma20.empty and not ma60.empty and ma20.iloc[-1] > ma60.iloc[-1]) else "neutral"

        return {"rsi": rsi, "macd_signal": macd_signal, "ma_trend": ma_trend}

    def set_stock_pool(self, stock_pool: list[str]):
        """设置股票池

        Args:
            stock_pool: 股票代码列表

        """
        self.stock_pool = stock_pool
        logger.info(f"股票池已设置，包含 {len(stock_pool)} 只股票")

    def set_as_of_date(self, as_of_date: str) -> None:
        """允许上游（调度器/服务）设置“选股对齐日期”，用于监督学习特征对齐。"""
        self._as_of_date = str(as_of_date)

    def _get_as_of_yyyymmdd(self) -> str:
        s = str(self._as_of_date or "").strip()
        if len(s) >= 10 and s[4] == "-" and s[7] == "-":
            return s.replace("-", "")[:8]
        if len(s) == 8 and s.isdigit():
            return s
        return datetime.now().strftime("%Y%m%d")

    def _load_daily_basic_snapshot(self, as_of_yyyymmdd: str) -> pd.DataFrame:
        """读取本地 daily_basic 单日快照（SSOT）。

        约定：
        - 路径：trad_data/unified/raw/stock/fundamental/daily/{YYYYMMDD}_fundamental.csv
        - 字段：ts_code/trade_date/pe/pb/ps/dv_ttm/total_mv/circ_mv...
        """
        key = str(as_of_yyyymmdd)
        cached = self._daily_basic_snapshot_cache.get(key)
        if cached is not None:
            return cached

        p = (
            Path("trad_data")
            / "unified"
            / "raw"
            / "stock"
            / "fundamental"
            / "daily"
            / f"{key}_fundamental.csv"
        )
        if not p.exists():
            df = pd.DataFrame()
            self._daily_basic_snapshot_cache[key] = df
            return df

        try:
            df = pd.read_csv(p)
        except Exception:
            df = pd.DataFrame()
            self._daily_basic_snapshot_cache[key] = df
            return df

        if df is None or df.empty:
            df = pd.DataFrame()
            self._daily_basic_snapshot_cache[key] = df
            return df

        df = df.copy()
        if "ts_code" in df.columns and "symbol" not in df.columns:
            df["symbol"] = df["ts_code"].astype(str)
        if "symbol" in df.columns:
            df["symbol"] = df["symbol"].astype(str)
            df = df.set_index("symbol", drop=False)
        self._daily_basic_snapshot_cache[key] = df
        return df

    def _compute_local_market_features_from_snapshots(
        self,
        *,
        symbols: list[str],
        as_of_yyyymmdd: str,
        window_trade_days: int = 60,
        return_trade_days: int = 20,
        vol_trade_days: int = 20,
    ) -> pd.DataFrame:
        """从本地 date snapshot（SSOT）派生完整模式常用字段（选股侧复用）。

        字段集合：avg_amount_60d/close_latest/return_20d/volatility_20d + float_mv_*。
        """
        if not symbols:
            return pd.DataFrame()

        sym_set = {str(s) for s in symbols if str(s).strip()}
        if not sym_set:
            return pd.DataFrame()

        daily_dir = (
            Path("trad_data") / "unified" / "raw" / "stock" / "stock_daily" / "daily"
        )
        if not daily_dir.exists():
            return pd.DataFrame()

        def _iter_files():
            for p in daily_dir.glob("*_stock_daily.csv"):
                name = p.name
                if len(name) < 8 or not name[:8].isdigit():
                    continue
                ymd = int(name[:8])
                if ymd <= int(as_of_yyyymmdd):
                    yield ymd, p

        files = sorted(_iter_files(), key=lambda x: x[0])
        if not files:
            return pd.DataFrame()

        files = files[-max(1, int(window_trade_days)) :]
        frames: list[pd.DataFrame] = []
        for _ymd, p in files:
            try:
                df = pd.read_csv(p, usecols=["symbol", "close", "amount"])
            except Exception:
                try:
                    df = pd.read_csv(p)
                    keep = [c for c in ["symbol", "close", "amount"] if c in df.columns]
                    df = df.loc[:, keep]
                except Exception:
                    continue
            if df is None or df.empty or "symbol" not in df.columns:
                continue
            df = df.copy()
            df["symbol"] = df["symbol"].astype(str)
            df = df[df["symbol"].isin(sym_set)]
            if df.empty:
                continue
            df["trade_date_yyyymmdd"] = int(p.name[:8])
            frames.append(df)

        if not frames:
            return pd.DataFrame()

        panel = pd.concat(frames, ignore_index=True, copy=False)
        panel["symbol"] = panel["symbol"].astype(str)
        panel["close"] = pd.to_numeric(panel.get("close"), errors="coerce")
        panel["amount"] = pd.to_numeric(panel.get("amount"), errors="coerce")
        panel = panel.sort_values(by=["symbol", "trade_date_yyyymmdd"], kind="mergesort")

        def _calc_one(grp: pd.DataFrame) -> pd.Series:
            close_s = grp["close"].dropna()
            amt_s = grp["amount"]

            close_latest = float(close_s.iloc[-1]) if not close_s.empty else None
            avg_amount_60d = float(amt_s.mean()) if not amt_s.empty else None

            ret_20d = None
            if len(close_s) >= int(return_trade_days) + 1 and close_latest is not None:
                base = close_s.iloc[-(int(return_trade_days) + 1)]
                if base and base == base:
                    ret_20d = float(close_latest / float(base) - 1.0)

            vol_20d = None
            if len(close_s) >= int(vol_trade_days) + 2:
                r = close_s.pct_change().dropna()
                if len(r) >= int(vol_trade_days):
                    vol_20d = float(r.tail(int(vol_trade_days)).std())

            return pd.Series(
                {
                    "avg_amount_60d": avg_amount_60d,
                    "close_latest": close_latest,
                    "return_20d": ret_20d,
                    "volatility_20d": vol_20d,
                }
            )

        try:
            feats = (
                panel.groupby("symbol", sort=False)
                .apply(_calc_one, include_groups=False)  # pandas>=2.2
                .reset_index()
            )
        except TypeError:
            feats = panel.groupby("symbol", sort=False).apply(_calc_one).reset_index()
        feats["symbol"] = feats["symbol"].astype(str)

        # merge share_capital latest snapshot (<= as_of_yyyymmdd)
        sc_dir = (
            Path("trad_data") / "unified" / "raw" / "stock" / "share_capital" / "daily"
        )
        if sc_dir.exists():
            best: tuple[int, Path] | None = None
            for p in sc_dir.glob("*_share_capital.csv"):
                name = p.name
                if len(name) < 8 or not name[:8].isdigit():
                    continue
                ymd = int(name[:8])
                if ymd <= int(as_of_yyyymmdd) and (best is None or ymd > best[0]):
                    best = (ymd, p)
            if best is not None:
                try:
                    sc = pd.read_csv(best[1], usecols=["symbol", "float_market_value"])
                    sc = sc.copy()
                    sc["symbol"] = sc["symbol"].astype(str)
                    sc["float_mv_wan"] = pd.to_numeric(
                        sc["float_market_value"], errors="coerce"
                    )
                    sc["float_mv_billion"] = sc["float_mv_wan"] / 10000.0
                    sc = sc.loc[:, ["symbol", "float_mv_wan", "float_mv_billion"]]
                    feats = feats.merge(sc, on="symbol", how="left")
                except Exception:
                    pass

        return feats

    def select_stocks(self, market_data: pd.DataFrame, trader_type: str = "stable") -> list[str]:
        """根据指定的交易员类型选择股票

        Args:
            market_data: 市场数据
            trader_type: 交易员类型 ('stable', 'trend', 'opportunistic')

        Returns:
            List[str]: 选中的股票代码列表

        """
        start_time = datetime.now()
        trace_id = generate_trace_id()

        try:
            self._pending_scores = None
            self._pending_diagnostics = None
            self._pending_used_supervised = False

            if self.stock_pool is None:
                logger.warning("股票池未设置")
                return []

            # 判断是否使用MoE模式（支持灰度发布）
            should_use_moe = self._should_use_moe_for_selection(trace_id)
            # explorer：先保证“可用且不低质”的可回放产出，不在此处强行走 MoE 灰度。
            # MoE 扩展到 explorer 需要独立的专家/训练证据（后续阶段推进）。
            if str(trader_type).lower() == "explorer":
                should_use_moe = False

            if should_use_moe and self.moe_coordinator:
                logger.info(f"使用MoE架构选择股票 [trace_id={trace_id}]")
                selections = self._select_stocks_with_moe(market_data, trader_type, trace_id)
                self.performance_stats["moe_selections"] += 1
            else:
                logger.info(f"使用传统架构选择股票 [trace_id={trace_id}]")
                selections = self._select_stocks_traditional(market_data, trader_type, trace_id)
                self.performance_stats["traditional_selections"] += 1

            # 更新性能统计
            self._update_performance_stats(start_time, len(selections))

            # 记录选股历史
            self._record_selection_history(
                trader_type,
                selections,
                should_use_moe,
                trace_id,
                start_time,
                scores=self._pending_scores,
                diagnostics=self._pending_diagnostics,
                used_supervised=self._pending_used_supervised,
            )

            # 审计选股过程
            self._audit_selection(
                trader_type,
                selections,
                market_data,
                should_use_moe,
                trace_id,
            )

            return selections

        except Exception as e:
            logger.error(f"选择股票时发生错误 [trace_id={trace_id}]: {e}")
            self.performance_stats["error_count"] += 1
            return []

    def _should_use_moe_for_selection(self, trace_id: str) -> bool:
        """判断是否应该使用MoE进行选股（灰度发布）"""
        if not self.use_moe or not self.moe_coordinator:
            return False

        if self.moe_rollout_percentage >= 100.0:
            return True

        if self.moe_rollout_percentage <= 0.0:
            return False

        # 基于trace_id的哈希进行灰度发布
        h = zlib.crc32(str(trace_id).encode("utf-8")) % 100
        return float(h) < float(self.moe_rollout_percentage)

    def _select_stocks_with_moe(
        self,
        market_data: pd.DataFrame,
        trader_type: str,
        trace_id: str,
    ) -> list[str]:
        """使用MoE架构选择股票

        Args:
            market_data: 市场数据
            trader_type: 交易员类型
            trace_id: 追踪ID

        Returns:
            List[str]: 选中的股票代码列表

        """
        try:
            coordinator = self.moe_coordinator
            if coordinator is None:
                logger.warning(f"MoE协调器不可用，无法执行MoE选股 [trace_id={trace_id}]")
                return []

            # 选股评分策略（SSOT 在 StockSelector；MoECoordinator 只负责单标的决策融合）
            score_strategy = self._get_moe_selection_score_strategy()

            # 获取候选股票池
            candidate_stocks = self._get_candidate_stocks(market_data, trace_id)
            if not candidate_stocks:
                logger.warning(f"没有候选股票 [trace_id={trace_id}]")
                return []

            # 生成市场环境（真实数据；缺失则由上游/报告显式暴露，不造假）
            market_env_result = self.market_judge.judge_market_state(market_data)
            market_env = {
                "environment": market_env_result.environment.value,
                "confidence": market_env_result.confidence,
                "trend_direction": market_env_result.trend_direction.value,
                "volatility_state": market_env_result.volatility_state.value,
                "probability_distribution": {
                    k.value: v for k, v in market_env_result.probability_distribution.items()
                },
            }

            as_of_date = self._as_of_date or datetime.now().strftime("%Y-%m-%d")

            scored: list[tuple[str, float]] = []
            drop_reasons: dict[str, int] = {}

            # 对每只候选股票进行 MoE 决策（真实特征；缺失则丢弃并计数）
            for stock_code in candidate_stocks:
                try:
                    stock_features = self._build_moe_stock_features(
                        str(stock_code),
                        as_of_date=str(as_of_date),
                    )
                    if stock_features is None:
                        drop_reasons["missing_stock_features"] = drop_reasons.get(
                            "missing_stock_features", 0
                        ) + 1
                        continue

                    # 补充快照字段（若存在；不强制要求）
                    try:
                        row = market_data.loc[str(stock_code)]
                        if hasattr(row, "get"):
                            if "close" in row.index:
                                stock_features["snapshot_close"] = float(row.get("close"))
                            if "volume" in row.index:
                                stock_features["snapshot_volume"] = float(row.get("volume"))
                    except Exception:
                        pass

                    moe_decision = coordinator.make_decision(
                        market_data=market_data,
                        market_env=market_env,
                        stock_features=stock_features,
                        trace_id=f"{trace_id}_{stock_code}",
                    )

                    score = self._score_moe_decision_for_selection(moe_decision, score_strategy)
                    if not math.isfinite(score):
                        drop_reasons["non_finite_score"] = drop_reasons.get("non_finite_score", 0) + 1
                        continue

                    if self._should_select_stock(moe_decision, trader_type):
                        scored.append((str(stock_code), score))
                except Exception:
                    drop_reasons["exception"] = drop_reasons.get("exception", 0) + 1
                    continue

            scored.sort(key=lambda x: x[1], reverse=True)
            selected_stocks = [s for s, _ in scored]
            score_list = [float(v) for _s, v in scored]

            diagnostics = {
                "mode": "moe",
                "as_of_date": str(as_of_date),
                "candidate_count": int(len(candidate_stocks)),
                "selected_count": int(len(selected_stocks)),
                "moe_selection_score_strategy": str(score_strategy),
                "drop_reasons": drop_reasons,
            }
            self._pending_scores = score_list
            self._pending_diagnostics = diagnostics
            self._pending_used_supervised = False

            logger.info(
                f"MoE选股完成: 候选{len(candidate_stocks)}只，选中{len(selected_stocks)}只 "
                f"[trader_type={trader_type}, trace_id={trace_id}]",
            )
            return selected_stocks

        except Exception as e:
            logger.error(f"MoE选股过程出错 [trace_id={trace_id}]: {e}")
            return []

    def _get_moe_selection_score_strategy(self) -> str:
        """读取 MoE 选股评分策略（仅影响 StockSelector 的 TopK 排序，不改变 MoE 决策融合本身）。

        支持值（约定）：
        - weighted_average（默认）：final_expected_return * final_confidence
        - max_confidence：max(expert.expected_return * expert.confidence)
        - majority_vote：按专家动作多数票分组，对“多数派”计算平均(expected_return*confidence)*majority_fraction

        说明：
        - 该策略属于“选股层”概念，而不是 MoECoordinator 的职责；
        - 未配置/配置非法时，必须回退为 weighted_average（保持生产语义稳定）。
        """
        raw: Any = self.config.get("moe_selection_score_strategy")
        if raw is None:
            moe_sel = self.config.get("moe_selection")
            if isinstance(moe_sel, dict):
                raw = moe_sel.get("aggregation_strategy")
        if not isinstance(raw, str):
            return "weighted_average"
        v = raw.strip().lower()
        allowed = {"weighted_average", "max_confidence", "majority_vote"}
        return v if v in allowed else "weighted_average"

    @staticmethod
    def _normalize_action_to_int(action: Any) -> int:
        """将多种动作表示收敛为 0/1/2（三态：hold/buy/sell）。"""
        if isinstance(action, int):
            return action if action in (0, 1, 2) else 0
        s = action.value if hasattr(action, "value") else str(action)
        s = str(s).lower().strip()
        if s in {"buy", "strong_buy", "1"}:
            return 1
        if s in {"sell", "strong_sell", "2"}:
            return 2
        return 0

    @staticmethod
    def _safe_pred_get(pred: Any, key: str, default: float) -> float:
        if isinstance(pred, dict):
            try:
                return float(pred.get(key, default) if pred.get(key, default) is not None else default)
            except Exception:
                return float(default)
        if hasattr(pred, key):
            try:
                val = getattr(pred, key)
                return float(val if val is not None else default)
            except Exception:
                return float(default)
        return float(default)

    def _score_moe_decision_for_selection(self, moe_decision: Any, strategy: str) -> float:
        """将单标的 MoE 决策结果映射为“选股排序分数”（仅用于 TopK 排序）。"""
        # 默认/回退策略：与历史实现保持一致，避免引入隐形行为变化
        base_score = self._safe_pred_get(moe_decision, "expected_return", 0.0) * self._safe_pred_get(
            moe_decision, "final_confidence", 0.0
        )
        if strategy == "weighted_average":
            return float(base_score)

        preds = getattr(moe_decision, "expert_predictions", None)
        if not isinstance(preds, dict) or not preds:
            return float(base_score)

        if strategy == "max_confidence":
            best = None
            for pred in preds.values():
                score = self._safe_pred_get(pred, "expected_return", 0.0) * self._safe_pred_get(
                    pred, "confidence", 0.0
                )
                if best is None or score > best:
                    best = score
            return float(best if best is not None else base_score)

        if strategy == "majority_vote":
            # 按 action 多数票聚合，强调“共识”而非门控权重（仅用于排序）
            buckets: dict[int, list[Any]] = {0: [], 1: [], 2: []}
            for pred in preds.values():
                act = self._normalize_action_to_int(getattr(pred, "action", pred.get("action") if isinstance(pred, dict) else None))
                buckets[act].append(pred)
            total = sum(len(v) for v in buckets.values())
            if total <= 0:
                return float(base_score)
            majority_act = max(buckets.keys(), key=lambda k: len(buckets[k]))
            majority_preds = buckets.get(majority_act, [])
            majority_fraction = float(len(majority_preds)) / float(total) if total else 0.0
            if not majority_preds:
                return float(base_score)
            avg = sum(
                self._safe_pred_get(p, "expected_return", 0.0) * self._safe_pred_get(p, "confidence", 0.0)
                for p in majority_preds
            ) / float(len(majority_preds))
            return float(avg * majority_fraction)

        return float(base_score)

    def _select_stocks_traditional(
        self,
        market_data: pd.DataFrame,
        trader_type: str,
        trace_id: str,
    ) -> list[str]:
        """使用传统架构选择股票

        Args:
            market_data: 市场数据
            trader_type: 交易员类型
            trace_id: 追踪ID

        Returns:
            List[str]: 选中的股票代码列表

        """
        try:
            # 监督学习优先（真实数据 + 可追溯模型），缺数据/缺模型时显式降级到规则。
            if bool(self.config.get("supervised_enabled", True)):
                supervised = self._select_stocks_supervised(market_data, trader_type, trace_id)
                if supervised is not None:
                    return supervised

            # 判断市场环境
            market_env_result = self.market_judge.judge_market_state(market_data)

            # 将新版接口结果转换为旧版格式
            market_env = {
                "environment": market_env_result.environment.value,
                "confidence": market_env_result.confidence,
                "trend_direction": market_env_result.trend_direction.value,
                "volatility_state": market_env_result.volatility_state.value,
                "probability_distribution": {
                    k.value: v for k, v in market_env_result.probability_distribution.items()
                },
            }

            # 根据交易员类型选择股票
            if trader_type == "stable":
                return self._select_stable_stocks(market_env, trace_id)
            if trader_type == "trend":
                return self._select_trend_stocks(market_env, trace_id)
            if trader_type == "opportunistic":
                return self._select_opportunistic_stocks(market_env, trace_id)
            if trader_type == "explorer":
                return self._select_explorer_stocks(
                    market_env=market_env,
                    market_data=market_data,
                    trace_id=trace_id,
                )
            logger.error(f"未知的交易员类型: {trader_type} [trace_id={trace_id}]")
            return []

        except Exception as e:
            logger.error(f"传统选股过程出错 [trace_id={trace_id}]: {e}")
            return []

    def _select_explorer_stocks(
        self,
        *,
        market_env: dict[str, Any],
        market_data: pd.DataFrame,
        trace_id: str,
    ) -> list[str]:
        """探索型选股（最小可用基线）。

        目标：
        - 先能稳定产出（不返回空），并落盘可回放事实；
        - 不使用随机/假数据兜底；
        - 初期质量不追求最优，但必须“不过差”。
        """
        if self.stock_pool is None:
            logger.warning(f"股票池未设置 [trace_id={trace_id}]")
            return []

        candidate_stocks = self._get_candidate_stocks(market_data, trace_id)
        if not candidate_stocks:
            self._pending_scores = []
            self._pending_diagnostics = {
                "mode": "explorer",
                "selection_kind": "empty_candidate_pool",
                "market_env": dict(market_env) if isinstance(market_env, dict) else {},
            }
            self._pending_used_supervised = False
            return []

        try:
            min_score = float(self.config.get("explorer_min_score", 55.0) or 55.0)
        except Exception:  # noqa: BLE001
            min_score = 55.0
        try:
            candidate_limit = int(self.config.get("explorer_candidate_limit", 200) or 200)
        except Exception:  # noqa: BLE001
            candidate_limit = 200
        candidate_limit = max(20, candidate_limit)

        base_scored: list[tuple[str, float]] = []
        drop_reasons: dict[str, int] = {}
        for sym in candidate_stocks:
            try:
                analysis = self._fundamental_filter(
                    str(sym),
                    min_score=float(min_score),
                    min_rating="C",
                    trace_id=trace_id,
                )
            except Exception:  # noqa: BLE001
                drop_reasons["fundamental_exception"] = drop_reasons.get(
                    "fundamental_exception", 0
                ) + 1
                continue

            if analysis is None:
                drop_reasons["fundamental_filtered"] = drop_reasons.get(
                    "fundamental_filtered", 0
                ) + 1
                continue

            try:
                score = float(analysis.get("comprehensive_score", 0.0) or 0.0)
            except Exception:  # noqa: BLE001
                drop_reasons["fundamental_non_finite"] = drop_reasons.get(
                    "fundamental_non_finite", 0
                ) + 1
                continue

            if not math.isfinite(score):
                drop_reasons["fundamental_non_finite"] = drop_reasons.get(
                    "fundamental_non_finite", 0
                ) + 1
                continue

            base_scored.append((str(sym), float(score)))

        base_scored.sort(key=lambda x: x[1], reverse=True)
        pre_candidates = [s for s, _ in base_scored[:candidate_limit]]
        if not pre_candidates:
            # 降级策略：当基本面数据缺失/全被过滤时，仍然产出可回放的候选。
            # 选择逻辑：按当日快照成交量排序（不造假、不额外拉取历史），确保“可交易性/流动性”作为下限。
            ranked: list[tuple[str, float]] = []
            for sym in candidate_stocks:
                try:
                    row = market_data.loc[str(sym)]
                    v = float(row.get("volume", 0.0) or 0.0) if hasattr(row, "get") else 0.0
                except Exception:  # noqa: BLE001
                    v = 0.0
                if math.isfinite(v):
                    ranked.append((str(sym), v))
            ranked.sort(key=lambda x: x[1], reverse=True)

            try:
                top_n = int(self.config.get("explorer_top_n", 120) or 120)
            except Exception:  # noqa: BLE001
                top_n = 120
            top_n = max(20, top_n)

            selected = [s for s, _ in ranked[:top_n]]
            score_list = [float(sc) for _s, sc in ranked[:top_n]]

            self._pending_scores = score_list
            self._pending_diagnostics = {
                "mode": "explorer",
                "selection_kind": "fallback_volume_rank",
                "candidate_count": int(len(candidate_stocks)),
                "drop_reasons": drop_reasons,
                "market_env": dict(market_env) if isinstance(market_env, dict) else {},
            }
            self._pending_used_supervised = False
            return selected

        try:
            top_n = int(self.config.get("explorer_top_n", 120) or 120)
        except Exception:  # noqa: BLE001
            top_n = 120
        top_n = max(20, top_n)

        base_map = {s: sc for s, sc in base_scored}
        final_scored: list[tuple[str, float]] = []
        for sym in pre_candidates:
            base_score = float(base_map.get(str(sym), 0.0) or 0.0)

            bonus = 0.0
            try:
                ti = self._get_basic_technical_indicators(str(sym))
                ma_trend = str(ti.get("ma_trend") or "")
                rsi = float(ti.get("rsi", 50.0) or 50.0)
                macd_sig = float(ti.get("macd_signal", 0.0) or 0.0)

                if ma_trend == "up":
                    bonus += 3.0
                if macd_sig > 0:
                    bonus += 1.0
                if 40.0 <= rsi <= 70.0:
                    bonus += 1.0
                if rsi >= 80.0:
                    bonus -= 2.0
            except Exception:  # noqa: BLE001
                drop_reasons["technical_unavailable"] = drop_reasons.get(
                    "technical_unavailable", 0
                ) + 1

            final = float(base_score) + float(bonus)
            if math.isfinite(final):
                final_scored.append((str(sym), final))
            else:
                drop_reasons["final_non_finite"] = drop_reasons.get(
                    "final_non_finite", 0
                ) + 1

        final_scored.sort(key=lambda x: x[1], reverse=True)
        selected = [s for s, _ in final_scored[:top_n]]
        score_list = [float(sc) for _s, sc in final_scored[:top_n]]

        diagnostics = {
            "mode": "explorer",
            "selection_kind": "fundamental_then_light_technical",
            "candidate_count": int(len(candidate_stocks)),
            "fundamental_scored_count": int(len(base_scored)),
            "pre_candidate_limit": int(candidate_limit),
            "pre_candidates_count": int(len(pre_candidates)),
            "selected_count": int(len(selected)),
            "drop_reasons": drop_reasons,
            "market_env": dict(market_env) if isinstance(market_env, dict) else {},
        }

        self._pending_scores = score_list
        self._pending_diagnostics = diagnostics
        self._pending_used_supervised = False
        return selected

    def _resolve_supervised_model_path(self, trader_type: str) -> Path | None:
        # 显式路径（便于测试/回放）
        raw_path = self.config.get("supervised_model_path")
        if isinstance(raw_path, str) and raw_path.strip():
            p = Path(raw_path.strip())
            return p if p.exists() and p.is_file() else None

        raw_paths = self.config.get("supervised_model_paths")
        if isinstance(raw_paths, dict):
            key = str(trader_type).lower()
            for k in (key, "default", "*"):
                v = raw_paths.get(k)
                if isinstance(v, str) and v.strip():
                    p = Path(v.strip())
                    if p.exists() and p.is_file():
                        return p

        # 默认：从模型目录中选择最新的 trader_type 模型
        model_dir = self.config.get("supervised_model_dir")
        if isinstance(model_dir, str) and model_dir.strip():
            base = Path(model_dir.strip())
        else:
            try:
                from config.path_manager import get_path_manager

                base = Path(get_path_manager().get_model_dir()) / "stock_selection_supervised"
            except Exception:
                return None

        if not base.exists() or not base.is_dir():
            return None

        key = str(trader_type).lower()
        candidates = list(base.glob(f"{key}__*.pkl"))
        if not candidates:
            candidates = list(base.glob("default__*.pkl"))
        if not candidates:
            return None
        candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return candidates[0]

    def _load_supervised_model(self, trader_type: str) -> dict[str, Any] | None:
        key = str(trader_type).lower()
        if key in self._supervised_model_cache:
            return self._supervised_model_cache[key]

        path = self._resolve_supervised_model_path(key)
        if path is None:
            self._supervised_model_cache[key] = None
            return None

        try:
            payload = pickle.loads(path.read_bytes())
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"监督模型读取失败: {path}: {exc}")
            self._supervised_model_cache[key] = None
            return None

        if not isinstance(payload, dict):
            self._supervised_model_cache[key] = None
            return None

        pipe = payload.get("pipeline")
        cols = payload.get("feature_cols")
        if pipe is None or not callable(getattr(pipe, "predict", None)):
            self._supervised_model_cache[key] = None
            return None
        if not isinstance(cols, list) or not all(isinstance(c, str) for c in cols):
            self._supervised_model_cache[key] = None
            return None

        payload = dict(payload)
        payload["_model_path"] = str(path)
        self._supervised_model_cache[key] = payload
        return payload

    def _select_stocks_supervised(
        self,
        market_data: pd.DataFrame,
        trader_type: str,
        trace_id: str,
    ) -> list[str] | None:
        """监督学习选股：仅使用真实行情构造特征，缺数据则丢弃并计数，不做假数据兜底。

        返回：
        - list[str]：成功走监督学习路径（即使结果为空也算走过）
        - None：无法走监督学习（缺 as_of_date/缺 data_manager/缺模型），上层应降级到规则
        """
        if self.stock_pool is None:
            return None

        if self.data_manager is None or not callable(getattr(self.data_manager, "get_stock_data", None)):
            logger.info(f"监督学习不可用：data_manager 缺失 [trace_id={trace_id}]")
            return None

        if not self._as_of_date:
            logger.info(f"监督学习不可用：as_of_date 未设置 [trace_id={trace_id}]")
            return None

        model = self._load_supervised_model(trader_type)
        if model is None:
            logger.info(f"监督学习不可用：未找到可用模型 [trader_type={trader_type}, trace_id={trace_id}]")
            return None

        as_of_dt = parse_date_ymd(self._as_of_date)
        if as_of_dt is None:
            logger.info(f"监督学习不可用：as_of_date 格式非法: {self._as_of_date} [trace_id={trace_id}]")
            return None

        start = (as_of_dt.date() - timedelta(days=110)).isoformat()
        end = (as_of_dt.date() + timedelta(days=1)).isoformat()

        candidate_stocks = self._get_candidate_stocks(market_data, trace_id)
        feature_cols: list[str] = list(model["feature_cols"])
        pipe = model["pipeline"]

        scores: list[tuple[str, float]] = []
        drop_reasons: dict[str, int] = {}
        for symbol in candidate_stocks:
            try:
                raw = self.data_manager.get_stock_data(symbol, start_date=start, end_date=end)
            except Exception:  # noqa: BLE001
                drop_reasons["load_error"] = drop_reasons.get("load_error", 0) + 1
                continue

            if not isinstance(raw, pd.DataFrame) or raw.empty:
                drop_reasons["missing_data"] = drop_reasons.get("missing_data", 0) + 1
                continue

            feats = build_supervised_features(ohlcv_df=raw, as_of_date=self._as_of_date)
            if feats is None:
                drop_reasons["missing_features"] = drop_reasons.get("missing_features", 0) + 1
                continue

            row = [float(feats.get(c)) for c in feature_cols]
            if not all(math.isfinite(x) for x in row):
                drop_reasons["non_finite"] = drop_reasons.get("non_finite", 0) + 1
                continue

            try:
                pred = pipe.predict([row])
                score = float(pred[0]) if hasattr(pred, "__len__") else float(pred)
            except Exception:  # noqa: BLE001
                drop_reasons["predict_error"] = drop_reasons.get("predict_error", 0) + 1
                continue

            if not math.isfinite(score):
                drop_reasons["non_finite_score"] = drop_reasons.get("non_finite_score", 0) + 1
                continue

            scores.append((symbol, score))

        scores.sort(key=lambda x: x[1], reverse=True)
        selections = [s for s, _ in scores]
        score_list = [float(sc) for _s, sc in scores]

        diagnostics = {
            "mode": "supervised",
            "model_path": str(model.get("_model_path") or ""),
            "feature_cols": feature_cols,
            "candidate_count": len(candidate_stocks),
            "scored_count": len(scores),
            "drop_reasons": drop_reasons,
        }

        self._pending_scores = score_list
        self._pending_diagnostics = diagnostics
        self._pending_used_supervised = True
        return selections

    def _get_candidate_stocks(self, market_data: pd.DataFrame, trace_id: str) -> list[str]:
        """获取候选股票池"""
        if self.stock_pool is None:
            logger.warning(f"股票池未设置 [trace_id={trace_id}]")
            return []

        # 基础筛选：剔除停牌、ST等股票
        candidate_stocks = []
        for stock_code in self.stock_pool:
            if stock_code in market_data.index:
                stock_info = market_data.loc[stock_code]
                # 简单筛选逻辑
                if (
                    stock_info.get("volume", 0) > 0
                    and not stock_code.startswith("ST")
                    and stock_info.get("close", 0) > 0
                ):
                    candidate_stocks.append(stock_code)

        logger.debug(f"候选股票池: {len(candidate_stocks)}只 [trace_id={trace_id}]")
        return candidate_stocks

    def _prepare_stock_data(self, market_data: pd.DataFrame, stock_code: str) -> pd.DataFrame:
        """为单只股票准备数据"""
        if stock_code not in market_data.index:
            return pd.DataFrame()

        # 提取单只股票的数据
        stock_data = market_data.loc[[stock_code]].copy()
        return stock_data

    def _build_moe_stock_features(self, stock_code: str, *, as_of_date: str) -> dict[str, Any] | None:
        """为 MoE 构造单只股票特征（真实数据；缺失则返回 None）。

        说明：当前 MoE 迁移期优先复用监督学习特征（训练/生产共用的真实口径），避免引入假数据。
        """
        dt = parse_date_ymd(as_of_date)
        if dt is None:
            return None

        if self.data_manager is None:
            return None

        start_date = (dt - timedelta(days=200)).strftime("%Y-%m-%d")
        end_date = dt.strftime("%Y-%m-%d")

        raw: pd.DataFrame | None = None
        try:
            if hasattr(self.data_manager, "get_stock_data"):
                raw = self.data_manager.get_stock_data(
                    symbol=str(stock_code),
                    start_date=start_date,
                    end_date=end_date,
                )
            elif hasattr(self.data_manager, "load_stock_data"):
                raw = self.data_manager.load_stock_data(
                    symbol=str(stock_code),
                    start_date=start_date,
                    end_date=end_date,
                )
        except TypeError:
            try:
                raw = self.data_manager.get_stock_data(str(stock_code), start_date, end_date)
            except Exception:
                raw = None
        except Exception:
            raw = None

        if raw is None or not isinstance(raw, pd.DataFrame) or raw.empty:
            return None

        feats = build_supervised_features(ohlcv_df=raw, as_of_date=str(as_of_date))
        if feats is None:
            return None

        out: dict[str, Any] = dict(feats)
        out["symbol"] = str(stock_code)
        return out

    def _should_select_stock(self, moe_decision: "MoEDecision", trader_type: str) -> bool:
        """根据MoE决策判断是否选择股票"""
        # 基本条件：动作为买入且置信度足够高
        try:
            action_int = int(moe_decision.final_action)
        except Exception:
            action_int = 0
        if action_int != 1:
            return False

        # 根据交易员类型设置不同的置信度阈值
        confidence_thresholds = {
            "stable": 0.6,  # 稳定型要求较高置信度
            "trend": 0.5,  # 趋势型中等置信度
            "opportunistic": 0.4,  # 机会型较低置信度
        }

        threshold = confidence_thresholds.get(trader_type, 0.5)
        return moe_decision.final_confidence >= threshold

    def _update_performance_stats(self, start_time: datetime, selection_count: int):
        """更新性能统计"""
        duration = (datetime.now() - start_time).total_seconds()
        self.performance_stats["total_selections"] += 1
        self.performance_stats["total_duration"] += duration
        self.performance_stats["avg_duration"] = (
            self.performance_stats["total_duration"] / self.performance_stats["total_selections"]
        )
        self.performance_stats["last_selection_count"] = selection_count

    def _record_selection_history(
        self,
        trader_type: str,
        selections: list[str],
        used_moe: bool,
        trace_id: str,
        start_time: datetime,
        scores: list[float] | None = None,
        diagnostics: dict[str, Any] | None = None,
        used_supervised: bool = False,
    ):
        """记录选股历史"""
        history_record = {
            "timestamp": start_time.isoformat(),
            "trader_type": trader_type,
            "selections": selections,
            "selection_count": len(selections),
            "used_moe": used_moe,
            "used_supervised": bool(used_supervised),
            "trace_id": trace_id,
            "duration": (datetime.now() - start_time).total_seconds(),
        }
        if scores is not None:
            history_record["scores"] = list(scores)
        if diagnostics is not None:
            history_record["diagnostics"] = dict(diagnostics)

        self.selection_history.append(history_record)
        self._last_selection_payload = history_record

        # 保持历史记录在合理范围内
        if len(self.selection_history) > 1000:
            self.selection_history = self.selection_history[-500:]

    def get_last_selection_payload(self) -> dict[str, Any] | None:
        return dict(self._last_selection_payload) if isinstance(self._last_selection_payload, dict) else None

    def _audit_selection(
        self,
        trader_type: str,
        selections: list[str],
        market_data: pd.DataFrame,
        used_moe: bool,
        trace_id: str,
    ):
        """审计选股过程"""
        if not self.audit_logger:
            return

        audit_data = {
            "stage": "stock_selection",
            "trader_type": trader_type,
            "selection_count": len(selections),
            "selected_stocks": selections,
            "used_moe": used_moe,
            "market_data_shape": market_data.shape,
            "trace_id": trace_id,
            "timestamp": datetime.now().isoformat(),
        }

        try:
            self.audit_logger.log_selection(audit_data)
        except Exception as e:
            logger.error(f"审计日志记录失败 [trace_id={trace_id}]: {e}")

    def _select_stable_stocks(
        self,
        market_env: dict[str, Any],
        trace_id: str | None = None,
    ) -> list[str]:
        """选择稳健型股票（增强版：使用综合财务分析）"""
        if not self.stock_pool:
            logger.warning(f"股票池未设置 [trace_id={trace_id}]")
            return []

        try:
            selected_stocks = []
            stock_scores = []  # 用于排序

            as_of_yyyymmdd = self._get_as_of_yyyymmdd()
            offline_mode = not bool(getattr(self.fundamental_analyzer, "tushare_loader", None))
            local_feats = self._compute_local_market_features_from_snapshots(
                symbols=[str(s) for s in self.stock_pool],
                as_of_yyyymmdd=as_of_yyyymmdd,
            )
            if not local_feats.empty and "symbol" in local_feats.columns:
                local_feats = local_feats.copy()
                local_feats["symbol"] = local_feats["symbol"].astype(str)
                local_feats = local_feats.set_index("symbol", drop=False)

            for symbol in self.stock_pool:
                try:
                    sym = str(symbol)

                    # 使用综合财务筛选（稳健型要求：综合评分≥70，评级≥B）
                    # 离线(daily_basic-only)时：降低门槛，避免“字段缺失→全过滤”。
                    min_score = 50.0 if offline_mode else 70.0
                    min_rating = "C" if offline_mode else "B"
                    analysis = self._fundamental_filter(
                        sym,
                        min_score=float(min_score),
                        min_rating=str(min_rating),
                        trace_id=trace_id,
                    )

                    if analysis is None:
                        continue

                    data_mode = str(
                        analysis.get("data_mode")
                        or ("daily_basic" if offline_mode else "comprehensive")
                    )
                    if data_mode == "daily_basic":
                        feat_row = None
                        if (
                            isinstance(local_feats, pd.DataFrame)
                            and (not local_feats.empty)
                            and (sym in local_feats.index)
                        ):
                            feat_row = local_feats.loc[sym]

                        def _get_float(name: str, *, _row=feat_row) -> float | None:
                            if _row is None or not hasattr(_row, "get"):
                                return None
                            try:
                                v = pd.to_numeric(_row.get(name), errors="coerce")
                                if pd.isna(v):
                                    return None
                                return float(v)
                            except Exception:
                                return None

                        avg_amount_60d = _get_float("avg_amount_60d")
                        close_latest = _get_float("close_latest")
                        vol_20d = _get_float("volatility_20d")
                        float_mv_billion = _get_float("float_mv_billion")

                        if avg_amount_60d is not None and avg_amount_60d < 5000.0:
                            continue
                        if close_latest is not None and close_latest < 1.0:
                            continue

                        bonus_score = 0.0
                        advanced_val = analysis.get("advanced_valuation", {}) or {}
                        dividend_rating = advanced_val.get("dividend_rating", "unknown")
                        if dividend_rating == "high":
                            bonus_score += 5.0
                        elif dividend_rating == "medium":
                            bonus_score += 2.0

                        if vol_20d is not None and vol_20d >= 0:
                            bonus_score += max(0.0, (0.06 - vol_20d) / 0.06) * 5.0

                        if float_mv_billion is not None and float_mv_billion > 0:
                            bonus_score += min(float_mv_billion / 200.0, 1.0) * 2.0

                        comp = float(analysis.get("comprehensive_score", 0.0) or 0.0)
                        final_score = comp + float(bonus_score)
                        stock_scores.append(
                            {
                                "symbol": sym,
                                "score": final_score,
                                "comprehensive_score": comp,
                                "rating": analysis.get("rating", "D"),
                                "health_score": 0.0,
                                "health_rating": "N/A",
                                "profitability_rating": "N/A",
                                "risk_level": "unknown",
                                "dividend_rating": dividend_rating,
                                "data_mode": data_mode,
                            }
                        )
                        continue

                    # 稳健型偏好：财务健康、盈利质量、费用控制
                    scores = analysis.get("scores", {})
                    ratings = analysis.get("ratings", {})
                    risk_assessment = analysis.get("risk_assessment", {})

                    # 检查财务健康
                    health_score = scores.get("health", 0)
                    health_rating = ratings.get("health", "D")

                    # 检查盈利质量
                    profitability_rating = ratings.get("profitability", "D")

                    # 检查风险等级
                    risk_level = risk_assessment.get("risk_level", "high")

                    # 稳健型严格要求
                    # 1. 财务健康评分>80 或 健康评级≥A
                    # 2. 盈利质量评级≥A
                    # 3. 风险等级=low
                    is_stable = (
                        (health_score > 80 or health_rating in ["A+", "A"])
                        and (profitability_rating in ["A+", "A"])
                        and (risk_level == "low")
                    )

                    if not is_stable:
                        logger.debug(
                            f"[{symbol}] 不符合稳健型标准 - "
                            f"健康:{health_score:.1f}/{health_rating}, "
                            f"盈利:{profitability_rating}, 风险:{risk_level} [trace_id={trace_id}]"
                        )
                        continue

                    # 稳健型评分加成
                    bonus_score = 0

                    # 财务健康A+奖励
                    if health_rating == "A+":
                        bonus_score += 5

                    # 盈利质量A+奖励
                    if profitability_rating == "A+":
                        bonus_score += 5

                    # 股息率奖励
                    advanced_val = analysis.get("advanced_valuation", {})
                    dividend_rating = advanced_val.get("dividend_rating", "low")
                    if dividend_rating == "high":  # >3%
                        bonus_score += 5
                    elif dividend_rating == "medium":  # 1-3%
                        bonus_score += 2

                    # 综合评分 + 稳健奖励
                    final_score = analysis["comprehensive_score"] + bonus_score

                    stock_scores.append(
                        {
                            "symbol": sym,
                            "score": final_score,
                            "comprehensive_score": analysis["comprehensive_score"],
                            "rating": analysis["rating"],
                            "health_score": health_score,
                            "health_rating": health_rating,
                            "profitability_rating": profitability_rating,
                            "risk_level": risk_level,
                            "dividend_rating": dividend_rating,
                            "data_mode": data_mode,
                        }
                    )

                except Exception as e:
                    logger.debug(f"处理股票 {symbol} 时发生错误 [trace_id={trace_id}]: {e}")
                    continue

            # 按最终评分排序
            stock_scores.sort(key=lambda x: x["score"], reverse=True)
            selected_stocks = [item["symbol"] for item in stock_scores[:20]]

            score_list = [float(item["score"]) for item in stock_scores[: len(selected_stocks)]]
            self._pending_scores = score_list
            self._pending_diagnostics = {
                "mode": "traditional",
                "selection_kind": "stable",
                "as_of_yyyymmdd": str(as_of_yyyymmdd),
                "candidate_count": int(len(self.stock_pool)),
                "scored_count": int(len(stock_scores)),
                "fundamental_data_mode": "daily_basic" if offline_mode else "comprehensive",
            }
            self._pending_used_supervised = False

            logger.info(
                f"稳健型股票选择完成，共选出 {len(selected_stocks)} 只股票 "
                f"（候选{len(stock_scores)}只） [trace_id={trace_id}]",
            )

            if stock_scores:
                top_stock = stock_scores[0]
                logger.info(
                    f"Top稳健股: {top_stock['symbol']} - 评分{top_stock['score']:.1f} "
                    f"(综合{top_stock['comprehensive_score']:.1f} + 稳健奖励), "
                    f"评级{top_stock['rating']}, 健康{top_stock['health_rating']}, "
                    f"盈利{top_stock['profitability_rating']}, 风险{top_stock['risk_level']} "
                    f"[trace_id={trace_id}]"
                )

            return selected_stocks

        except Exception as e:
            logger.error(f"选择稳健型股票时发生错误 [trace_id={trace_id}]: {e}")
            return []

    def _select_trend_stocks(
        self,
        market_env: dict[str, Any],
        trace_id: str | None = None,
    ) -> list[str]:
        """选择趋势型股票（增强版：使用综合财务分析+技术指标）"""
        if not self.stock_pool:
            logger.warning(f"股票池未设置 [trace_id={trace_id}]")
            return []

        try:
            selected_stocks = []
            stock_scores = []  # 用于排序

            as_of_yyyymmdd = self._get_as_of_yyyymmdd()
            offline_mode = not bool(getattr(self.fundamental_analyzer, "tushare_loader", None))
            local_feats = self._compute_local_market_features_from_snapshots(
                symbols=[str(s) for s in self.stock_pool],
                as_of_yyyymmdd=as_of_yyyymmdd,
            )
            if not local_feats.empty and "symbol" in local_feats.columns:
                local_feats = local_feats.copy()
                local_feats["symbol"] = local_feats["symbol"].astype(str)
                local_feats = local_feats.set_index("symbol", drop=False)

            for symbol in self.stock_pool:
                try:
                    # 使用综合财务筛选（趋势型要求：综合评分≥65，成长评分>70）
                    sym = str(symbol)
                    min_score = 40.0 if offline_mode else 65.0
                    analysis = self._fundamental_filter(
                        sym, min_score=float(min_score), min_rating="C", trace_id=trace_id
                    )

                    if analysis is None:
                        continue

                    # 趋势型偏好：成长性、技术趋势
                    scores = analysis.get("scores", {})
                    growth_score = scores.get("growth", 0)

                    data_mode = str(
                        analysis.get("data_mode")
                        or ("daily_basic" if offline_mode else "comprehensive")
                    )

                    # 成长性要求：仅在 comprehensive 可用时启用；daily_basic-only 用技术趋势兜底
                    if data_mode != "daily_basic" and growth_score <= 70:
                        logger.debug(
                            f"[{symbol}] 成长性不足 - 成长评分:{growth_score:.1f} (要求>70) "
                            f"[trace_id={trace_id}]"
                        )
                        continue

                    # 获取技术指标
                    try:
                        indicators = self._get_basic_technical_indicators(symbol)

                        # 趋势型技术筛选：上升趋势+动量指标
                        rsi = indicators.get("rsi", 50)
                        macd_signal = indicators.get("macd_signal", 0)
                        ma_trend = indicators.get("ma_trend", "neutral")

                        # 技术条件：RSI在30-70区间，MACD金叉，均线上升
                        tech_confirmed = 30 < rsi < 70 and macd_signal > 0 and ma_trend == "up"

                        if not tech_confirmed:
                            logger.debug(
                                f"[{symbol}] 技术趋势不确认 - "
                                f"RSI:{rsi:.1f}, MACD:{macd_signal:.2f}, "
                                f"MA趋势:{ma_trend} [trace_id={trace_id}]"
                            )
                            continue

                    except Exception as tech_error:
                        logger.debug(
                            f"[{symbol}] 技术指标计算失败: {tech_error} [trace_id={trace_id}]"
                        )
                        continue

                    # 趋势型评分加成
                    bonus_score = 0

                    # 成长评分>80奖励
                    if data_mode != "daily_basic" and growth_score > 80:
                        bonus_score += 5

                    # 高级估值合理性检查
                    advanced_val = analysis.get("advanced_valuation", {})
                    peg = advanced_val.get("peg")
                    peg_rating = advanced_val.get("peg_rating", "N/A")

                    # PEG<2.0奖励（成长股估值合理）
                    if peg is not None and peg < 2.0:
                        bonus_score += 5

                    # 强劲动量奖励
                    if rsi > 60:  # 强势区间
                        bonus_score += 3

                    # 本地派生收益加成（可选：缺失则跳过）
                    try:
                        if (
                            isinstance(local_feats, pd.DataFrame)
                            and (not local_feats.empty)
                            and (sym in local_feats.index)
                        ):
                            rr = pd.to_numeric(
                                local_feats.loc[sym].get("return_20d"),
                                errors="coerce",
                            )
                            if pd.notna(rr):
                                bonus_score += max(0.0, float(rr)) * 50.0
                    except Exception:
                        pass

                    # 综合评分 + 趋势奖励
                    final_score = analysis["comprehensive_score"] + bonus_score

                    stock_scores.append(
                        {
                            "symbol": sym,
                            "score": final_score,
                            "comprehensive_score": analysis["comprehensive_score"],
                            "rating": analysis["rating"],
                            "growth_score": growth_score,
                            "peg": peg,
                            "peg_rating": peg_rating,
                            "rsi": rsi,
                            "ma_trend": ma_trend,
                            "data_mode": data_mode,
                        }
                    )

                except Exception as e:
                    logger.error(f"计算股票 {symbol} 时出错 [trace_id={trace_id}]: {e}")
                    continue

            # 按最终评分排序
            stock_scores.sort(key=lambda x: x["score"], reverse=True)
            selected_stocks = [item["symbol"] for item in stock_scores[:20]]

            score_list = [float(item["score"]) for item in stock_scores[: len(selected_stocks)]]
            self._pending_scores = score_list
            self._pending_diagnostics = {
                "mode": "traditional",
                "selection_kind": "trend",
                "as_of_yyyymmdd": str(as_of_yyyymmdd),
                "candidate_count": int(len(self.stock_pool)),
                "scored_count": int(len(stock_scores)),
                "fundamental_data_mode": "daily_basic" if offline_mode else "comprehensive",
            }
            self._pending_used_supervised = False

            logger.info(
                f"趋势型选股完成，选中 {len(selected_stocks)} 只股票 "
                f"（候选{len(stock_scores)}只） [trace_id={trace_id}]"
            )

            if stock_scores:
                top_stock = stock_scores[0]
                logger.info(
                    f"Top趋势股: {top_stock['symbol']} - 评分{top_stock['score']:.1f} "
                    f"(综合{top_stock['comprehensive_score']:.1f} + 趋势奖励), "
                    f"评级{top_stock['rating']}, 成长{top_stock['growth_score']:.1f}, "
                    f"PEG:{top_stock['peg_rating']}, RSI:{top_stock['rsi']:.1f} "
                    f"[trace_id={trace_id}]"
                )

            return selected_stocks

        except Exception as e:
            logger.error(f"选择趋势型股票时发生错误 [trace_id={trace_id}]: {e}")
            return []

    def _get_market_adaptive_thresholds(self, market_env: dict[str, Any]) -> dict[str, Any]:
        """根据市场环境动态调整筛选阈值

        Args:
            market_env: 市场环境字典，包含environment字段

        Returns:
            阈值配置字典
        """
        environment = market_env.get("environment", "oscillating")

        # 牛市策略（进攻型）：成长优先
        if environment == "bullish":
            return {
                "strategy_type": "aggressive",
                "min_comprehensive_score": 65.0,  # 综合评分要求降低
                "min_rating": "C",  # 评级要求降低
                "min_growth_score": 80.0,  # 成长评分要求高
                "min_profitability_score": 60.0,  # 盈利要求适中
                "min_health_score": 60.0,  # 健康要求适中
                "max_peg": 1.5,  # PEG<1.5
                "min_revenue_growth": 0.20,  # 营收增长>20%
                "risk_tolerance": "medium",  # 中等风险容忍度
                "focus": "growth",  # 聚焦成长
                "bonus_weights": {
                    "growth": 10,  # 成长股大幅加分
                    "peg_undervalued": 8,
                    "high_momentum": 5,
                },
            }

        # 熊市策略（防御型）：质量优先
        elif environment == "bearish":
            return {
                "strategy_type": "defensive",
                "min_comprehensive_score": 75.0,  # 综合评分要求高
                "min_rating": "B",  # 评级要求高
                "min_growth_score": 50.0,  # 成长要求降低
                "min_profitability_score": 80.0,  # 盈利要求高
                "min_health_score": 80.0,  # 健康要求高
                "max_debt_ratio": 0.50,  # 负债率<50%
                "min_dividend_yield": 0.03,  # 股息率>3%
                "min_roe": 0.12,  # ROE>12%
                "min_cash_ratio": 0.30,  # 现金比率>30%
                "risk_tolerance": "low",  # 低风险容忍度
                "focus": "quality",  # 聚焦质量
                "bonus_weights": {
                    "health_a_plus": 10,  # 健康A+大幅加分
                    "profitability_a_plus": 10,
                    "high_dividend": 8,
                    "low_debt": 5,
                },
            }

        # 震荡市策略（平衡型）：平衡选股
        else:  # oscillating
            return {
                "strategy_type": "balanced",
                "min_comprehensive_score": 70.0,  # 综合评分适中
                "min_rating": "C",  # 评级适中
                "min_growth_score": 65.0,  # 成长要求适中
                "min_profitability_score": 70.0,  # 盈利要求适中
                "min_health_score": 70.0,  # 健康要求适中
                "min_roe": 0.10,  # ROE>10%
                "max_peg": 1.5,  # PEG<1.5
                "risk_tolerance": "medium",  # 中等风险容忍度
                "focus": "balanced",  # 平衡策略
                "bonus_weights": {
                    "balanced_scores": 5,  # 各项均衡加分
                    "peg_fair": 3,
                    "moderate_growth": 3,
                },
            }

    def _fundamental_filter(
        self,
        symbol: str,
        min_score: float = 60.0,
        min_rating: str = "C",
        trace_id: str | None = None,
    ) -> dict[str, Any] | None:
        """综合财务筛选（使用FundamentalAnalyzer的comprehensive_analysis）

        Args:
            symbol: 股票代码
            min_score: 最低综合评分（0-100）
            min_rating: 最低评级（A+/A/B/C/D）
            trace_id: 追踪ID

        Returns:
            如果通过筛选，返回综合分析结果；否则返回None
        """
        try:
            as_of_yyyymmdd = self._get_as_of_yyyymmdd()

            # 离线优先：当前本地 SSOT 仅覆盖 daily_basic（日频快照）。若强依赖
            # “成长/盈利/健康”等财报字段，会导致筛选链路产空。
            daily_basic = self._load_daily_basic_snapshot(as_of_yyyymmdd)
            has_daily_basic = (daily_basic is not None) and (not daily_basic.empty)

            # 在线/全量基本面：仅在明确注入 loader 时启用；否则使用 daily_basic-only。
            use_comprehensive = bool(
                getattr(self.fundamental_analyzer, "tushare_loader", None)
            )
            if use_comprehensive:
                analysis = self.fundamental_analyzer.comprehensive_analysis(symbol)
                if isinstance(analysis, dict) and "data_mode" not in analysis:
                    analysis["data_mode"] = "comprehensive"
            else:
                if (not has_daily_basic) or (str(symbol) not in daily_basic.index):
                    return None

                row = daily_basic.loc[str(symbol)]
                pe = pd.to_numeric(row.get("pe"), errors="coerce")
                pb = pd.to_numeric(row.get("pb"), errors="coerce")
                ps = pd.to_numeric(row.get("ps"), errors="coerce")
                dv_ttm = pd.to_numeric(row.get("dv_ttm"), errors="coerce")

                dividend_yield = None
                try:
                    if pd.notna(dv_ttm):
                        v = float(dv_ttm)
                        if v >= 0:
                            dividend_yield = v / 100.0
                except Exception:
                    dividend_yield = None

                score = 0.0
                try:
                    if pd.notna(pe):
                        v = float(pe)
                        if v > 0:
                            score += max(0.0, 30.0 - v) * 2.0  # 0..60
                except Exception:
                    pass
                try:
                    if pd.notna(pb):
                        v = float(pb)
                        if v > 0:
                            score += max(0.0, 5.0 - v) * 10.0  # 0..50
                except Exception:
                    pass
                try:
                    if dividend_yield is not None:
                        score += min(float(dividend_yield), 0.05) / 0.05 * 10.0
                except Exception:
                    pass
                score = float(max(0.0, min(100.0, score)))

                if score >= 90:
                    rating = "A+"
                    recommendation = "强烈推荐"
                elif score >= 80:
                    rating = "A"
                    recommendation = "推荐"
                elif score >= 70:
                    rating = "B"
                    recommendation = "谨慎推荐"
                elif score >= 60:
                    rating = "C"
                    recommendation = "观望"
                else:
                    rating = "D"
                    recommendation = "不推荐"

                def _dividend_rating(y: float | None) -> str:
                    if y is None:
                        return "unknown"
                    if y >= 0.03:
                        return "high"
                    if y >= 0.01:
                        return "medium"
                    return "low"

                analysis = {
                    "symbol": str(symbol),
                    "data_mode": "daily_basic",
                    "comprehensive_score": score,
                    "rating": rating,
                    "recommendation": recommendation,
                    "scores": {
                        "valuation": score,
                        "growth": 0.0,
                        "profitability": 0.0,
                        "health": 0.0,
                    },
                    "ratings": {"profitability": "N/A", "health": "N/A"},
                    "advanced_valuation": {
                        "peg": None,
                        "peg_rating": "N/A",
                        "ev_ebitda": None,
                        "ev_ebitda_rating": "N/A",
                        "dividend_yield": dividend_yield,
                        "dividend_rating": _dividend_rating(dividend_yield),
                    },
                    "risk_assessment": {
                        "risk_level": "unknown",
                        "risk_count": 0,
                        "risks": [],
                        "summary": "本地仅有 daily_basic 快照，缺少财报健康/偿债口径",
                    },
                    "raw_daily_basic": {
                        "pe": None if pd.isna(pe) else float(pe),
                        "pb": None if pd.isna(pb) else float(pb),
                        "ps": None if pd.isna(ps) else float(ps),
                        "dv_ttm": None if pd.isna(dv_ttm) else float(dv_ttm),
                    },
                }

            if "error" in analysis:
                logger.debug(f"[{symbol}] 财务分析失败: {analysis['error']} [trace_id={trace_id}]")
                return None

            # 获取综合评分和评级
            comprehensive_score = analysis.get("comprehensive_score", 0)
            rating = analysis.get("rating", "D")

            # 评级映射
            rating_map = {"A+": 5, "A": 4, "B": 3, "C": 2, "D": 1}
            min_rating_value = rating_map.get(min_rating, 2)
            current_rating_value = rating_map.get(rating, 1)

            # 评分和评级筛选
            if comprehensive_score >= min_score and current_rating_value >= min_rating_value:
                logger.debug(
                    f"[{symbol}] 通过财务筛选 - 评分:{comprehensive_score:.1f}, 评级:{rating} "
                    f"[trace_id={trace_id}]"
                )
                return analysis
            else:
                logger.debug(
                    f"[{symbol}] 未通过财务筛选 - "
                    f"评分:{comprehensive_score:.1f}(要求≥{min_score}), "
                    f"评级:{rating}(要求≥{min_rating}) [trace_id={trace_id}]"
                )
                return None

        except Exception as e:
            logger.error(f"[{symbol}] 财务筛选异常: {e} [trace_id={trace_id}]")
            return None

    def _select_opportunistic_stocks(
        self,
        market_env: dict[str, Any],
        trace_id: str | None = None,
    ) -> list[str]:
        """选择机会型股票（增强版：使用综合财务分析）"""
        if not self.stock_pool:
            logger.warning(f"股票池未设置 [trace_id={trace_id}]")
            return []

        try:
            selected_stocks = []
            stock_scores = []  # 用于排序

            as_of_yyyymmdd = self._get_as_of_yyyymmdd()
            offline_mode = not bool(getattr(self.fundamental_analyzer, "tushare_loader", None))

            for symbol in self.stock_pool:
                try:
                    # 使用综合财务筛选（机会型要求：综合评分≥60）
                    sym = str(symbol)
                    min_score = 45.0 if offline_mode else 60.0
                    analysis = self._fundamental_filter(
                        sym, min_score=float(min_score), min_rating="C", trace_id=trace_id
                    )

                    if analysis is None:
                        continue

                    data_mode = str(
                        analysis.get("data_mode")
                        or ("daily_basic" if offline_mode else "comprehensive")
                    )

                    # 机会型偏好：低估股票
                    advanced_val = analysis.get("advanced_valuation", {})
                    peg = advanced_val.get("peg")
                    peg_rating = advanced_val.get("peg_rating", "N/A")
                    ev_rating = advanced_val.get("ev_ebitda_rating", "N/A")

                    # 优先选择：PEG<1.0（低估）或 EV/EBITDA<8（合理）
                    bonus_score = 0
                    if peg_rating == "undervalued":
                        bonus_score += 10
                    if ev_rating == "undervalued":
                        bonus_score += 10

                    # 综合评分 + 低估奖励
                    final_score = analysis["comprehensive_score"] + bonus_score

                    stock_scores.append(
                        {
                            "symbol": sym,
                            "score": final_score,
                            "comprehensive_score": analysis["comprehensive_score"],
                            "rating": analysis["rating"],
                            "peg": peg,
                            "peg_rating": peg_rating,
                            "data_mode": data_mode,
                        }
                    )

                except Exception as e:
                    logger.error(f"分析股票 {symbol} 基本面时出错 [trace_id={trace_id}]: {e}")
                    continue

            # 按最终评分排序
            stock_scores.sort(key=lambda x: x["score"], reverse=True)
            selected_stocks = [item["symbol"] for item in stock_scores[:20]]

            score_list = [float(item["score"]) for item in stock_scores[: len(selected_stocks)]]
            self._pending_scores = score_list
            self._pending_diagnostics = {
                "mode": "traditional",
                "selection_kind": "opportunistic",
                "as_of_yyyymmdd": str(as_of_yyyymmdd),
                "candidate_count": int(len(self.stock_pool)),
                "scored_count": int(len(stock_scores)),
                "fundamental_data_mode": "daily_basic" if offline_mode else "comprehensive",
            }
            self._pending_used_supervised = False

            logger.info(
                f"机会型选股完成，选中 {len(selected_stocks)} 只股票 "
                f"（候选{len(stock_scores)}只） [trace_id={trace_id}]"
            )

            if stock_scores:
                top_stock = stock_scores[0]
                logger.info(
                    f"Top机会股: {top_stock['symbol']} - 评分{top_stock['score']:.1f} "
                    f"(综合{top_stock['comprehensive_score']:.1f} + 低估奖励), "
                    f"评级{top_stock['rating']}, PEG:{top_stock['peg_rating']} "
                    f"[trace_id={trace_id}]"
                )

            return selected_stocks

        except Exception as e:
            logger.error(f"选择机会型股票时发生错误 [trace_id={trace_id}]: {e}")
            return []

    def get_performance_report(self) -> dict[str, Any]:
        """获取选股性能报告"""
        return {
            "performance_stats": self.performance_stats.copy(),
            "recent_selections": self.selection_history[-10:] if self.selection_history else [],
            "moe_coordinator_stats": (
                self.moe_coordinator.get_performance_report() if self.moe_coordinator else None
            ),
        }

    def update_moe_rollout_percentage(self, percentage: float):
        """更新MoE灰度发布比例"""
        if 0.0 <= percentage <= 100.0:
            self.moe_rollout_percentage = percentage
            logger.info(f"MoE灰度发布比例更新为: {percentage}%")
        else:
            logger.error(f"无效的灰度发布比例: {percentage}")

    def update_config(self, new_config: dict[str, Any]):
        """更新配置参数"""
        self.config.update(new_config)
        self.min_market_cap = self.config.get("min_market_cap", self.min_market_cap)
        self.max_pe_ratio = self.config.get("max_pe_ratio", self.max_pe_ratio)
        self.min_roe = self.config.get("min_roe", self.min_roe)
        self.min_dividend_yield = self.config.get("min_dividend_yield", self.min_dividend_yield)
        self.use_moe = self.config.get("use_moe", self.use_moe)
        logger.info(f"配置已更新: {new_config}")

    def get_status(self) -> dict[str, Any]:
        """获取选择器状态"""
        return {
            "selector_name": "StockSelector",
            "config": self.config,
            "stock_pool_size": len(self.stock_pool) if self.stock_pool else 0,
            "use_moe": self.use_moe,
        }


def generate_trace_id() -> str:
    """生成追踪ID"""
    return str(uuid.uuid4())[:8]


def create_stock_selector(
    config: dict[str, Any] | None = None,
    *,
    data_manager: Any | None = None,
) -> StockSelector:
    """创建股票选择器实例的工厂函数"""
    return StockSelector(config, data_manager=data_manager)
