#!/usr/bin/env python3
"""策略评估器选择器模块"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol, SupportsFloat, cast

import numpy as np
import pandas as pd

from share.interfaces import IMarketEnvJudge
from zinfra.logging import get_logger

logger = get_logger(__name__)
JsonDict = dict[str, object]
JsonRows = list[JsonDict]
MARKET_PROBABILITY_NORMALIZATION_EXCEPTIONS = (
    TypeError,
    ValueError,
    OverflowError,
)
READONLY_STRATEGY_EVALUATION_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    FloatingPointError,
    OverflowError,
)


def _normalize_market_probability_distribution(value: object) -> dict[str, float]:
    if not isinstance(value, Mapping):
        return {}
    out: dict[str, float] = {}
    for key, item in value.items():
        raw_key = getattr(key, "value", key)
        try:
            val = float(item)
        except MARKET_PROBABILITY_NORMALIZATION_EXCEPTIONS:
            continue
        out[str(raw_key)] = float(max(0.0, min(1.0, val)))
    return out


def _json_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _json_rows(value: object) -> JsonRows:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, Mapping)]


def _float_or_zero(value: object) -> float:
    try:
        return float(cast(SupportsFloat, value))
    except READONLY_STRATEGY_EVALUATION_EXCEPTIONS:
        return 0.0


class _StrategyEvaluatorLike(Protocol):
    def evaluate_strategy(
        self,
        strategy_name: str,
        market_data: pd.DataFrame,
        config: Mapping[str, object],
    ) -> JsonDict: ...


class _EvolutionaryFrameworkWithAiEvaluation(Protocol):
    def evaluate_ai_strategy(
        self,
        strategy_name: str,
        backtest_result: Mapping[str, object],
    ) -> JsonDict: ...


def _scalar_float(value: object) -> float:
    return float(cast(SupportsFloat, value))


class StrategySelector:
    """策略选择器类"""

    def __init__(
        self,
        evaluator: _StrategyEvaluatorLike | None = None,
        market_judge: IMarketEnvJudge | None = None,
        evolutionary_framework: object | None = None,
    ):
        """初始化策略评估器和选择器

        参数:
            evaluator: UnifiedTrainingEvaluator 实例，用于执行评估（统一评估器）
            market_judge: 市场环境判断器（接口：share.interfaces.IMarketEnvJudge）
            evolutionary_framework: 进化/评估框架（可选；当前只做 best-effort，不作为强依赖）
        """
        self.evaluator = evaluator
        self.market_judge = market_judge
        self.evolutionary_framework = evolutionary_framework

        # 策略配置
        self.strategy_configs: dict[str, JsonDict] = {}
        self.performance_history: dict[str, JsonRows] = {}
        self.selection_criteria = {
            "sharpe_ratio_weight": 0.3,
            "max_drawdown_weight": 0.2,
            "win_rate_weight": 0.2,
            "profit_factor_weight": 0.15,
            "stability_weight": 0.15,
        }

        logger.info("策略选择器初始化完成")

    # =====================================================================
    # 轻量级契约实现（不依赖 evaluator/market_judge/evolutionary_framework）
    # =====================================================================

    def evaluate_performance(self, performance_data: pd.DataFrame) -> JsonDict:
        """评估策略表现（契约：返回 dict 且包含关键指标）。"""
        if (
            performance_data is None
            or not isinstance(performance_data, pd.DataFrame)
            or performance_data.empty
        ):
            return {"risk_adjusted_return": 0.0, "consistency_score": 0.0, "drawdown_recovery": 0.0}

        returns = performance_data.get("returns")
        sharpe = performance_data.get("sharpe_ratio")
        max_dd = performance_data.get("max_drawdown")

        if returns is not None:
            mean_ret = float(pd.to_numeric(returns, errors="coerce").mean())
            std_ret = float(pd.to_numeric(returns, errors="coerce").std())
        else:
            mean_ret, std_ret = 0.0, 0.0

        if sharpe is not None:
            risk_adj = float(pd.to_numeric(sharpe, errors="coerce").mean())
        else:
            risk_adj = mean_ret / (std_ret + 1e-12)

        consistency = float(1.0 / (std_ret + 1e-6))

        if max_dd is not None:
            drawdown_recovery = float(-pd.to_numeric(max_dd, errors="coerce").mean())
        else:
            drawdown_recovery = 0.0

        return {
            "risk_adjusted_return": risk_adj,
            "consistency_score": consistency,
            "drawdown_recovery": drawdown_recovery,
        }

    def assess_risk(self, portfolio_returns: pd.Series) -> JsonDict:
        """风险评估（契约：包含 var/cvar/volatility/beta/correlation_risk）。"""
        if portfolio_returns is None:
            return {
                "var_95": 0.0,
                "cvar_95": 0.0,
                "volatility": 0.0,
                "beta": 0.0,
                "correlation_risk": 0.0,
            }

        series = pd.to_numeric(pd.Series(portfolio_returns), errors="coerce").dropna()
        if series.empty:
            return {
                "var_95": 0.0,
                "cvar_95": 0.0,
                "volatility": 0.0,
                "beta": 0.0,
                "correlation_risk": 0.0,
            }

        var_95 = float(np.percentile(series, 5))
        tail = series[series <= var_95]
        cvar_95 = float(tail.mean()) if not tail.empty else var_95
        volatility = float(series.std())

        return {
            "var_95": var_95,
            "cvar_95": cvar_95,
            "volatility": volatility,
            "beta": 0.0,
            "correlation_risk": 0.0,
        }

    def optimize_allocation(self, returns_matrix: pd.DataFrame) -> dict[str, float] | pd.Series:
        """分配优化（契约：权重和为 1）。"""
        if (
            returns_matrix is None
            or not isinstance(returns_matrix, pd.DataFrame)
            or returns_matrix.empty
        ):
            return {}

        variances: pd.Series = returns_matrix.var().replace(0, np.nan)
        inv_var: pd.Series = (1.0 / variances).fillna(0.0)

        total = float(inv_var.sum())
        if total <= 0:
            weights = pd.Series(1.0 / len(returns_matrix.columns), index=returns_matrix.columns)
        else:
            weights = inv_var / total

        return {str(key): float(value) for key, value in weights.to_dict().items()}

    def should_rebalance(
        self, current_portfolio: Mapping[str, float], market_conditions: Mapping[str, object]
    ) -> JsonDict:
        """是否需要再平衡（契约：返回 dict 且包含字段）。"""
        current_portfolio = current_portfolio or {}
        market_conditions = market_conditions or {}

        volatility_regime = str(market_conditions.get("volatility_regime", ""))
        should = volatility_regime.lower() in {"high", "extreme"}
        urgency = 0.8 if should else 0.2

        total = sum(float(v) for v in current_portfolio.values()) or 1.0
        new_weights = {k: float(v) / total for k, v in current_portfolio.items()}

        return {
            "should_rebalance": should,
            "new_weights": new_weights,
            "rebalance_reason": "volatility_regime_high" if should else "stable",
            "urgency_score": float(urgency),
        }

    def rank_strategies(
        self, strategy_metrics: dict[str, dict[str, float]]
    ) -> JsonRows:
        """策略排序（契约：返回 list[dict]，包含 strategy/score/rank）。"""
        strategy_metrics = strategy_metrics or {}
        scored: list[tuple[str, float]] = []
        for name, metrics in strategy_metrics.items():
            ret = float(metrics.get("return", 0.0))
            risk = float(metrics.get("risk", 0.0))
            sharpe = float(metrics.get("sharpe", 0.0))
            score = sharpe + ret - risk
            scored.append((name, score))

        scored.sort(key=lambda x: x[1], reverse=True)
        return [{"strategy": n, "score": s, "rank": i + 1} for i, (n, s) in enumerate(scored)]

    def analyze_correlations(self, strategy_returns: pd.DataFrame) -> JsonDict:
        """相关性分析（契约：返回 dict，含矩阵/分散度/聚类结果）。"""
        if (
            strategy_returns is None
            or not isinstance(strategy_returns, pd.DataFrame)
            or strategy_returns.empty
        ):
            empty = pd.DataFrame()
            return {
                "correlation_matrix": empty,
                "diversification_ratio": 0.0,
                # 明确 no_data：禁止用 placeholder 伪装"已做聚类分析"。
                "cluster_analysis": {"status": "no_data", "reason": "empty_input", "clusters": []},
            }

        corr = strategy_returns.corr()
        if corr.size == 0:
            diversification = 0.0
        else:
            upper = corr.where(np.triu(np.ones(corr.shape), k=1).astype(bool)).stack()
            avg_corr = _scalar_float(upper.mean()) if not upper.empty else 0.0
            diversification = float(1.0 - max(min(avg_corr, 1.0), -1.0))

        return {
            "correlation_matrix": corr,
            "diversification_ratio": diversification,
            # 当前未实现真实聚类：返回显式 no_data，避免误导下游与 UI。
            "cluster_analysis": {"status": "no_data", "reason": "not_implemented", "clusters": []},
        }

    def detect_market_regime(self, market_data: pd.DataFrame) -> JsonDict:
        """市场状态检测（契约：返回 dict，含当前状态/概率/历史/信号）。"""
        if market_data is None or not isinstance(market_data, pd.DataFrame) or market_data.empty:
            return {
                "current_regime": "unknown",
                "regime_probability": {},
                "regime_history": [],
                "transition_signals": {},
            }

        vol = market_data.get("volatility")
        if vol is None:
            current = "unknown"
            prob = {"unknown": 1.0}
        else:
            v = _scalar_float(pd.to_numeric(vol, errors="coerce").mean())
            if v >= 0.03:
                current = "high_volatility"
                prob = {"high_volatility": 0.8, "low_volatility": 0.2}
            else:
                current = "low_volatility"
                prob = {"low_volatility": 0.8, "high_volatility": 0.2}

        return {
            "current_regime": current,
            "regime_probability": prob,
            "regime_history": [{"regime": current}],
            "transition_signals": {"signal": "stable"},
        }

    def validate_data(self, data: pd.DataFrame) -> bool:
        """数据校验（契约：有效数据返回 True，非法数据返回 False）。"""
        if data is None or not isinstance(data, pd.DataFrame) or data.empty:
            return False
        if "timestamp" not in data.columns or "returns" not in data.columns:
            return False

        returns = pd.to_numeric(data["returns"], errors="coerce")
        if returns.isna().any():
            return False

        return True

    def _require_dependencies(
        self,
    ) -> tuple[_StrategyEvaluatorLike, IMarketEnvJudge]:
        """显式检查依赖，避免无依赖时静默降级。

        约束：
        - 本模块属于 strategies 层，禁止反向依赖 zservices。
        - 依赖必须由上层（zservices / composition root）显式注入。
        """
        evaluator = self.evaluator
        market_judge = self.market_judge

        if evaluator is None or market_judge is None:
            raise ValueError(
                "StrategySelector requires evaluator/market_judge for strategy evaluation"
            )
        return evaluator, market_judge

    def evaluate_strategies(
        self,
        strategies: list[str],
        market_data: pd.DataFrame,
    ) -> JsonDict:
        """评估多个策略的表现

        Args:
            strategies: 策略名称列表
            market_data: 市场数据

        Returns:
            策略评估结果

        """
        try:
            self._require_dependencies()

            if not strategies:
                return {"status": "no_strategies", "results": {}}

            evaluation_results: dict[str, JsonDict] = {}

            for strategy_name in strategies:
                logger.info("开始评估策略: %s", strategy_name)

                # 获取策略配置
                strategy_config = self.strategy_configs.get(strategy_name, {})

                # 执行策略评估
                result = self._evaluate_single_strategy(strategy_name, market_data, strategy_config)
                evaluation_results[strategy_name] = result

                # 更新历史记录
                self._update_performance_history(strategy_name, result)

            # 计算综合排名
            rankings = self._calculate_strategy_rankings(evaluation_results)

            return {
                "status": "success",
                "results": evaluation_results,
                "rankings": rankings,
                "timestamp": pd.Timestamp.now(),
            }

        except READONLY_STRATEGY_EVALUATION_EXCEPTIONS as e:
            logger.error("评估策略时发生错误: %s", e)
            return {"status": "error", "error": str(e)}

    def _evaluate_single_strategy(
        self,
        strategy_name: str,
        market_data: pd.DataFrame,
        config: Mapping[str, object],
    ) -> JsonDict:
        """评估单个策略"""
        try:
            evaluator, market_judge = self._require_dependencies()
            evolutionary_framework = self.evolutionary_framework

            # 读取市场状态概率，只作评估留痕，不再用单标签直接调整策略参数。
            market_env_result = market_judge.judge_market_state(
                index_data=market_data,
                macro_data=None,
                timestamp=pd.Timestamp.now(),
            )
            probability_distribution = _normalize_market_probability_distribution(
                getattr(market_env_result, "probability_distribution", None)
            )
            adjusted_config = dict(config)

            # 执行回测评估
            backtest_result = evaluator.evaluate_strategy(
                strategy_name,
                market_data,
                adjusted_config,
            )

            # 计算性能指标
            performance_metrics = self._calculate_performance_metrics(backtest_result)

            # AI策略特殊处理
            if self._is_ai_strategy(strategy_name) and evolutionary_framework is not None:
                # 兼容：旧调用方期望有 evaluate_ai_strategy，但当前实现可能不存在。
                if hasattr(evolutionary_framework, "evaluate_ai_strategy"):
                    try:
                        ai_metrics = cast(
                            _EvolutionaryFrameworkWithAiEvaluation,
                            evolutionary_framework,
                        ).evaluate_ai_strategy(
                            strategy_name,
                            backtest_result,
                        )
                        if isinstance(ai_metrics, dict):
                            performance_metrics.update(ai_metrics)
                    except READONLY_STRATEGY_EVALUATION_EXCEPTIONS as e:
                        performance_metrics["ai_metrics_error"] = str(e)
                else:
                    performance_metrics["ai_metrics_status"] = "no_framework_method"

            return {
                "strategy_name": strategy_name,
                "market_env_probability_distribution": probability_distribution,
                "performance_metrics": performance_metrics,
                "backtest_result": backtest_result,
                "config_used": adjusted_config,
            }

        except READONLY_STRATEGY_EVALUATION_EXCEPTIONS as e:
            logger.error("评估策略 %s 时发生错误: %s", strategy_name, e)
            return {"strategy_name": strategy_name, "error": str(e), "performance_metrics": {}}

    def _calculate_performance_metrics(self, backtest_result: Mapping[str, object]) -> JsonDict:
        """计算性能指标"""
        try:
            if "returns" not in backtest_result:
                return {}

            returns_series = pd.to_numeric(pd.Series(backtest_result["returns"]), errors="coerce").dropna()
            if returns_series.empty:
                return {}

            returns = returns_series.to_numpy(dtype=float)
            if returns.size == 0:
                return {}

            # 基础指标（用 numpy 计算，避免 pandas stubs 导致的 dtype 扩散）
            total_return = float(np.prod(1.0 + returns) - 1.0)
            annualized_return = float((1.0 + total_return) ** (252.0 / float(returns.size)) - 1.0)
            volatility = float(np.std(returns, ddof=1) * np.sqrt(252.0))

            # 夏普比率
            sharpe_ratio = float(annualized_return / volatility) if volatility > 0 else 0.0

            # 最大回撤
            cumulative_returns = np.cumprod(1.0 + returns)
            running_max = np.maximum.accumulate(cumulative_returns)
            drawdown = (cumulative_returns - running_max) / running_max
            max_drawdown = float(np.min(drawdown))

            # 胜率
            win_rate = float(np.mean(returns > 0))

            # 盈亏比
            winning_trades = returns[returns > 0]
            losing_trades = returns[returns < 0]

            if losing_trades.size > 0 and winning_trades.size > 0:
                profit_factor = float(np.mean(winning_trades) / abs(np.mean(losing_trades)))
            else:
                profit_factor = 0.0

            # 稳定性指标（收益率标准差的倒数）
            stability_score = float(1.0 / (float(np.std(returns, ddof=1)) + 1e-6))

            return {
                "total_return": total_return,
                "annualized_return": annualized_return,
                "volatility": volatility,
                "sharpe_ratio": sharpe_ratio,
                "max_drawdown": max_drawdown,
                "win_rate": win_rate,
                "profit_factor": profit_factor,
                "stability_score": stability_score,
                "total_trades": len(returns),
                "winning_trades": len(winning_trades),
                "losing_trades": len(losing_trades),
            }

        except READONLY_STRATEGY_EVALUATION_EXCEPTIONS as e:
            logger.error("计算性能指标时发生错误: %s", e)
            return {}

    def _calculate_strategy_rankings(
        self,
        evaluation_results: Mapping[str, object],
    ) -> JsonRows:
        """计算策略排名"""
        try:
            rankings: JsonRows = []

            for strategy_name, result in evaluation_results.items():
                result_payload = _json_dict(result)
                metrics = _json_dict(result_payload.get("performance_metrics"))
                if not metrics:
                    continue

                # 计算综合得分
                score = 0.0
                score += (
                    _float_or_zero(metrics.get("sharpe_ratio"))
                    * self.selection_criteria["sharpe_ratio_weight"]
                )
                score += (1 - abs(_float_or_zero(metrics.get("max_drawdown")))) * self.selection_criteria[
                    "max_drawdown_weight"
                ]
                score += _float_or_zero(metrics.get("win_rate")) * self.selection_criteria["win_rate_weight"]
                score += (
                    min(_float_or_zero(metrics.get("profit_factor")), 5)
                    / 5
                    * self.selection_criteria["profit_factor_weight"]
                )
                score += (
                    min(_float_or_zero(metrics.get("stability_score")), 10)
                    / 10
                    * self.selection_criteria["stability_weight"]
                )

                rankings.append(
                    {"strategy_name": strategy_name, "score": score, "metrics": metrics},
                )

            # 按得分排序
            rankings.sort(key=lambda x: _float_or_zero(x.get("score")), reverse=True)

            # 添加排名
            for i, ranking in enumerate(rankings):
                ranking["rank"] = i + 1

            return rankings

        except READONLY_STRATEGY_EVALUATION_EXCEPTIONS as e:
            logger.error("计算策略排名时发生错误: %s", e)
            return []

    def _is_ai_strategy(self, strategy_name: str) -> bool:
        """判断是否为AI策略"""
        ai_keywords = ["ai", "ml", "neural", "deep", "lstm", "transformer"]
        return any(keyword in strategy_name.lower() for keyword in ai_keywords)

    def _update_performance_history(self, strategy_name: str, result: Mapping[str, object]) -> None:
        """更新策略性能历史"""
        try:
            if strategy_name not in self.performance_history:
                self.performance_history[strategy_name] = []

            history_entry = {
                "timestamp": pd.Timestamp.now(),
                "performance_metrics": _json_dict(result.get("performance_metrics")),
                "market_env_probability_distribution": _normalize_market_probability_distribution(
                    result.get("market_env_probability_distribution")
                ),
            }

            self.performance_history[strategy_name].append(history_entry)

            # 保持历史记录在合理范围内
            if len(self.performance_history[strategy_name]) > 100:
                self.performance_history[strategy_name] = self.performance_history[strategy_name][
                    -100:
                ]

        except READONLY_STRATEGY_EVALUATION_EXCEPTIONS as e:
            logger.error("更新性能历史时发生错误: %s", e)

    def select_best_strategy(
        self,
        strategies: list[str],
        market_data: pd.DataFrame,
    ) -> JsonDict:
        """选择最佳策略"""
        try:
            # 评估所有策略
            evaluation_results = self.evaluate_strategies(strategies, market_data)

            if str(evaluation_results.get("status") or "") != "success":
                return evaluation_results

            rankings = _json_rows(evaluation_results.get("rankings"))

            if not rankings:
                return {"status": "no_valid_strategies", "selected_strategy": None}

            # 选择排名第一的策略
            best_strategy = rankings[0]

            return {
                "status": "success",
                "selected_strategy": best_strategy["strategy_name"],
                "selection_score": best_strategy["score"],
                "performance_metrics": best_strategy["metrics"],
                "all_rankings": rankings,
            }

        except READONLY_STRATEGY_EVALUATION_EXCEPTIONS as e:
            logger.error("选择最佳策略时发生错误: %s", e)
            return {"status": "error", "error": str(e)}

    def update_strategy_config(self, strategy_name: str, config: Mapping[str, object]) -> None:
        """更新策略配置"""
        self.strategy_configs[strategy_name] = dict(config)
        logger.info("策略 %s 配置已更新", strategy_name)

    def update_selection_criteria(self, criteria: dict[str, float]) -> None:
        """更新选择标准权重"""
        self.selection_criteria.update(criteria)

        # 确保权重总和为1
        total_weight = sum(self.selection_criteria.values())
        if total_weight > 0:
            for key in self.selection_criteria:
                self.selection_criteria[key] /= total_weight

        logger.info("选择标准已更新: %s", self.selection_criteria)

    def get_performance_history(self, strategy_name: str) -> JsonRows:
        """获取策略性能历史"""
        return self.performance_history.get(strategy_name, [])

    def get_status(self) -> JsonDict:
        """获取选择器状态"""
        return {
            "selector_name": "StrategySelector",
            "registered_strategies": list(self.strategy_configs.keys()),
            "selection_criteria": self.selection_criteria,
            "performance_history_count": {
                name: len(history) for name, history in self.performance_history.items()
            },
        }


def create_strategy_selector(
    evaluator: _StrategyEvaluatorLike,
    market_judge: IMarketEnvJudge,
    evolutionary_framework: object | None = None,
) -> StrategySelector:
    """创建策略选择器实例

    Args:
        evaluator: UnifiedTrainingEvaluator统一评估器实例
        market_judge: 市场判断器实例
        evolutionary_framework: AI进化框架实例（可选；若缺失则相关能力 fail-fast）

    Returns:
        StrategySelector实例

    """
    return StrategySelector(evaluator, market_judge, evolutionary_framework)
