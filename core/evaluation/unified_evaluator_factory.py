"""
统一评估器工厂

提供统一的评估器实例创建和管理功能。
支持自动适配器选择、配置验证和评估器缓存。

核心功能：
1. 评估器类型自动识别和适配器选择
2. 评估器实例创建和配置验证
3. 评估器实例缓存和复用
4. 向后兼容性支持
"""

import logging
from typing import Any

from adapters import BacktestEngineAdapter, SSOTEvaluatorAdapter, StrategyEvaluatorAdapter
from contracts.evaluation_contracts import EvaluationConfig, EvaluatorType
from contracts.ievaluator import BaseEvaluator, IEvaluator

logger = logging.getLogger(__name__)


class EvaluatorFactory:
    """
    统一评估器工厂

    负责创建和管理各种类型的评估器实例，提供统一的IEvaluator接口。
    支持适配器模式和原生IEvaluator实现。
    """

    def __init__(self):
        """初始化工厂"""
        self._evaluator_cache: dict[str, IEvaluator] = {}
        self._adapter_registry: dict[EvaluatorType, type[BaseEvaluator]] = {
            EvaluatorType.AUTOGEN: StrategyEvaluatorAdapter,
            EvaluatorType.SSOT: SSOTEvaluatorAdapter,
            EvaluatorType.BACKTEST: BacktestEngineAdapter,
        }

    def create_evaluator(
        self,
        evaluator_type: EvaluatorType | str,
        config: dict[str, Any] | None = None,
        cache_key: str | None = None,
        use_cache: bool = True,
        **kwargs,
    ) -> IEvaluator:
        """
        创建评估器实例

        Args:
            evaluator_type: 评估器类型
            config: 评估器配置
            cache_key: 缓存键，如果提供且use_cache=True则会缓存实例
            use_cache: 是否使用缓存
            **kwargs: 传递给评估器构造函数的额外参数

        Returns:
            IEvaluator: 评估器实例

        Raises:
            ValueError: 不支持的评估器类型
            RuntimeError: 评估器创建失败
        """
        # 标准化评估器类型
        if isinstance(evaluator_type, str):
            try:
                evaluator_type = EvaluatorType(evaluator_type)
            except ValueError as e:
                raise ValueError(f"不支持的评估器类型: {evaluator_type}") from e

        # 检查缓存
        if use_cache and cache_key and cache_key in self._evaluator_cache:
            logger.debug(f"从缓存返回评估器: {cache_key}")
            return self._evaluator_cache[cache_key]

        # 创建评估器实例
        try:
            evaluator = self._create_evaluator_instance(evaluator_type, config, **kwargs)

            # 验证配置
            if config and not evaluator.validate_config(config):
                raise RuntimeError(f"评估器配置验证失败: {evaluator_type}")

            # 缓存实例
            if use_cache and cache_key:
                self._evaluator_cache[cache_key] = evaluator
                logger.debug(f"评估器已缓存: {cache_key}")

            return evaluator

        except Exception as e:
            logger.error(f"创建评估器失败 {evaluator_type}: {e}", exc_info=True)
            raise RuntimeError(f"创建评估器失败: {e}") from e

    def _create_evaluator_instance(
        self, evaluator_type: EvaluatorType, config: dict[str, Any] | None, **kwargs
    ) -> IEvaluator:
        """
        创建具体的评估器实例

        Args:
            evaluator_type: 评估器类型
            config: 配置参数
            **kwargs: 额外参数

        Returns:
            IEvaluator: 评估器实例
        """
        if evaluator_type not in self._adapter_registry:
            raise ValueError(f"不支持的评估器类型: {evaluator_type}")

        adapter_class = self._adapter_registry[evaluator_type]

        # 准备初始化参数
        init_kwargs = kwargs.copy()
        if config:
            init_kwargs.update(config)

        # 根据评估器类型进行特殊处理
        if evaluator_type == EvaluatorType.AUTOGEN:
            return self._create_strategy_evaluator(adapter_class, init_kwargs)
        elif evaluator_type == EvaluatorType.SSOT:
            return self._create_ssot_evaluator(adapter_class, init_kwargs)
        elif evaluator_type == EvaluatorType.BACKTEST:
            return self._create_backtest_evaluator(adapter_class, init_kwargs)
        else:
            # 通用创建方式
            return adapter_class(**init_kwargs)

    def _create_strategy_evaluator(
        self, adapter_class: type[BaseEvaluator], kwargs: dict[str, Any]
    ) -> IEvaluator:
        """
        创建StrategyEvaluator适配器实例

        Args:
            adapter_class: 适配器类
            kwargs: 初始化参数

        Returns:
            IEvaluator: 适配器实例
        """
        # 提取StrategyEvaluator特有的参数
        strategy_evaluator = kwargs.pop("strategy_evaluator", None)
        trader_type = kwargs.pop("trader_type", None)

        return adapter_class(
            strategy_evaluator=strategy_evaluator, trader_type=trader_type, **kwargs
        )

    def _create_ssot_evaluator(
        self, adapter_class: type[BaseEvaluator], kwargs: dict[str, Any]
    ) -> IEvaluator:
        """
        创建SSOTEvaluator适配器实例

        Args:
            adapter_class: 适配器类
            kwargs: 初始化参数

        Returns:
            IEvaluator: 适配器实例
        """
        # 提取SSOTEvaluator特有的参数
        ssot_evaluator = kwargs.pop("ssot_evaluator", None)
        reward_mechanism = kwargs.pop("reward_mechanism", None)

        return adapter_class(
            ssot_evaluator=ssot_evaluator, reward_mechanism=reward_mechanism, **kwargs
        )

    def _create_backtest_evaluator(
        self, adapter_class: type[BaseEvaluator], kwargs: dict[str, Any]
    ) -> IEvaluator:
        """
        创建BacktestEngine适配器实例

        Args:
            adapter_class: 适配器类
            kwargs: 初始化参数

        Returns:
            IEvaluator: 适配器实例
        """
        # 提取BacktestEngine特有的参数
        backtest_engine = kwargs.pop("backtest_engine", None)

        return adapter_class(backtest_engine=backtest_engine, **kwargs)

    def create_unified_evaluator(
        self, config: EvaluationConfig | None = None, **kwargs
    ) -> IEvaluator:
        """
        创建统一评估器（UnifiedTrainingEvaluator的IEvaluator适配版本）

        Args:
            config: 评估配置
            **kwargs: 额外参数

        Returns:
            IEvaluator: 统一评估器实例
        """
        # 延迟导入避免循环依赖
        from core.evaluation.unified_training_evaluator import UnifiedTrainingEvaluator

        # 创建UnifiedTrainingEvaluator实例
        unified_evaluator = UnifiedTrainingEvaluator()

        # 包装为适配器（如果需要）
        # 这里假设UnifiedTrainingEvaluator已经实现了IEvaluator接口
        # 如果没有，需要创建相应的适配器

        return unified_evaluator

    def register_adapter(self, evaluator_type: EvaluatorType, adapter_class: type[BaseEvaluator]):
        """
        注册自定义适配器

        Args:
            evaluator_type: 评估器类型
            adapter_class: 适配器类
        """
        self._adapter_registry[evaluator_type] = adapter_class
        logger.info(f"注册适配器: {evaluator_type} -> {adapter_class.__name__}")

    def clear_cache(self, cache_key: str | None = None):
        """
        清理缓存

        Args:
            cache_key: 特定的缓存键，如果为None则清理所有缓存
        """
        if cache_key:
            if cache_key in self._evaluator_cache:
                del self._evaluator_cache[cache_key]
                logger.debug(f"清理缓存: {cache_key}")
        else:
            self._evaluator_cache.clear()
            logger.debug("清理所有评估器缓存")

    def get_supported_types(self) -> list[EvaluatorType]:
        """
        获取支持的评估器类型列表

        Returns:
            list[EvaluatorType]: 支持的评估器类型
        """
        return list(self._adapter_registry.keys())

    def is_type_supported(self, evaluator_type: EvaluatorType | str) -> bool:
        """
        检查是否支持指定的评估器类型

        Args:
            evaluator_type: 评估器类型

        Returns:
            bool: 是否支持
        """
        if isinstance(evaluator_type, str):
            try:
                evaluator_type = EvaluatorType(evaluator_type.upper())
            except ValueError:
                return False

        return evaluator_type in self._adapter_registry


# 全局工厂实例
_global_factory: EvaluatorFactory | None = None


def get_evaluator_factory() -> EvaluatorFactory:
    """
    获取全局评估器工厂实例

    Returns:
        EvaluatorFactory: 工厂实例
    """
    global _global_factory
    if _global_factory is None:
        _global_factory = EvaluatorFactory()
    return _global_factory


def create_evaluator(
    evaluator_type: EvaluatorType | str, config: dict[str, Any] | None = None, **kwargs
) -> IEvaluator:
    """
    便捷函数：创建评估器实例

    Args:
        evaluator_type: 评估器类型
        config: 配置参数
        **kwargs: 额外参数

    Returns:
        IEvaluator: 评估器实例
    """
    factory = get_evaluator_factory()
    return factory.create_evaluator(evaluator_type, config, **kwargs)
