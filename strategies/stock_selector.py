#!/usr/bin/env python3
"""股票选择器模块

基于多种因子和策略选择合适的股票进行投资。
当前正式运行面只保留传统规则 / 监督学习 / LGBMRanker 选股分支。
"""

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from share.interfaces import IMarketEnvJudge
from share.types.market_environment_types import (
    MarketEnvironment,
    MarketEnvironmentScore,
    TrendDirection,
    VolatilityState,
)
from share.utils.daily_basic_fundamental_service import (
    LocalDailyBasicFundamentalService,
)
from zcore.indicators.technical_indicator_calculator import TechnicalIndicatorCalculator
from zinfra.logging.log_config import get_logger

# 审计追踪
try:
    from zinfra.base.audit import AuditLogger

    AUDIT_AVAILABLE = True
except ImportError:
    AUDIT_AVAILABLE = False

logger = get_logger(__name__)

SELECTOR_DIAGNOSTIC_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    ImportError,
)
SELECTOR_DATA_MANAGER_INJECTION_EXCEPTIONS = (
    AttributeError,
    TypeError,
    ValueError,
    RuntimeError,
)
SELECTOR_MARKET_JUDGE_RESOLVE_EXCEPTIONS = (
    ImportError,
    AttributeError,
    RuntimeError,
    TypeError,
    ValueError,
)
SELECTOR_AUDIT_LOGGER_INIT_EXCEPTIONS = (
    AttributeError,
    TypeError,
    ValueError,
    RuntimeError,
    OSError,
)
SELECTOR_CSV_READ_EXCEPTIONS = (
    OSError,
    UnicodeDecodeError,
    TypeError,
    ValueError,
)
SELECTOR_SHARE_CAPITAL_MERGE_EXCEPTIONS = (
    OSError,
    UnicodeDecodeError,
    TypeError,
    ValueError,
    KeyError,
)
SELECTOR_TOPLEVEL_SELECTION_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
SELECTOR_LGBM_PAYLOAD_EXCEPTIONS = (
    ImportError,
    AttributeError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
)
SELECTOR_LGBM_SCORING_EXCEPTIONS = (
    ImportError,
    AttributeError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
)
SELECTOR_AUDIT_LOG_EXCEPTIONS = (
    AttributeError,
    TypeError,
    ValueError,
    RuntimeError,
    OSError,
)


