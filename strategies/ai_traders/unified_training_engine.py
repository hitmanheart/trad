import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import pandas as pd
import torch
from stable_baselines3.common.base_class import BaseAlgorithm
from torch import nn
from torch.utils.data import DataLoader

logger = logging.getLogger(__name__)


class TrainingMode(Enum):
    """训练模式枚举"""

    REINFORCEMENT_LEARNING = "rl"  # 强化学习模式
    SUPERVISED_LEARNING = "sl"  # 监督学习模式
    HYBRID = "hybrid"  # 混合模式


class ModelType(Enum):
    """模型类型枚举"""

    PYTORCH = "pytorch"  # PyTorch模型
    STABLE_BASELINES = "sb3"  # Stable-Baselines3模型
    CUSTOM = "custom"  # 自定义模型
    NEURAL_NETWORK = "neural_network"  # 神经网络模型

    @classmethod
    def from_string(cls, value: str) -> "ModelType":
        """从字符串创建ModelType实例

        Args:
            value: 模型类型字符串

        Returns:
            ModelType: 对应的枚举值

        Raises:
            ValueError: 当输入的字符串不匹配任何枚举值时
        """
        # 标准化输入：转小写并处理常见别名
        normalized_value = value.lower().strip()

        # 直接匹配枚举值
        for model_type in cls:
            if model_type.value == normalized_value:
                return model_type

        # 处理常见别名
        alias_mapping = {
            "rl": cls.STABLE_BASELINES,  # 强化学习默认使用SB3
            "reinforcement_learning": cls.STABLE_BASELINES,
            "nn": cls.NEURAL_NETWORK,
            "neural": cls.NEURAL_NETWORK,
            "torch": cls.PYTORCH,
        }

        if normalized_value in alias_mapping:
            return alias_mapping[normalized_value]

        # 如果都不匹配，抛出异常
        valid_values = [mt.value for mt in cls] + list(alias_mapping.keys())
        raise ValueError(f"无效的模型类型: '{value}'. 有效值: {valid_values}")


@dataclass
class TrainingConfig:
    """统一训练配置"""

    mode: TrainingMode
    model_type: ModelType
    epochs: int = 100
    batch_size: int = 32
    learning_rate: float = 0.001
    validation_split: float = 0.2
    early_stopping_patience: int = 10
    save_best_model: bool = True
    device: str = "cpu"
    random_seed: int | None = None
    custom_params: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.custom_params is None:
            self.custom_params = {}


@dataclass
class TrainingResult:
    """训练结果"""

    success: bool
    model: BaseAlgorithm | nn.Module | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    history: dict[str, list[float]] = field(default_factory=dict)
    model_path: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    error_message: str | None = None


