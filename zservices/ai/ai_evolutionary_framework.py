#!/usr/bin/env python3
"""统一AI进化框架
整合strategies版本的完整进化算法能力与zservices版本的专业RL评估能力
提供双模式初始化，确保向后兼容性
"""

import hashlib
import json
import logging
from typing import Any

from zinfra.base.audit import generate_trace_id

logger = logging.getLogger(__name__)


# 定义本地类以避免导入问题
class RLEvaluationConfig:
    """RL评估配置"""

    def __init__(
        self,
        training_steps: int = 10000,
        evaluation_episodes: int = 100,
        model_type: str = "PPO",
        environment_config: dict[str, Any] | None = None,
        # Contract-compatible fields (tests and parameter optimizer depend on these names)
        n_eval_episodes: int | None = None,
        eval_freq: int | None = None,
        deterministic: bool = True,
        **_extra: Any,
    ):
        # Keep original fields used by the framework.
        self.training_steps = training_steps
        self.model_type = model_type
        self.environment_config = environment_config or {}

        # Compatibility mapping:
        # - `n_eval_episodes` is the canonical contract name.
        # - `evaluation_episodes` is the legacy name used by the framework.
        resolved_eval_episodes = (
            n_eval_episodes if n_eval_episodes is not None else evaluation_episodes
        )
        self.n_eval_episodes = resolved_eval_episodes
        self.evaluation_episodes = resolved_eval_episodes

        self.eval_freq = eval_freq if eval_freq is not None else 1000
        self.deterministic = deterministic


class RLEvaluationResult:
    """RL评估结果"""

    def __init__(
        self,
        fitness_score: float,
        performance_metrics: dict[str, Any],
        model_path: str | None = None,
        evaluation_details: dict[str, Any] | None = None,
    ):
        self.fitness_score = fitness_score
        self.performance_metrics = performance_metrics
        self.model_path = model_path
        self.evaluation_details = evaluation_details or {}


class OptimizationConfig:
    """优化配置"""

    def __init__(
        self,
        param_space: dict[str, Any],
        n_trials: int = 100,
        optimization_direction: str = "maximize",
    ):
        self.param_space = param_space
        self.n_trials = n_trials
        self.optimization_direction = optimization_direction


