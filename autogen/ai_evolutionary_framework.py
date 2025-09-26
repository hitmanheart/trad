"""
AI进化框架

提供AI个体的进化评估功能，支持与强化学习(RL)评估系统的集成。
本模块实现了个体适应度评估、RL模型构建等核心功能。
"""

import logging
from typing import Any

from contracts.evaluation_contracts import EvaluationResult, MetricType
from contracts.rl_environment_contracts import EnhancedRLModelConfig
from contracts.rl_evaluation_contracts import EnhancedIndividualConfig, RLEvaluationConfig
from contracts.unified_evaluator_schema import PerformanceMetrics
from core.evaluation.rl_feature_extractors import get_feature_extractor_class
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator

logger = logging.getLogger(__name__)


class AIEvolutionaryFramework:
    """
    AI进化框架

    # 负责AI个体的进化评估，支持与RL评估系统的深度集成。
    # 提供标准化的个体评估接口和适应度计算功能。
    # 
    # 主要功能：
    # - RL个体评估与适应度计算
    # - 个体配置到RL模型的转换
    # - 与UnifiedTrainingEvaluator的集成
    # - 评估结果的标准化处理
    """
    def __init__(
        self, 
        unified_evaluator: UnifiedTrainingEvaluator | None = None,
        config: dict[str, Any] | None = None
    ):
        """
        初始化AI进化框架
        
        Args:
            unified_evaluator: 统一训练评估器实例，如果为None则自动创建
            config: 框架配置参数
        """
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        self.config = config or {}
        
        # 初始化统一评估器（依赖注入）
        if unified_evaluator is not None:
            self.unified_evaluator = unified_evaluator
        else:
            self.unified_evaluator = UnifiedTrainingEvaluator()
            self.logger.info("自动创建UnifiedTrainingEvaluator实例")
        
        # 初始化评估缓存
        self.evaluation_cache = {}
        
        self.logger.info("AIEvolutionaryFramework初始化完成")
    
    def _evaluate_individual_with_rl(
        self, 
        individual: dict[str, Any], 
        config: RLEvaluationConfig
    ) -> float:
        """
        RL个体评估
        
        从个体配置构建RL模型，使用统一评估器进行评估，
        并计算个体的整体适应度分数。
        
        Args:
            individual: 个体配置字典，包含模型参数、网络结构等信息
            config: RL评估配置，定义评估参数和环境设置
            
        Returns:
            float: 个体适应度分数，范围通常为[0.0, 1.0]或更高
            
        Raises:
            ValueError: 当个体配置无效时
            RuntimeError: 当RL模型构建或评估失败时
        """
        try:
            # 参数验证
            if not isinstance(individual, dict):
                raise ValueError(f"个体配置必须为字典类型，当前类型: {type(individual)}")
            
            if not isinstance(config, RLEvaluationConfig):
                raise ValueError(f"配置必须为RLEvaluationConfig类型，当前类型: {type(config)}")
            
            # 生成缓存键
            cache_key = self._generate_cache_key(individual, config)
            if cache_key in self.evaluation_cache:
                self.logger.debug(f"使用缓存结果: {cache_key}")
                return self.evaluation_cache[cache_key]
            
            self.logger.info(f"开始评估个体: {individual.get('id', 'unknown')}")
            
            # 1. 构建RL模型
            rl_model = self._build_rl_model(individual)
            if rl_model is None:
                self.logger.error("RL模型构建失败")
                return 0.0
            
            # 2. RL评估
            result: EvaluationResult = self.unified_evaluator.evaluate_rl_model_enhanced(
                rl_model, config
            )
            
            # 3. 适应度计算
            if not result.success:
                self.logger.warning(f"RL评估失败: {result.error_message}")
                return 0.0
            
            # 从性能指标中提取适应度分数
            fitness_score = self._calculate_fitness_from_metrics(result.performance_metrics)
            
            # 缓存结果
            self.evaluation_cache[cache_key] = fitness_score
            
            self.logger.info(f"个体评估完成，适应度: {fitness_score:.4f}")
            return fitness_score
            
        except Exception as e:
            self.logger.error(f"个体评估异常: {e}")
            # 返回最低适应度，避免中断进化过程
            return 0.0
    
    def _build_rl_model(self, individual: dict[str, Any]) -> Any | None:
        """
        从个体配置构建RL模型（增强版，融合111目录标准）
        
        根据个体的基因配置构建对应的RL模型实例。
        支持111目录的丰富参数配置，包括policy_kwargs和algorithm_kwargs。
        
        Args:
            individual: 个体配置字典，支持以下格式：
                - 原始字典格式（向后兼容）
                - 111目录标准格式（policy_kwargs, algorithm_kwargs等）
                
        Returns:
            Optional[Any]: 构建的RL模型实例，失败时返回None
        """
        try:
            # 1. 配置标准化 - 支持多种输入格式
            if isinstance(individual, dict):
                # 尝试转换为增强配置格式
                try:
                    enhanced_config = EnhancedIndividualConfig.from_dict(individual)
                    self.logger.debug("使用增强配置格式构建RL模型")
                    
                    # 使用EnhancedRLModelConfig进行更精确的模型构建
                    rl_config = self._convert_to_enhanced_rl_config(enhanced_config)
                    return self._build_rl_model_with_enhanced_config(rl_config)
                    
                except Exception as e:
                    self.logger.debug(f"配置转换失败，使用原始格式: {e}")
                    # 回退到原始格式处理
                    return self._build_rl_model_legacy(individual)
            else:
                self.logger.error(f"不支持的个体配置类型: {type(individual)}")
                return None
                
        except Exception as e:
            self.logger.error(f"RL模型构建失败: {e}")
            return None
    
    def _convert_to_enhanced_rl_config(
        self, individual_config: EnhancedIndividualConfig
    ) -> EnhancedRLModelConfig:
        """
        将个体配置转换为增强RL模型配置
        
        Args:
            individual_config: 个体配置
            
        Returns:
            EnhancedRLModelConfig: 增强RL模型配置
        """
        # 构建基础配置
        config_dict = {
            'algorithm': individual_config.model_type,
            'policy': 'MlpPolicy',
            'learning_rate': individual_config.learning_rate,
            'batch_size': individual_config.batch_size,
            'policy_kwargs': individual_config.policy_kwargs or {},
            'algorithm_kwargs': individual_config.algorithm_kwargs or {},
            'device': 'auto',
            'seed': 42
        }
        
        # 处理网络架构
        if individual_config.network_arch:
            if 'hidden_sizes' in individual_config.network_arch:
                config_dict['policy_kwargs']['net_arch'] = \
                    individual_config.network_arch['hidden_sizes']
            
            if 'activation' in individual_config.network_arch:
                activation_mapping = {
                    'tanh': 'tanh',
                    'relu': 'relu', 
                    'sigmoid': 'sigmoid'
                }
                activation = individual_config.network_arch['activation']
                if activation in activation_mapping:
                    config_dict['policy_kwargs']['activation_fn'] = activation_mapping[activation]
        
        return EnhancedRLModelConfig(**config_dict)
    
    def _build_rl_model_with_enhanced_config(self, config: EnhancedRLModelConfig) -> Any | None:
        """
        使用增强配置构建RL模型
        
        Args:
            config: 增强RL模型配置
            
        Returns:
            构建的RL模型实例
        """
        try:
            # 检查依赖
            try:
                import stable_baselines3 as sb3
            except ImportError:
                self.logger.warning("缺少stable_baselines3依赖，返回模拟模型")
                return self._create_mock_rl_model({})
            
            # 获取模型类
            model_class = self._get_model_class(config.algorithm, sb3)
            if model_class is None:
                return None
            
            # 转换为stable_baselines3参数
            model_kwargs = config.to_stable_baselines3_kwargs()
            
            # 处理自定义特征提取器
            if ('policy_kwargs' in model_kwargs and 
                'features_extractor_class' in model_kwargs['policy_kwargs']):
                extractor_name = model_kwargs['policy_kwargs']['features_extractor_class']
                if isinstance(extractor_name, str):
                    extractor_class = get_feature_extractor_class(extractor_name)
                    if extractor_class:
                        model_kwargs['policy_kwargs']['features_extractor_class'] = extractor_class
                        self.logger.debug(f"加载自定义特征提取器: {extractor_name}")
            
            # 创建模型实例
            model = model_class(**model_kwargs)
            
            self.logger.debug(f"RL模型构建成功: {model_class.__name__} (增强配置)")
            return model
            
        except Exception as e:
            self.logger.error(f"增强配置RL模型构建失败: {e}")
            return None
    
    def _build_rl_model_legacy(self, individual: dict[str, Any]) -> Any | None:
        """
        原始格式的RL模型构建（向后兼容）
        
        Args:
            individual: 原始格式的个体配置
            
        Returns:
            Optional[Any]: 构建的RL模型实例
        """
        try:
            # 提取个体配置（原始格式）
            model_type = individual.get('model_type', 'PPO')
            hyperparams = individual.get('hyperparams', {})
            policy_kwargs = individual.get('policy_kwargs', {})
            
            self.logger.debug(f"构建RL模型（兼容模式）: {model_type}")
            
            # 检查依赖
            try:
                import stable_baselines3 as sb3
            except ImportError:
                self.logger.warning("缺少stable_baselines3依赖，返回模拟模型")
                return self._create_mock_rl_model(individual)
            
            # 模型类选择
            model_class = self._get_model_class(model_type, sb3)
            if model_class is None:
                return None
            
            # 构建模型参数（原始格式）
            model_kwargs = {
                'policy': 'MlpPolicy',
                'env': None,
                'verbose': 0,
                **hyperparams
            }
            
            if policy_kwargs:
                model_kwargs['policy_kwargs'] = policy_kwargs
            
            # 创建模型实例
            model = model_class(**model_kwargs)
            
            self.logger.debug(f"RL模型构建成功（兼容模式）: {model_class.__name__}")
            return model
            
        except Exception as e:
            self.logger.error(f"RL模型构建失败（兼容模式）: {e}")
            return None
    
    def _get_model_class(self, model_type: str, sb3_module) -> Any | None:
        """
        获取模型类（111目录标准）
        
        Args:
            model_type: 模型类型字符串
            sb3_module: stable_baselines3模块
            
        Returns:
            模型类或None
        """
        model_type = model_type.upper()
        
        model_mapping = {
            'PPO': sb3_module.PPO,
            'A2C': sb3_module.A2C,
            'DQN': sb3_module.DQN,
            'SAC': sb3_module.SAC,
            'TD3': sb3_module.TD3,
            'DDPG': sb3_module.DDPG
        }
        
        if model_type in model_mapping:
            return model_mapping[model_type]
        else:
            self.logger.warning(f"不支持的模型类型: {model_type}，使用PPO")
            return model_mapping['PPO']
    
    def _build_model_kwargs(self, config: EnhancedIndividualConfig) -> dict[str, Any]:
        """
        构建模型参数（111目录标准）
        
        Args:
            config: 增强配置对象
            
        Returns:
            模型构建参数字典
        """
        # 基础参数
        model_kwargs = {
            'policy': 'MlpPolicy',
            'env': None,  # 环境将在评估时提供
            'verbose': 0,
            'learning_rate': config.learning_rate,
            'batch_size': config.batch_size
        }
        
        # 策略网络参数（111目录标准）
        if config.policy_kwargs:
            # 处理网络架构
            policy_kwargs = config.policy_kwargs.copy()
            
            # 从network_arch合并参数
            if config.network_arch.get('hidden_sizes'):
                policy_kwargs['net_arch'] = config.network_arch['hidden_sizes']
            
            # 激活函数映射
            activation_mapping = {
                'tanh': 'tanh',
                'relu': 'relu', 
                'sigmoid': 'sigmoid'
            }
            
            if config.network_arch.get('activation'):
                activation = config.network_arch['activation']
                if activation in activation_mapping:
                    policy_kwargs['activation_fn'] = activation_mapping[activation]
            
            model_kwargs['policy_kwargs'] = policy_kwargs
        
        # 算法特定参数（111目录标准）
        if config.algorithm_kwargs:
            # 过滤出模型构造函数支持的参数
            supported_params = [
                'gamma', 'gae_lambda', 'clip_range', 'ent_coef', 'vf_coef',
                'max_grad_norm', 'target_kl', 'n_epochs', 'n_steps'
            ]
            
            for param in supported_params:
                if param in config.algorithm_kwargs:
                    model_kwargs[param] = config.algorithm_kwargs[param]
        
        return model_kwargs
    
    def _create_mock_rl_model(self, individual: dict[str, Any]) -> Any:
        """
        创建模拟RL模型
        
        当缺少依赖或构建失败时，创建一个模拟模型用于测试。
        
        Args:
            individual: 个体配置
            
        Returns:
            Any: 模拟模型对象
        """
        class MockRLModel:
            """模拟RL模型"""
            
            def __init__(self, individual_config: dict[str, Any]):
                self.config = individual_config
                self.model_type = individual_config.get('model_type', 'PPO')
            
            def predict(self, observation, deterministic=True):
                """模拟预测方法"""
                import numpy as np
                # 返回随机动作和状态值
                action = np.random.randint(0, 3)  # 假设3个动作
                state = None
                return action, state
            
            def learn(self, total_timesteps):
                """模拟学习方法"""
                pass
        
        return MockRLModel(individual)
    
    def _calculate_fitness_from_metrics(self, metrics) -> float:
        """Compute fitness from performance metrics using MetricType-driven weighting."""

        if metrics is None:
            return 0.0

        if hasattr(metrics, "overall_fitness") and metrics.overall_fitness is not None:
            return float(metrics.overall_fitness)

        if isinstance(metrics, dict):
            try:
                metrics = PerformanceMetrics(**metrics)
            except Exception as exc:  # pragma: no cover - defensive branch
                self.logger.error(f"无法解析指标字典: {exc}")
                return 0.0

        if not isinstance(metrics, PerformanceMetrics):
            self.logger.error("metrics对象不是PerformanceMetrics类型")
            return 0.0

        fitness_sum = 0.0
        total_category_weight = 0.0
        category_scores: dict[MetricType, float] = {}

        for metric_type, category_weight in self._CATEGORY_WEIGHTS.items():
            field_weights = self._CATEGORY_FIELD_WEIGHTS.get(metric_type)
            if not field_weights:
                default_fields = PerformanceMetrics.fields_for_metric_type(metric_type)
                field_weights = {field_name: 1.0 for field_name in default_fields}

            if not field_weights:
                continue

            weighted_sum = 0.0
            total_field_weight = 0.0

            for field_name, field_weight in field_weights.items():
                if PerformanceMetrics.metric_type_for_field(field_name) != metric_type:
                    continue
                if not hasattr(metrics, field_name):
                    continue

                value = getattr(metrics, field_name)
                if value is None:
                    continue

                normalized_score = self._normalize_metric(field_name, value)
                weighted_sum += field_weight * normalized_score
                total_field_weight += abs(field_weight)

            if total_field_weight == 0.0:
                continue

            category_score = weighted_sum / total_field_weight
            category_scores[metric_type] = category_score
            fitness_sum += category_weight * category_score
            total_category_weight += abs(category_weight)

        if total_category_weight == 0.0:
            return 0.0

        fitness = fitness_sum / total_category_weight
        fitness = max(0.0, min(1.0, fitness))

        self.logger.debug(
            "指标分类得分",
            extra={
                "metric_category_scores": {mt.value: score for mt, score in category_scores.items()}
            },
        )

        return fitness

    def _normalize_metric(self, metric_name: str, value: float) -> float:
        """Normalize heterogeneous metrics into a 0-1 score where 1.0 is best."""

        if value is None:
            return 0.0

        metric_name = metric_name.lower()
        numeric_value = float(value)

        if metric_name in {"sharpe_ratio", "sortino_ratio", "calmar_ratio", "information_ratio"}:
            return max(0.0, min(1.0, (numeric_value + 2.0) / 5.0))
        if metric_name in {"total_return", "annualized_return", "cumulative_return", "alpha"}:
            return max(0.0, min(1.0, (numeric_value + 0.5) / 2.5))
        if metric_name == "mean_reward":
            return max(0.0, min(1.0, (numeric_value + 100.0) / 200.0))
        if metric_name == "max_drawdown":
            clipped = max(0.0, min(numeric_value, 1.0))
            return max(0.0, min(1.0, 1.0 - clipped))
        if metric_name in {"recovery_factor", "profit_factor"}:
            return max(0.0, min(1.0, numeric_value / 5.0))
        if metric_name in {"volatility", "var_95", "cvar_95", "downside_deviation", 
                          "std_reward", "value_loss", "policy_loss"}:
            return 1.0 / (1.0 + max(numeric_value, 0.0))
        if metric_name in {"win_rate", "stability_score", "consistency_score", 
                          "policy_entropy", "trade_efficiency", "position_efficiency", 
                          "volatility_adaptation", "trend_adaptation"}:
            return max(0.0, min(1.0, numeric_value))
        if metric_name in {"total_trades", "winning_trades", "losing_trades"}:
            return max(0.0, min(1.0, numeric_value / 100.0))
        if metric_name == "avg_trade_duration":
            return 1.0 / (1.0 + max(numeric_value, 0.0))
        if metric_name in {"trade_frequency", "turnover_rate"}:
            return max(0.0, min(1.0, numeric_value / 10.0))
        if metric_name in {"beta", "tracking_error"}:
            return 1.0 / (1.0 + abs(numeric_value))
        if metric_name in {"novelty_score", "diversity_score", "innovation_index"}:
            return max(0.0, min(1.0, numeric_value))

        return max(0.0, min(1.0, numeric_value))

    def _generate_cache_key(self, individual: dict[str, Any], config: RLEvaluationConfig) -> str:
        """
        生成评估缓存键
        
        Args:
            individual: 个体配置
            config: 评估配置
            
        Returns:
            str: 缓存键
        """
        import hashlib
        import json
        
        # 创建包含关键信息的字典
        cache_data = {
            'individual_id': individual.get('id', 'unknown'),
            'model_type': individual.get('model_type', 'PPO'),
            'hyperparams': individual.get('hyperparams', {}),
            'n_eval_episodes': config.n_eval_episodes,
            'deterministic': config.deterministic,
            'symbol': config.symbol,
            'start_date': config.start_date,
            'end_date': config.end_date
        }
        
        # 生成哈希键
        cache_str = json.dumps(cache_data, sort_keys=True)
        return hashlib.md5(cache_str.encode()).hexdigest()[:16]
    
    def clear_cache(self):
        """清空评估缓存"""
        self.evaluation_cache.clear()
        self.logger.info("评估缓存已清空")
    
    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        return {
            'cache_size': len(self.evaluation_cache),
            'cache_keys': list(self.evaluation_cache.keys())
        }
