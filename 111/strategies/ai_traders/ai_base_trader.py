import logging

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional, Union

import pandas as pd

from stable_baselines3.common.base_class import BaseAlgorithm

from core.persistence.i_model_persistence import ModelNotFoundError, ModelPersistenceError
from core.persistence.model_persistence_factory import get_default_model_persistence
from strategies.fundamental_analyzer import FundamentalAnalyzer

from .model_persistence_manager import get_model_persistence_manager

logger = logging.getLogger(__name__)


class BaseEnvTrader(ABC):
    """
    AI交易员的通用基类，定义了标准接口和通用功能。
    """

    def __init__(self, config: Dict[str, Any]):
        """
        初始化交易员。

        :param config: 包含交易员配置的字典。
        """
        self.config = config
        self.model: Union[BaseAlgorithm, None] = None
        self.env = None
        self.is_trained = False
        self.trader_id = config.get("trader_id", self.__class__.__name__)
        self.version = config.get("version", "1.0.0")

        # 初始化模型持久化器（向后兼容）
        self._persistence = get_default_model_persistence()
        
        # 初始化统一模型持久化管理器
        self._model_manager = get_model_persistence_manager()

        # 生成模型ID
        self._model_id = f"{self.trader_id}_{self.version}"
        
        # 基本面分析支持（可选启用，确保向后兼容）
        self.enable_fundamental = config.get("enable_fundamental", False)
        self.fundamental_analyzer = None
        self._fundamental_cache = {}  # 基本面数据缓存
        
        if self.enable_fundamental:
            try:
                # 初始化基本面分析器
                fundamental_config = config.get("fundamental_config", {})
                self.fundamental_analyzer = FundamentalAnalyzer(fundamental_config)
                logger.info(f"交易者 {self.trader_id} 已启用基本面分析功能")
            except Exception as e:
                logger.warning(f"交易者 {self.trader_id} 基本面分析器初始化失败: {e}，将禁用基本面功能")
                self.enable_fundamental = False
                self.fundamental_analyzer = None

    @abstractmethod
    def prepare_data(self, **kwargs) -> pd.DataFrame:
        """
        准备训练和回测所需的数据。
        子类必须实现此方法以加载、清洗和预处理数据。
        """
        pass

    @abstractmethod
    def create_environment(self, data: pd.DataFrame, **kwargs):
        """
        根据准备好的数据创建交易环境。
        子类必须实现此方法以定义其特定的交易环境。
        """
        pass

    @abstractmethod
    def train_model(self, data: pd.DataFrame, **kwargs) -> Union[BaseAlgorithm, None]:
        """
        训练交易模型。
        子类必须实现此方法以定义其模型的训练逻辑。

        Returns:
            Union[BaseAlgorithm, None]: 训练好的强化学习模型，如果训练失败则返回None
        """
        pass

    @abstractmethod
    def predict(self, observation: Any, **kwargs) -> Any:
        """
        使用训练好的模型进行预测。
        子类必须实现此方法以定义预测逻辑。
        """
        pass

    def select_best_model(self, **kwargs) -> Union[BaseAlgorithm, None]:
        """
        评估并选择最佳模型。
        子类可以实现此方法以定义模型选择的逻辑。
        默认实现为不执行任何操作。

        Returns:
            Union[BaseAlgorithm, None]: 选择的最佳模型，如果没有模型则返回None
        """
        logger.info(f"No model selection logic implemented for {self.trader_id}. Skipping.")
        if self.model:
            return self.model
        return None

    def save_model(self, model_id: Optional[str] = None, metadata: Optional[Dict[str, Any]] = None) -> str:
        """
        保存训练好的模型到统一持久化系统。

        Args:
            model_id: 模型ID（可选，默认使用trader_id_version）
            metadata: 额外的元数据

        Returns:
            str: 保存路径或标识符
        """
        if not self.model:
            raise ModelPersistenceError(f"交易者 {self.trader_id} 没有可保存的模型")

        # 使用提供的model_id或默认ID
        save_id = model_id or self._model_id

        try:
            # 使用统一模型持久化管理器
            result = self._model_manager.save_model(
                model=self.model,
                model_id=save_id,
                trainer_id=self.trader_id,
                trainer_class=self.__class__.__name__,
                training_config=self.config,
                training_metrics=metadata.get("training_metrics", {}) if metadata else {},
                training_history=metadata.get("training_history", {}) if metadata else {},
                validation_metrics=metadata.get("validation_metrics", {}) if metadata else {},
                test_metrics=metadata.get("test_metrics", {}) if metadata else {},
                tags=metadata.get("tags", []) if metadata else [],
                description=metadata.get("description") if metadata else None,
                is_production=metadata.get("is_production", False) if metadata else False
            )

            logger.info(f"交易者 {self.trader_id} 模型保存成功: {save_id}")
            return result

        except Exception as e:
            logger.error(f"交易者 {self.trader_id} 模型保存失败: {e}")
            raise ModelPersistenceError(f"模型保存失败: {e}") from e

    def load_model(self, model_id: Optional[str] = None, model_cls: Optional[Any] = None) -> bool:
        """
        从统一持久化系统加载预训练的模型。

        Args:
            model_id: 模型ID（可选，默认使用trader_id_version）
            model_cls: 模型类（可选，用于类型检查）

        Returns:
            bool: 加载是否成功
        """
        # 使用提供的model_id或默认ID
        load_id = model_id or self._model_id

        try:
            # 使用统一模型持久化管理器
            self.model, model_metadata = self._model_manager.load_model(
                model_id=load_id,
                model_class=model_cls
            )

            # 验证模型兼容性
            if model_metadata.trainer_class != self.__class__.__name__:
                logger.warning(
                    f"模型 {load_id} 的交易者类型 {model_metadata.trainer_class} "
                    f"与当前类型 {self.__class__.__name__} 不匹配"
                )

            self.is_trained = True
            logger.info(f"交易者 {self.trader_id} 模型加载成功: {load_id} (训练器: {model_metadata.trainer_id})")
            return True

        except ModelNotFoundError:
            logger.warning(f"交易者 {self.trader_id} 的模型 {load_id} 未找到")
            return False
        except Exception as e:
            logger.error(f"交易者 {self.trader_id} 模型加载失败: {e}")
            return False

    def get_model_metadata(self, model_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """
        获取模型元数据。

        Args:
            model_id: 模型ID（可选，默认使用trader_id_version）

        Returns:
            Optional[Dict[str, Any]]: 模型元数据，如果不存在则返回None
        """
        load_id = model_id or self._model_id

        try:
            if self._persistence.exists(load_id):
                return self._persistence.get_metadata(load_id)
            else:
                logger.warning(f"模型 {load_id} 不存在")
                return None
        except Exception as e:
            logger.error(f"获取模型元数据失败: {e}")
            return None

    def list_saved_models(self) -> Dict[str, Dict[str, Any]]:
        """
        列出该交易者的所有已保存模型。

        Returns:
            Dict[str, Dict[str, Any]]: 模型ID到元数据的映射
        """
        try:
            # 使用统一模型持久化管理器
            models_metadata = self._model_manager.list_models(trainer_id=self.trader_id)
            
            # 转换为向后兼容的格式
            result = {}
            for model_id, metadata in models_metadata.items():
                result[model_id] = {
                    "metadata": metadata.to_dict(),
                    "model_id": model_id,
                    "trainer_id": metadata.trainer_id,
                    "created_at": metadata.created_at.isoformat(),
                    "model_type": metadata.model_type
                }
            
            return result

        except Exception as e:
            logger.error(f"列出模型失败: {e}")
            return {}

    def delete_model(self, model_id: Optional[str] = None) -> bool:
        """
        删除指定的模型。

        Args:
            model_id: 模型ID（可选，默认使用trader_id_version）

        Returns:
            bool: 删除是否成功
        """
        delete_id = model_id or self._model_id

        try:
            # 使用统一模型持久化管理器
            success = self._model_manager.delete_model(delete_id)
            if success:
                logger.info(f"交易者 {self.trader_id} 的模型 {delete_id} 删除成功")
                # 如果删除的是当前模型，清空引用
                if delete_id == self._model_id:
                    self.model = None
                    self.is_trained = False
            else:
                logger.warning(f"交易者 {self.trader_id} 的模型 {delete_id} 删除失败")

            return success

        except Exception as e:
            logger.error(f"删除模型失败: {e}")
            return False

    def cleanup_old_models(self, keep_count: int = 5) -> int:
        """
        清理旧版本模型，只保留最新的几个版本。

        Args:
            keep_count: 保留的模型数量

        Returns:
            int: 清理的模型数量
        """
        try:
            # 使用统一模型持久化管理器
            deleted_count = self._model_manager.cleanup_old_models(
                trainer_id=self.trader_id,
                keep_count=keep_count,
                keep_production=True  # 保留生产模型
            )

            logger.info(f"交易者 {self.trader_id} 清理了 {deleted_count} 个旧模型")
            return deleted_count

        except Exception as e:
            logger.error(f"清理旧模型失败: {e}")
            return 0

    def auto_save_after_training(self, training_metadata: Optional[Dict[str, Any]] = None) -> Optional[str]:
        """
        训练后自动保存模型（带时间戳版本）。

        Args:
            training_metadata: 训练相关的元数据

        Returns:
            Optional[str]: 保存的模型ID，如果保存失败则返回None
        """
        if not self.model or not self.is_trained:
            logger.warning(f"交易者 {self.trader_id} 没有训练好的模型可保存")
            return None

        try:
            from datetime import datetime

            # 生成带时间戳的模型ID
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            versioned_id = f"{self.trader_id}_{self.version}_{timestamp}"

            # 准备训练元数据
            metadata = {"training_completed_at": datetime.now().isoformat(), "auto_saved": True}

            if training_metadata:
                metadata.update(training_metadata)

            # 保存模型
            _ = self.save_model(model_id=versioned_id, metadata=metadata)

            # 清理旧版本（保留最新5个）
            self.cleanup_old_models(keep_count=5)

            return versioned_id

        except Exception as e:
            logger.error(f"自动保存模型失败: {e}")
            return None

    def run_full_cycle(self, **kwargs):
        """
        执行完整的交易流程：准备数据 -> 创建环境 -> 训练模型 -> 选择模型 -> 自动保存。
        """
        logger.info(f"Running full cycle for {self.trader_id}")

        try:
            # 原有流程
            data = self.prepare_data(**kwargs)
            self.create_environment(data, **kwargs)
            self.train_model(data, **kwargs)
            self.select_best_model(**kwargs)

            # 自动保存训练好的模型
            if self.model and self.is_trained:
                saved_id = self.auto_save_after_training(
                    {"full_cycle_completed": True, "data_shape": str(data.shape) if hasattr(data, "shape") else None}
                )

                if saved_id:
                    logger.info(f"交易者 {self.trader_id} 完整流程完成，模型已保存: {saved_id}")
                else:
                    logger.warning(f"交易者 {self.trader_id} 完整流程完成，但模型保存失败")

            logger.info(f"Full cycle for {self.trader_id} completed.")

        except Exception as e:
            logger.error(f"交易者 {self.trader_id} 完整流程执行失败: {e}")
            raise
    
    def get_fundamental_data(self, symbol: str, use_cache: bool = True) -> Optional[Dict[str, Any]]:
        """
        获取股票的基本面数据。
        
        Args:
            symbol: 股票代码
            use_cache: 是否使用缓存
            
        Returns:
            Optional[Dict[str, Any]]: 基本面数据字典，如果未启用基本面分析或获取失败则返回None
        """
        if not self.enable_fundamental or not self.fundamental_analyzer:
            return None
            
        # 检查缓存
        if use_cache and symbol in self._fundamental_cache:
            return self._fundamental_cache[symbol]
            
        try:
            # 获取基本面数据
            fundamental_data = self.fundamental_analyzer.get_fundamental_data(symbol)
            
            if fundamental_data is not None and not fundamental_data.empty:
                # 转换为字典格式并缓存
                data_dict = fundamental_data.iloc[-1].to_dict()  # 使用最新数据
                
                if use_cache:
                    self._fundamental_cache[symbol] = data_dict
                    
                return data_dict
            else:
                logger.warning(f"股票 {symbol} 的基本面数据为空")
                return None
                
        except Exception as e:
            logger.error(f"获取股票 {symbol} 基本面数据失败: {e}")
            return None
    
    def get_fundamental_score(self, symbol: str, use_cache: bool = True) -> Optional[float]:
        """
        获取股票的基本面综合评分。
        
        Args:
            symbol: 股票代码
            use_cache: 是否使用缓存
            
        Returns:
            Optional[float]: 基本面综合评分（0-1之间），如果未启用基本面分析或获取失败则返回None
        """
        if not self.enable_fundamental or not self.fundamental_analyzer:
            return None
            
        try:
            # 获取综合分析结果
            analysis_result = self.fundamental_analyzer.comprehensive_analysis(symbol)
            
            if analysis_result and 'overall_score' in analysis_result:
                return analysis_result['overall_score']
            else:
                logger.warning(f"股票 {symbol} 的基本面评分获取失败")
                return None
                
        except Exception as e:
            logger.error(f"获取股票 {symbol} 基本面评分失败: {e}")
            return None
    
    def get_valuation_metrics(self, symbol: str, use_cache: bool = True) -> Optional[Dict[str, float]]:
        """
        获取股票的估值指标。
        
        Args:
            symbol: 股票代码
            use_cache: 是否使用缓存
            
        Returns:
            Optional[Dict[str, float]]: 估值指标字典（包含PE、PB、PS等），如果未启用基本面分析或获取失败则返回None
        """
        if not self.enable_fundamental or not self.fundamental_analyzer:
            return None
            
        try:
            # 获取估值分析结果
            valuation_result = self.fundamental_analyzer.analyze_valuation(symbol)
            
            if valuation_result:
                return {
                    'pe_ratio': valuation_result.get('pe_ratio'),
                    'pb_ratio': valuation_result.get('pb_ratio'),
                    'ps_ratio': valuation_result.get('ps_ratio'),
                    'valuation_score': valuation_result.get('valuation_score')
                }
            else:
                logger.warning(f"股票 {symbol} 的估值指标获取失败")
                return None
                
        except Exception as e:
            logger.error(f"获取股票 {symbol} 估值指标失败: {e}")
            return None
    
    def clear_fundamental_cache(self):
        """
        清空基本面数据缓存。
        """
        self._fundamental_cache.clear()
        logger.info(f"交易者 {self.trader_id} 基本面数据缓存已清空")
    
    def is_fundamental_enabled(self) -> bool:
        """
        检查是否启用了基本面分析功能。
        
        Returns:
            bool: 是否启用基本面分析
        """
        return self.enable_fundamental and self.fundamental_analyzer is not None
