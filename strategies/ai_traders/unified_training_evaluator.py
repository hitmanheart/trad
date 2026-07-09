"""
文件路径：strategies/ai_traders/unified_training_evaluator.py
文件名：unified_training_evaluator.py
文件职责：提供训练域统一评估入口，并保持训练域对 zcore/zinfra 的依赖隔离。

约束：
- 训练域只允许依赖 share 契约与本目录内实现；
- 不允许静默降级：缺少评估所需依赖时必须显式失败（抛错或返回失败 EvaluationResult）。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Protocol, cast

import numpy as np
import pandas as pd

from share.contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluationRequest,
    EvaluationResponse,
    EvaluationResult,
    EvaluatorType,
)
from share.contracts.unified_evaluator_schema import PerformanceMetrics
from share.interfaces import IModelEvaluator
from zinfra.logging import get_logger

from .evaluators import evaluate_rl_enhanced, evaluate_supervised_enhanced

logger = get_logger(__name__)
FACTS_ONLY_TRAINING_EVALUATOR_EXCEPTIONS = (
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    FloatingPointError,
    OverflowError,
)
EVALUATOR_ENUM_PARSE_EXCEPTIONS = (
    TypeError,
    ValueError,
)
OPTIONAL_BACKTEST_IMPORT_EXCEPTIONS = (
    ImportError,
    ModuleNotFoundError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    AttributeError,
)
TRAINING_EVALUATOR_RUNTIME_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    ImportError,
)

HAS_RL_SUPPORT = True
ConfigDict = Mapping[str, object]
JsonDict = dict[str, object]
TradeHistory = list[JsonDict]
EvaluationCache = dict[str, list[EvaluationResult]]


class _EvaluateProtocol(Protocol):
    def evaluate(self, request: EvaluationRequest, **kwargs: object) -> object: ...


class _BacktestProtocol(Protocol):
    def run_backtest(
        self,
        request_or_config: object,
        *,
        strategy_instance: object = None,
        market_data: object = None,
    ) -> JsonDict: ...


_PERFORMANCE_METRIC_INT_FIELDS = {"total_trades", "winning_trades", "losing_trades"}


def _as_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _as_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, str | int | float):
        try:
            return float(value)
        except (TypeError, ValueError, OverflowError):
            return default
    return default


def _as_int(value: object, default: int = 0) -> int:
    if isinstance(value, str | int | float):
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return default
    return default


def _cache_bucket(cache: EvaluationCache, key: str) -> list[EvaluationResult]:
    bucket = cache.get(key)
    if bucket is None:
        bucket = []
        cache[key] = bucket
    return bucket


def _empty_if_none(value: str | None) -> str:
    return "" if value is None else value


def _set_success_error_message_none(result: EvaluationResult) -> None:
    """Preserve legacy successful-evaluation payloads without widening the interface."""
    object.__setattr__(result, "error_message", None)


class UnifiedTrainingEvaluator:
    """训练域内统一评估器：以 share.contracts 为唯一 I/O 契约口径。"""

    def __init__(
        self,
        config: ConfigDict | None = None,
        evaluator: IModelEvaluator | None = None,
        reward_config: ConfigDict | None = None,
        **kwargs: object,
    ) -> None:
        self.config = dict(config) if isinstance(config, dict) else {}
        self.reward_config = dict(reward_config) if isinstance(reward_config, dict) else {}
        self.logger = get_logger(f"{__name__}.{self.__class__.__name__}")
        self.evaluation_cache: EvaluationCache = {}

        if reward_config:
            self.config.update({"reward_config": reward_config})
        for key, value in kwargs.items():
            self.config[key] = value

        self._evaluator = evaluator

        # 迁移期 patch 点（E2E/契约测试会 patch 这些字段）
        self._ssot_evaluator: _EvaluateProtocol | None = None
        self._backtest_evaluator: _BacktestProtocol | None = None
        # 兼容旧命名：部分 E2E 测试会 patch `_backtest_engine`
        self._backtest_engine: _BacktestProtocol | None = None
        # 增强评估占位（兼容增强契约）
        self.rl_evaluator: _EnhancedRLEvaluatorStub | None = _EnhancedRLEvaluatorStub()
        self.supervised_evaluator: _EnhancedSupervisedEvaluatorStub | None = _EnhancedSupervisedEvaluatorStub()
        self.model_comparator: _ModelComparatorStub | None = _ModelComparatorStub(self)

    def health_check(self) -> JsonDict:
        """健康检查：对外暴露组件可用性状态（facts-only）。

        说明：
        - 这里的 ssot/backtest 仅反映"是否已 wiring/可用"，不代表评估结果质量。
        - 统一评估器禁止"假装可用"：缺依赖/缺 wiring 的组件必须显示为 False。
        """
        diag: JsonDict = {}

        ssot_ok = bool(
            self._ssot_evaluator is not None and callable(getattr(self._ssot_evaluator, "evaluate", None))
        )

        # Backtest: prefer injected engine/evaluator; otherwise check if BacktestEngine is importable.
        backtest_ok = False
        injected = self._backtest_evaluator or self._backtest_engine
        if injected is not None and callable(getattr(injected, "run_backtest", None)):
            backtest_ok = True
        else:
            try:
                from backtest.engine.backtest_engine import BacktestEngine  # noqa: F401

                backtest_ok = True
            except OPTIONAL_BACKTEST_IMPORT_EXCEPTIONS as exc:  # pragma: no cover
                diag["backtest_import_error"] = str(exc)

        components = {
            "rl_enhanced": bool(self.rl_evaluator is not None),
            "supervised_enhanced": bool(self.supervised_evaluator is not None),
            "ssot": bool(ssot_ok),
            "backtest": bool(backtest_ok),
        }
        out: JsonDict = {"status": "healthy", "components": components}
        if diag:
            out["diagnostics"] = diag
        return out

    def _performance_metrics_from_dict(self, payload: ConfigDict) -> PerformanceMetrics:
        """从 dict 构造 PerformanceMetrics（忽略未知字段）。"""
        if not isinstance(payload, Mapping):
            return PerformanceMetrics()
        allowed = set(PerformanceMetrics.__dataclass_fields__.keys())
        metrics = PerformanceMetrics()
        for key, value in payload.items():
            if key not in allowed:
                continue
            if key in _PERFORMANCE_METRIC_INT_FIELDS:
                setattr(metrics, key, _as_int(value))
            else:
                setattr(metrics, key, _as_float(value))
        return metrics

    def _calculate_real_metrics(self, payload: ConfigDict) -> PerformanceMetrics:
        """Backtest 路径的真实指标计算入口（facts-only）。

        Contract:
        - If evaluator already returns a `performance_metrics` dict, trust it.
        - Otherwise, derive metrics from engine facts (daily_returns / portfolio_history / trade_history).
        - Never fabricate data: if no usable facts are present, return empty metrics (all zeros).

        Note:
        - This keeps UnifiedTrainingEvaluator as a thin router + formatter, but avoids the
          historical pitfall where RealDailyBacktestEngine results looked "successful" while
          metrics stayed all-zero due to missing `performance_metrics` payload.
        """
        if not isinstance(payload, dict):
            return PerformanceMetrics()

        metrics_payload = payload.get("performance_metrics")
        if isinstance(metrics_payload, dict) and metrics_payload:
            return self._performance_metrics_from_dict(metrics_payload)

        # Compatibility: some evaluators (and tests) return a flat dict containing
        # metric fields at the top-level (no `performance_metrics` wrapper).
        allowed = set(PerformanceMetrics.__dataclass_fields__.keys())
        if any(k in payload for k in allowed):
            return self._performance_metrics_from_dict(payload)

        # 1) Prefer explicit daily_returns facts from the engine.
        daily_returns = payload.get("daily_returns")
        if isinstance(daily_returns, list) and daily_returns:
            try:
                s = pd.Series(pd.to_numeric(pd.Series(daily_returns), errors="coerce"), dtype=float).dropna()
            except FACTS_ONLY_TRAINING_EVALUATOR_EXCEPTIONS:
                s = pd.Series([], dtype=float)
            if not s.empty:
                d = self.calculate_performance_metrics(s)
                # Trade stats from facts (best-effort)
                trades = payload.get("trade_history")
                if isinstance(trades, list):
                    d["total_trades"] = int(len(trades))
                return self._performance_metrics_from_dict(d)

        # 2) Fallback: derive returns from portfolio_history facts.
        ph = payload.get("portfolio_history")
        if isinstance(ph, list) and ph:
            try:
                df = pd.DataFrame(ph)
                if "portfolio_value" in df.columns and len(df) >= 2:
                    d = self.calculate_performance_metrics(df[["portfolio_value"]].copy())
                    trades = payload.get("trade_history")
                    if isinstance(trades, list):
                        d["total_trades"] = int(len(trades))
                    return self._performance_metrics_from_dict(d)
            except FACTS_ONLY_TRAINING_EVALUATOR_EXCEPTIONS:
                pass

        return PerformanceMetrics()

    def _result_from_evaluator_payload(
        self,
        request: EvaluationRequest,
        payload: object,
        evaluator_mode: str,
    ) -> EvaluationResult:
        """把外部 evaluator 的 payload 转换为统一 EvaluationResult。"""
        if isinstance(payload, EvaluationResult):
            return payload
        if isinstance(payload, PerformanceMetrics):
            payload = {"success": True, "performance_metrics": payload.to_dict()}
        if not isinstance(payload, dict):
            raise TypeError("evaluator payload must be dict or EvaluationResult")

        metrics_payload = payload.get("performance_metrics")
        # 兼容：部分评估器/测试会把 PerformanceMetrics 展平成顶层 dict
        # （无 performance_metrics 包裹）
        if not isinstance(metrics_payload, dict):
            metrics_payload = payload
        metrics = self._performance_metrics_from_dict(metrics_payload)
        success = bool(payload.get("success", True))
        raw_error = payload.get("error_message")
        # 契约字段为 str，成功时也保持空字符串以满足类型约束
        error_message = str(raw_error or "")

        timestamp = payload.get("timestamp")
        if timestamp is None and hasattr(request, "timestamp"):
            timestamp = request.timestamp

        portfolio_history = payload.get("portfolio_history") or []
        trade_history = payload.get("trade_history") or []
        metadata = dict(payload.get("metadata") or {})
        metadata.setdefault("evaluation_mode", evaluator_mode)

        return EvaluationResult(
            evaluator_type=request.config.evaluator_type,
            evaluation_mode=request.config.evaluation_mode,
            success=success,
            error_message=error_message if not success else "",
            performance_metrics=metrics,
            overall_fitness=float(
                payload.get("fitness") or getattr(metrics, "overall_fitness", 0.0) or 0.0
            ),
            portfolio_history=portfolio_history if isinstance(portfolio_history, list) else [],
            trade_history=trade_history if isinstance(trade_history, list) else [],
            timestamp=timestamp,
            metadata=metadata,
        )

    def set_model_evaluator(self, evaluator: IModelEvaluator) -> None:
        if evaluator is None:
            raise ValueError("evaluator is required")
        self._evaluator = evaluator

    def _initialize_evaluators(self) -> None:
        """兼容旧调用链/测试：初始化内部评估组件（幂等）。"""
        # 历史兼容：曾经这里会创建 `_reward_mechanism`（适配层最小 reward 计算）。
        # 但该对象非常容易被误用/误解为"长期标准"，导致口径漂移与脑裂。
        # 现保留方法仅用于兼容旧测试调用点（幂等），不再创建额外机制对象。
        self.config.setdefault("_legacy_adapter_initialized", True)

    def _ensure_evaluator_initialized(self) -> None:
        """兼容旧调用链/测试：确保内部组件已初始化（幂等）。"""
        self._initialize_evaluators()

    @staticmethod
    def _legacy_overall_fitness_from_metrics(metrics_dict: ConfigDict) -> float:
        """Legacy adapter fitness (facts-only).

        约束：
        - 仅用于兼容旧的 evaluate(performance_dict, EvaluationConfig) 调用方式；
        - 不引入新的"隐藏评分规则"（避免脑裂）；
        - 若未提供 fitness/overall_fitness，则返回 0.0。
        """
        if not isinstance(metrics_dict, dict):
            return 0.0
        v = metrics_dict.get("fitness")
        if isinstance(v, (int, float)):
            return float(v)
        v2 = metrics_dict.get("overall_fitness")
        if isinstance(v2, (int, float)):
            return float(v2)
        return 0.0

    def calculate_performance_metrics(self, performance_data: object) -> dict[str, float]:
        """兼容旧调用链/测试：从收益序列或 dict 生成指标字典。"""
        # 支持 pandas Series/DataFrame 的 pct_change 或直接 dict
        returns: pd.Series | None = None
        if isinstance(performance_data, pd.DataFrame) and "portfolio_value" in performance_data:
            returns = performance_data.dropna()["portfolio_value"].pct_change().dropna()
        elif isinstance(performance_data, pd.Series):
            returns = performance_data.dropna().dropna()
        elif isinstance(performance_data, dict):
            # 已经是指标 dict，直接返回数值化结果
            return {
                k: float(v) if isinstance(v, (int, float)) else 0.0
                for k, v in performance_data.items()
            }

        if returns is None:
            return {
                "total_return": 0.0,
                "annualized_return": 0.0,
                "volatility": 0.0,
                "max_drawdown": 0.0,
                "var_95": 0.0,
                "cvar_95": 0.0,
                "sharpe_ratio": 0.0,
                "sortino_ratio": 0.0,
                "calmar_ratio": 0.0,
                "information_ratio": 0.0,
                "win_rate": 0.0,
                "profit_factor": 0.0,
                "recovery_factor": 0.0,
                "stability_score": 0.0,
                "skewness": 0.0,
                "kurtosis": 0.0,
            }

        assert returns is not None
        if not isinstance(returns, pd.Series):
            returns = pd.Series(returns, dtype=float)
        else:
            returns = cast(pd.Series, returns.astype(float))

        # 强制数值化并保持 float dtype，避免对象/日期混入
        numeric_returns: pd.Series = pd.Series(pd.to_numeric(returns, errors="coerce"), dtype=float).dropna()
        if numeric_returns.empty or not pd.api.types.is_numeric_dtype(numeric_returns.dtype):
            return {
                "total_return": 0.0,
                "annualized_return": 0.0,
                "volatility": 0.0,
                "max_drawdown": 0.0,
                "var_95": 0.0,
                "cvar_95": 0.0,
                "sharpe_ratio": 0.0,
                "sortino_ratio": 0.0,
                "calmar_ratio": 0.0,
                "information_ratio": 0.0,
                "win_rate": 0.0,
                "profit_factor": 0.0,
                "recovery_factor": 0.0,
                "stability_score": 0.0,
                "skewness": 0.0,
                "kurtosis": 0.0,
            }

        if len(numeric_returns) == 0:
            return {
                "total_return": 0.0,
                "annualized_return": 0.0,
                "volatility": 0.0,
                "max_drawdown": 0.0,
                "var_95": 0.0,
                "cvar_95": 0.0,
                "sharpe_ratio": 0.0,
                "sortino_ratio": 0.0,
                "calmar_ratio": 0.0,
                "information_ratio": 0.0,
                "win_rate": 0.0,
                "profit_factor": 0.0,
                "recovery_factor": 0.0,
                "stability_score": 0.0,
                "skewness": 0.0,
                "kurtosis": 0.0,
            }

        returns_array = numeric_returns.to_numpy(dtype=float)
        if returns_array.size == 0:
            return {
                "total_return": 0.0,
                "annualized_return": 0.0,
                "volatility": 0.0,
                "max_drawdown": 0.0,
                "var_95": 0.0,
                "cvar_95": 0.0,
                "sharpe_ratio": 0.0,
                "sortino_ratio": 0.0,
                "calmar_ratio": 0.0,
                "information_ratio": 0.0,
                "win_rate": 0.0,
                "profit_factor": 0.0,
                "recovery_factor": 0.0,
                "stability_score": 0.0,
                "skewness": 0.0,
                "kurtosis": 0.0,
            }

        total_return = float(np.prod(returns_array + 1.0) - 1.0)
        annualized_return = float(total_return)
        volatility = float(np.std(returns_array, ddof=1)) if returns_array.size > 1 else 0.0
        downside = returns_array[returns_array < 0]
        downside_deviation = float(np.std(downside, ddof=1)) if downside.size > 1 else 0.0
        max_drawdown = 0.0
        if returns_array.size > 0:
            cum_returns = np.cumprod(1 + returns_array)
            peak = np.maximum.accumulate(cum_returns)
            dd = (cum_returns - peak) / peak
            max_drawdown = float(dd.min()) if dd.size > 0 else 0.0

        var_95 = float(np.percentile(returns_array, 5)) if returns_array.size > 0 else 0.0
        tail = returns_array[returns_array <= var_95] if returns_array.size > 0 else np.array([], dtype=float)
        cvar_95 = float(tail.mean()) if tail.size > 0 else 0.0
        sharpe_ratio = (
            float((returns_array.mean() / (np.std(returns_array, ddof=1) + 1e-9)) * np.sqrt(252))
            if returns_array.size > 1
            else 0.0
        )
        sortino_ratio = (
            float((returns_array.mean() / (downside_deviation + 1e-9)) * np.sqrt(252))
            if returns_array.size > 1
            else 0.0
        )
        calmar_ratio = float(total_return / (abs(max_drawdown) + 1e-9)) if max_drawdown != 0 else 0.0
        information_ratio = sharpe_ratio
        win_rate = float(np.mean(returns_array > 0)) if returns_array.size > 0 else 0.0
        profit_factor = (
            float((returns_array[returns_array > 0].sum()) / (abs(returns_array[returns_array < 0].sum()) + 1e-9))
            if returns_array.size > 0 and returns_array[returns_array < 0].size > 0
            else 0.0
        )
        recovery_factor = float(total_return / (abs(max_drawdown) + 1e-9)) if max_drawdown != 0 else 0.0
        stability_score = float(max(0.0, 1.0 - abs(max_drawdown)))
        skewness = float(cast(float, numeric_returns.skew())) if len(numeric_returns) > 2 else 0.0
        kurtosis = float(cast(float, numeric_returns.kurtosis())) if len(numeric_returns) > 3 else 0.0

        return {
            "total_return": total_return,
            "annualized_return": annualized_return,
            "volatility": volatility,
            "max_drawdown": max_drawdown,
            "var_95": var_95,
            "cvar_95": cvar_95,
            "sharpe_ratio": sharpe_ratio,
            "sortino_ratio": sortino_ratio,
            "calmar_ratio": calmar_ratio,
            "information_ratio": information_ratio,
            "win_rate": win_rate,
            "profit_factor": profit_factor,
            "recovery_factor": recovery_factor,
            "stability_score": stability_score,
            "skewness": skewness,
            "kurtosis": kurtosis,
        }

    def evaluate_rl_model(self, model: object, env: object, episodes: int = 10) -> JsonDict:
        """兼容旧接口：直接调用内部 RL 评估函数。"""
        if not HAS_RL_SUPPORT:
            return {"model_type": "rl", "episodes": episodes, "performance_metrics": {}}
        return self._evaluate_rl_model(model, env, {"episodes": episodes})

    def get_supported_modes(self) -> list[EvaluationMode]:
        """返回评估器支持的 EvaluationMode 列表（契约方法）。"""
        return list(EvaluationMode)

    def get_supported_mode_values(self) -> list[str]:
        """返回评估器支持的 EvaluationMode.value 列表（契约方法）。"""
        return [mode.value for mode in self.get_supported_modes()]

    def validate_config(self, config: EvaluationConfig | ConfigDict) -> JsonDict:
        """验证评估配置（包含模式验证逻辑，契约方法）。"""
        errors: list[str] = []
        is_valid = False
        try:
            normalized = self._dict_to_config(config) if isinstance(config, Mapping) else config
            is_valid = normalized.evaluation_mode in self.get_supported_modes()
        except FACTS_ONLY_TRAINING_EVALUATOR_EXCEPTIONS as exc:  # noqa: BLE001
            errors.append(str(exc))
            is_valid = False
        return {"is_valid": bool(is_valid), "validation_errors": errors}

    def get_evaluator_type(self) -> EvaluatorType:
        return EvaluatorType.SSOT

    def evaluate_rl_enhanced(self, model: object, env: object, episodes: int = 5) -> EvaluationResult:
        """薄封装到 rl_enhanced 评估，缺依赖时返回失败结果。"""
        try:
            cfg = (
                self._dict_to_config(self.config)
                if isinstance(self.config, dict)
                else self.config
                or EvaluationConfig(
                    evaluator_type=EvaluatorType.SSOT,
                    evaluation_mode=EvaluationMode.TRAINING,
                    symbol="DEFAULT",
                    start_date="2023-01-01",
                    end_date="2023-12-31",
                )
            )
            result = evaluate_rl_enhanced(model, env, cfg, enhanced_config={"n_episodes": episodes})
            # 契约期望：evaluator_type 归一到 SSOT
            result.evaluator_type = EvaluatorType.SSOT
            result.metadata = dict(result.metadata or {})
            result.metadata.setdefault("evaluation_type", "rl_enhanced")
            # 兼容 tests 访问 result.metrics
            result.metrics = result.performance_metrics
            _cache_bucket(self.evaluation_cache, "rl").append(result)
            return result
        except FACTS_ONLY_TRAINING_EVALUATOR_EXCEPTIONS as exc:  # noqa: BLE001
            return EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TRAINING,
                success=False,
                error_message=str(exc),
                performance_metrics=PerformanceMetrics(),
                portfolio_history=[],
                trade_history=[],
                metadata={"evaluation_type": "rl_enhanced"},
            )

    def evaluate_supervised_enhanced(
        self, model: object, test_data: ConfigDict
    ) -> EvaluationResult:
        """薄封装到 supervised_enhanced 评估。"""
        try:
            cfg = (
                self._dict_to_config(self.config)
                if isinstance(self.config, dict)
                else self.config
                or EvaluationConfig(
                    evaluator_type=EvaluatorType.SSOT,
                    evaluation_mode=EvaluationMode.TRAINING,
                    symbol="DEFAULT",
                    start_date="2023-01-01",
                    end_date="2023-12-31",
                )
            )
            result = evaluate_supervised_enhanced(
                model,
                test_data if isinstance(test_data, dict) else {"X_test": None, "y_test": None},
                cfg,
                enhanced_config={},
            )
            result.metadata = dict(result.metadata or {})
            result.metadata.setdefault("evaluation_type", "supervised_enhanced")
            _cache_bucket(self.evaluation_cache, "supervised").append(result)
            return result
        except FACTS_ONLY_TRAINING_EVALUATOR_EXCEPTIONS as exc:  # noqa: BLE001
            return EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TRAINING,
                success=False,
                error_message=str(exc),
                performance_metrics=PerformanceMetrics(),
                portfolio_history=[],
                trade_history=[],
                metadata={"evaluation_type": "supervised_enhanced"},
            )

    def get_cached_results(self) -> EvaluationCache:
        return self.evaluation_cache

    def compare_models(
        self, models: list[object], test_data: ConfigDict
    ) -> dict[str, EvaluationResult]:
        results: dict[str, EvaluationResult] = {}
        base_config = (
            self._dict_to_config(self.config)
            if isinstance(self.config, dict)
            else self.config
            or EvaluationConfig(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TRAINING,
                symbol="DEFAULT",
                start_date="2023-01-01",
                end_date="2023-12-31",
            )
        )
        for idx, model in enumerate(models):
            res = self.evaluate(
                EvaluationRequest(config=base_config), model_or_engine=model, test_data=test_data
            )
            if isinstance(res, EvaluationResponse):
                res = res.result
            results[f"model_{idx}"] = res
        return results

    def get_evaluation_summary(self, results: dict[str, EvaluationResult]) -> pd.DataFrame:
        rows = []
        for name, res in results.items():
            perf = res.performance_metrics if res is not None else None
            if perf is None:
                metrics = {}
            else:
                metrics = perf.to_dict()
            rows.append({"model": name, **metrics})
        return pd.DataFrame(rows)

    def _normalize_request(
        self, request: EvaluationRequest | ConfigDict | EvaluationConfig
    ) -> EvaluationRequest:
        """将输入标准化为 EvaluationRequest（用于单测契约）。"""
        if isinstance(request, EvaluationRequest):
            return request
        config = self._normalize_request_to_config(request)
        return EvaluationRequest(config=config)

    def _normalize_request_to_config(
        self,
        request: EvaluationRequest | ConfigDict | EvaluationConfig,
    ) -> EvaluationConfig:
        if isinstance(request, Mapping):
            return self._dict_to_config(request)
        if isinstance(request, EvaluationRequest):
            return request.config
        return request

    def _dict_to_config(self, payload: ConfigDict) -> EvaluationConfig:
        evaluator_type = payload.get("evaluator_type", EvaluatorType.SSOT)
        if isinstance(evaluator_type, str):
            evaluator_type = EvaluatorType(evaluator_type)
        if not isinstance(evaluator_type, EvaluatorType):
            evaluator_type = EvaluatorType.SSOT

        evaluation_mode = payload.get("evaluation_mode", EvaluationMode.TRAINING)
        if isinstance(evaluation_mode, str):
            evaluation_mode = EvaluationMode(evaluation_mode)
        if not isinstance(evaluation_mode, EvaluationMode):
            evaluation_mode = EvaluationMode.TRAINING

        return EvaluationConfig(
            evaluator_type=evaluator_type,
            evaluation_mode=evaluation_mode,
            symbol=str(payload.get("symbol") or "DEFAULT"),
            start_date=str(payload.get("start_date") or "2023-01-01"),
            end_date=str(payload.get("end_date") or "2023-12-31"),
            initial_capital=_as_float(payload.get("initial_capital"), 100000.0),
            strategy_config=_as_dict(payload.get("strategy_config")),
            evaluator_specific_config=_as_dict(payload.get("evaluator_specific_config")),
            metadata=_as_dict(payload.get("metadata")),
        )

    def _evaluate_with_ssot(self, request: EvaluationRequest, **kwargs: object) -> EvaluationResult:
        evaluator = getattr(self, "_ssot_evaluator", None)
        if evaluator is not None and callable(getattr(evaluator, "evaluate", None)):
            payload = evaluator.evaluate(request, **kwargs)
            return self._result_from_evaluator_payload(request, payload, evaluator_mode="ssot")
        return self._build_failure_result(
            request,
            evaluator_mode="ssot",
            error_message="SSOT evaluator 未配置（禁止使用模拟/随机数据兜底）",
        )

    def _evaluate_with_backtest(
        self, request: EvaluationRequest, **kwargs: object
    ) -> EvaluationResult:
        # 路由优先级（最小入侵 + 可验证闭环）：
        # 1) 调用方显式传入的 model_or_engine（若提供 run_backtest）
        # 2) 兼容注入字段：_backtest_evaluator / _backtest_engine
        # 3) 默认回退：BacktestEngine wrapper（委托逐日回测引擎；缺数据 fail-fast）
        evaluator = kwargs.get("model_or_engine")
        if evaluator is None or not callable(getattr(evaluator, "run_backtest", None)):
            evaluator = getattr(self, "_backtest_evaluator", None) or getattr(
                self, "_backtest_engine", None
            )

        if evaluator is None or not callable(getattr(evaluator, "run_backtest", None)):
            try:
                from backtest.engine.backtest_engine import BacktestEngine

                # Perf: reuse the same backtest engine instance within this evaluator instance.
                # - runtime-only optimization (no business semantic changes)
                # - avoids repeated engine initialization in long autogen/shadow runs
                if getattr(self, "_backtest_engine", None) is None or not callable(
                    getattr(getattr(self, "_backtest_engine", None), "run_backtest", None)
                ):
                    self._backtest_engine = cast(_BacktestProtocol, BacktestEngine())
                evaluator = self._backtest_engine
            except TRAINING_EVALUATOR_RUNTIME_EXCEPTIONS as exc:
                return self._build_failure_result(
                    request,
                    evaluator_mode="backtest",
                    error_message=f"Backtest evaluator 无法初始化: {exc}",
                )

        if evaluator is not None and callable(getattr(evaluator, "run_backtest", None)):
            backtest_evaluator = cast(_BacktestProtocol, evaluator)
            # 仅透传 BacktestEngine 支持的 kwargs，避免把 evaluate() 的通用入参（例如
            # model_or_engine/test_data）误传给引擎导致 TypeError。
            strategy_instance = kwargs.get("strategy_instance") or getattr(
                request, "strategy_instance", None
            )
            market_data = kwargs.get("market_data") or getattr(request, "market_data", None)
            raw = backtest_evaluator.run_backtest(
                request,
                strategy_instance=strategy_instance,
                market_data=market_data,
            )
            if not isinstance(raw, dict):
                raise TypeError("backtest engine must return dict payload")
            metrics = self._calculate_real_metrics(raw)

            # Evidence facts SSOT:
            # - Keep a compact copy of engine facts for evidence reports.
            # - Always include a stable key set so downstream code can rely on presence
            #   (values may be empty lists if the engine did not produce them).
            cfg = request.config
            ef_start = raw.get("start_date") or getattr(cfg, "start_date", None) or ""
            ef_end = raw.get("end_date") or getattr(cfg, "end_date", None) or ""
            ef_universe = raw.get("universe")
            if not isinstance(ef_universe, list):
                # Best-effort fallback to config hints.
                uni2 = None
                try:
                    uni2 = (cfg.strategy_config or {}).get("universe")
                except FACTS_ONLY_TRAINING_EVALUATOR_EXCEPTIONS:
                    uni2 = None
                if not isinstance(uni2, list):
                    try:
                        uni2 = (cfg.evaluator_specific_config or {}).get("universe")
                    except FACTS_ONLY_TRAINING_EVALUATOR_EXCEPTIONS:
                        uni2 = None
                ef_universe = uni2 if isinstance(uni2, list) else []
                if not ef_universe and getattr(cfg, "symbol", None):
                    ef_universe = [str(cfg.symbol)]
            ef_daily_returns = raw.get("daily_returns")
            ef_daily_returns = ef_daily_returns if isinstance(ef_daily_returns, list) else []
            ef_order_history = raw.get("order_history")
            ef_order_history = ef_order_history if isinstance(ef_order_history, list) else []

            # Best-effort: merge extra engine facts emitted by the underlying engine (e.g., perf diagnostics).
            ef_extra: JsonDict = {}
            try:
                raw_ef = raw.get("engine_facts")
                if isinstance(raw_ef, dict) and raw_ef:
                    # Do not override the stable minimum keys required by Convergence-2 contract.
                    for k, v in raw_ef.items():
                        if k in ("start_date", "end_date", "universe", "daily_returns", "order_history"):
                            continue
                        ef_extra[str(k)] = v
            except FACTS_ONLY_TRAINING_EVALUATOR_EXCEPTIONS:
                ef_extra = {}
            payload = {
                "success": True,
                "performance_metrics": metrics.to_dict(),
                "portfolio_history": raw.get("portfolio_history") or [],
                "trade_history": raw.get("trade_history") or [],
                "metadata": {
                    "engine": raw.get("engine"),
                    "config_snapshot": raw.get("config_snapshot"),
                    "engine_facts": {
                        "start_date": str(ef_start),
                        "end_date": str(ef_end),
                        "universe": [str(x) for x in ef_universe if str(x)],
                        "daily_returns": list(ef_daily_returns),
                        "order_history": list(ef_order_history),
                        **ef_extra,
                    },
                },
            }
            return self._result_from_evaluator_payload(request, payload, evaluator_mode="backtest")
        if evaluator is not None and callable(getattr(evaluator, "evaluate", None)):
            evaluate_evaluator = cast(_EvaluateProtocol, evaluator)
            evaluator_payload = evaluate_evaluator.evaluate(request, **kwargs)
            return self._result_from_evaluator_payload(
                request, evaluator_payload, evaluator_mode="backtest"
            )
        return self._build_failure_result(
            request,
            evaluator_mode="backtest",
            error_message="Backtest evaluator 未配置（禁止使用模拟/随机数据兜底）",
        )

    def _build_failure_result(
        self,
        request: EvaluationRequest,
        *,
        evaluator_mode: str,
        error_message: str,
    ) -> EvaluationResult:
        """缺少 evaluator 时的显式失败结果（fail-fast，禁止模拟/随机数据兜底）。"""
        return EvaluationResult(
            evaluator_type=request.config.evaluator_type,
            evaluation_mode=request.config.evaluation_mode,
            success=False,
            error_message=str(error_message or "evaluator not configured"),
            performance_metrics=PerformanceMetrics(),
            portfolio_history=[],
            trade_history=[],
            metadata={"evaluation_mode": evaluator_mode},
        )


    def evaluate(
        self,
        request: EvaluationRequest | ConfigDict | EvaluationConfig,
        model_or_engine: object = None,
        test_data: object = None,
        **kwargs: object,
    ) -> EvaluationResponse | EvaluationResult:
        # 兼容：旧 SSOT adapter 调用方式：
        # evaluate(performance_dict, EvaluationConfig) -> EvaluationResult
        if (
            isinstance(model_or_engine, EvaluationConfig)
            and isinstance(request, dict)
            and test_data is None
        ):
            self._ensure_evaluator_initialized()
            metrics_dict = self.calculate_performance_metrics(request)
            perf = self._performance_metrics_from_dict(metrics_dict)
            overall_fitness = float(self._legacy_overall_fitness_from_metrics(metrics_dict))
            return EvaluationResult(
                evaluator_type=model_or_engine.evaluator_type,
                evaluation_mode=model_or_engine.evaluation_mode,
                success=True,
                performance_metrics=perf,
                overall_fitness=overall_fitness,
                fitness_components={},
                portfolio_history=[],
                trade_history=[],
                metadata={"evaluation_type": "legacy_ssot_adapter"},
            )

        # 兼容：部分调用方/单测期望直接返回 EvaluationResult（不包 EvaluationResponse）
        return_result_only = isinstance(request, EvaluationConfig)
        start_time = datetime.now()

        if request is None:
            result = EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TRAINING,
                success=False,
                error_message="Evaluation request cannot be empty",
                performance_metrics=PerformanceMetrics(),
                portfolio_history=[],
                trade_history=[],
                evaluation_start_time=start_time,
                evaluation_end_time=datetime.now(),
                evaluation_duration_seconds=0.0,
            )
            response = EvaluationResponse(result=result, processing_time=0.0)
            return response.result if return_result_only else response

        if isinstance(request, EvaluationRequest) and getattr(request, "config", None) is None:
            result = EvaluationResult(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TRAINING,
                success=False,
                error_message="Evaluation configuration cannot be empty",
                performance_metrics=PerformanceMetrics(),
                portfolio_history=[],
                trade_history=[],
                evaluation_start_time=start_time,
                evaluation_end_time=datetime.now(),
                evaluation_duration_seconds=0.0,
            )
            response = EvaluationResponse(result=result, processing_time=0.0)
            return response.result if return_result_only else response

        normalized = self._normalize_request(request)
        config = normalized.config

        evaluator_type = config.evaluator_type
        if isinstance(evaluator_type, str):
            try:
                evaluator_type = EvaluatorType(evaluator_type)
            except EVALUATOR_ENUM_PARSE_EXCEPTIONS:
                result = EvaluationResult(
                    evaluator_type=EvaluatorType.SSOT,
                    evaluation_mode=getattr(config, "evaluation_mode", EvaluationMode.TRAINING),
                    success=False,
                    error_message="不支持的评估器类型",
                    performance_metrics=PerformanceMetrics(),
                    portfolio_history=[],
                    trade_history=[],
                    evaluation_start_time=start_time,
                    evaluation_end_time=datetime.now(),
                    evaluation_duration_seconds=0.0,
                )
                response = EvaluationResponse(result=result, processing_time=0.0)
                return response.result if return_result_only else response

        config.evaluator_type = evaluator_type
        self.logger.info(
            "开始评估，类型: %s", getattr(evaluator_type, "value", str(evaluator_type))
        )

        try:
            if evaluator_type == EvaluatorType.SSOT:
                result = self._evaluate_with_ssot(
                    normalized, model_or_engine=model_or_engine, test_data=test_data, **kwargs
                )
            elif evaluator_type == EvaluatorType.BACKTEST:
                result = self._evaluate_with_backtest(
                    normalized, model_or_engine=model_or_engine, test_data=test_data, **kwargs
                )
            elif evaluator_type == EvaluatorType.RL_UNIFIED:
                result = evaluate_rl_enhanced(
                    model_or_engine,
                    test_data,
                    config,
                    enhanced_config=_as_dict(kwargs.get("enhanced_config")),
                )
            elif evaluator_type == EvaluatorType.UNIFIED:
                result = evaluate_supervised_enhanced(
                    model_or_engine,
                    test_data if isinstance(test_data, dict) else {"X": test_data, "y": None},
                    config,
                    enhanced_config=_as_dict(kwargs.get("enhanced_config")),
                )
            else:
                if self._evaluator is None:
                    raise RuntimeError("IModelEvaluator is not injected")
                result = self._evaluator.evaluate(
                    config=config,
                    model_obj=model_or_engine,
                    trace_id=kwargs.get("trace_id"),
                )

            end_time = datetime.now()
            duration = (end_time - start_time).total_seconds()
            result.evaluation_start_time = start_time
            result.evaluation_end_time = end_time
            result.evaluation_duration_seconds = duration
            if getattr(result, "success", False):
                # 历史 E2E 契约期望成功时 error_message 为 None。
                _set_success_error_message_none(result)
            self.logger.info("评估完成，耗时: %.2f 秒", duration)
            response = EvaluationResponse(result=result, processing_time=duration)
            return response.result if return_result_only else response

        except Exception as exc:
            self.logger.error("评估过程出错: %s", exc)
            failed_type = getattr(config, "evaluator_type", EvaluatorType.SSOT)
            exc_str = str(exc)
            if isinstance(failed_type, EvaluatorType) and failed_type == EvaluatorType.SSOT:
                if exc_str == "SSOT评估失败":
                    error_message = exc_str
                else:
                    error_message = f"SSOT evaluator execution failed: {exc_str}"
            else:
                error_message = exc_str
            result = EvaluationResult(
                evaluator_type=failed_type,
                evaluation_mode=getattr(config, "evaluation_mode", EvaluationMode.TRAINING),
                success=False,
                error_message=error_message,
                performance_metrics=PerformanceMetrics(),
                portfolio_history=[],
                trade_history=[],
                evaluation_start_time=start_time,
                evaluation_end_time=datetime.now(),
                evaluation_duration_seconds=0.0,
            )
            response = EvaluationResponse(result=result, processing_time=0.0)
            return response.result if return_result_only else response

    def _format_ssot_result(
        self, raw_result: ConfigDict, config: EvaluationConfig
    ) -> EvaluationResult:
        payload = dict(raw_result or {})
        payload.setdefault("success", True)
        payload.setdefault("performance_metrics", raw_result.get("performance_metrics", raw_result))
        return self._result_from_evaluator_payload(
            EvaluationRequest(config=config), payload, evaluator_mode="ssot"
        )

    def _format_backtest_result(
        self, raw_result: ConfigDict, config: EvaluationConfig
    ) -> EvaluationResult:
        payload = dict(raw_result or {})
        payload.setdefault("success", True)
        payload.setdefault("performance_metrics", raw_result.get("performance_metrics", raw_result))
        return self._result_from_evaluator_payload(
            EvaluationRequest(config=config), payload, evaluator_mode="backtest"
        )

    def _evaluate_rl_model(self, model: object, env: object, config: ConfigDict) -> JsonDict:
        """最小 RL 评估入口（供单测 patch/调用）。"""
        _ = model
        _ = env
        episodes = _as_int(config.get("episodes"), 10) if isinstance(config, Mapping) else 10
        return {
            "total_return": 0.0,
            "sharpe_ratio": 0.0,
            "max_drawdown": 0.0,
            "portfolio_history": {},
            "trade_history": [],
            "evaluation_time": datetime.now().isoformat(),
            "episodes": episodes,
        }

    def evaluate_rl_model_enhanced(self, model: object, env: object, config: object) -> JsonDict:
        """Enhanced RL evaluation API (contract alias, flattened dict).

        Hard constraints (long-term):
        - Do NOT return success=True with empty/fabricated metrics.
        - Missing deps or missing env-provided evidence must fail-fast with a structured payload.

        Implementation note:
        - We delegate to `evaluate_rl_enhanced` which already enforces dependency checks.
        """
        from share.contracts.evaluation_contracts import EvaluationConfig
        from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType

        algorithm = getattr(config, "algorithm", None)
        training_mode = getattr(config, "training_mode", None)
        symbol = getattr(config, "symbol", None)
        start_date = getattr(config, "start_date", None)
        end_date = getattr(config, "end_date", None)

        episodes = getattr(config, "n_eval_episodes", None)
        if episodes is None:
            episodes = getattr(config, "episodes", None)
        try:
            episodes_i = int(episodes) if episodes is not None else 10
        except FACTS_ONLY_TRAINING_EVALUATOR_EXCEPTIONS:
            episodes_i = 10

        if model is None or env is None:
            return {
                "success": False,
                "evaluator_type": "rl_unified",
                "evaluation_mode": "training",
                "performance_metrics": {},
                "metadata": {
                    "reason": "missing_model_or_env",
                    "algorithm": str(algorithm) if algorithm is not None else None,
                    "training_mode": str(training_mode) if training_mode is not None else None,
                    "symbol": symbol,
                },
            }

        eval_cfg = EvaluationConfig(
            evaluator_type=EvaluatorType.RL_UNIFIED,
            evaluation_mode=EvaluationMode.BACKTEST,
            symbol=str(symbol) if symbol is not None else None,
            start_date=str(start_date) if start_date is not None else None,
            end_date=str(end_date) if end_date is not None else None,
            evaluator_specific_config={"n_episodes": int(episodes_i)},
            metadata={
                "algorithm": str(algorithm) if algorithm is not None else None,
                "training_mode": str(training_mode) if training_mode is not None else None,
            },
        )

        try:
            res = evaluate_rl_enhanced(model, env, eval_cfg, {"n_episodes": int(episodes_i)})
            raw_payload = res.to_dict()
            payload = dict(raw_payload) if isinstance(raw_payload, Mapping) else {}
            # Stabilize contract-facing keys.
            payload.setdefault("success", bool(getattr(res, "success", False)))
            payload.setdefault("evaluator_type", "rl_unified")
            payload.setdefault("evaluation_mode", "training")
            payload.setdefault("performance_metrics", {})
            payload.setdefault("metadata", {})
            metadata = payload.get("metadata")
            if isinstance(metadata, dict):
                metadata.setdefault(
                    "adapter",
                    "UnifiedTrainingEvaluator.evaluate_rl_model_enhanced",
                )
            return payload
        except TRAINING_EVALUATOR_RUNTIME_EXCEPTIONS as e:
            return {
                "success": False,
                "evaluator_type": "rl_unified",
                "evaluation_mode": "training",
                "performance_metrics": {},
                "metadata": {
                    "reason": "rl_enhanced_exception",
                    "error": str(e),
                    "algorithm": str(algorithm) if algorithm is not None else None,
                    "training_mode": str(training_mode) if training_mode is not None else None,
                    "symbol": symbol,
                },
            }


## NOTE: 历史兼容类 `_SimpleRewardMechanism` 已删除。
## 理由：它会让新人误以为"这是长期 reward/fitness 标准"，从而在训练/评估链路里就地加逻辑，造成口径漂移与脑裂。


class _EnhancedRLEvaluatorStub:
    """轻量 RL 评估占位，满足契约/测试接口。"""

    def calculate_rl_metrics(
        self, portfolio_history: pd.DataFrame, trade_history: TradeHistory
    ) -> PerformanceMetrics:
        try:
            if (
                portfolio_history is not None
                and not portfolio_history.empty
                and "portfolio_value" in portfolio_history
            ):
                values = portfolio_history["portfolio_value"].tolist()
                total_return = (values[-1] - values[0]) / values[0] if values else 0.0
                max_dd = 0.0
                peak = values[0] if values else 0.0
                for v in values:
                    peak = max(peak, v)
                    if peak:
                        max_dd = max(max_dd, (peak - v) / peak)
                total_trades = len(trade_history or [])
                winning_trades = len(
                    [t for t in trade_history or [] if _as_float(t.get("profit")) > 0.0]
                )
                losing_trades = total_trades - winning_trades
            else:
                total_return = 0.0
                max_dd = 0.0
                total_trades = winning_trades = losing_trades = 0
            return PerformanceMetrics(
                total_return=total_return,
                max_drawdown=max_dd,
                total_trades=total_trades,
                winning_trades=winning_trades,
                losing_trades=losing_trades,
            )
        except FACTS_ONLY_TRAINING_EVALUATOR_EXCEPTIONS:
            return PerformanceMetrics()


class _EnhancedSupervisedEvaluatorStub:
    """轻量监督评估占位，提供基本接口。"""

    def evaluate_supervised(self, model: object, test_data: ConfigDict) -> PerformanceMetrics:
        return PerformanceMetrics()


class _ModelComparatorStub:
    """模型比较占位，使用外部 evaluator.evaluate 结果。"""

    def __init__(self, evaluator: UnifiedTrainingEvaluator):
        self._evaluator = evaluator

    def compare(self, models: list[object], test_data: ConfigDict) -> dict[str, EvaluationResult]:
        return self._evaluator.compare_models(models, test_data)


__all__ = ["UnifiedTrainingEvaluator"]
