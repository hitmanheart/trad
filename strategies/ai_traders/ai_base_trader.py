import logging

from abc import ABC, abstractmethod
from typing import Any, Dict, Union

import pandas as pd

from stable_baselines3.common.base_class import BaseAlgorithm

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

    def save_model(self, path: str):
        """
        保存训练好的模型。
        """
        if self.model and hasattr(self.model, "save"):
            self.model.save(path)
            logger.info(f"Model for {self.trader_id} saved to {path}")
        else:
            logger.warning(f"Model for {self.trader_id} does not support saving or is not trained.")

    def load_model(self, path: str, model_cls: Any):
        """
        加载预训练的模型。
        """
        if model_cls and hasattr(model_cls, "load"):
            self.model = model_cls.load(path)
            self.is_trained = True
            logger.info(f"Model for {self.trader_id} loaded from {path}")
        else:
            logger.error(f"Model class {model_cls} does not support loading.")

    def run_full_cycle(self, **kwargs):
        """
        执行完整的交易流程：准备数据 -> 创建环境 -> 训练模型 -> 选择模型。
        """
        logger.info(f"Running full cycle for {self.trader_id}")
        data = self.prepare_data(**kwargs)
        self.create_environment(data, **kwargs)
        self.train_model(data, **kwargs)
        self.select_best_model(**kwargs)
        logger.info(f"Full cycle for {self.trader_id} completed.")
