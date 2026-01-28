from __future__ import annotations

import logging
from typing import Any

import numpy as np
import pandas as pd

from backtest.engine.backtest_engine import BacktestEngine
from share.contracts.evaluation_contracts import EvaluationConfig
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from zservices.autogen.generated_strategy import GeneratedStrategy

logger = logging.getLogger(__name__)


class StrategyEvaluator:
    """
    评估一个给定策略配置在历史数据上的表现,并提供多维评价
    """

    def __init__(
        self, backtesting_engine: BacktestEngine, fitness_weights: dict[str, dict[str, float]]
    ):
        """
        初始化评估器
        :param backtesting_engine: 用于回测的引擎
        :param fitness_weights: 一个字典定义了不同交易员类型的适应度计算权重
        """
        if not backtesting_engine:
            raise ValueError("Backtesting engine must be provided.")
        if not fitness_weights:
            raise ValueError("Fitness weights must be provided.")

        self.backtesting_engine = backtesting_engine
        self.fitness_weights = fitness_weights

        logger.debug(
            "StrategyEvaluator.__init__ fitness_weights keys=%s", list(fitness_weights.keys())
        )

    def evaluate(
        self,
        strategy_config: Any,
        start_date: str,
        end_date: str,
        all_data: dict,
        market_env_history: pd.DataFrame | None = None,
        population_phenotypes: list[dict[str, Any]] | None = None,
    ) -> dict:
        """ "
        评估一个给定策略配置在历史数据上的表现,并提供多维评价
        :param strategy_config: 要评估的策略配置
        :param start_date: 回测开始日期
        :param end_date: 回测结束日期
        :param all_data: 预加载的所有股票数据
        :param market_env_history: 包含市场环境标签的时间序列DataFrame
        :param population_phenotypes: 现有种群表型列表,用于计算新颖度
        :return: 一个包含评估结果的字典
        """
        # 1. 运行回测并获取基础结果
        results = self._run_backtest(strategy_config, start_date, end_date, all_data)
        if not results:
            return self._get_default_evaluation()

        portfolio_history_df = results.get("portfolio_history")
        trade_history = results.get("trade_history", [])
        if (
            (not isinstance(portfolio_history_df, pd.DataFrame))
            or portfolio_history_df.empty
            or len(portfolio_history_df) < 2
        ):
            return self._get_default_evaluation()
        # 2. 计算通用性能指标
        general_performance = results.get("general_performance")
        if not isinstance(general_performance, dict) or not general_performance:
            general_performance = self._calculate_general_performance(
                portfolio_history_df, trade_history
            )
        # 3. 计算情境表现
        contextual_performance = self._calculate_contextual_performance(
            portfolio_history_df, market_env_history
        )
        # 4. 提取当前策略的表型(包含行为特征)
        current_phenotype = self._get_strategy_phenotype(strategy_config, portfolio_history_df)

        # 5. 计算新颖度得分
        novelty_score = self._calculate_novelty_score(
            current_phenotype, population_phenotypes if population_phenotypes else []
        )
        general_performance["novelty_score"] = novelty_score
        # 6. 计算交易员适应度(包含新颖度)
        trader_fitness = self._calculate_trader_fitness(general_performance, contextual_performance)
        logger.debug("trader_fitness keys=%s", list(trader_fitness.keys()))

        return {
            "general_performance": general_performance,
            "contextual_performance": contextual_performance,
            "trader_fitness": trader_fitness,
            "novelty_score": novelty_score,
            "portfolio_values": portfolio_history_df["total_value"].values.tolist(),
            "phenotype": current_phenotype,
        }

    def _run_backtest(self, strategy_config, start_date, end_date, all_data):
        """Run local daily backtest(s) via BacktestEngine (RealDailyBacktestEngine).

        Contract:
        - local SSOT only (UnifiedDataManager)
        - fail-fast on missing/invalid data; no simulated fallback results
        """
        _ = all_data  # legacy arg; real engine loads local SSOT

        if isinstance(strategy_config, dict):
            symbols = strategy_config.get("symbols", [])
        else:
            symbols = getattr(strategy_config, "symbols", None)

        if not isinstance(symbols, list) or not symbols:
            return None

        # Evaluate per-symbol to avoid multi-asset calendar-alignment failure cascades.
        # Business policy: allow a small number of missing symbols, but fail-fast when too many fail.
        max_failed = 2
        failures: list[str] = []
        per_symbol_perf: list[dict[str, float]] = []
        trade_history_all: list[dict[str, Any]] = []
        first_df: pd.DataFrame | None = None

        for sym in [str(s) for s in symbols if isinstance(s, str) and s]:
            try:
                # Build a single-asset GeneratedStrategy instance.
                if isinstance(strategy_config, dict):
                    cfg_dict = dict(strategy_config)
                else:
                    cfg_dict = {
                        "strategy_id": getattr(strategy_config, "strategy_id", ""),
                        "parameters": getattr(strategy_config, "parameters", {}) or {},
                        "language": getattr(strategy_config, "language", "python"),
                    }
                cfg_dict["symbols"] = [sym]

                strat = GeneratedStrategy(cfg_dict)
                try:
                    strat.initialize()
                except Exception:
                    # If BaseTrader.initialize is not available/compatible, keep running.
                    pass

                cfg = EvaluationConfig(
                    evaluator_type=EvaluatorType.BACKTEST,
                    evaluation_mode=EvaluationMode.BACKTEST,
                    symbol=sym,
                    start_date=str(start_date),
                    end_date=str(end_date),
                    strategy_config={"universe": [sym]},
                    metadata={"source": "autogen_evaluator", "symbol": sym},
                )

                raw = self.backtesting_engine.run_backtest(cfg, strategy_instance=strat)
                ph = raw.get("portfolio_history") if isinstance(raw, dict) else None
                th = raw.get("trade_history") if isinstance(raw, dict) else None
                th_list: list[dict[str, Any]] = []
                if isinstance(th, list):
                    for item in th:
                        if isinstance(item, dict):
                            th_list.append(dict(item))

                if not isinstance(ph, list) or len(ph) < 2:
                    raise ValueError("portfolio_history_missing_or_too_short")

                df = pd.DataFrame(ph)
                if "portfolio_value" in df.columns and "total_value" not in df.columns:
                    df = df.rename(columns={"portfolio_value": "total_value"})
                if "total_value" not in df.columns:
                    raise ValueError("missing_total_value")

                if "date" in df.columns:
                    df["date"] = pd.to_datetime(df["date"], errors="coerce")
                    df = df.dropna(subset=["date"]).set_index("date")

                if df.empty or len(df) < 2:
                    raise ValueError("portfolio_history_df_too_short")

                gp = self._calculate_general_performance(df, th_list)
                # Only keep numeric keys we know how to aggregate.
                per_symbol_perf.append({
                    "total_return": float(gp.get("total_return", 0.0) or 0.0),
                    "sharpe_ratio": float(gp.get("sharpe_ratio", 0.0) or 0.0),
                    "max_drawdown": float(gp.get("max_drawdown", 0.0) or 0.0),
                    "win_rate": float(gp.get("win_rate", 0.0) or 0.0),
                    "avg_win": float(gp.get("avg_win", 0.0) or 0.0),
                    "avg_loss": float(gp.get("avg_loss", 0.0) or 0.0),
                    "total_trades": float(gp.get("total_trades", 0.0) or 0.0),
                })

                trade_history_all.extend(th_list)
                if first_df is None:
                    first_df = df

            except Exception as e:
                failures.append(f"{sym}:{e}")
                if len(failures) > max_failed:
                    logger.error("autogen backtest failed too many symbols: %s", failures[:3])
                    return None

        if first_df is None or not per_symbol_perf:
            return None

        # Aggregate general performance across successful symbols.
        def _mean(key: str) -> float:
            vals = [float(x.get(key, 0.0) or 0.0) for x in per_symbol_perf]
            return float(sum(vals) / len(vals)) if vals else 0.0

        def _min(key: str) -> float:
            vals = [float(x.get(key, 0.0) or 0.0) for x in per_symbol_perf]
            return float(min(vals)) if vals else 0.0

        def _sum(key: str) -> float:
            vals = [float(x.get(key, 0.0) or 0.0) for x in per_symbol_perf]
            return float(sum(vals)) if vals else 0.0

        general = {
            "total_return": _mean("total_return"),
            "sharpe_ratio": _mean("sharpe_ratio"),
            # drawdown is negative; min() captures the worst case
            "max_drawdown": _min("max_drawdown"),
            "win_rate": _mean("win_rate"),
            "avg_win": _mean("avg_win"),
            "avg_loss": _mean("avg_loss"),
            "total_trades": int(_sum("total_trades")),
        }

        return {
            "portfolio_history": first_df,
            "trade_history": trade_history_all,
            "general_performance": general,
            "symbols_success": int(len(per_symbol_perf)),
            "symbols_failed": int(len(failures)),
            "failures_sample": failures[:3],
        }

    def _calculate_general_performance(
        self, portfolio_history_df: pd.DataFrame, trade_history: list
    ) -> dict:
        """计算通用的策略性能指标"""
        portfolio_values = portfolio_history_df["total_value"].values.tolist()
        if len(portfolio_values) < 2:
            return self._get_default_evaluation()["general_performance"]

        # 计算收益率
        returns = pd.Series(portfolio_values).pct_change().dropna()
        if returns.empty:
            return self._get_default_evaluation()["general_performance"]

        total_return = (portfolio_values[-1] / portfolio_values[0]) - 1

        # 计算夏普比率
        if returns.std() != 0:
            sharpe_ratio = returns.mean() / returns.std() * np.sqrt(252)
        else:
            sharpe_ratio = 0.0

        # 计算最大回撤
        peak = np.maximum.accumulate(portfolio_values)
        drawdown = (np.array(portfolio_values) - peak) / peak
        max_drawdown = np.min(drawdown)

        # 计算交易统计
        trade_stats = self._calculate_trade_stats(trade_history)

        return {
            "total_return": total_return,
            "sharpe_ratio": sharpe_ratio,
            "max_drawdown": max_drawdown,
            **trade_stats,
        }

    def _calculate_trade_stats(self, trade_history: list) -> dict:
        """计算交易统计信息"""
        if not trade_history:
            return {"win_rate": 0.0, "avg_win": 0.0, "avg_loss": 0.0, "total_trades": 0}

        profitable_trades = [t for t in trade_history if t.get("profit", 0) > 0]
        losing_trades = [t for t in trade_history if t.get("profit", 0) <= 0]
        total_trades = len(trade_history)
        win_trades = len(profitable_trades)
        if total_trades > 0:
            win_rate = win_trades / total_trades
            avg_win = (
                sum(t.get("profit", 0) for t in profitable_trades) / len(profitable_trades)
                if profitable_trades
                else 0.0
            )
            avg_loss = (
                sum(t.get("profit", 0) for t in losing_trades) / len(losing_trades)
                if losing_trades
                else 0.0
            )
        else:
            win_rate = 0.0
            avg_win = 0.0
            avg_loss = 0.0

        return {
            "win_rate": win_rate,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "total_trades": total_trades,
        }

    def _calculate_contextual_performance(
        self, portfolio_history: pd.DataFrame, market_env_history: pd.DataFrame | None
    ) -> dict[str, Any]:
        """根据市场环境计算情境表现"""
        if market_env_history is None or market_env_history.empty:
            return {"error": "Market environment data not provided."}

        # 确保索引类型一致
        portfolio_history.index = pd.to_datetime(portfolio_history.index)
        market_env_history.index = pd.to_datetime(market_env_history.index)

        # 合并组合历史和市场环境
        merged_data = pd.merge(
            portfolio_history, market_env_history, left_index=True, right_index=True, how="left"
        )
        merged_data["environment"] = merged_data["environment"].ffill()

        contextual_returns = {}
        for env, group in merged_data.groupby("environment"):
            if len(group) > 1:
                values = group["total_value"].values
                contextual_total_return = (values[-1] / values[0]) - 1
                contextual_returns[env] = {"total_return": contextual_total_return}

        return contextual_returns

    def _calculate_trader_fitness(
        self, general_perf: dict[str, Any], contextual_perf: dict[str, Any]
    ) -> dict[str, float]:
        """根据AI交易员画像计算适应度分数"""
        fitness_scores = {}
        trader_types = ["stable", "trend", "opportunistic", "explorer"]

        logger.debug("fitness_weights keys=%s", list(self.fitness_weights.keys()))
        for trader in trader_types:
            score = 0.0
            weights = self.fitness_weights.get(trader, {})
            logger.debug("trader=%s weights=%s", trader, weights)

            for metric, weight in weights.items():
                if metric.startswith("contextual"):
                    env = metric.split("_")[1] if len(metric.split("_")) > 1 else ""
                    score += contextual_perf.get(env, {}).get("total_return", 0) * weight
                else:
                    score += general_perf.get(metric, 0) * weight

            fitness_scores[trader] = score

        return fitness_scores

    def _get_strategy_phenotype(
        self, strategy_config: Any, portfolio_history: pd.DataFrame | None = None
    ) -> dict[str, Any]:
        """获取策略表型特征（best-effort, facts-only）。

        Notes:
        - AutoGen 评估链路传入的 strategy_config 可能是 `GeneratedStrategy` 实例；
          此时不能假设 dict.get("params") 的旧结构。
        - 当前版本的新颖度仅用于 monitoring/facts，不应影响生产交易语义。
        """
        params: dict[str, Any] = {}
        if isinstance(strategy_config, dict):
            raw = strategy_config.get("params") or strategy_config.get("parameters") or {}
            params = raw if isinstance(raw, dict) else {}
        else:
            raw = getattr(strategy_config, "parameters", None) or {}
            params = raw if isinstance(raw, dict) else {}

        indicators = params.get("indicators") if isinstance(params, dict) else None

        indicator_features: dict[str, Any] = {}
        # New schema (AutoGen): indicators is a list of configs with `indicator_class`.
        if isinstance(indicators, list):
            for cfg in indicators:
                if not isinstance(cfg, dict):
                    continue
                cls = str(cfg.get("indicator_class") or cfg.get("class") or "").strip()
                if not cls:
                    continue
                indicator_features.setdefault(cls, {"class": cls})
        # Legacy schema: indicators is a dict.
        elif isinstance(indicators, dict):
            for _k, ind_cfg in indicators.items():
                if not isinstance(ind_cfg, dict):
                    continue
                cls = str(ind_cfg.get("class") or "").strip()
                if not cls:
                    continue
                indicator_features.setdefault(cls, {"class": cls})

        # 2. 行为特征(Phenotype from Behavior)
        behavioral_features = {}
        if portfolio_history is not None and not portfolio_history.empty:
            returns = portfolio_history["total_value"].pct_change().dropna()
            if not returns.empty:
                behavioral_features = {
                    "returns_mean": returns.mean(),
                    "returns_std": returns.std(),
                    "returns_skew": returns.skew(),
                    "returns_kurt": returns.kurtosis(),
                }

        return {
            "indicators": indicator_features,
            "behavioral": behavioral_features,
        }

    def _calculate_novelty_score(
        self, current_phenotype: dict[str, Any], population_phenotypes: list[dict[str, Any]]
    ) -> float:
        """计算当前表型相对于种群的新颖度得分"""
        if not population_phenotypes:
            return 1.0  # 如果种群为空,则新颖度最高
        # 简化实现:返回固定值
        return 0.5

    def _get_default_evaluation(self) -> dict:
        """获取默认的评估结果"""
        return {
            "general_performance": {
                "total_return": 0.0,
                "sharpe_ratio": 0.0,
                "max_drawdown": 0.0,
                "win_rate": 0.0,
                "avg_win": 0.0,
                "avg_loss": 0.0,
                "total_trades": 0,
                "novelty_score": 0.0,
            },
            "contextual_performance": {"error": "No market environment data"},
            "trader_fitness": {
                "stable": 0.0,
                "trend": 0.0,
                "opportunistic": 0.0,
                "explorer": 0.0,
            },
            "novelty_score": 0.0,
            "portfolio_values": [],
            "phenotype": {},
        }