class UnifiedTrainingEngine(ABC):
    """
    统一训练引擎抽象类，支持强化学习和监督学习的训练流程。
    这个类继承了BaseEnvTrader和news/ml/ModelTrainer的功能，
    提供了统一的训练接口和多种训练模式的支持。
    """

    def __init__(self, config: TrainingConfig, trader_id: str | None = None):
        """
        初始化统一训练引擎。
        Args:
            config: 训练配置
            trader_id: 交易ID，可选
        """
        self.config = config
        self.trader_id = trader_id or self.__class__.__name__
        self.model: BaseAlgorithm | nn.Module | None = None
        self.environment = None
        self.is_trained = False
        self.training_history: dict[str, list[float]] = {}

        # 设置随机种子
        if config.random_seed is not None:
            self._set_random_seed(config.random_seed)

        logger.info(f"初始化统一训练引擎: {self.trader_id}, 模式: {config.mode.value}")

    def _set_random_seed(self, seed: int):
        """设置随机种子以确保结果可重现"""
        import random

        import numpy as np

        random.seed(seed)
        np.random.seed(seed)
        if torch.cuda.is_available():
            torch.manual_seed(seed)
            torch.cuda.manual_seed(seed)
            torch.cuda.manual_seed_all(seed)

    # ==================== 数据准备接口 ====================

    @abstractmethod
    def prepare_training_data(self, **kwargs) -> pd.DataFrame | tuple[DataLoader, DataLoader]:
        """
        准备训练数据。
        对于强化学习模式，返回DataFrame用于构建环境。
        对于监督学习模式，返回(train_loader, val_loader)元组。
        Returns:
            Union[pd.DataFrame, Tuple[DataLoader, DataLoader]]: 准备好的训练数据
        """
        pass

    @abstractmethod
    def create_model(self, **kwargs) -> BaseAlgorithm | nn.Module:
        """
        构建模型实例。
        根据配置的模型类型来构建相应的模型。
        Returns:
            Union[BaseAlgorithm, nn.Module]: 构建的模型实例
        """
        pass

    def create_environment(self, data: pd.DataFrame, **kwargs):
        """
        构建训练环境，用于强化学习模式。
        Args:
            data: 训练数据
        """
        if self.config.mode == TrainingMode.REINFORCEMENT_LEARNING:
            self.environment = self._create_rl_environment(data, **kwargs)
        else:
            logger.info(f"模式 {self.config.mode.value} 无需构建环境")

    @abstractmethod
    def _create_rl_environment(self, data: pd.DataFrame, **kwargs):
        """
        构建强化学习环境的抽象方法。
        子类需要实现此方法。
        """
        pass

    # ==================== 训练执行接口 ====================

    def train(self, **kwargs) -> TrainingResult:
        """
        统一训练入口，根据配置的训练模式执行相应的训练流程。

        Returns:
            TrainingResult: 训练结果
        """
        try:
            logger.info(f"开始训练 {self.trader_id}，模式: {self.config.mode.value}")

            # 准备训练数据
            data = self.prepare_training_data(**kwargs)

            # 根据训练模式执行相应的训练流程
            if self.config.mode == TrainingMode.REINFORCEMENT_LEARNING:
                if not isinstance(data, pd.DataFrame):
                    raise ValueError("强化学习模式需要DataFrame格式的数据")
                result = self._train_rl(data, **kwargs)
            elif self.config.mode == TrainingMode.SUPERVISED_LEARNING:
                if not isinstance(data, tuple) or len(data) != 2:
                    raise ValueError("监督学习模式需要(train_loader, val_loader)格式的数据")
                result = self._train_sl(data, **kwargs)
            elif self.config.mode == TrainingMode.HYBRID:
                result = self._train_hybrid(data, **kwargs)
            else:
                raise ValueError(f"不支持的训练模式: {self.config.mode}")

            if result.success:
                self.is_trained = True
                self.model = result.model
                logger.info(f"训练完成: {self.trader_id}")
            else:
                logger.error(f"训练失败: {self.trader_id}, 错误: {result.error_message}")

            return result

        except Exception as e:
            error_msg = f"训练过程中发生异常: {str(e)}"
            logger.error(error_msg, exc_info=True)
            return TrainingResult(success=False, error_message=error_msg)

    def _train_rl(self, data: pd.DataFrame, **kwargs) -> TrainingResult:
        """
        强化学习训练流程
        """
        try:
            logger.info("执行强化学习训练")

            # 创建环境
            self.create_environment(data, **kwargs)
            if self.environment is None:
                return TrainingResult(success=False, error_message="环境创建失败")

            # 创建模型
            if self.model is None:
                self.model = self.create_model(**kwargs)

            # 执行强化学习训练
            return self._execute_rl_training(**kwargs)

        except Exception as e:
            error_msg = f"强化学习训练失败: {str(e)}"
            logger.error(error_msg, exc_info=True)
            return TrainingResult(success=False, error_message=error_msg)

    def _train_sl(self, data: tuple[DataLoader, DataLoader], **kwargs) -> TrainingResult:
        """
        监督学习训练流程
        """
        try:
            logger.info("执行监督学习训练")

            train_loader, val_loader = data

            # 创建模型
            if self.model is None:
                self.model = self.create_model(**kwargs)

            # 执行监督学习训练
            return self._execute_sl_training(train_loader, val_loader, **kwargs)

        except Exception as e:
            error_msg = f"监督学习训练失败: {str(e)}"
            logger.error(error_msg, exc_info=True)
            return TrainingResult(success=False, error_message=error_msg)

    def _train_hybrid(self, data: Any, **kwargs) -> TrainingResult:
        """
        混合训练流程：监督学习预训练 + 强化学习微调
        """
        try:
            logger.info("执行混合训练：监督学习预训练 + 强化学习微调")

            # 第一阶段：监督学习预训练
            if isinstance(data, tuple) and len(data) == 2:
                sl_result = self._train_sl(data, **kwargs)
                if not sl_result.success:
                    return sl_result

                # 第二阶段：强化学习微调
                # 需要从监督学习数据中提取DataFrame用于RL
                rl_data = self._extract_rl_data_from_sl(data, **kwargs)
                if rl_data is not None:
                    rl_result = self._train_rl(rl_data, **kwargs)
                    if rl_result.success:
                        # 合并训练结果
                        combined_metrics = {**sl_result.metrics, **rl_result.metrics}
                        combined_history = {**sl_result.history, **rl_result.history}
                        return TrainingResult(
                            success=True,
                            model=rl_result.model,  # 使用RL微调后的模型
                            metrics=combined_metrics,
                            history=combined_history,
                            metadata={"sl_result": sl_result, "rl_result": rl_result},
                        )
                    else:
                        # RL失败，返回SL结果
                        logger.warning("强化学习微调失败，返回监督学习结果")
                        return sl_result
                else:
                    logger.warning("无法从监督学习数据中提取RL数据，仅使用监督学习结果")
                    return sl_result
            else:
                return TrainingResult(
                    success=False, error_message="混合训练模式需要监督学习格式的数据"
                )

        except Exception as e:
            error_msg = f"混合训练失败: {str(e)}"
            logger.error(error_msg, exc_info=True)
            return TrainingResult(success=False, error_message=error_msg)

    def _extract_rl_data_from_sl(
        self, sl_data: tuple[DataLoader, DataLoader], **kwargs
    ) -> pd.DataFrame | None:
        """
        从监督学习数据中提取强化学习所需的DataFrame数据
        子类可以重写此方法以实现特定的数据转换逻辑
        """
        logger.info("从监督学习数据中提取强化学习数据（默认实现返回None）")
        return None

    @abstractmethod
    def _execute_rl_training(self, **kwargs) -> TrainingResult:
        """
        执行强化学习训练的抽象方法。
        子类必须实现此方法。
        """
        pass

    @abstractmethod
    def _execute_sl_training(
        self, train_loader: DataLoader, val_loader: DataLoader, **kwargs
    ) -> TrainingResult:
        """
        执行监督学习训练的抽象方法。
        子类必须实现此方法。
        """
        pass

    # ==================== 评估预测接口 ====================

    @abstractmethod
    def evaluate(self, test_data: Any, **kwargs) -> dict[str, float]:
        """
        评估模型性能。
        Args:
            test_data: 测试数据

        Returns:
            Dict[str, float]: 评估结果
        """
        pass

    @abstractmethod
    def predict(self, input_data: Any, **kwargs) -> Any:
        """
        使用训练好的模型进行预测。
        Args:
            input_data: 输入数据

        Returns:
            Any: 预测结果
        """
        pass

    # ==================== 模型管理接口 ====================

    def save_model(self, model_path: str, **kwargs) -> bool:
        """
        保存训练好的模型
        Args:
            model_path: 模型保存路径
        Returns:
            bool: 保存是否成功
        """
        try:
            if self.model is None:
                logger.error("没有可保存的模型")
                return False

            if isinstance(self.model, nn.Module):
                # PyTorch模型
                torch.save(
                    {
                        "model_state_dict": self.model.state_dict(),
                        "config": self.config,
                        "trader_id": self.trader_id,
                        "training_history": self.training_history,
                    },
                    model_path,
                )
            elif hasattr(self.model, "save"):
                # Stable-Baselines3模型
                self.model.save(model_path)
            else:
                logger.error(f"不支持的模型类型: {type(self.model)}")
                return False

            logger.info(f"模型已保存到: {model_path}")
            return True

        except Exception as e:
            logger.error(f"保存模型失败: {str(e)}", exc_info=True)
            return False

    def load_model(self, model_path: str, **kwargs) -> bool:
        """
        加载训练好的模型
        Args:
            model_path: 模型路径
        Returns:
            bool: 加载是否成功
        """
        try:
            if self.config.model_type == ModelType.PYTORCH:
                # PyTorch模型
                checkpoint = torch.load(model_path, map_location=self.config.device)
                if self.model is None:
                    self.model = self.create_model(**kwargs)
                self.model.load_state_dict(checkpoint["model_state_dict"])
                self.training_history = checkpoint.get("training_history", {})
            elif self.config.model_type == ModelType.STABLE_BASELINES:
                # Stable-Baselines3模型
                from stable_baselines3 import PPO

                model_class = kwargs.get("model_class", PPO)
                self.model = model_class.load(model_path)
            else:
                logger.error(f"不支持的模型类型: {self.config.model_type}")
                return False

            self.is_trained = True
            logger.info(f"模型已从 {model_path} 加载")
            return True

        except Exception as e:
            logger.error(f"加载模型失败: {str(e)}", exc_info=True)
            return False

    def get_model_info(self) -> dict[str, Any]:
        """
        获取模型信息。
        Returns:
            Dict[str, Any]: 模型信息
        """
        return {
            "trader_id": self.trader_id,
            "model_type": self.config.model_type.value,
            "training_mode": self.config.mode.value,
            "is_trained": self.is_trained,
            "model_class": type(self.model).__name__ if self.model else None,
            "config": {
                "epochs": self.config.epochs,
                "batch_size": self.config.batch_size,
                "learning_rate": self.config.learning_rate,
                "device": self.config.device,
            },
        }

    def reset(self):
        """
        重置训练引擎状态。
        """
        self.model = None
        self.environment = None
        self.is_trained = False
        self.training_history = {}
        logger.info(f"训练引擎 {self.trader_id} 已重置")

    def __str__(self) -> str:
        return (
            f"UnifiedTrainingEngine(trader_id={self.trader_id}, "
            f"mode={self.config.mode.value}, trained={self.is_trained})"
        )

    def __repr__(self) -> str:
        return self.__str__()
