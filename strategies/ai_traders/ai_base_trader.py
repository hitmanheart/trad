import logging
from abc import ABC, abstractmethod
from typing import Any

import pandas as pd
from stable_baselines3.common.base_class import BaseAlgorithm

from core.persistence.i_model_persistence import ModelNotFoundError, ModelPersistenceError
from core.persistence.model_persistence_factory import get_default_model_persistence
from strategies.fundamental_analyzer import FundamentalAnalyzer

from .model_persistence_manager import get_model_persistence_manager

logger = logging.getLogger(__name__)


class BaseEnvTrader(ABC):
    """
    AI交易器的抽象基类，定义了统一接口和功能。
    """

    def __init__(self, config: dict[str, Any]):
        """
        初始化交易器。
        :param config: 包含交易器配置的字典。
        """
        self.config = config
        self.model: BaseAlgorithm | None = None
        self.env = None
        self.is_trained = False
        self.trader_id = config.get("trader_id", self.__class__.__name__)
        self.version = config.get("version", "1.0.0")

        # 初始化模型持久化器（异常安全）
        self._persistence = get_default_model_persistence()

        # 初始化集中模型管理器
        self._model_manager = get_model_persistence_manager()

        # 缓存模型ID
        self._model_id = f"{self.trader_id}_{self.version}"

        # 基本面分析开关，可复用，异常安全
        self.enable_fundamental = config.get("enable_fundamental", False)
        self.fundamental_analyzer = None
        self._fundamental_cache = {}  # 基本面数据缓存
        if self.enable_fundamental:
            try:
                # 初始化基本面分析器
                fundamental_config = config.get("fundamental_config", {})
                self.fundamental_analyzer = FundamentalAnalyzer(fundamental_config)
                logger.info(f"交易器 {self.trader_id} 已启用基本面分析功能")
            except Exception as e:
                logger.warning(
                    f"交易器 {self.trader_id} 基本面分析器初始化失败: {e}，将禁用基本面分析"
                )
                self.enable_fundamental = False
                self.fundamental_analyzer = None

    @abstractmethod
    def prepare_data(self, **kwargs) -> pd.DataFrame:
        """
        准备训练或预测所需的数据。
        子类必须实现此方法以加载、预处理各种数据。
        """
        pass

    @abstractmethod
    def create_environment(self, data: pd.DataFrame, **kwargs):
        """
        根据准备好的数据创建交易环境。
        子类必须实现此方法以定义特定交易环境。
        """
        pass

    @abstractmethod
    def train_model(self, data: pd.DataFrame, **kwargs) -> BaseAlgorithm | None:
        """
        训练交易模型。
        子类必须实现此方法以定义模型的训练流程。
        Returns:
            Union[BaseAlgorithm, None]: 训练好的强化学习模型，如果训练失败则返回None
        """
        pass

    @abstractmethod
    def predict(self, observation: Any, **kwargs) -> Any:
        """
        使用训练好的模型进行预测。
        子类必须实现此方法以定义预测流程。
        """
        pass

    def select_best_model(self, **kwargs) -> BaseAlgorithm | None:
        """
        评估并选择最佳模型。
        子类可以实现此方法以定义模型选择流程。
        默认实现为不执行任何选择。
        Returns:
            Union[BaseAlgorithm, None]: 选择的最佳模型，如果没有模型则返回None
        """
        logger.info(f"No model selection logic implemented for {self.trader_id}. Skipping.")
        if self.model:
            return self.model
        return None

    def save_model(
        self, model_id: str | None = None, metadata: dict[str, Any] | None = None
    ) -> str:
        """
        保存训练好的模型到集中存储系统。
        Args:
            model_id: 模型ID，可选，默认使用trader_id_version
            metadata: 额外的元数据

        Returns:
            str: 保存路径或标识符
        """
        if not self.model:
            raise ModelPersistenceError(f"交易器 {self.trader_id} 没有可保存的模型")

        # 使用提供的model_id或默认ID
        save_id = model_id or self._model_id

        try:
            # 使用集中模型管理器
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
                is_production=metadata.get("is_production", False) if metadata else False,
            )

            logger.info(f"交易器 {self.trader_id} 模型保存成功: {save_id}")
            return result

        except Exception as e:
            logger.error(f"交易器 {self.trader_id} 模型保存失败: {e}")
            raise ModelPersistenceError(f"模型保存失败: {e}") from e

    def load_model(self, model_id: str | None = None, model_cls: Any | None = None) -> bool:
        """
        从集中存储系统加载预训练的模型。
        Args:
            model_id: 模型ID，可选，默认使用trader_id_version
            model_cls: 模型类，可选，用于类型验证

        Returns:
            bool: 加载是否成功
        """
        # 使用提供的model_id或默认ID
        load_id = model_id or self._model_id

        try:
            # 使用集中模型管理器
            self.model, model_metadata = self._model_manager.load_model(
                model_id=load_id, model_class=model_cls
            )

            # 验证模型元数据
            if model_metadata.trainer_class != self.__class__.__name__:
                logger.warning(
                    f"模型 {load_id} 的交易器类名 {model_metadata.trainer_class} "
                    f"与当前类名 {self.__class__.__name__} 不匹配"
                )

            self.is_trained = True
            logger.info(
                f"交易器 {self.trader_id} 模型加载成功: {load_id} "
                f"(训练器: {model_metadata.trainer_id})"
            )
            return True

        except ModelNotFoundError:
            logger.warning(f"交易器 {self.trader_id} 的模型 {load_id} 未找到")
            return False
        except Exception as e:
            logger.error(f"交易器 {self.trader_id} 模型加载失败: {e}")
            return False

    def get_model_metadata(self, model_id: str | None = None) -> dict[str, Any] | None:
        """
        获取模型元数据。
        Args:
            model_id: 模型ID，可选，默认使用trader_id_version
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

    def list_saved_models(self) -> dict[str, dict[str, Any]]:
        """
        列出该交易器的所有已保存模型。
        Returns:
            Dict[str, Dict[str, Any]]: 模型ID到元数据的映射
        """
        try:
            # 使用集中模型管理器
            models_metadata = self._model_manager.list_models(trainer_id=self.trader_id)

            return {
                model_id: {
                    "trainer_id": metadata.trainer_id,
                    "trainer_class": metadata.trainer_class,
                    "training_config": metadata.training_config,
                    "training_metrics": metadata.training_metrics,
                    "training_history": metadata.training_history,
                    "validation_metrics": metadata.validation_metrics,
                    "test_metrics": metadata.test_metrics,
                    "tags": metadata.tags,
                    "description": metadata.description,
                    "is_production": metadata.is_production,
                    "created_at": metadata.created_at,
                    "updated_at": metadata.updated_at,
                }
                for model_id, metadata in models_metadata.items()
            }

        except Exception as e:
            logger.error(f"列出已保存模型失败: {e}")
            return {}

    def delete_model(self, model_id: str | None = None) -> bool:
        """
        删除已保存的模型。
        Args:
            model_id: 模型ID，可选，默认使用trader_id_version
        Returns:
            bool: 删除是否成功
        """
        delete_id = model_id or self._model_id

        try:
            # 使用集中模型管理器
            success = self._model_manager.delete_model(model_id=delete_id)
            if success:
                logger.info(f"交易器 {self.trader_id} 模型删除成功: {delete_id}")
            else:
                logger.warning(f"交易器 {self.trader_id} 模型删除失败或模型不存在: {delete_id}")
            return success

        except Exception as e:
            logger.error(f"交易器 {self.trader_id} 模型删除失败: {e}")
            return False

    def get_training_status(self) -> dict[str, Any]:
        """
        获取训练状态信息。
        Returns:
            Dict[str, Any]: 训练状态信息
        """
        return {
            "trader_id": self.trader_id,
            "is_trained": self.is_trained,
            "model_id": self._model_id if self.is_trained else None,
            "enable_fundamental": self.enable_fundamental,
            "fundamental_analyzer_available": self.fundamental_analyzer is not None,
        }

    def get_config_summary(self) -> dict[str, Any]:
        """
        获取配置摘要信息。
        Returns:
            Dict[str, Any]: 配置摘要信息
        """
        return {
            "trader_id": self.trader_id,
            "version": self.version,
            "model_id": self._model_id,
            "enable_fundamental": self.enable_fundamental,
            "config_keys": list(self.config.keys()),
        }
