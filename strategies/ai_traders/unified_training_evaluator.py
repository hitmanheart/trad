"""
统一训练评估器
提供统一的模型评估接口，支持多种评估器类型（SSOT、回测、AutoGen等）
"""

import logging
import warnings
from datetime import datetime
from typing import Any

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
from core.evaluation.model_comparator import ModelComparator
from core.evaluation.rl_environment_factory import RLEnvironmentFactory
from core.evaluation.rl_model_manager import RLModelManager

# 导入新建的专业评估器模块
from .evaluators import evaluate_rl_enhanced, evaluate_supervised_enhanced

logger = logging.getLogger(__name__)


class UnifiedTrainingEvaluator:
    """
    统一训练评估器
    支持多种评估器类型的统一接口，提供标准化的评估流程
    融合111目录的增强评估能力，支持RL和监督学习专业评估
    """

    def __init__(
        self,
        config: dict[str, Any] = None,
        reward_config: dict[str, Any] = None,
        **kwargs
    ):
        """
        初始化统一评估器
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
        **kwargs
    ) -> EvaluationResult:
        """
        统一评估接口
        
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
                EvaluatorType.SUPERVISED_UNIFIED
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
                    if 'config' in locals() 
                    else EvaluatorType.SSOT
                ),
                evaluation_mode=(
                    config.evaluation_mode 
                    if 'config' in locals() 
                    else EvaluationMode.TRAINING
                ),
                success=False,
                error_message=str(e),
                performance_metrics=PerformanceMetrics(),
                portfolio_history=[],
                trade_history=[],
                evaluation_start_time=start_time,
                evaluation_end_time=datetime.now(),
                evaluation_duration_seconds=(datetime.now() - start_time).total_seconds()
            )

    def _dict_to_config(self, config_dict: dict[str, Any]) -> EvaluationConfig:
        """将字典转换为EvaluationConfig对象"""
        return EvaluationConfig(
            evaluator_type=EvaluatorType(config_dict.get('evaluator_type', 'ssot')),
            evaluation_mode=EvaluationMode(config_dict.get('evaluation_mode', 'training')),
            symbol=config_dict.get('symbol', '000001.SZ'),
            start_date=config_dict.get('start_date', '2023-01-01'),
            end_date=config_dict.get('end_date', '2023-12-31'),
            initial_capital=config_dict.get('initial_capital', 100000.0)
        )

    def _evaluate_legacy_format(
        self, 
        model_or_engine: Any, 
        test_data: Any, 
        config: EvaluationConfig
    ) -> EvaluationResult:
        """评估传统格式模型"""
        # 检测模型类型并路由到相应的评估方法
        if hasattr(model_or_engine, 'predict') or hasattr(model_or_engine, 'get_action'):
            return self._evaluate_rl_model(model_or_engine, test_data, config)
        else:
            return self._evaluate_supervised_model(model_or_engine, test_data, config)

    def _evaluate_rl_model(
        self, 
        model_or_engine: Any, 
        test_env: Any, 
        config: EvaluationConfig
    ) -> EvaluationResult:
        """评估强化学习模型"""
        try:
            # 使用新的函数式接口
            enhanced_config = self.config.get('enhanced_config', {})
            return evaluate_rl_enhanced(model_or_engine, test_env, config, enhanced_config)
        except Exception as e:
            self.logger.error(f"RL模型评估失败: {e}")
            return self._create_basic_result(config, EvaluatorType.RL_UNIFIED, error=str(e))

    def _evaluate_supervised_model(
        self, 
        model_or_engine: Any, 
        test_data: Any, 
        config: EvaluationConfig
    ) -> EvaluationResult:
        """评估监督学习模型"""
        try:
            # 使用新的函数式接口
            enhanced_config = self.config.get('enhanced_config', {})
            return evaluate_supervised_enhanced(model_or_engine, test_data, config, enhanced_config)
        except Exception as e:
            self.logger.error(f"监督学习模型评估失败: {e}")
            return self._create_basic_result(config, config.evaluator_type, error=str(e))

    def _create_basic_result(
        self, 
        config: EvaluationConfig, 
        evaluator_type: EvaluatorType,
        error: str = None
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
            metadata={'config': config.__dict__}
        )

    def get_supported_evaluators(self) -> list[str]:
        """获取支持的评估器类型列表"""
        return [evaluator_type.value for evaluator_type in EvaluatorType]

    def health_check(self) -> dict[str, Any]:
        """健康检查"""
        status = {
            'status': 'healthy',
            'timestamp': datetime.now().isoformat(),
            'components': {
                'rl_enhanced': True,  # 函数式接口始终可用
                'supervised_enhanced': True,  # 函数式接口始终可用
                'rl_env_factory': self._rl_env_factory is not None,
                'rl_model_manager': self._rl_model_manager is not None,
            },
            'config': self.config,
            'cache_size': len(self.evaluation_cache)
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
            return self.evaluation_cache.get(cache_key)
        return list(self.evaluation_cache.values())

    def compare_models(
        self,
        models: list,
        test_data: Any,
        config: EvaluationConfig = None
    ) -> dict[str, EvaluationResult]:
        """
        比较多个模型的性能
        
        Args:
            models: 模型列表
            test_data: 测试数据
            config: 评估配置（可选）
            
        Returns:
            dict[str, EvaluationResult]: 模型比较结果
        """
        self.logger.info(f"开始比较{len(models)}个模型")
        
        # 使用默认配置如果未提供
        if config is None:
            config = EvaluationConfig(
                evaluator_type=EvaluatorType.SSOT,
                evaluation_mode=EvaluationMode.TRAINING,
                symbol="DEFAULT",
                start_date="2023-01-01",
                end_date="2023-12-31"
            )
        
        # 定义评估函数
        def evaluator_func(model, data, eval_config):
            return self.evaluate(eval_config, model_or_engine=model, test_data=data)
        
        # 委托给模型比较器
        return self.model_comparator.compare_models(models, test_data, config, evaluator_func)

    def get_evaluation_summary(self, evaluation_results: dict[str, EvaluationResult]) -> Any:
        """
        获取评估结果摘要
        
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
    """
    过渡期兼容函数（计划废弃）
    Args:
        config: 配置字典

    Returns:
        UnifiedTrainingEvaluator: 评估器实例
    """
    warnings.warn(
        "create_unified_evaluator已废弃，请直接使用UnifiedTrainingEvaluator",
        DeprecationWarning,
        stacklevel=2
    )
    return UnifiedTrainingEvaluator(config)