class StockSelector:
    """股票选择器类

    当前正式运行面只保留传统规则 / 监督学习 / LGBMRanker 选股分支。
    """

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        *,
        data_manager: Any | None = None,
        market_judge: IMarketEnvJudge | None = None,
    ):
        """初始化股票选择器

        Args:
            config: 配置参数字典

        """
        self.config = dict(config or {})
        self.min_market_cap = self.config.get("min_market_cap", 1000000000)  # 10亿
        self.max_pe_ratio = self.config.get("max_pe_ratio", 30)
        self.min_roe = self.config.get("min_roe", 0.1)  # 10%
        self.min_dividend_yield = self.config.get("min_dividend_yield", 0.02)  # 2%

        # 技术指标计算器可选注入数据管理器（用于复用上层已加载的数据/缓存策略）。
        # 不强制依赖具体接口，避免在选股模块引入跨层耦合；如果不兼容则退化为默认行为。
        self.tech_calculator = TechnicalIndicatorCalculator()
        if data_manager is not None and hasattr(self.tech_calculator, "set_data_manager"):
            try:
                # TechnicalIndicatorCalculator.set_data_manager 期望 IDataManager；
                # 这里允许上游传入 IUnifiedDataManager 等兼容实现，运行时由实现方兜底。
                self.tech_calculator.set_data_manager(data_manager)
            except SELECTOR_DATA_MANAGER_INJECTION_EXCEPTIONS as exc:
                logger.warning(f"技术指标计算器注入 data_manager 失败，将使用默认数据源: {exc}")
        # 约束：strategies 层禁止反向依赖 zservices（避免双向依赖）。
        # MarketEnvJudge 必须通过主 DI（SSOT: zinfra.di.container.Container）提供；
        # 禁止从 share.di 全局注册表读取（share.di 逐步退役，避免脑裂真值源）。
        self.market_judge: IMarketEnvJudge | None = market_judge
        if self.market_judge is None:
            try:
                from zinfra.di.container import Container

                mj = Container.get_instance().try_resolve(IMarketEnvJudge)
                if mj is not None:
                    self.market_judge = mj
            except SELECTOR_MARKET_JUDGE_RESOLVE_EXCEPTIONS:
                self.market_judge = None
        self.data_manager = data_manager
        self._as_of_date: str | None = None
        self._lgbm_ranker_model_cache: dict[str, dict[str, Any] | None] = {}
        self._last_selection_payload: dict[str, Any] | None = None
        self._pending_scores: list[float] | None = None
        self._pending_diagnostics: dict[str, Any] | None = None
        self._daily_basic_fundamental_service = LocalDailyBasicFundamentalService()

        if "use_moe" in self.config:
            logger.info("StockSelector 已移除退役的 use_moe 配置，正式选股不再暴露 MoE 开关")
            self.config.pop("use_moe", None)

        # 审计日志
        self.audit_logger = None
        if AUDIT_AVAILABLE:
            try:
                self.audit_logger = AuditLogger()
            except SELECTOR_AUDIT_LOGGER_INIT_EXCEPTIONS as e:
                logger.warning(f"审计日志初始化失败: {e}")

        # 股票池
        self.stock_pool: list[str] | None = None

        # 选股历史和性能统计
        self.selection_history: list[dict[str, Any]] = []
        self.performance_stats = {
            "total_selections": 0,
            "traditional_selections": 0,
            "total_duration": 0.0,
            "avg_duration": 0.0,
            "error_count": 0,
            "last_selection_count": 0,
            "formal_lgbm_primary_count": 0,
            "legacy_fallback_count": 0,
            "legacy_fallback_reason_counts": {},
            "selector_runtime_path_last": "",
        }

        logger.info("股票选择器初始化完成 [formal_selection_mode=traditional_or_model_ranker_only]")

    def _allow_legacy_traditional_fallback(self) -> bool:
        return bool(self.config.get("allow_legacy_traditional_fallback", False))

    def _formal_selection_fail_fast_enabled(self) -> bool:
        return bool(self.config.get("lgbm_ranker_enabled", False)) and not self._allow_legacy_traditional_fallback()

    def _mark_selector_runtime_path(
        self,
        *,
        runtime_path: str,
        trader_type: str,
        legacy_fallback_active: bool,
        legacy_fallback_reason: str | None = None,
    ) -> None:
        """补运行路径诊断，不改变正式选股结果。"""
        diagnostics = (
            dict(self._pending_diagnostics)
            if isinstance(self._pending_diagnostics, dict)
            else {}
        )
        diagnostics["selector_runtime_path"] = str(runtime_path)
        diagnostics["selector_runtime_trader_type"] = str(trader_type)
        diagnostics["legacy_fallback_active"] = bool(legacy_fallback_active)
        if legacy_fallback_active:
            diagnostics["legacy_runtime_path_status"] = (
                "legacy_lane_degraded_formal_primary_unavailable"
            )
            diagnostics["legacy_fallback_reason"] = str(
                legacy_fallback_reason or "lgbm_ranker_unavailable_or_failed"
            )
            diagnostics["legacy_fallback_fundamental_contract_mode"] = (
                "daily_basic_only"
                if bool(self._uses_daily_basic_fundamental_only())
                else "mixed_or_comprehensive"
            )
        else:
            diagnostics["legacy_runtime_path_status"] = "formal_primary_path"
        self._pending_diagnostics = diagnostics

    def _record_selector_runtime_path_stats(self) -> None:
        """把运行路径诊断沉淀到轻量统计状态，便于后续评估 legacy 删除条件。"""
        diagnostics = self._pending_diagnostics
        if not isinstance(diagnostics, dict):
            return

        runtime_path = str(diagnostics.get("selector_runtime_path") or "").strip()
        if runtime_path:
            self.performance_stats["selector_runtime_path_last"] = runtime_path

        if bool(diagnostics.get("legacy_fallback_active")):
            self.performance_stats["legacy_fallback_count"] += 1
            reason = str(
                diagnostics.get("legacy_fallback_reason")
                or "lgbm_ranker_unavailable_or_failed"
            ).strip()
            reason_counts = self.performance_stats.get("legacy_fallback_reason_counts")
            if not isinstance(reason_counts, dict):
                reason_counts = {}
            reason_counts[reason] = int(reason_counts.get(reason, 0)) + 1
            self.performance_stats["legacy_fallback_reason_counts"] = reason_counts
        elif runtime_path == "formal_lgbm_ranker_primary":
            self.performance_stats["formal_lgbm_primary_count"] += 1

    def _build_market_env_score_fallback(self) -> MarketEnvironmentScore:
        """在缺失 MarketEnvJudge 时返回稳定默认（避免在 MoE 研究链路里硬崩）。"""
        from datetime import datetime

        return MarketEnvironmentScore(
            environment=MarketEnvironment.NEUTRAL,
            confidence=0.5,
            probability_distribution={MarketEnvironment.NEUTRAL: 1.0},
            volatility_state=VolatilityState.MEDIUM,
            trend_direction=TrendDirection.SIDEWAYS,
            trend_strength=0.0,
            timestamp=datetime.now(),
        )

    def _build_lgbm_runtime_readiness(self, trader_type: str) -> dict[str, Any]:
        """只读诊断：汇总 formal LGBM path 的前置可用性，不改变行为。"""
        model_payload = self._load_lgbm_ranker_model(str(trader_type))
        readiness = {
            "enabled": bool(self.config.get("lgbm_ranker_enabled", False)),
            "stock_pool_ready": self.stock_pool is not None,
            "data_manager_ready": self.data_manager is not None
            and callable(getattr(self.data_manager, "get_stock_data", None)),
            "as_of_date_ready": bool(self._as_of_date),
            "model_payload_ready": isinstance(model_payload, dict),
        }
        readiness["ready"] = all(bool(readiness[key]) for key in (
            "enabled",
            "stock_pool_ready",
            "data_manager_ready",
            "as_of_date_ready",
            "model_payload_ready",
        ))
        return readiness

    def _build_lgbm_unavailable_reason(
        self,
        *,
        readiness: dict[str, Any],
    ) -> str:
        if not bool(readiness.get("enabled")):
            return "lgbm_ranker_disabled"
        if not bool(readiness.get("stock_pool_ready")):
            return "stock_pool_missing"
        if not bool(readiness.get("data_manager_ready")):
            return "data_manager_missing"
        if not bool(readiness.get("as_of_date_ready")):
            return "as_of_date_missing"
        if not bool(readiness.get("model_payload_ready")):
            return "lgbm_model_payload_missing"
        return "lgbm_ranker_unavailable_or_failed"

    def _mark_lgbm_runtime_readiness(
        self,
        *,
        trader_type: str,
        readiness: dict[str, Any],
    ) -> None:
        diagnostics = (
            dict(self._pending_diagnostics)
            if isinstance(self._pending_diagnostics, dict)
            else {}
        )
        diagnostics["formal_lgbm_runtime_readiness"] = dict(readiness)
        diagnostics["formal_lgbm_readiness_status"] = (
            "ready" if bool(readiness.get("ready")) else "not_ready"
        )
        diagnostics["formal_lgbm_runtime_trader_type"] = str(trader_type)
        diagnostics["formal_lgbm_unavailable_reason"] = self._build_lgbm_unavailable_reason(
            readiness=readiness,
        )
        self._pending_diagnostics = diagnostics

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
        return self._daily_basic_fundamental_service.load_snapshot(str(as_of_yyyymmdd))

    def _uses_daily_basic_fundamental_only(self) -> bool:
        """当前正式选股主线仅使用本地 daily_basic 口径。"""
        return True

    def _build_fundamental_analysis_from_daily_basic(
        self,
        *,
        symbol: str,
        row: pd.Series,
    ) -> dict[str, Any]:
        """把本地 daily_basic 快照统一映射为选股侧稳定消费契约。"""
        return self._daily_basic_fundamental_service.build_analysis_from_row(
            symbol=str(symbol),
            row=row,
        )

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
            except SELECTOR_CSV_READ_EXCEPTIONS:
                try:
                    df = pd.read_csv(p)
                    keep = [c for c in ["symbol", "close", "amount"] if c in df.columns]
                    df = df.loc[:, keep]
                except SELECTOR_CSV_READ_EXCEPTIONS:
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
                except SELECTOR_SHARE_CAPITAL_MERGE_EXCEPTIONS:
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

            if self.stock_pool is None:
                logger.warning("股票池未设置")
                return []

            logger.info(f"使用正式选股主链选择股票 [trace_id={trace_id}]")
            selections = self._select_stocks_traditional(market_data, trader_type, trace_id)
            self.performance_stats["traditional_selections"] += 1
            self._record_selector_runtime_path_stats()

            # 更新性能统计
            self._update_performance_stats(start_time, len(selections))

            # 记录选股历史
            self._record_selection_history(
                trader_type,
                selections,
                False,
                trace_id,
                start_time,
                scores=self._pending_scores,
                diagnostics=self._pending_diagnostics,
            )

            # 审计选股过程
            self._audit_selection(
                trader_type,
                selections,
                market_data,
                False,
                trace_id,
            )

            return selections

        except SELECTOR_TOPLEVEL_SELECTION_EXCEPTIONS as e:
            logger.error(f"选择股票时发生错误 [trace_id={trace_id}]: {e}")
            self.performance_stats["error_count"] += 1
            if self._formal_selection_fail_fast_enabled():
                raise
            return []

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
            readiness = self._build_lgbm_runtime_readiness(str(trader_type))
            self._mark_lgbm_runtime_readiness(
                trader_type=str(trader_type),
                readiness=readiness,
            )
            # LGBMRanker 优先（若启用并可用）：这是当前唯一正式模型主链。
            lgbm_ranker = self._select_stocks_lgbm_ranker(market_data, trader_type, trace_id)
            if lgbm_ranker is not None:
                self._mark_selector_runtime_path(
                    runtime_path="formal_lgbm_ranker_primary",
                    trader_type=str(trader_type),
                    legacy_fallback_active=False,
                )
                return lgbm_ranker

            legacy_fallback_reason = (
                "lgbm_ranker_unavailable_or_failed"
                if bool(self.config.get("lgbm_ranker_enabled", False))
                else "lgbm_ranker_disabled"
            )
            if bool(self.config.get("lgbm_ranker_enabled", False)) and not self._allow_legacy_traditional_fallback():
                diagnostics = (
                    dict(self._pending_diagnostics)
                    if isinstance(self._pending_diagnostics, dict)
                    else {}
                )
                diagnostics["selector_runtime_path"] = "formal_lgbm_ranker_primary_unavailable"
                diagnostics["legacy_fallback_active"] = False
                diagnostics["legacy_fallback_blocked"] = True
                diagnostics["legacy_fallback_reason"] = str(legacy_fallback_reason)
                diagnostics["legacy_runtime_path_status"] = "formal_primary_unavailable_fail_fast"
                self._pending_diagnostics = diagnostics
                raise RuntimeError(f"formal_lgbm_ranker_unavailable:{legacy_fallback_reason}")

            # 判断市场环境
            mj = self.market_judge
            market_env_result = (
                mj.judge_market_state(market_data) if mj is not None else self._build_market_env_score_fallback()
            )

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
                out = self._select_stable_stocks(market_env, trace_id)
                self._mark_selector_runtime_path(
                    runtime_path="legacy_traditional_fallback_lane",
                    trader_type=str(trader_type),
                    legacy_fallback_active=True,
                    legacy_fallback_reason=legacy_fallback_reason,
                )
                return out
            if trader_type == "trend":
                out = self._select_trend_stocks(market_env, trace_id)
                self._mark_selector_runtime_path(
                    runtime_path="legacy_traditional_fallback_lane",
                    trader_type=str(trader_type),
                    legacy_fallback_active=True,
                    legacy_fallback_reason=legacy_fallback_reason,
                )
                return out
            if trader_type == "opportunistic":
                out = self._select_opportunistic_stocks(market_env, trace_id)
                self._mark_selector_runtime_path(
                    runtime_path="legacy_traditional_fallback_lane",
                    trader_type=str(trader_type),
                    legacy_fallback_active=True,
                    legacy_fallback_reason=legacy_fallback_reason,
                )
                return out
            if trader_type == "explorer":
                out = self._select_explorer_stocks(
                    market_env=market_env,
                    market_data=market_data,
                    trace_id=trace_id,
                )
                self._mark_selector_runtime_path(
                    runtime_path="legacy_traditional_fallback_lane",
                    trader_type=str(trader_type),
                    legacy_fallback_active=True,
                    legacy_fallback_reason=legacy_fallback_reason,
                )
                return out
            logger.error(f"未知的交易员类型: {trader_type} [trace_id={trace_id}]")
            return []

        except SELECTOR_DIAGNOSTIC_EXCEPTIONS as e:
            logger.error(f"传统选股过程出错 [trace_id={trace_id}]: {e}")
            if self._formal_selection_fail_fast_enabled():
                raise
            return []

    def _select_explorer_stocks(
        self,
        *,
        market_env: dict[str, Any],
        market_data: pd.DataFrame,
        trace_id: str,
    ) -> list[str]:
        """Thin wrapper: implementation moved to stock_selector_modules/stock_selector_trader_lane_selectors.py (avoid drift)."""
        from .stock_selector_modules.stock_selector_trader_lane_selectors import (
            _select_explorer_stocks as _impl,
        )

        return _impl(self, market_env=market_env, market_data=market_data, trace_id=trace_id)

    def _load_lgbm_ranker_model(self, trader_type: str) -> dict[str, Any] | None:
        key = str(trader_type).lower()
        if key in self._lgbm_ranker_model_cache:
            return self._lgbm_ranker_model_cache[key]

        try:
            from .stock_selector_lgbm_ranker import load_lgbm_ranker_payload

            payload = load_lgbm_ranker_payload(config=dict(self.config or {}), trader_type=key)
        except SELECTOR_LGBM_PAYLOAD_EXCEPTIONS:
            payload = None

        self._lgbm_ranker_model_cache[key] = payload if isinstance(payload, dict) else None
        return self._lgbm_ranker_model_cache[key]

    def _select_stocks_lgbm_ranker(
        self,
        market_data: pd.DataFrame,
        trader_type: str,
        trace_id: str,
    ) -> list[str] | None:
        """LGBMRanker 截面排序选股（可选路径）。"""
        if self.stock_pool is None:
            return None
        if not bool(self.config.get("lgbm_ranker_enabled", False)):
            return None
        if self.data_manager is None or not callable(getattr(self.data_manager, "get_stock_data", None)):
            logger.info(f"LGBMRanker 不可用：data_manager 缺失 [trace_id={trace_id}]")
            return None
        if not self._as_of_date:
            logger.info(f"LGBMRanker 不可用：as_of_date 未设置 [trace_id={trace_id}]")
            return None

        payload = self._load_lgbm_ranker_model(trader_type)
        if payload is None:
            logger.info(f"LGBMRanker 不可用：未找到可用模型 [trader_type={trader_type}, trace_id={trace_id}]")
            return None

        candidate_stocks = self._get_candidate_stocks(market_data, trace_id)
        if not candidate_stocks:
            return []

        try:
            from .stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

            scored, diag = score_candidates_with_lgbm_ranker(
                data_manager=self.data_manager,
                candidates=[str(s) for s in candidate_stocks],
                as_of_date=str(self._as_of_date),
                payload=payload,
                trader_type=str(trader_type),
            )
        except SELECTOR_LGBM_SCORING_EXCEPTIONS as exc:
            logger.info(f"LGBMRanker 评分失败: {exc} [trace_id={trace_id}]")
            return None

        selections = [s for s, _ in scored]
        scores = [float(v) for _s, v in scored]
        self._pending_scores = list(scores)
        self._pending_diagnostics = dict(diag or {})

        return selections

    def _get_candidate_stocks(self, market_data: pd.DataFrame, trace_id: str) -> list[str]:
        """获取候选股票池"""
        if self.stock_pool is None:
            logger.warning(f"股票池未设置 [trace_id={trace_id}]")
            return []

        # 重要约束（防脑裂 + 可测试性）：
        # - strategies 层不直接读取本地 SSOT 快照文件（suspend/stk_limit），避免单元测试依赖外部数据；
        # - 统一的快照加载与可交易性 gate 由 zservices/scheduler 层负责（并将必要的事实注入 market_snapshot）。
        # - 这里仅基于传入的 market_snapshot 做最小事实过滤，并复用共享的 TradabilityCheck 语义。
        from share.utils.tradability_checks import check_tradability_from_snapshot

        suspended: set[str] | None = None
        stk_limit: dict[str, dict[str, float]] | None = None

        # 基础筛选：剔除停牌、ST等股票
        candidate_stocks = []
        for stock_code in self.stock_pool:
            if stock_code not in market_data.index:
                continue
            if str(stock_code).startswith("ST"):
                continue

            chk = check_tradability_from_snapshot(
                symbol=str(stock_code),
                as_of_date=str(self._as_of_date or ""),
                market_snapshot=market_data,
                suspended=suspended,
                stk_limit=stk_limit,
                side="buy",
                price_field="open",
                require_bar_date_match=False,
            )
            if chk.is_tradable:
                candidate_stocks.append(str(stock_code))

        logger.debug(f"候选股票池: {len(candidate_stocks)}只 [trace_id={trace_id}]")
        return candidate_stocks

    def _prepare_stock_data(self, market_data: pd.DataFrame, stock_code: str) -> pd.DataFrame:
        """为单只股票准备数据"""
        if stock_code not in market_data.index:
            return pd.DataFrame()

        # 提取单只股票的数据
        stock_data = market_data.loc[[stock_code]].copy()
        return stock_data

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
    ):
        """记录选股历史"""
        history_record = {
            "timestamp": start_time.isoformat(),
            "trader_type": trader_type,
            "selections": selections,
            "selection_count": len(selections),
            "used_moe": used_moe,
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
        except SELECTOR_AUDIT_LOG_EXCEPTIONS as e:
            logger.error(f"审计日志记录失败 [trace_id={trace_id}]: {e}")

    def _select_stable_stocks(
        self,
        market_env: dict[str, Any],
        trace_id: str | None = None,
    ) -> list[str]:
        """Thin wrapper: implementation moved to stock_selector_modules/stock_selector_trader_lane_selectors.py (avoid drift)."""
        from .stock_selector_modules.stock_selector_trader_lane_selectors import (
            _select_stable_stocks as _impl,
        )

        return _impl(self, market_env=market_env, trace_id=trace_id)

    def _select_trend_stocks(
        self,
        market_env: dict[str, Any],
        trace_id: str | None = None,
    ) -> list[str]:
        """Thin wrapper: implementation moved to stock_selector_modules/stock_selector_trader_lane_selectors.py (avoid drift)."""
        from .stock_selector_modules.stock_selector_trader_lane_selectors import (
            _select_trend_stocks as _impl,
        )

        return _impl(self, market_env=market_env, trace_id=trace_id)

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
        """Thin wrapper: implementation moved to stock_selector_modules/stock_selector_fundamental_filters.py (avoid drift)."""
        from .stock_selector_modules.stock_selector_fundamental_filters import (
            _fundamental_filter as _impl,
        )

        return _impl(self, symbol=symbol, min_score=min_score, min_rating=min_rating, trace_id=trace_id)

    def _select_opportunistic_stocks(
        self,
        market_env: dict[str, Any],
        trace_id: str | None = None,
    ) -> list[str]:
        """Thin wrapper: implementation moved to stock_selector_modules/stock_selector_trader_lane_selectors.py (avoid drift)."""
        from .stock_selector_modules.stock_selector_trader_lane_selectors import (
            _select_opportunistic_stocks as _impl,
        )

        return _impl(self, market_env=market_env, trace_id=trace_id)

    def get_performance_report(self) -> dict[str, Any]:
        """获取选股性能报告"""
        return {
            "performance_stats": self.performance_stats.copy(),
            "recent_selections": self.selection_history[-10:] if self.selection_history else [],
            "selector_runtime_path_summary": {
                "last_runtime_path": str(
                    self.performance_stats.get("selector_runtime_path_last") or ""
                ),
                "formal_lgbm_primary_count": int(
                    self.performance_stats.get("formal_lgbm_primary_count", 0)
                ),
                "legacy_fallback_count": int(
                    self.performance_stats.get("legacy_fallback_count", 0)
                ),
                "legacy_fallback_reason_counts": dict(
                    self.performance_stats.get("legacy_fallback_reason_counts") or {}
                ),
            },
        }

    def update_config(self, new_config: dict[str, Any]):
        """更新配置参数"""
        self.config.update(new_config)
        self.config.pop("use_moe", None)
        self.min_market_cap = self.config.get("min_market_cap", self.min_market_cap)
        self.max_pe_ratio = self.config.get("max_pe_ratio", self.max_pe_ratio)
        self.min_roe = self.config.get("min_roe", self.min_roe)
        self.min_dividend_yield = self.config.get("min_dividend_yield", self.min_dividend_yield)
        logger.info(f"配置已更新: {new_config}")

    def get_status(self) -> dict[str, Any]:
        """获取选择器状态"""
        return {
            "selector_name": "StockSelector",
            "config": self.config,
            "stock_pool_size": len(self.stock_pool) if self.stock_pool else 0,
            "selector_runtime_path_summary": {
                "last_runtime_path": str(
                    self.performance_stats.get("selector_runtime_path_last") or ""
                ),
                "formal_lgbm_primary_count": int(
                    self.performance_stats.get("formal_lgbm_primary_count", 0)
                ),
                "legacy_fallback_count": int(
                    self.performance_stats.get("legacy_fallback_count", 0)
                ),
                "legacy_fallback_reason_counts": dict(
                    self.performance_stats.get("legacy_fallback_reason_counts") or {}
                ),
            },
        }


def generate_trace_id() -> str:
    """生成追踪ID"""
    return str(uuid.uuid4())[:8]


def create_stock_selector(
    config: dict[str, Any] | None = None,
    *,
    data_manager: Any | None = None,
    market_judge: IMarketEnvJudge | None = None,
) -> StockSelector:
    """创建股票选择器实例的工厂函数"""
    return StockSelector(config, data_manager=data_manager, market_judge=market_judge)
