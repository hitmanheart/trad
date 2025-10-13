"""统一训练评估器
提供统一的模型评估接口，支持多种评估器类型（SSOT、回测、AutoGen等）
"""

import logging
import warnings
from datetime import datetime
from typing import TYPE_CHECKING, Any

from contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluationRequest,
    EvaluationResult,
    EvaluatorType,
)
from contracts.unified_evaluator_schema import (
    PerformanceMetrics,
)
from zcore.evaluation.model_comparator import ModelComparator
from zcore.evaluation.rl_environment_factory import RLEnvironmentFactory
from zcore.evaluation.rl_model_manager import RLModelManager

# 导入新建的专业评估器模块
from .evaluators import evaluate_rl_enhanced, evaluate_supervised_enhanced

# 类型检查时导入
if TYPE_CHECKING:
    from contracts.training_contracts import EvaluationMetrics, TrainingConfig

logger = logging.getLogger(__name__)


class UnifiedTrainingEvaluator:
    """统一训练评估器
    支持多种评估器类型的统一接口，提供标准化的评估流程
    融合111目录的增强评估能力，支持RL和监督学习专业评估
    """

    def __init__(
        self,
        config: dict[str, Any] = None,
        reward_config: dict[str, Any] = None,
        **kwargs,
    ):
        """初始化统一评估器
        Args:
            config: 评估器配置
            reward_config: 奖励配置（兼容性参数）
        """
        self.config = config or {}
        self.reward_config = reward_config or {}
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        self.evaluation_cache = {}

        # 合并所有配置
        if reward_config:
            self.config.update({"reward_config": reward_config})

        # 处理其他kwargs参数
        for key, value in kwargs.items():
            self.config[key] = value

        # 初始化评估器组件
        self._initialize_evaluators()

        # 初始化RL相关组件
        self._rl_env_factory = RLEnvironmentFactory()
        self._rl_model_manager = RLModelManager()

        # 初始化模型比较器
        self.model_comparator = ModelComparator()

        self.logger.info("UnifiedTrainingEvaluator初始化完成")

    def _initialize_evaluators(self):
        """初始化专业评估器组件"""
        try:
            # 新的函数式接口，无需实例化
            self.logger.info("专业评估器组件初始化完成（函数式接口）")
        except Exception as e:
            self.logger.error(f"评估器组件初始化失败: {e}")

    def evaluate(
        self,
        request: EvaluationRequest | dict[str, Any],
        model_or_engine: Any = None,
        test_data: Any = None,
        **kwargs,
    ) -> EvaluationResult:
        """统一评估接口
        
        Args:
            request: 评估请求或配置字典
            model_or_engine: 模型或训练引擎
            test_data: 测试数据
            **kwargs: 其他参数
            
        Returns:
            EvaluationResult: 评估结果

        """
        start_time = datetime.now()

        try:
            # 标准化请求格式
            if isinstance(request, dict):
                config = self._dict_to_config(request)
            elif isinstance(request, EvaluationRequest):
                config = request.config
            else:
                config = request

            self.logger.info(f"开始评估，类型: {config.evaluator_type.value}")

            # 根据评估器类型路由到相应的评估方法
            if config.evaluator_type == EvaluatorType.RL_UNIFIED:
                result = self._evaluate_rl_model(model_or_engine, test_data, config)
            elif config.evaluator_type in [
                EvaluatorType.SSOT,
                EvaluatorType.BACKTEST,
                EvaluatorType.SUPERVISED_UNIFIED,
            ]:
                result = self._evaluate_supervised_model(model_or_engine, test_data, config)
            else:
                result = self._evaluate_legacy_format(model_or_engine, test_data, config)

            # 计算评估时长
            end_time = datetime.now()
            duration = (end_time - start_time).total_seconds()

            # 更新结果的时间信息
            result.evaluation_start_time = start_time
            result.evaluation_end_time = end_time
            result.evaluation_duration_seconds = duration

            self.logger.info(f"评估完成，耗时: {duration:.2f}秒")
            return result

        except Exception as e:
            self.logger.error(f"评估过程出错: {e}")
            # 返回失败结果
            return EvaluationResult(
                evaluator_type=(
                    config.evaluator_type
                    if "config" in locals()
                    else EvaluatorType.SSOT
                ),
                evaluation_mode=(
                    config.evaluation_mode
                    if "config" in locals()
                    else EvaluationMode.TRAINING
                ),
                success=False,
                error_message=str(e),
                performance_metrics=PerformanceMetrics(),
                portfolio_history=[],
                trade_history=[],
                evaluation_start_time=start_time,
                evaluation_end_time=datetime.now(),
                evaluation_duration_seconds=(datetime.now() - start_time).total_seconds(),
            )

    def _dict_to_config(self, config_dict: dict[str, Any]) -> EvaluationConfig:
        """将字典转换为EvaluationConfig对象"""
        return EvaluationConfig(
            evaluator_type=EvaluatorType(config_dict.get("evaluator_type", "ssot")),
            evaluation_mode=EvaluationMode(config_dict.get("evaluation_mode", "training")),
            symbol=config_dict.get("symbol", "000001.SZ"),
            start_date=config_dict.get("start_date", "2023-01-01"),
            end_date=config_dict.get("end_date", "2023-12-31"),
            initial_capital=config_dict.get("initial_capital", 100000.0),
        )

    def _evaluate_legacy_format(
        self,
        model_or_engine: Any,
        test_data: Any,
        config: EvaluationConfig,
    ) -> EvaluationResult:
        """评估传统格式模型"""
        # 检测模型类型并路由到相应的评估方法
        if hasattr(model_or_engine, "predict") or hasattr(model_or_engine, "get_action"):
            return self._evaluate_rl_model(model_or_engine, test_data, config)
        return self._evaluate_supervised_model(model_or_engine, test_data, config)

    def _evaluate_rl_model(
        self,
        model_or_engine: Any,
        test_env: Any,
        config: EvaluationConfig,
    ) -> EvaluationResult:
        """评估强化学习模型"""
        try:
            # 使用新的函数式接口
            enhanced_config = self.config.get("enhanced_config", {})
            return evaluate_rl_enhanced(model_or_engine, test_env, config, enhanced_config)
        except Exception as e:
            self.logger.error(f"RL模型评估失败: {e}")
            return self._create_basic_result(config, EvaluatorType.RL_UNIFIED, error=str(e))

    def _evaluate_supervised_model(
        self,
        model_or_engine: Any,
        test_data: Any,
        config: EvaluationConfig,
    ) -> EvaluationResult:
        """评估监督学习模型"""
        try:
            # 使用新的函数式接口
            enhanced_config = self.config.get("enhanced_config", {})
            return evaluate_supervised_enhanced(model_or_engine, test_data, config, enhanced_config)
        except Exception as e:
            self.logger.error(f"监督学习模型评估失败: {e}")
            return self._create_basic_result(config, config.evaluator_type, error=str(e))

    def _create_basic_result(
        self,
        config: EvaluationConfig,
        evaluator_type: EvaluatorType,
        error: str = None,
    ) -> EvaluationResult:
        """创建基础评估结果"""
        return EvaluationResult(
            evaluator_type=evaluator_type,
            evaluation_mode=config.evaluation_mode,
            success=error is None,
            error_message=error,
            performance_metrics=PerformanceMetrics(),
            portfolio_history=[],
            trade_history=[],
            evaluation_start_time=datetime.now(),
            evaluation_end_time=datetime.now(),
            evaluation_duration_seconds=0.0,
            metadata={"config": config.__dict__},
        )

    def get_supported_evaluators(self) -> list[str]:
        """获取支持的评估器类型列表"""
        return [evaluator_type.value for evaluator_type in EvaluatorType]

    def health_check(self) -> dict[str, Any]:
        """健康检查"""
        status = {
            "status": "healthy",
            "timestamp": datetime.now().isoformat(),
            "components": {
                "rl_enhanced": True,  # 函数式接口始终可用
                "supervised_enhanced": True,  # 函数式接口始终可用
                "rl_env_factory": self._rl_env_factory is not None,
                "rl_model_manager": self._rl_model_manager is not None,
            },
            "config": self.config,
            "cache_size": len(self.evaluation_cache),
        }
        return status

    def get_evaluation_history(self) -> list[dict[str, Any]]:
        """获取评估历史"""
        return list(self.evaluation_cache.values())

    def clear_cache(self):
        """清空评估缓存"""
        self.evaluation_cache.clear()
        self.logger.info("评估缓存已清空")

    def get_cached_results(self, cache_key: str = None) -> dict[str, Any] | list[dict[str, Any]]:
        """获取缓存的评估结果"""
        if cache_key:
            return self.evaluation_cache.get(cache_key, {})
        return list(self.evaluation_cache.values())

    # === 新增的增强评估方法 ===

    def evaluate_rl_model_enhanced(
        self,
        model: Any,
        env: Any,
        config: "TrainingConfig",
    ) -> dict[str, Any]:
        """增强版强化学习模型评估 - 替换占位符实现，使用统一配置
        
        Args:
            model: RL模型实例
            env: 训练/测试环境
            config: 统一训练配置（TrainingConfig）
            
        Returns:
            dict[str, Any]: 增强评估结果

        """
        self.logger.info(f"开始增强RL模型评估，算法: {config.algorithm.value}")

        try:
            # 转换TrainingConfig到EvaluationConfig
            eval_config = self._convert_training_to_evaluation_config(
                config, EvaluatorType.RL_UNIFIED)

            # 构建增强配置
            enhanced_config = self._build_rl_enhanced_config(config)

            # 调用增强评估函数
            result = evaluate_rl_enhanced(model, env, eval_config, enhanced_config)

            # 转换为字典格式并添加TrainingConfig特有信息
            enhanced_result = {
                "success": result.success,
                "evaluator_type": result.evaluator_type.value,
                "evaluation_mode": result.evaluation_mode.value,
                "performance_metrics": (
                    result.performance_metrics.__dict__
                    if result.performance_metrics else {}
                ),
                "portfolio_history": result.portfolio_history,
                "trade_history": result.trade_history,
                "evaluation_duration": result.evaluation_duration_seconds,
                "metadata": {
                    **result.metadata,
                    "training_algorithm": config.algorithm.value,
                    "training_mode": config.training_mode.value,
                    "epochs": config.epochs,
                    "learning_rate": config.learning_rate,
                    "rl_params": config.rl_params,
                    "trace_id": config.trace_id,
                },
                "error_message": result.error_message,
            }

            # 缓存结果
            cache_key = f"rl_enhanced_{config.trace_id}_{hash(str(config.__dict__))}"
            self.evaluation_cache[cache_key] = enhanced_result

            self.logger.info(f"RL增强评估完成，成功: {result.success}")
            return enhanced_result

        except Exception as e:
            self.logger.error(f"RL增强评估失败: {e}")
            return {
                "success": False,
                "error_message": str(e),
                "evaluator_type": EvaluatorType.RL_UNIFIED.value,
                "metadata": {
                    "training_algorithm": config.algorithm.value,
                    "trace_id": config.trace_id,
                },
            }

    def evaluate_sl_model_enhanced(
        self,
        model: Any,
        test_data: dict[str, Any],
        config: "TrainingConfig",
    ) -> dict[str, Any]:
        """增强版监督学习模型评估 - 替换占位符实现，使用统一配置
        
        Args:
            model: 监督学习模型实例
            test_data: 测试数据字典
            config: 统一训练配置（TrainingConfig）
            
        Returns:
            dict[str, Any]: 增强评估结果

        """
        self.logger.info(f"开始增强监督学习模型评估，算法: {config.algorithm.value}")

        try:
            # 转换TrainingConfig到EvaluationConfig
            eval_config = self._convert_training_to_evaluation_config(
                config, EvaluatorType.SUPERVISED_UNIFIED)

            # 构建增强配置
            enhanced_config = self._build_sl_enhanced_config(config)

            # 调用增强评估函数
            result = evaluate_supervised_enhanced(model, test_data, eval_config, enhanced_config)

            # 转换为字典格式并添加TrainingConfig特有信息
            enhanced_result = {
                "success": result.success,
                "evaluator_type": result.evaluator_type.value,
                "evaluation_mode": result.evaluation_mode.value,
                "performance_metrics": (
                    result.performance_metrics.__dict__
                    if result.performance_metrics else {}
                ),
                "portfolio_history": result.portfolio_history,
                "trade_history": result.trade_history,
                "evaluation_duration": result.evaluation_duration_seconds,
                "metadata": {
                    **result.metadata,
                    "training_algorithm": config.algorithm.value,
                    "training_mode": config.training_mode.value,
                    "epochs": config.epochs,
                    "learning_rate": config.learning_rate,
                    "sl_params": config.sl_params,
                    "validation_split": config.validation_split,
                    "trace_id": config.trace_id,
                },
                "error_message": result.error_message,
            }

            # 缓存结果
            cache_key = f"sl_enhanced_{config.trace_id}_{hash(str(config.__dict__))}"
            self.evaluation_cache[cache_key] = enhanced_result

            self.logger.info(f"监督学习增强评估完成，成功: {result.success}")
            return enhanced_result

        except Exception as e:
            self.logger.error(f"监督学习增强评估失败: {e}")
            return {
                "success": False,
                "error_message": str(e),
                "evaluator_type": EvaluatorType.SUPERVISED_UNIFIED.value,
                "metadata": {
                    "training_algorithm": config.algorithm.value,
                    "trace_id": config.trace_id,
                },
            }

    def multi_metric_evaluation(
        self,
        model: Any,
        data: dict[str, Any],
        config: "TrainingConfig",
    ) -> "EvaluationMetrics":
        """多维度评估指标计算，支持参数化配置
        
        Args:
            model: 模型实例（RL或监督学习）
            data: 评估数据（环境或测试数据）
            config: 统一训练配置（TrainingConfig）
            
        Returns:
            EvaluationMetrics: 标准化评估指标

        """
        from contracts.training_contracts import EvaluationMetrics, TrainingMode

        self.logger.info(f"开始多维度评估，训练模式: {config.training_mode.value}")

        try:
            # 根据训练模式选择评估策略
            if config.training_mode == TrainingMode.REINFORCEMENT_LEARNING:
                # RL模式：data应包含环境
                env = data.get("env") or data
                rl_result = self.evaluate_rl_model_enhanced(model, env, config)

                # 从RL结果构建EvaluationMetrics
                metrics = EvaluationMetrics(
                    mean_reward=rl_result.get("performance_metrics", {}).get("total_return", 0.0),
                    std_reward=rl_result.get("performance_metrics", {}).get("volatility", 0.0),
                    episode_length=rl_result.get("performance_metrics", {}).get(
                        "avg_episode_length", 0.0),
                    training_time=rl_result.get("evaluation_duration", 0.0),
                    sample_count=config.evaluation_episodes,
                    validation_score=rl_result.get("performance_metrics", {}).get(
                        "sharpe_ratio", 0.0),
                )

            elif config.training_mode == TrainingMode.SUPERVISED_LEARNING:
                # 监督学习模式：data应包含测试数据
                test_data = data.get("test_data") or data
                sl_result = self.evaluate_sl_model_enhanced(model, test_data, config)

                # 从监督学习结果构建EvaluationMetrics
                perf_metrics = sl_result.get("performance_metrics", {})
                metrics = EvaluationMetrics(
                    accuracy=perf_metrics.get("accuracy", None),
                    loss=perf_metrics.get("loss", None),
                    precision=perf_metrics.get("precision", None),
                    recall=perf_metrics.get("recall", None),
                    f1_score=perf_metrics.get("f1_score", None),
                    training_time=sl_result.get("evaluation_duration", 0.0),
                    sample_count=len(test_data.get("y", [])) if isinstance(test_data, dict) else 0,
                    validation_score=perf_metrics.get("r2_score", None),
                )

            elif config.training_mode == TrainingMode.HYBRID_LEARNING:
                # 混合模式：同时进行RL和监督学习评估
                rl_data = data.get("rl_data") or data.get("env")
                sl_data = data.get("sl_data") or data.get("test_data")

                rl_result = self.evaluate_rl_model_enhanced(
                    model, rl_data, config) if rl_data else None
                sl_result = self.evaluate_sl_model_enhanced(
                    model, sl_data, config) if sl_data else None

                # 合并两种评估结果
                metrics = EvaluationMetrics(
                    # RL指标
                    mean_reward=rl_result.get("performance_metrics", {}).get(
                        "total_return", 0.0) if rl_result else None,
                    std_reward=rl_result.get("performance_metrics", {}).get(
                        "volatility", 0.0) if rl_result else None,
                    episode_length=rl_result.get("performance_metrics", {}).get(
                        "avg_episode_length", 0.0) if rl_result else None,

                    # 监督学习指标
                    accuracy=sl_result.get("performance_metrics", {}).get(
                        "accuracy", None) if sl_result else None,
                    loss=sl_result.get("performance_metrics", {}).get(
                        "loss", None) if sl_result else None,
                    precision=sl_result.get("performance_metrics", {}).get(
                        "precision", None) if sl_result else None,
                    recall=sl_result.get("performance_metrics", {}).get(
                        "recall", None) if sl_result else None,
                    f1_score=sl_result.get("performance_metrics", {}).get(
                        "f1_score", None) if sl_result else None,

                    # 通用指标
                    training_time=max(
                        rl_result.get("evaluation_duration", 0.0) if rl_result else 0.0,
                        sl_result.get("evaluation_duration", 0.0) if sl_result else 0.0,
                    ),
                    sample_count=config.evaluation_episodes,
                    validation_score=(
                        (rl_result.get("performance_metrics", {}).get(
                            "sharpe_ratio", 0.0) if rl_result else 0.0) +
                        (sl_result.get("performance_metrics", {}).get(
                            "r2_score", 0.0) if sl_result else 0.0)
                    ) / 2,
                )

            else:
                # 其他模式的默认处理
                self.logger.warning(f"未知训练模式: {config.training_mode.value}，使用默认评估")
                metrics = EvaluationMetrics(
                    training_time=0.0,
                    sample_count=0,
                )

            self.logger.info(f"多维度评估完成，样本数: {metrics.sample_count}")
            return metrics

        except Exception as e:
            self.logger.error(f"多维度评估失败: {e}")
            # 返回空的评估指标
            return EvaluationMetrics(
                training_time=0.0,
                sample_count=0,
            )

    def convert_legacy_evaluation_params(self, legacy_params: dict[str, Any]) -> dict[str, Any]:
        """转换遗留评估参数到统一格式
        
        Args:
            legacy_params: 遗留参数字典
            
        Returns:
            dict[str, Any]: 转换后的统一格式参数

        """
        self.logger.info("开始转换遗留评估参数")

        try:
            # 创建参数迁移映射
            unified_params = {}
            migration_info = {
                "converted_fields": [],
                "skipped_fields": [],
                "warnings": [],
            }

            # 基本参数映射
            param_mapping = {
                # 训练参数
                "epochs": "epochs",
                "batch_size": "batch_size",
                "learning_rate": "learning_rate",
                "lr": "learning_rate",  # 别名

                # 评估参数
                "eval_episodes": "evaluation_episodes",
                "n_episodes": "evaluation_episodes",
                "episodes": "evaluation_episodes",
                "validation_split": "validation_split",
                "val_split": "validation_split",  # 别名

                # 模型参数
                "model_config": "model_params",
                "model_params": "model_params",

                # 环境参数
                "env_config": "env_params",
                "environment_config": "env_params",
                "env_params": "env_params",

                # 系统参数
                "device": "device",
                "seed": "seed",
                "random_seed": "seed",  # 别名
                "save_path": "save_path",
                "model_save_path": "save_path",  # 别名
            }

            # 执行基本参数转换
            for legacy_key, unified_key in param_mapping.items():
                if legacy_key in legacy_params:
                    unified_params[unified_key] = legacy_params[legacy_key]
                    migration_info["converted_fields"].append(f"{legacy_key} -> {unified_key}")

            # 算法类型转换
            if "algorithm" in legacy_params:
                algo_value = legacy_params["algorithm"]
                if isinstance(algo_value, str):
                    algo_mapping = {
                        "ppo": "ppo",
                        "sac": "sac",
                        "dqn": "dqn",
                        "supervised": "supervised",
                        "hybrid": "hybrid",
                    }
                    unified_params["algorithm"] = algo_mapping.get(algo_value.lower(), algo_value)
                    migration_info["converted_fields"].append(f"algorithm: {algo_value}")
                else:
                    unified_params["algorithm"] = algo_value

            # 训练模式转换
            if "training_mode" in legacy_params:
                mode_value = legacy_params["training_mode"]
                if isinstance(mode_value, str):
                    mode_mapping = {
                        "rl": "reinforcement_learning",
                        "reinforcement_learning": "reinforcement_learning",
                        "sl": "supervised_learning",
                        "supervised_learning": "supervised_learning",
                        "supervised": "supervised_learning",
                        "hybrid": "hybrid_learning",
                        "hybrid_learning": "hybrid_learning",
                        "transfer": "transfer_learning",
                        "transfer_learning": "transfer_learning",
                    }
                    unified_params["training_mode"] = mode_mapping.get(
                        mode_value.lower(), mode_value,
                    )
                    migration_info["converted_fields"].append(f"training_mode: {mode_value}")
                else:
                    unified_params["training_mode"] = mode_value

            # RL专用参数转换
            rl_param_keys = [
                "n_steps", "gamma", "gae_lambda", "clip_range", "ent_coef",
                "vf_coef", "max_grad_norm", "buffer_size", "learning_starts",
                "tau", "train_freq", "gradient_steps",
            ]
            rl_params = {}
            for key in rl_param_keys:
                if key in legacy_params:
                    rl_params[key] = legacy_params[key]
                    migration_info["converted_fields"].append(f"rl_params.{key}")

            if rl_params:
                unified_params["rl_params"] = rl_params

            # 监督学习专用参数转换
            sl_param_keys = [
                "optimizer", "loss_function", "early_stopping", "patience",
                "min_delta", "monitor",
            ]
            sl_params = {}
            for key in sl_param_keys:
                if key in legacy_params:
                    sl_params[key] = legacy_params[key]
                    migration_info["converted_fields"].append(f"sl_params.{key}")

            if sl_params:
                unified_params["sl_params"] = sl_params

            # 处理未映射的参数
            mapped_keys = (
                set(param_mapping.keys()) |
                {"algorithm", "training_mode"} |
                set(rl_param_keys) |
                set(sl_param_keys)
            )
            for key, value in legacy_params.items():
                if key not in mapped_keys:
                    # 将未映射的参数放入legacy_params字段
                    if "legacy_params" not in unified_params:
                        unified_params["legacy_params"] = {}
                    unified_params["legacy_params"][key] = value
                    migration_info["skipped_fields"].append(key)

            # 添加迁移元数据
            unified_params["_migration_info"] = migration_info

            self.logger.info(
                f"参数转换完成，转换字段: {len(migration_info['converted_fields'])}, "
                f"跳过字段: {len(migration_info['skipped_fields'])}",
            )

            return unified_params

        except Exception as e:
            self.logger.error(f"参数转换失败: {e}")
            return {
                "legacy_params": legacy_params,
                "_migration_info": {
                    "converted_fields": [],
                    "skipped_fields": list(legacy_params.keys()),
                    "warnings": [f"转换失败: {e!s}"],
                },
            }

    # === 辅助方法 ===

    def _convert_training_to_evaluation_config(
        self,
        training_config: "TrainingConfig",
        evaluator_type: EvaluatorType,
    ) -> EvaluationConfig:
        """将TrainingConfig转换为EvaluationConfig"""
        from contracts.training_contracts import TrainingMode

        # 确定评估模式
        if training_config.training_mode == TrainingMode.REINFORCEMENT_LEARNING:
            eval_mode = EvaluationMode.TRAINING
        elif training_config.training_mode == TrainingMode.SUPERVISED_LEARNING:
            eval_mode = EvaluationMode.VALIDATION
        else:
            eval_mode = EvaluationMode.TESTING

        return EvaluationConfig(
            evaluator_type=evaluator_type,
            evaluation_mode=eval_mode,
            symbol="UNIFIED",  # 统一符号
            start_date="2023-01-01",  # 默认日期范围
            end_date="2023-12-31",
            evaluator_specific_config={
                "n_episodes": training_config.evaluation_episodes,
                "validation_split": training_config.validation_split,
                "device": training_config.device,
                "seed": training_config.seed,
                "trace_id": training_config.trace_id,
            },
        )

    def _build_rl_enhanced_config(self, training_config: "TrainingConfig") -> dict[str, Any]:
        """构建RL增强配置"""
        enhanced_config = {
            "detailed_analysis": True,
            "n_episodes": training_config.evaluation_episodes,
            "device": training_config.device,
            "seed": training_config.seed,
        }

        # 添加RL特定参数
        if training_config.rl_params:
            enhanced_config.update(training_config.rl_params)

        # 添加环境参数
        if training_config.env_params:
            enhanced_config["env_config"] = training_config.env_params

        return enhanced_config

    def _build_sl_enhanced_config(self, training_config: "TrainingConfig") -> dict[str, Any]:
        """构建监督学习增强配置"""
        enhanced_config = {
            "detailed_analysis": True,
            "validation_split": training_config.validation_split,
            "device": training_config.device,
            "seed": training_config.seed,
        }

        # 添加监督学习特定参数
        if training_config.sl_params:
            enhanced_config.update(training_config.sl_params)

        # 添加模型参数
        if training_config.model_params:
            enhanced_config["model_config"] = training_config.model_params

        return enhanced_config

    def compare_models(
        self,
        models: list,
        test_data: Any,
        config: EvaluationConfig = None,
    ) -> dict[str, EvaluationResult]:

        self.logger.info(f"开始比较{len(models)}个模型")

        # 使用默认配置如果未提供
        if config is None:
            config = EvaluationConfig(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TRAINING,
                symbol="DEFAULT",
                start_date="2023-01-01",
                end_date="2023-12-31",
            )

        # 定义评估函数
        def evaluator_func(model, data, eval_config):
            return self.evaluate(eval_config, model_or_engine=model, test_data=data)

        # 委托给模型比较器
        return self.model_comparator.compare_models(models, test_data, config, evaluator_func)

    def get_supported_modes(self) -> list:
        """获取支持的评估模式
        
        Returns:
            list: 支持的评估模式列表

        """
        from contracts.evaluation_contracts import EvaluationMode
        return [
            EvaluationMode.TRAINING,
            EvaluationMode.VALIDATION,
            EvaluationMode.TESTING,
            EvaluationMode.PRODUCTION,
        ]

    def get_supported_mode_values(self) -> list:
        """获取支持的评估模式值（字符串形式）
        
        Returns:
            list: 支持的评估模式值列表

        """
        modes = self.get_supported_modes()
        return [mode.value for mode in modes]

    def validate_config(self, config) -> None:
        """验证配置的有效性
        
        Args:
            config: 评估配置对象
            
        Raises:
            ValueError: 配置无效时抛出

        """
        if hasattr(config, "mode"):
            # 如果模式是字符串，尝试转换为枚举
            if isinstance(config.mode, str):
                from contracts.evaluation_mode_interface_contract import convert_string_to_enum
                try:
                    config.mode = convert_string_to_enum(config.mode)
                except ValueError as e:
                    raise ValueError(f"不支持的评估模式: {config.mode}") from e

            # 验证模式是否在支持列表中
            supported_modes = self.get_supported_modes()
            if config.mode not in supported_modes:
                raise ValueError(f"不支持的评估模式: {config.mode}")

        self.logger.info(f"配置验证通过: {config}")

    def get_evaluation_summary(self, evaluation_results: dict[str, EvaluationResult]) -> Any:
        """获取评估结果摘要
        
        Args:
            evaluation_results: 评估结果字典
            
        Returns:
            评估摘要（通常是DataFrame）

        """
        self.logger.info("生成评估摘要")
        return self.model_comparator.get_evaluation_summary(evaluation_results)


# 检查是否有强化学习支持
try:
    import importlib.util
    HAS_RL_SUPPORT = importlib.util.find_spec("stable_baselines3") is not None
except ImportError:
    HAS_RL_SUPPORT = False


# 向后兼容的工厂函数
def create_unified_evaluator(config: dict = None) -> UnifiedTrainingEvaluator:
    """过渡期兼容函数（计划废弃）
    Args:
        config: 配置字典

    Returns:
        UnifiedTrainingEvaluator: 评估器实例

    """
    warnings.warn(
        "create_unified_evaluator已废弃，请直接使用UnifiedTrainingEvaluator",
        DeprecationWarning,
        stacklevel=2,
    )
    return UnifiedTrainingEvaluator(config)
