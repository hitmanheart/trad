import json
import logging
import os
import time

from datetime import datetime
from typing import Dict, Optional, Tuple

import numpy as np
# Optuna 为可选依赖：若不可用，使用轻量级兼容层降级，保证测试与核心功能可运行
try:
    import optuna as _optuna  # 优先使用真实optuna
    optuna = _optuna
    _OPTUNA_AVAILABLE = True
except Exception:
    _OPTUNA_AVAILABLE = False
    import random

    class _SimpleTrial:
        """最小实现的 Trial 对象，提供 suggest_* 与 set_user_attr 接口"""
        def __init__(self, number: int, rng: Optional[random.Random] = None):
            self.number = number
            self._user_attrs = {}
            self._rng = rng or random.Random()
            # 兼容：objective可能需要回读最近一次参数
            self._last_params = None

        def suggest_float(self, name: str, low: float, high: float) -> float:
            val = self._rng.uniform(low, high)
            return val

        def suggest_int(self, name: str, low: int, high: int) -> int:
            return self._rng.randint(low, max(low, high))

        def suggest_categorical(self, name: str, choices):
            # choices 可能是list/tuple/np.ndarray
            seq = list(choices)
            return self._rng.choice(seq) if hasattr(self._rng, "choice") else seq[self._rng.randrange(len(seq))]

        def set_user_attr(self, key: str, value):
            self._user_attrs[key] = value
            if key == "params" and isinstance(value, dict):
                # 记录最近一次参数，便于 SimpleStudy 在未设置时兜底
                self._last_params = value

    class _SimpleStudy:
        """最小实现的 Study 对象，提供 optimize、best_params、best_value、trials、direction 属性"""
        def __init__(self, direction: str = "maximize", study_name: Optional[str] = None, pruner=None, sampler=None):
            self.direction = direction
            self.study_name = study_name or "simple_study"
            self.pruner = pruner
            self.sampler = sampler
            self.best_params = None
            self.best_value = float("-inf") if direction == "maximize" else float("inf")
            self.trials = []

        def optimize(self, objective_fn, n_trials: int = 10, timeout: Optional[int] = None, n_jobs: int = 1):
            # 为保证确定性，固定随机种子
            rng = random.Random(42)
            start = time.time()
            trial_num = 0
            while trial_num < n_trials:
                if timeout is not None and (time.time() - start) >= timeout:
                    break
                trial = _SimpleTrial(number=trial_num, rng=rng)
                score = objective_fn(trial)
                # 从 trial 的 user_attrs 里读取 params（objective 中会写入）
                params = getattr(trial, "_user_attrs", {}).get("params")
                # 方向判断
                is_better = (self.direction == "maximize" and score > self.best_value) or (
                    self.direction == "minimize" and score < self.best_value
                )
                if is_better:
                    self.best_value = score
                    # 若 objective 未写入 params，则尝试使用 _last_params；否则置空字典
                    self.best_params = params if isinstance(params, dict) else (trial._last_params or {})
                # 记录 trial（最小信息）
                self.trials.append(trial)
                trial_num += 1

        # 兼容：某些代码可能检查 get_param_importance 是否存在
        def get_param_importance(self):  # pragma: no cover - 简化实现
            class _Dummy:
                def to_dict(self_inner):
                    return {}
            return _Dummy()

    class _Pruners:
        class SuccessiveHalvingPruner:
            pass

        class MedianPruner:
            pass

    class _Samplers:
        class TPESampler:
            pass

        class RandomSampler:
            pass

        class GridSampler:
            def __init__(self, grid_space):
                self.grid_space = grid_space

    class _SimpleOptunaModule:
        pruners = _Pruners()
        samplers = _Samplers()
        Trial = _SimpleTrial

        def create_study(self, direction: str = "maximize", pruner=None, sampler=None, study_name: Optional[str] = None):
            return _SimpleStudy(direction=direction, study_name=study_name, pruner=pruner, sampler=sampler)

    # 将 shim 暴露为 optuna，以兼容后续类型注解与调用
    optuna = _SimpleOptunaModule()

from strategies.evolutionary_optimizer import AIEvolutionaryFramework
from strategies.market_env_judge import MarketEnvJudge

# 配置日志 - 使用与项目一致的日志设置
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("HyperparameterOptimizer")
logger.info("Hyperparameter optimization module initialized")


