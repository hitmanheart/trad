import logging

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional, Union

import pandas as pd

from stable_baselines3.common.base_class import BaseAlgorithm

from core.persistence.i_model_persistence import ModelNotFoundError, ModelPersistenceError
from core.persistence.model_persistence_factory import get_default_model_persistence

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

        # 初始化模型持久化器
        self._persistence = get_default_model_persistence()

        # 生成模型ID
        self._model_id = f"{self.trader_id}_{self.version}"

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

        # 准备元数据
        save_metadata = {
            "trader_id": self.trader_id,
            "trader_class": self.__class__.__name__,
            "version": self.version,
            "model_type": type(self.model).__name__,
            "is_trained": self.is_trained,
            "config": self.config,
        }

        if metadata:
            save_metadata.update(metadata)

        try:
            # 使用统一持久化接口保存
            result = self._persistence.save_model(model=self.model, model_id=save_id, metadata=save_metadata)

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
            # 检查模型是否存在
            if not self._persistence.exists(load_id):
                logger.warning(f"交易者 {self.trader_id} 的模型 {load_id} 不存在")
                return False

            # 加载模型
            self.model = self._persistence.load_model(model_id=load_id, model_class=model_cls)

            # 获取并验证元数据
            metadata = self._persistence.get_metadata(load_id)

            # 验证模型兼容性
            if metadata.get("trader_class") != self.__class__.__name__:
                logger.warning(
                    f"模型 {load_id} 的交易者类型 {metadata.get('trader_class')} "
                    f"与当前类型 {self.__class__.__name__} 不匹配"
                )

            self.is_trained = True
            logger.info(f"交易者 {self.trader_id} 模型加载成功: {load_id}")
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
            # 过滤条件：匹配trader_class
            filter_criteria = {"trader_class": self.__class__.__name__}

            all_models = self._persistence.list_models(filter_criteria)

            # 进一步过滤：匹配trader_id
            trader_models = {}
            for model_id, metadata in all_models.items():
                if metadata.get("metadata", {}).get("trader_id") == self.trader_id:
                    trader_models[model_id] = metadata

            return trader_models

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
            success = self._persistence.delete_model(delete_id)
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
            # 获取该交易者的所有模型
            trader_models = self.list_saved_models()

            if len(trader_models) <= keep_count:
                logger.info(f"交易者 {self.trader_id} 的模型数量 ({len(trader_models)}) 未超过保留数量 ({keep_count})")
                return 0

            # 按保存时间排序
            sorted_models = sorted(trader_models.items(), key=lambda x: x[1].get("saved_at", ""), reverse=True)

            # 删除多余的模型
            deleted_count = 0
            for model_id, _ in sorted_models[keep_count:]:
                try:
                    if self.delete_model(model_id):
                        deleted_count += 1
                except Exception as e:
                    logger.warning(f"清理模型 {model_id} 失败: {e}")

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