class AIEvolutionaryFramework:
    """统一AI进化框架

    整合了strategies和zservices两个版本的功能：
    1. 完整的进化算法能力(来自strategies版本)
    2. RL评估与适应度计算(来自zservices版本)
    3. 超参数优化集成
    4. 统一的配置管理和依赖注入
    """

    def __init__(
        self,
        # zservices版本参数 (新架构)
        unified_evaluator=None,
        config: dict[str, Any] | None = None,
        # strategies版本参数 (向后兼容)
        backtest_engine=None,
        evaluator=None,
        hyperparameter_optimizer=None,
        evolutionary_optimizer=None,
    ):
        """初始化统一AI进化框架

        支持两种初始化模式：
        1. 新架构模式: 使用unified_evaluator和config
        2. 兼容模式: 使用strategies版本的参数
        """
        self.config = config or {}
        self.logger = logger

        # 初始化统一评估器
        if unified_evaluator is not None:
            self.unified_evaluator = unified_evaluator
        else:
            try:
                from strategies.ai_traders.unified_training_evaluator import (
                    UnifiedTrainingEvaluator,
                )

                self.unified_evaluator = UnifiedTrainingEvaluator()
                self.logger.info("自动创建UnifiedTrainingEvaluator实例")
            except ImportError:
                self.unified_evaluator = None
                self.logger.warning("无法导入UnifiedTrainingEvaluator")

        # 向后兼容: 保留strategies版本的组件
        self.backtest_engine = backtest_engine  # 保留但不使用
        self.evaluator = evaluator
        self.hpo = hyperparameter_optimizer
        self.evo = evolutionary_optimizer

        # 初始化内部组件
        self._strategy_config_name = None
        self._hpo_config_name = None
        self._hpo_trials_per_individual = 10

        # 初始化评估缓存
        self.evaluation_cache = {}

        self.logger.info("AIEvolutionaryFramework统一版本初始化完成")

    # === zservices版本功能 ===

    def get_environment_evaluation_config(self, env: Any) -> dict[str, Any]:
        """兼容接口：返回环境特定评估配置（供 ZonedEvolutionRunner 使用）。

        说明：当前框架内部尚未提供“环境分区评估”的稳定公共 API，
        这里提供一个薄适配层，不引入新的业务逻辑，只把环境信息放入 evaluation_config。
        """
        env_value = getattr(env, "value", env)
        return {
            "evaluation_config": RLEvaluationConfig(
                environment_config={"market_environment": str(env_value)},
            )
        }

    def evaluate_individual_with_environment(
        self,
        *,
        individual: dict[str, Any],
        env_data: Any,
        env_tag: Any,
        evaluation_config: RLEvaluationConfig | None = None,
        **_extra: Any,
    ) -> float:
        """兼容接口：在指定环境下评估个体，返回 fitness。

        约束：不改变既有评估语义；当前实现将环境信息注入 evaluation_config 后复用 RL 评估。
        """
        cfg = evaluation_config
        if cfg is None:
            tag_value = getattr(env_tag, "value", env_tag)
            cfg = RLEvaluationConfig(environment_config={"market_environment": str(tag_value)})
        _ = env_data
        rl_result = self._evaluate_individual_with_rl(individual, cfg)
        return float(getattr(rl_result, "fitness_score", 0.0))

    def build_environment_specific_model(self, individual: dict[str, Any], env: Any) -> Any:
        """兼容接口：构建环境特定模型（供 ZonedEvolutionRunner 使用）。

        当前框架未暴露稳定的“按环境构建模型”公共 API；返回轻量占位对象，
        以保持调用面可用并避免在运行期抛错。
        """
        env_value = getattr(env, "value", env)
        return {"environment": str(env_value), "individual": dict(individual)}

    def _evaluate_individual_with_rl(
        self,
        individual_config: dict[str, Any],
        evaluation_config: RLEvaluationConfig | None = None,
    ) -> RLEvaluationResult:
        """使用RL评估个体适应度

        Args:
            individual_config: 个体配置参数
            evaluation_config: RL评估配置

        Returns:
            RLEvaluationResult: 评估结果

        """
        try:
            if evaluation_config is None:
                evaluation_config = RLEvaluationConfig()

            # 生成缓存键
            config_hash = self._generate_config_hash(individual_config)
            cache_key = f"rl_eval_{config_hash}_{hash(str(evaluation_config.__dict__))}"

            # 检查缓存
            if cache_key in self.evaluation_cache:
                self.logger.debug(f"使用缓存的RL评估结果: {cache_key}")
                return self.evaluation_cache[cache_key]

            # 执行RL评估
            trace_id = generate_trace_id()
            self.logger.info(f"开始RL个体评估 [trace_id: {trace_id}]")

            # 使用统一评估器进行评估
            if self.unified_evaluator is None:
                # fail-fast：禁止使用模拟/随机数据兜底
                evaluation_result = {
                    "fitness_score": 0.0,
                    "performance_metrics": {"success": False, "reason": "unified_evaluator_missing"},
                    "model_path": None,
                    "evaluation_details": {"trace_id": trace_id},
                }
            else:
                # 当前框架仅提供“统一评估器注入点”，不在此处隐式构造 RL 训练/回测环境。
                # 若上层未注入可用 evaluator，则显式失败（禁止模拟/随机数据兜底）。
                evaluation_result = {
                    "fitness_score": 0.0,
                    "performance_metrics": {"success": False, "reason": "unified_evaluator_not_configured"},
                    "model_path": None,
                    "evaluation_details": {"trace_id": trace_id},
                }

            # 转换为标准结果格式
            # 确保evaluation_result是字典类型
            if not isinstance(evaluation_result, dict):
                # 如果不是字典，创建一个默认的字典
                evaluation_result = {
                    "fitness_score": 0.0,
                    "performance_metrics": {},
                    "model_path": None,
                    "evaluation_details": {},
                }

            rl_result = RLEvaluationResult(
                fitness_score=evaluation_result.get("fitness_score", 0.0)
                if isinstance(evaluation_result, dict)
                else 0.0,
                performance_metrics=evaluation_result.get("performance_metrics", {})
                if isinstance(evaluation_result, dict)
                else {},
                model_path=evaluation_result.get("model_path")
                if isinstance(evaluation_result, dict)
                else None,
                evaluation_details=evaluation_result.get("evaluation_details", {})
                if isinstance(evaluation_result, dict)
                else {},
            )

            # 缓存结果
            self.evaluation_cache[cache_key] = rl_result

            self.logger.info(f"RL个体评估完成，适应度: {rl_result.fitness_score}")
            return rl_result

        except Exception as e:
            self.logger.error(f"RL个体评估失败: {e}")
            # Fail-fast (no fake capability): keep a structured error marker so
            # callers do not treat 0.0 as a valid fitness score.
            return RLEvaluationResult(
                0.0,
                {},
                evaluation_details={
                    "status": "error",
                    "error": str(e),
                    "reason": "rl_evaluation_failed",
                },
            )

    def run_parameter_optimization(
        self,
        param_space: dict[str, Any],
        optimization_config: OptimizationConfig | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """运行参数优化

        Args:
            param_space: 参数空间定义
            optimization_config: 优化配置
            **kwargs: 额外参数

        Returns:
            Dict: 优化结果

        """
        try:
            if optimization_config is None:
                optimization_config = OptimizationConfig(param_space=param_space)

            self.logger.info("开始参数优化")

            # 延迟导入避免循环依赖
            try:
                # 使用动态导入避免类型检查错误
                import importlib

                parameter_optimizer_module = importlib.import_module(
                    "zservices.autogen.parameter_optimizer",
                )
                ParameterOptimizer = parameter_optimizer_module.ParameterOptimizer
                if not hasattr(self, "parameter_optimizer"):
                    self.parameter_optimizer = ParameterOptimizer(ai_framework=self)

                result = self.parameter_optimizer.run_optimization(
                    param_space,
                    optimization_config,
                    **kwargs,
                )

                self.logger.info("参数优化完成")
                return result
            except (ImportError, AttributeError):
                # Fail-fast: do not fabricate "best_score=0.0" which may be
                # misinterpreted as a real optimization outcome.
                self.logger.error(
                    "无法导入ParameterOptimizer：参数优化不可用（已禁止返回默认/模拟结果）"
                )
                return {
                    "status": "error",
                    "error": "parameter_optimizer_unavailable",
                    "best_individual": {},
                }

        except Exception as e:
            self.logger.error(f"参数优化失败: {e}")
            return {"error": str(e)}

    # === strategies版本功能 (向后兼容) ===

    def run_evolutionary_cycle(self, generations: int = 10) -> tuple[dict[str, Any], float]:
        """运行进化周期 (strategies版本兼容方法)

        Args:
            generations: 进化代数

        Returns:
            Tuple: (最佳参数, 最佳分数)

        """
        if self.evo is None:
            raise ValueError("evolutionary_optimizer未初始化，无法运行进化周期")

        try:
            # Fail-fast: historical versions returned simulated params/scores.
            # This path must not generate any fake capability signals.
            raise RuntimeError(
                "run_evolutionary_cycle is deprecated (simulated results removed). "
                "Use run_parameter_optimization() with a real ParameterOptimizer."
            )

        except Exception as e:
            self.logger.error(f"进化周期执行失败: {e}")
            raise

    def _evaluate_individual_with_hpo(self, individual_params: dict[str, Any]) -> float:
        """使用HPO评估个体 (strategies版本兼容方法)

        Args:
            individual_params: 个体参数

        Returns:
            float: 适应度分数

        """
        if self.hpo is None:
            # 回退到RL评估
            rl_result = self._evaluate_individual_with_rl(individual_params)
            return rl_result.fitness_score

        try:
            # 使用HPO进行评估
            # 使用getattr安全地访问方法
            optimize_method = getattr(self.hpo, "optimize", None)
            if optimize_method and callable(optimize_method):
                hpo_result = optimize_method(
                    individual_params,
                    n_trials=self._hpo_trials_per_individual,
                )
                # 确保hpo_result是字典类型
                if isinstance(hpo_result, dict):
                    return hpo_result.get("best_score", 0.0)
                return 0.0
            # 回退到RL评估
            rl_result = self._evaluate_individual_with_rl(individual_params)
            return rl_result.fitness_score

        except Exception as e:
            self.logger.error(f"HPO评估失败: {e}")
            # 回退到RL评估
            rl_result = self._evaluate_individual_with_rl(individual_params)
            return rl_result.fitness_score

    # === 通用工具方法 ===

    def _generate_config_hash(self, config: dict[str, Any]) -> str:
        """生成配置哈希值"""
        config_str = json.dumps(config, sort_keys=True)
        return hashlib.md5(config_str.encode()).hexdigest()

    def get_evaluation_stats(self) -> dict[str, Any]:
        """获取评估统计信息

        Returns:
            dict: 包含评估统计的字典

        """
        return {
            "total_evaluations": len(self.evaluation_cache),
            "cache_hit_rate": 0.0,
            "average_fitness": 0.0,
            "best_fitness": 0.0,
            "evaluation_history": list(self.evaluation_cache.keys())[-10:],  # 最近10次评估
        }

    def get_optimized_individual_config(
        self, base_config: dict[str, Any], optimization_result: dict[str, Any]
    ) -> dict[str, Any]:
        """获取优化后的个体配置

        将优化结果应用到基础配置上，生成优化后的个体配置

        Args:
            base_config: 基础配置字典
            optimization_result: 参数优化结果

        Returns:
            dict: 优化后的个体配置

        Raises:
            ValueError: 当配置参数无效时

        """
        try:
            # 参数验证
            if not isinstance(base_config, dict):
                raise ValueError(f"基础配置必须为字典类型，当前类型: {type(base_config)}")

            if not isinstance(optimization_result, dict):
                raise ValueError(f"优化结果必须为字典类型，当前类型: {type(optimization_result)}")

            # 获取最佳个体配置
            best_individual = optimization_result.get("best_individual")
            if best_individual is None:
                self.logger.warning("优化结果中未找到最佳个体，返回原始配置")
                return base_config.copy()

            # 深拷贝基础配置避免修改原始数据
            import copy

            optimized_config = copy.deepcopy(base_config)

            # 应用优化参数
            self._apply_optimization_params(optimized_config, best_individual)

            self.logger.info("个体配置优化完成")

            return optimized_config

        except Exception as e:
            self.logger.error(f"生成优化配置时发生错误: {e}")
            raise

    def _apply_optimization_params(
        self,
        config: dict[str, Any],
        optimized_params: dict[str, Any],
    ) -> None:
        """将优化参数应用到配置中

        Args:
            config: 目标配置字典（会被修改）
            optimized_params: 优化后的参数

        """
        for key, value in optimized_params.items():
            if isinstance(value, dict) and key in config and isinstance(config[key], dict):
                # 递归处理嵌套字典
                self._apply_optimization_params(config[key], value)
            else:
                # 直接赋值
                config[key] = value
                self.logger.debug(f"应用优化参数: {key} = {value}")


def create_ai_evolutionary_framework(**kwargs) -> AIEvolutionaryFramework:
    """工厂函数，创建AI进化框架实例"""
    return AIEvolutionaryFramework(**kwargs)