class HyperparameterOptimizer:
    """
    超参数优化器，支持多种优化算法和目标函数，与MarketEnvJudge和AIEvolutionaryFramework无缝集成
    """

    def __init__(
        self,
        env_creator,
        strategy_creator,
        param_space: Dict,
        market_judge: Optional[MarketEnvJudge] = None,
        evolutionary_framework: Optional[AIEvolutionaryFramework] = None,
    ):
        """
        初始化超参数优化器

        :param env_creator: 环境创建函数
        :param strategy_creator: 策略创建函数
        :param param_space: 参数空间配置
        :param market_judge: 市场环境评估器，用于市场状态分析
        :param evolutionary_framework: 进化优化框架，用于与现有优化流程集成
        """
        self.env_creator = env_creator
        self.strategy_creator = strategy_creator
        self.param_space = param_space
        self.market_judge = market_judge
        self.evolutionary_framework = evolutionary_framework
        self.study = None
        self.best_params = None
        self.best_score = -np.inf
        self.optimization_history = []
        self.study_name = f"hyperopt_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        self.results_path = os.path.join("results", "hyperopt", self.study_name)
        os.makedirs(self.results_path, exist_ok=True)

        logger.info(f"HyperparameterOptimizer initialized with param_space: {list(param_space.keys())}")
        if market_judge:
            logger.info("MarketEnvJudge integration enabled")
        if evolutionary_framework:
            logger.info("AIEvolutionaryFramework integration enabled")
        if not _OPTUNA_AVAILABLE:
            # 降级提示，但不中断流程
            logger.warning("optuna 不可用，已启用内置轻量级优化器（随机采样），功能将受限但测试可运行")

    def setup_hyperparameter_optimization(
        self,
        objective_type: str = "sharpe",
        direction: str = "maximize",
        pruner_type: str = "asha",
        sampler_type: str = "tpe",
        market_adaptive: bool = False,
    ):
        """
        设置超参数优化配置

        :param objective_type: 目标函数类型: 'sharpe', 'return', 'calmar', 'custom'
        :param direction: 优化方向: 'maximize' 或 'minimize'
        :param pruner_type: 剪枝器类型: 'asha', 'median', 'none'
        :param sampler_type: 采样器类型: 'tpe', 'random', 'grid'
        :param market_adaptive: 是否启用市场自适应优化
        """
        # 验证参数
        if objective_type not in ["sharpe", "return", "calmar", "custom"]:
            raise ValueError(f"不支持的目标函数类型: {objective_type}")
        if direction not in ["maximize", "minimize"]:
            raise ValueError(f"不支持的优化方向: {direction}")
        if pruner_type not in ["asha", "median", "none"]:
            raise ValueError(f"不支持的剪枝器类型: {pruner_type}")
        if sampler_type not in ["tpe", "random", "grid"]:
            raise ValueError(f"不支持的采样器类型: {sampler_type}")

        # 检查市场自适应优化是否可行
        self.market_adaptive = market_adaptive
        if market_adaptive and not self.market_judge:
            logger.warning("Market adaptive optimization requested but MarketEnvJudge not provided. Disabling.")
            self.market_adaptive = False
        elif market_adaptive:
            logger.info("Market adaptive optimization enabled")

        # 创建剪枝器
        pruner = None
        if pruner_type == "asha":
            pruner = optuna.pruners.SuccessiveHalvingPruner()
            logger.info("Using SuccessiveHalvingPruner for pruning")
        elif pruner_type == "median":
            pruner = optuna.pruners.MedianPruner()
            logger.info("Using MedianPruner for pruning")
        else:
            logger.info("No pruning enabled")

        # 创建采样器（降级模式下仅用于兼容，无实际作用）
        sampler = None
        if sampler_type == "tpe":
            sampler = optuna.samplers.TPESampler()
            logger.info("Using TPESampler for sampling")
        elif sampler_type == "random":
            sampler = optuna.samplers.RandomSampler()
            logger.info("Using RandomSampler for sampling")
        elif sampler_type == "grid":
            sampler = optuna.samplers.GridSampler(self._convert_to_grid_space())
            logger.info("Using GridSampler for sampling")

        # 创建研究
        self.study = optuna.create_study(
            direction=direction, pruner=pruner, sampler=sampler, study_name=self.study_name
        )

        # 设置目标函数
        self.objective_type = objective_type
        logger.info(f"Hyperparameter optimization setup complete. Objective: {objective_type}, Direction: {direction}")
        logger.info(f"Study name: {self.study_name}")

    def _convert_to_grid_space(self) -> Dict:
        """
        将参数空间转换为网格采样器所需的格式
        """
        grid_space = {}
        for name, config in self.param_space.items():
            if "values" in config:
                grid_space[name] = config["values"]
            elif "low" in config and "high" in config and "step" in config:
                # 生成等间隔的值
                values = np.arange(config["low"], config["high"] + config["step"], config["step"]).tolist()
                grid_space[name] = values
            else:
                raise ValueError(f"参数 {name} 不支持网格采样，需要指定 'values' 或 'low', 'high' 和 'step'")
        return grid_space

    def objective(self, trial: optuna.Trial) -> float:
        """
        目标函数，用于评估参数组合的性能

        :param trial: 试验对象，用于采样参数
        :return: 评估分数
        """
        # 采样参数
        params = {}
        try:
            for name, config in self.param_space.items():
                if "type" not in config:
                    raise ValueError(f"参数 {name} 缺少 'type' 配置")

                param_type = config["type"]
                if param_type == "float":
                    if "low" in config and "high" in config:
                        params[name] = trial.suggest_float(name, config["low"], config["high"])
                    else:
                        raise ValueError(f"浮点数参数 {name} 缺少 'low' 或 'high' 配置")
                elif param_type == "int":
                    if "low" in config and "high" in config:
                        params[name] = trial.suggest_int(name, config["low"], config["high"])
                    else:
                        raise ValueError(f"整数参数 {name} 缺少 'low' 或 'high' 配置")
                elif param_type == "categorical":
                    if "choices" in config:
                        params[name] = trial.suggest_categorical(name, config["choices"])
                    else:
                        raise ValueError(f"分类参数 {name} 缺少 'choices' 配置")
                else:
                    raise ValueError(f"不支持的参数类型: {param_type}")

            logger.info(f"Trial {trial.number}: Sampled parameters: {params}")

            # 创建环境和策略
            env = self.env_creator()
            strategy = self.strategy_creator(params)

            # 市场自适应优化
            market_state = None
            if self.market_adaptive and self.market_judge:
                # 获取环境数据并判断市场状态
                market_data = env.get_market_data()
                market_state = self.market_judge.judge_market_state(market_data)
                logger.info(f"Trial {trial.number}: Current market state: {market_state}")

            # 评估策略
            if self.objective_type == "sharpe":
                score = self._evaluate_sharpe(strategy, env, market_state)
            elif self.objective_type == "return":
                score = self._evaluate_return(strategy, env, market_state)
            elif self.objective_type == "calmar":
                score = self._evaluate_calmar(strategy, env, market_state)
            elif self.objective_type == "custom":
                # 使用自定义评估函数
                score = self._evaluate_custom(strategy, env, market_state)
            else:
                raise ValueError(f"未知的目标函数类型: {self.objective_type}")

            # 记录结果
            trial.set_user_attr("params", params)
            trial.set_user_attr("score", score)
            if market_state:
                trial.set_user_attr("market_state", market_state)

            # 保存历史记录
            history_entry = {
                "trial_number": trial.number,
                "params": params,
                "score": score,
                "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            if market_state:
                history_entry["market_state"] = market_state
            self.optimization_history.append(history_entry)

            logger.info(f"Trial {trial.number}: Score: {score:.4f} ({self.objective_type})")
            return score
        except Exception as e:
            error_msg = f"Trial {trial.number} failed: {e!s}"
            logger.error(error_msg)
            # 记录失败的试验
            if params:
                self.optimization_history.append(
                    {
                        "trial_number": trial.number,
                        "params": params,
                        "score": -np.inf if self.study.direction == "maximize" else np.inf,
                        "error": str(e),
                        "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    }
                )
            return -np.inf if self.study.direction == "maximize" else np.inf

    def _evaluate_sharpe(self, strategy, env, market_state=None) -> float:
        """评估夏普比率"""
        try:
            logger.info("Starting Sharpe ratio evaluation")
            # 模拟回测
            risk_free_rate = 0.03  # 假设无风险收益率为3%
            returns = []
            for _ in range(100):  # 模拟100个交易日
                obs = env.reset()
                done = False
                while not done:
                    action = strategy.make_decision(obs)
                    obs, reward, done, info = env.step(action)
                    returns.append(reward)

            # 计算夏普比率
            returns = np.array(returns)
            excess_returns = returns - risk_free_rate / 252  # 日度无风险收益率
            sharpe = np.sqrt(252) * excess_returns.mean() / (excess_returns.std() + 1e-8)

            # 根据市场状态调整评分（如果启用）
            if market_state and self.market_adaptive:
                # 假设在不同市场状态下有不同的权重调整
                state_adjustment = 1.0
                if market_state == "bull":
                    state_adjustment = 1.1  # 牛市中 slightly increase weight
                elif market_state == "bear":
                    state_adjustment = 0.9  # 熊市中 slightly decrease weight
                sharpe = sharpe * state_adjustment
                logger.info(f"Adjusted Sharpe ratio for market state {market_state}: {sharpe:.4f}")

            logger.info(f"Sharpe ratio evaluation complete: {sharpe:.4f}")
            return sharpe
        except Exception as e:
            logger.error(f"Failed to calculate Sharpe ratio: {e}")
            return -np.inf

    def _evaluate_return(self, strategy, env, market_state=None) -> float:
        """评估总收益率"""
        try:
            logger.info("Starting return evaluation")
            # 模拟回测
            total_return = 0
            obs = env.reset()
            done = False
            while not done:
                action = strategy.make_decision(obs)
                obs, reward, done, info = env.step(action)
                total_return += reward

            # 根据市场状态调整评分（如果启用）
            if market_state and self.market_adaptive:
                state_adjustment = 1.0
                if market_state == "volatile":
                    state_adjustment = 1.2  # 波动市场中增加收益权重
                total_return = total_return * state_adjustment
                logger.info(f"Adjusted return for market state {market_state}: {total_return:.4f}")

            logger.info(f"Return evaluation complete: {total_return:.4f}")
            return total_return
        except Exception as e:
            logger.error(f"Failed to calculate return: {e}")
            return -np.inf

    def _evaluate_calmar(self, strategy, env, market_state=None) -> float:
        """评估卡玛比率"""
        try:
            logger.info("Starting Calmar ratio evaluation")
            # 模拟回测
            returns = []
            max_drawdown = 0
            peak_value = 0
            current_value = 1.0

            for _ in range(100):  # 模拟100个交易日
                obs = env.reset()
                done = False
                while not done:
                    action = strategy.make_decision(obs)
                    obs, reward, done, info = env.step(action)
                    current_value *= 1 + reward
                    peak_value = max(peak_value, current_value)
                    drawdown = (peak_value - current_value) / peak_value
                    max_drawdown = max(max_drawdown, drawdown)
                    returns.append(reward)

            # 计算年化收益率
            annual_return = (current_value ** (252 / len(returns))) - 1
            # 计算卡玛比率
            calmar = annual_return / (max_drawdown + 1e-8)

            # 根据市场状态调整评分（如果启用）
            if market_state and self.market_adaptive:
                state_adjustment = 1.0
                if market_state == "bear":
                    state_adjustment = 1.3  # 熊市中增加卡玛比率权重
                calmar = calmar * state_adjustment
                logger.info(f"Adjusted Calmar ratio for market state {market_state}: {calmar:.4f}")

            logger.info(f"Calmar ratio evaluation complete: {calmar:.4f}")
            return calmar
        except Exception as e:
            logger.error(f"Failed to calculate Calmar ratio: {e}")
            return -np.inf

    def _evaluate_custom(self, strategy, env, market_state=None) -> float:
        """自定义评估函数，默认实现考虑收益和风险的平衡"""
        try:
            logger.info("Starting custom evaluation")
            # 模拟回测
            returns = []
            max_drawdown = 0
            peak_value = 0
            current_value = 1.0

            for _ in range(100):  # 模拟100个交易日
                obs = env.reset()
                done = False
                while not done:
                    action = strategy.make_decision(obs)
                    obs, reward, done, info = env.step(action)
                    current_value *= 1 + reward
                    peak_value = max(peak_value, current_value)
                    drawdown = (peak_value - current_value) / peak_value
                    max_drawdown = max(max_drawdown, drawdown)
                    returns.append(reward)

            # 计算年化收益率和最大回撤
            annual_return = (current_value ** (252 / len(returns))) - 1

            # 自定义评分：收益-风险平衡
            # 我们希望最大化年化收益，同时最小化最大回撤
            custom_score = annual_return - max_drawdown

            # 根据市场状态调整评分（如果启用）
            if market_state and self.market_adaptive:
                state_adjustment = 1.0
                if market_state == "volatile":
                    state_adjustment = 1.1  # 波动市场中增加自定义评分权重
                custom_score = custom_score * state_adjustment
                logger.info(f"Adjusted custom score for market state {market_state}: {custom_score:.4f}")

            logger.info(f"Custom evaluation complete: {custom_score:.4f}")
            return custom_score
        except Exception as e:
            logger.error(f"Failed to calculate custom score: {e}")
            return -np.inf

    def optimize(self, n_trials: int = 50, timeout: Optional[int] = None, n_jobs: int = 1) -> Tuple[Dict, float]:
        """
        执行超参数优化

        :param n_trials: 试验次数
        :param timeout: 超时时间（秒）
        :param n_jobs: 并行工作数
        :return: (最佳参数, 最佳分数)
        """
        if self.study is None:
            raise ValueError("请先调用 setup_hyperparameter_optimization 方法")

        logger.info(
            f"Starting hyperparameter optimization with {n_trials} trials, timeout: {timeout}s, n_jobs: {n_jobs}"
        )
        start_time = time.time()

        # 执行优化
        try:
            self.study.optimize(self.objective, n_trials=n_trials, timeout=timeout, n_jobs=n_jobs)
            optimization_time = time.time() - start_time
            logger.info(f"Optimization completed in {optimization_time:.2f} seconds")
        except Exception as e:
            logger.error(f"Optimization failed: {e}")
            raise

        # 获取最佳结果
        self.best_params = self.study.best_params
        self.best_score = self.study.best_value

        # 如果有进化框架，将最佳参数传递给它
        if self.evolutionary_framework:
            logger.info("Updating evolutionary framework with best parameters")
            # 假设我们只有一个策略，名为'mock_strategy'
            strategy_name = next(iter(self.evolutionary_framework.strategies.keys()))
            self.evolutionary_framework.strategies[strategy_name].update_parameters(self.best_params)
            logger.info(f"Updated parameters for strategy: {strategy_name}")

        logger.info(
            f"Hyperparameter optimization completed. Best score: {self.best_score:.4f}, Best params: {self.best_params}"
        )

        # 保存结果
        self._save_results()

        return self.best_params, self.best_score

    def _save_results(self) -> None:
        """保存优化结果"""
        # 保存最佳参数
        with open(os.path.join(self.results_path, "best_params.json"), "w") as f:
            json.dump(self.best_params, f, ensure_ascii=False, indent=4)

        # 保存优化历史
        with open(os.path.join(self.results_path, "optimization_history.json"), "w") as f:
            json.dump(self.optimization_history, f, ensure_ascii=False, indent=4)

        # 保存研究信息
        study_info = {
            "best_score": self.best_score,
            "n_trials": len(self.study.trials),
            "study_name": self.study_name,
            "objective_type": self.objective_type,
            "direction": self.study.direction,
            "completed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        with open(os.path.join(self.results_path, "study_info.json"), "w") as f:
            json.dump(study_info, f, ensure_ascii=False, indent=4)

        logger.info(f"优化结果已保存至: {self.results_path}")

    def get_optimization_report(self) -> Dict:
        """
        获取优化报告

        :return: 包含优化信息的字典
        """
        if self.study is None:
            return {"error": "尚未执行优化"}

        # 计算参数重要性（如果支持）
        param_importance = None
        try:
            if hasattr(self.study, "get_param_importance"):
                param_importance = self.study.get_param_importance().to_dict()
        except Exception as e:
            logger.warning(f"Failed to calculate parameter importance: {e}")

        return {
            "best_params": self.best_params,
            "best_score": self.best_score,
            "n_trials": len(self.study.trials),
            "study_name": self.study_name,
            "objective_type": self.objective_type,
            "direction": self.study.direction,
            "optimization_history": self.optimization_history,
            "param_importance": param_importance,
        }

    def plot_optimization_history(self, save_path=None):
        """
        绘制优化历史曲线

        :param save_path: 保存路径，如果为None则直接显示
        :return: 图表对象
        """
        try:
            import matplotlib.pyplot as plt
            import seaborn as sns

            sns.set_style("whitegrid")
            plt.figure(figsize=(10, 6))

            # 提取历史分数
            scores = [entry["score"] for entry in self.optimization_history if "score" in entry]
            plt.plot(scores, "b-", label="Trial Score")
            plt.axhline(y=self.best_score, color="r", linestyle="--", label=f"Best Score: {self.best_score:.4f}")

            plt.title("Optimization History")
            plt.xlabel("Trial Number")
            plt.ylabel(self.objective_type.capitalize())
            plt.legend()

            if save_path:
                plt.savefig(save_path, dpi=300, bbox_inches="tight")
                logger.info(f"Optimization history plot saved to {save_path}")
            else:
                plt.show()

            return plt
        except Exception as e:
            logger.error(f"Failed to plot optimization history: {e}")
            return None

    def plot_param_importance(self, save_path=None):
        """
        绘制参数重要性图

        :param save_path: 保存路径，如果为None则直接显示
        :return: 图表对象
        """
        try:
            import matplotlib.pyplot as plt
            import seaborn as sns

            report = self.get_optimization_report()
            param_importance = report.get("param_importance")

            if not param_importance:
                logger.warning("No parameter importance data available")
                return None

            sns.set_style("whitegrid")
            plt.figure(figsize=(10, 6))

            # 排序参数重要性
            sorted_importance = sorted(param_importance.items(), key=lambda x: x[1], reverse=True)
            params, importance = zip(*sorted_importance)

            sns.barplot(x=list(importance), y=list(params))
            plt.title("Parameter Importance")
            plt.xlabel("Importance Score")
            plt.ylabel("Parameter")

            if save_path:
                plt.savefig(save_path, dpi=300, bbox_inches="tight")
                logger.info(f"Parameter importance plot saved to {save_path}")
            else:
                plt.show()

            return plt
        except Exception as e:
            logger.error(f"Failed to plot parameter importance: {e}")
            return None

    def export_best_strategy(self, export_path):
        """
        导出最佳参数配置的策略

        :param export_path: 导出路径
        :return: 导出状态
        """
        try:
            if not self.best_params:
                logger.error("No best parameters available. Run optimization first.")
                return False

            # 创建最佳参数配置的策略
            best_strategy = self.strategy_creator(self.best_params)

            # 保存策略
            if hasattr(best_strategy, "save_model"):
                best_strategy.save_model(export_path)
                logger.info(f"Best strategy exported to {export_path}")
                return True
            else:
                logger.error("Strategy does not have save_model method")
                return False
        except Exception as e:
            logger.error(f"Failed to export best strategy: {e}")
            return False


class MarketAwareHyperparameterOptimizer(HyperparameterOptimizer):
    """
    市场感知的超参数优化器，考虑不同市场状态下的参数表现
    """

    def __init__(self, env_creator, strategy_creator, param_space: Dict, market_judge: MarketEnvJudge):
        super().__init__(env_creator, strategy_creator, param_space, market_judge)
        if market_judge is None:
            raise ValueError("市场感知优化器需要提供 market_judge")

    def objective(self, trial: optuna.Trial) -> float:
        """
        考虑市场状态的目标函数
        """
        # 采样参数
        params = {}
        for name, config in self.param_space.items():
            if config["type"] == "float":
                params[name] = trial.suggest_float(name, config["low"], config["high"])
            elif config["type"] == "int":
                params[name] = trial.suggest_int(name, config["low"], config["high"])
            elif config["type"] == "categorical":
                params[name] = trial.suggest_categorical(name, config["choices"])

        try:
            # 创建环境和策略
            env = self.env_creator()
            strategy = self.strategy_creator(params)

            # 获取市场数据（实际应用中需要从环境中获取）
            market_data = env.get_market_data()

            # 分析市场环境
            market_env_prob = self.market_judge.analyze_market_environment(market_data)
            dominant_env = max(market_env_prob.items(), key=lambda x: x[1])[0]

            # 在不同市场状态下评估策略
            scores = {}
            total_weighted_score = 0

            for env_type, prob in market_env_prob.items():
                # 设置环境为特定市场状态
                env.set_market_state(env_type)
                # 评估策略
                if self.objective_type == "sharpe":
                    score = self._evaluate_sharpe(strategy, env)
                elif self.objective_type == "return":
                    score = self._evaluate_return(strategy, env)
                elif self.objective_type == "calmar":
                    score = self._evaluate_calmar(strategy, env)
                else:
                    score = self._evaluate_custom(strategy, env)

                scores[env_type] = score
                total_weighted_score += score * prob

            # 记录结果
            trial.set_user_attr("params", params)
            trial.set_user_attr("scores", scores)
            trial.set_user_attr("dominant_env", dominant_env)

            # 保存历史记录
            self.optimization_history.append(
                {
                    "trial_number": trial.number,
                    "params": params,
                    "scores": scores,
                    "weighted_score": total_weighted_score,
                    "dominant_env": dominant_env,
                    "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
            )

            return total_weighted_score
        except Exception as e:
            logger.error(f"评估参数失败: {params}, 错误: {e}")
            return -np.inf if self.study.direction == "maximize" else np.inf
