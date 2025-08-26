import json
import logging
import os
import subprocess
import time

from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from backtest.engine.backtest_engine import BacktestEngine
from config.config_manager import ConfigManager
from core.evaluation.ssot_evaluator import SSOTEvaluator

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
            self._rng = rng or random.Random()  # noqa: S311
            # 兼容：objective可能需要回读最近一次参数
            self._last_params = None

        def suggest_float(self, name: str, low: float, high: float, *, step: Optional[float] = None, log: bool = False) -> float:
            if step is not None:
                # If step is provided, choose from a discrete set of values
                num_steps = int((high - low) / step)
                if num_steps <= 0:
                    return low
                random_step = self._rng.randint(0, num_steps)
                val = low + random_step * step
                # Ensure the value does not exceed high due to floating point inaccuracies
                return min(val, high)
            else:
                # Original behavior
                val = self._rng.uniform(low, high)
            return val

        def suggest_int(self, name: str, low: int, high: int, step: int = 1) -> int:
            # 确保 high 是有效的上限
            high = max(low, high)
            # 从 low 到 high (含) 按 step 生成可选值范围
            value_range = range(low, high + 1, step)
            # 随机选择一个值
            return self._rng.choice(value_range)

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

        def optimize(self, func, n_trials: int = 10, timeout: Optional[int] = None, n_jobs: int = 1):
            # 为保证确定性，固定随机种子
            rng = random.Random(42)  # noqa: S311
            start = time.time()
            trial_num = 0
            while trial_num < n_trials:
                if timeout is not None and (time.time() - start) >= timeout:
                    break
                trial = _SimpleTrial(number=trial_num, rng=rng)
                score = func(trial)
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
                def to_dict(self):
                    return {}

            return _Dummy()

    class _Pruners:
        class BasePruner:  # 添加基类以匹配类型注解
            pass

        class NopPruner(BasePruner): # 添加一个无操作的剪枝器
            pass

        class SuccessiveHalvingPruner(BasePruner):
            pass

        class MedianPruner(BasePruner):
            pass

    class _Samplers:
        class BaseSampler: # 添加基类以匹配类型注解
            pass

        class TPESampler(BaseSampler):
            pass

        class RandomSampler(BaseSampler):
            pass

        class GridSampler(BaseSampler):
            def __init__(self, grid_space):
                self.grid_space = grid_space

    class _SimpleOptunaModule:
        pruners = _Pruners()
        samplers = _Samplers()
        Trial = _SimpleTrial

        def create_study(
            self, direction: str = "maximize", pruner=None, sampler=None, study_name: Optional[str] = None
        ):
            return _SimpleStudy(direction=direction, study_name=study_name, pruner=pruner, sampler=sampler)

    # 将 shim 暴露为 optuna，以兼容后续类型注解与调用
    optuna = _SimpleOptunaModule()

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
        backtest_engine: BacktestEngine,
        evaluator: SSOTEvaluator,
        results_path: str = "hpo_results",
    ):
        """
        初始化超参数优化器

        Args:
            backtest_engine (BacktestEngine): 用于执行回测的引擎实例.
            evaluator (SSOTEvaluator): 用于评估策略表现的评估器实例.
            results_path (str): HPO 结果的保存根路径.
        """
        if not _OPTUNA_AVAILABLE:
            logger.warning("Optuna 未安装，HPO 功能将受限。将使用内置的简易随机搜索。")

        self.backtest_engine = backtest_engine
        self.evaluator = evaluator
        self.results_path = results_path
        self.study = None
        self.optimization_history = []
        self.best_params = None
        self.best_score = -np.inf

        # 移除旧的、分散的属性
        self.strategy_creator = None
        self.param_space = None
        self.backtest_config_path = None
        self.objective_metric = None
        self.study_name = None
        self.storage = None
        self.direction = "maximize"
        self.pruner = None
        self.sampler = None
        self.load_if_exists = True

        logger.info("超参数优化器初始化完成。")

    def _create_or_load_study(self):
        """根据配置创建或加载 Optuna/Simple Study."""
        if _OPTUNA_AVAILABLE:
            # `create_study` with `load_if_exists=True` handles both cases
            logger.info(f"创建或加载 HPO 研究: {self.study_name}, 方向: {self.direction}")
            study = optuna.create_study(
                study_name=self.study_name,
                storage=self.storage,
                direction=self.direction,
                pruner=self.pruner,
                sampler=self.sampler,
                load_if_exists=self.load_if_exists,
            )
            return study
        else:
            # Optuna 不可用，使用内置的 SimpleStudy
            logger.info("使用内置的 SimpleStudy 进行优化。")
            return _SimpleStudy(
                direction=self.direction,
                study_name=self.study_name,
                pruner=self.pruner,
                sampler=self.sampler,
            )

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

    def _sample_params(self, trial, param_space: Optional[Dict] = None, prefix: str = "") -> Dict[str, Any]:
        """
        从 trial 对象中递归采样超参数，并为嵌套参数生成唯一名称。

        Args:
            trial: Optuna Trial 或 _SimpleTrial 对象.
            param_space: (可选) 要采样的参数空间，默认为 self.param_space.
            prefix: (可选) 用于创建唯一参数名称的前缀.

        Returns:
            Dict[str, Any]: 采样的、保持原始嵌套结构的超参数字典.
        """
        if param_space is None:
            param_space = self.param_space

        params = {}
        for name, config in param_space.items():
            # 为 Optuna 创建唯一的参数名，例如 "ppo_config.learning_rate"
            unique_name = f"{prefix}{name}" if prefix else name

            # 检查这是否是一个参数定义，而不是一个嵌套的命名空间
            is_param_config = isinstance(config, dict) and any(k in config for k in ['type', 'values', 'low', 'high'])

            if is_param_config:
                # 处理单个参数
                param_type = config.get("type")
                if param_type == "categorical" or "values" in config:
                    choices = config.get("values") or config.get("choices")
                    if choices is None:
                        raise ValueError(f"Categorical parameter '{unique_name}' requires 'choices' or 'values' key.")
                    params[name] = trial.suggest_categorical(unique_name, choices)
                elif param_type == "int":
                    params[name] = trial.suggest_int(
                        unique_name,
                        config["low"],
                        config["high"],
                        step=config.get("step", 1)
                    )
                elif param_type == "float":
                    params[name] = trial.suggest_float(
                        unique_name,
                        config["low"],
                        config["high"],
                        step=config.get("step"),
                        log=config.get("log", False)
                    )
                else:
                    raise ValueError(f"参数 {unique_name} 的配置类型无效: {config}")
            elif isinstance(config, dict):
                # 递归调用处理嵌套字典，传递更新后的前缀
                params[name] = self._sample_params(trial, config, prefix=f"{unique_name}.")
            else:
                raise ValueError(f"参数 {unique_name} 的配置格式不正确: {config}")
        return params

    def objective(self, trial: optuna.Trial, param_overrides: Optional[Dict[str, Any]] = None) -> float:
        """
        目标函数，供 Optuna 调用

        :param trial: Optuna Trial 对象
        :param param_overrides: (可选) 外部传入的参数，用于覆盖默认采样，来自进化算法.
        :return: 评估分数
        """
        params = self._sample_params(trial)
        if param_overrides:
            # 深层合并，外部参数优先
            def deep_update(source, overrides):
                for key, value in overrides.items():
                    if isinstance(value, dict) and key in source and isinstance(source[key], dict):
                        source[key] = deep_update(source.get(key, {}), value)
                    else:
                        source[key] = value
                return source
            params = deep_update(params, param_overrides)

        trial.set_user_attr("params", params)

        # 【重构】调用标准化的回测引擎
        try:
            # 1. 加载基础回测配置
            with open(self.backtest_config_path) as f:
                backtest_config = json.load(f)

            # 2. 更新配置：策略参数、输出目录
            backtest_config["strategy"]["parameters"] = params
            trial_results_path = os.path.join(self.results_path, f"trial_{trial.number}")
            backtest_config["reporting"]["output_dir"] = trial_results_path

            # 3. 实例化 ConfigManager 并设置当前 trial 的配置
            config_manager = ConfigManager.get_instance()
            config_manager.reset_instance() # 重置以加载新配置
            config_manager.update_config('backtest', backtest_config.get('backtest'))
            config_manager.update_config('strategy', backtest_config.get('strategy'))
            config_manager.update_config('reporting', backtest_config.get('reporting'))

            # 4. 实例化并运行回测引擎
            engine = BacktestEngine(config_manager=config_manager)
            result = engine.run_backtest(strategy_or_config=backtest_config)

            # 5. 生成报告并获取输出路径
            report_dir = engine.generate_report()
            if not os.path.exists(os.path.join(report_dir, "standard_report.json")):
                logger.warning(f"Trial {trial.number}: standard_report.json not found in {report_dir}. This trial will be penalized.")
                return -np.inf if self.study.direction == "maximize" else np.inf

            # 6. 使用 SSOTEvaluator 计算 reward_score
            logger.info(f"Trial {trial.number}: Evaluating backtest results using SSOTEvaluator.")
            evaluator = SSOTEvaluator(
                evaluation_id=f"hpo_trial_{trial.number}",
                backtest_output_path=report_dir,
                # HPO 期间，我们可能不需要完整的报告和图表，以加快速度
                generate_report=False, 
                generate_plots=False
            )
            evaluation_summary = evaluator.evaluate()
            
            # 7. 使用 reward_score 作为优化目标
            score = evaluation_summary.get("reward_score", 0.0)
            logger.info(f"Trial {trial.number}: Got reward_score: {score:.4f}")

            # 记录优化历史
            self.optimization_history.append({
                "trial": trial.number, 
                "params": params, 
                "score": score,
                "evaluation_summary": evaluation_summary # (可选) 记录更丰富的评估信息
            })
            trial.set_user_attr("score", score)
            trial.set_user_attr("evaluation_summary", evaluation_summary)

            # 更新最佳分数
            if (self.study.direction == "maximize" and score > self.best_score) or                (self.study.direction == "minimize" and score < self.best_score):
                self.best_score = score
                self.best_params = params

            return score

        except Exception as e:
            logger.error(f"Trial {trial.number} failed: {e}", exc_info=True)
            return -np.inf if self.direction == "maximize" else np.inf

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
            
            # 增加保护，防止returns为空或包含nan/inf
            if returns.size == 0 or not np.all(np.isfinite(returns)):
                logger.warning(f"无效的returns数组: size={returns.size}, contains_nan/inf={not np.all(np.isfinite(returns))}")
                return -np.inf

            excess_returns = returns - risk_free_rate / 252  # 日度无风险收益率
            
            # 增加标准差为0的保护
            std_dev = excess_returns.std()
            if std_dev < 1e-8:
                logger.warning(f"标准差过小 ({std_dev})，可能导致夏普比率计算不稳定。返回 0。")
                return 0.0

            sharpe = np.sqrt(252) * excess_returns.mean() / std_dev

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

    def run_optimization(
        self,
        strategy_config_name: str,
        hpo_config_name: str,
        n_trials: int = 100,
        timeout: Optional[int] = None,
        n_jobs: int = 1,
        param_overrides: Optional[Dict[str, Any]] = None,  # 新增参数
    ) -> Tuple[Dict[str, Any], float]:
        """
        运行完整的超参数优化流程。

        Args:
            strategy_config_name (str): 策略基础配置文件的名称 (例如 'config.json')。
            hpo_config_name (str): HPO 任务的配置文件名称 (例如 'hpo_config.json')。
            n_trials (int): 优化的试验次数。
            timeout (Optional[int]): 优化的最大时长（秒）。
            n_jobs (int): 并行任务数。
            param_overrides (Optional[Dict[str, Any]]): (可选) 外部传入的参数，用于覆盖默认采样。

        Returns:
            Tuple[Dict[str, Any], float]: (最佳参数, 最佳分数)
        """
        # 1. 加载 HPO 配置
        config_dir = self.backtest_engine.config_manager.config_dir
        hpo_config_path = os.path.join(config_dir, 'hpo', hpo_config_name)
        with open(hpo_config_path) as f:
            hpo_config = json.load(f)

        hpo_settings = hpo_config.get("hpo_settings", {})
        self.param_space = hpo_config.get("param_space", {})

        # 2. 设置研究参数
        self.study_name = hpo_settings.get("study_name", f"hpo_study_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
        self.direction = hpo_settings.get("direction", "maximize")
        self.storage = hpo_settings.get("storage") # 可以为 None
        self.load_if_exists = hpo_settings.get("load_if_exists", True)

        # 3. 设置回测配置路径
        self.backtest_config_path = os.path.join(config_dir, strategy_config_name)

        # 4. 创建或加载研究
        self.study = self._create_or_load_study()
        logger.info(f"成功设置并加载研究: {self.study_name}")

        # 5. 运行优化
        logger.info(f"开始超参数优化，计划运行 {n_trials} 次尝试，并行任务数: {n_jobs}")

        try:
            # 运行优化
            self.study.optimize(
                func=self.objective,
                n_trials=n_trials,
                timeout=timeout,
                n_jobs=n_jobs
            )

            # 获取并更新最佳结果
            self.best_params = self.study.best_params
            self.best_score = self.study.best_value

            logger.info(f"优化完成。最佳分数: {self.best_score}")
            logger.info(f"最佳参数: {self.best_params}")

            # 保存结果
            self._save_results()

            return self.best_params, self.best_score

        except Exception as e:
            logger.error(f"优化过程中出错: {e}", exc_info=True)
            # 如果优化过程中出错，保存已找到的最佳结果（如果有）并返回
            self._save_results()
            return self.best_params or {}, self.best_score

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
        # 1. 保存最佳参数
        if self.best_params:
            with open(os.path.join(self.results_path, "best_params.json"), "w", encoding='utf-8') as f:
                json.dump(self.best_params, f, ensure_ascii=False, indent=4)

        # 2. 处理并保存优化历史
        # 为了保持主历史文件简洁，我们将完整的评估摘要保存到各自的 trial 目录中
        history_for_summary = []
        for entry in self.optimization_history:
            trial_num = entry.get("trial")
            # 弹出 evaluation_summary 以免重复存储
            eval_summary = entry.pop("evaluation_summary", None)
            
            if eval_summary and trial_num is not None:
                trial_dir = os.path.join(self.results_path, f"trial_{trial_num}")
                os.makedirs(trial_dir, exist_ok=True)
                summary_path = os.path.join(trial_dir, "evaluation_summary.json")
                with open(summary_path, "w", encoding='utf-8') as f:
                    json.dump(eval_summary, f, ensure_ascii=False, indent=4)
            
            # entry 中已不含 evaluation_summary
            history_for_summary.append(entry)

        with open(os.path.join(self.results_path, "optimization_history.json"), "w", encoding='utf-8') as f:
            json.dump(history_for_summary, f, ensure_ascii=False, indent=4)

        # 3. 获取 Git 提交哈希
        try:
            commit_hash = subprocess.check_output(['git', 'rev-parse', 'HEAD']).decode('ascii').strip()
        except Exception as e:
            logger.warning(f"Could not get git commit hash: {e}")
            commit_hash = "N/A"

        # 4. 保存研究的整体信息
        study_info = {
            "best_score": self.best_score,
            "best_params": self.best_params,
            "n_trials": len(self.study.trials),
            "study_name": self.study_name,
            "objective_metric": self.objective_metric, # 注意：现在实际是 reward_score
            "direction": self.study.direction,
            "completed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "git_commit_hash": commit_hash,
        }
        with open(os.path.join(self.results_path, "study_info.json"), "w", encoding='utf-8') as f:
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

    def generate_plots(self, plot_types: Optional[List[str]] = None):
        """
        如果 Optuna 可用，则生成并保存优化过程的图表。

        Args:
            plot_types: 要生成的图表类型列表。
                        可选值: ["history", "importance", "slice"].
                        如果为 None, 则生成所有类型的图表。
        """
        if not _OPTUNA_AVAILABLE:
            logger.warning("Optuna is not available, skipping plot generation.")
            return

        if not self.study:
            logger.error("No study available. Run optimization first.")
            return

        if plot_types is None:
            plot_types = ["history", "importance", "slice"]

        plot_mapping = {
            "history": optuna.visualization.plot_optimization_history,
            "importance": optuna.visualization.plot_param_importances,
            "slice": optuna.visualization.plot_slice,
        }

        for plot_type in plot_types:
            if plot_type in plot_mapping:
                try:
                    fig = plot_mapping[plot_type](self.study)
                    plot_path = os.path.join(self.results_path, f"{plot_type}_plot.html")
                    fig.write_html(plot_path)
                    logger.info(f"Successfully generated and saved {plot_type} plot to {plot_path}")
                except Exception as e:
                    logger.error(f"Failed to generate {plot_type} plot: {e}", exc_info=True)
            else:
                logger.warning(f"Unknown plot type: {plot_type}. Supported types are: {list(plot_mapping.keys())}")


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
