import logging

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple, Union

import pandas as pd
import torch

from stable_baselines3.common.base_class import BaseAlgorithm
from torch import nn
from torch.utils.data import DataLoader

logger = logging.getLogger(__name__)


class TrainingMode(Enum):
    """训练模式枚举"""
    REINFORCEMENT_LEARNING = "rl"  # 强化学习模式
    SUPERVISED_LEARNING = "sl"     # 监督学习模式
    HYBRID = "hybrid"              # 混合模式


class ModelType(Enum):
    """模型类型枚举"""
    PYTORCH = "pytorch"            # PyTorch模型
    STABLE_BASELINES = "sb3"       # Stable-Baselines3模型
    CUSTOM = "custom"              # 自定义模型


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
    device: str = 'cpu'
    random_seed: Optional[int] = None
    custom_params: Dict[str, Any] = None

    def __post_init__(self):
        if self.custom_params is None:
            self.custom_params = {}


@dataclass
class TrainingResult:
    """训练结果"""
    success: bool
    model: Optional[Union[BaseAlgorithm, nn.Module]] = None
    metrics: Dict[str, Any] = None
    history: Dict[str, List[float]] = None
    model_path: Optional[str] = None
    metadata: Dict[str, Any] = None
    error_message: Optional[str] = None

    def __post_init__(self):
        if self.metrics is None:
            self.metrics = {}
        if self.history is None:
            self.history = {}
        if self.metadata is None:
            self.metadata = {}


class UnifiedTrainingEngine(ABC):
    """
    统一训练引擎基类，整合强化学习和监督学习的训练流程。
    
    这个类统一了BaseEnvTrader和news/ml/ModelTrainer的功能，
    提供标准化的训练接口，支持多种训练模式和模型类型。
    """

    def __init__(self, config: TrainingConfig, trader_id: str = None):
        """
        初始化统一训练引擎。

        Args:
            config: 训练配置
            trader_id: 交易员ID（可选）
        """
        self.config = config
        self.trader_id = trader_id or self.__class__.__name__
        self.model: Optional[Union[BaseAlgorithm, nn.Module]] = None
        self.environment = None
        self.is_trained = False
        self.training_history: Dict[str, List[float]] = {}
        
        # 设置随机种子
        if config.random_seed is not None:
            self._set_random_seed(config.random_seed)
            
        logger.info(f"初始化统一训练引擎: {self.trader_id}, 模式: {config.mode.value}")

    def _set_random_seed(self, seed: int):
        """设置随机种子以确保可重现性"""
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
    def prepare_training_data(self, **kwargs) -> Union[pd.DataFrame, Tuple[DataLoader, DataLoader]]:
        """
        准备训练数据。
        
        对于强化学习模式，返回DataFrame用于创建环境。
        对于监督学习模式，返回(train_loader, val_loader)元组。
        
        Returns:
            Union[pd.DataFrame, Tuple[DataLoader, DataLoader]]: 准备好的训练数据
        """
        pass

    @abstractmethod
    def create_model(self, **kwargs) -> Union[BaseAlgorithm, nn.Module]:
        """
        创建模型实例。
        
        根据配置的模型类型创建相应的模型。
        
        Returns:
            Union[BaseAlgorithm, nn.Module]: 创建的模型实例
        """
        pass

    def create_environment(self, data: pd.DataFrame, **kwargs):
        """
        创建训练环境（仅用于强化学习模式）。
        
        Args:
            data: 训练数据
        """
        if self.config.mode == TrainingMode.REINFORCEMENT_LEARNING:
            self.environment = self._create_rl_environment(data, **kwargs)
        else:
            logger.info(f"模式 {self.config.mode.value} 不需要创建环境")

    @abstractmethod
    def _create_rl_environment(self, data: pd.DataFrame, **kwargs):
        """
        创建强化学习环境的具体实现。
        子类需要实现此方法。
        """
        pass

    # ==================== 训练执行接口 ====================
    
    def train(self, **kwargs) -> TrainingResult:
        """
        执行统一训练流程。
        
        Returns:
            TrainingResult: 训练结果
        """
        try:
            logger.info(f"开始训练 {self.trader_id}，模式: {self.config.mode.value}")
            
            # 准备数据
            data = self.prepare_training_data(**kwargs)
            
            # 创建模型
            self.model = self.create_model(**kwargs)
            
            # 根据训练模式执行不同的训练逻辑
            if self.config.mode == TrainingMode.REINFORCEMENT_LEARNING:
                result = self._train_rl(data, **kwargs)
            elif self.config.mode == TrainingMode.SUPERVISED_LEARNING:
                result = self._train_sl(data, **kwargs)
            elif self.config.mode == TrainingMode.HYBRID:
                result = self._train_hybrid(data, **kwargs)
            else:
                raise ValueError(f"不支持的训练模式: {self.config.mode}")
            
            if result.success:
                self.is_trained = True
                self.training_history = result.history
                logger.info(f"训练完成: {self.trader_id}")
            else:
                logger.error(f"训练失败: {self.trader_id}, 错误: {result.error_message}")
            
            return result
            
        except Exception as e:
            error_msg = f"训练过程中发生异常: {str(e)}"
            logger.error(error_msg)
            return TrainingResult(
                success=False,
                error_message=error_msg
            )

    def _train_rl(self, data: pd.DataFrame, **kwargs) -> TrainingResult:
        """
        强化学习训练逻辑。
        
        Args:
            data: 训练数据
            
        Returns:
            TrainingResult: 训练结果
        """
        try:
            # 创建环境
            self.create_environment(data, **kwargs)
            
            if not self.environment:
                return TrainingResult(
                    success=False,
                    error_message="强化学习环境创建失败"
                )
            
            # 执行强化学习训练
            result = self._execute_rl_training(**kwargs)
            return result
            
        except Exception as e:
            return TrainingResult(
                success=False,
                error_message=f"强化学习训练失败: {str(e)}"
            )

    def _train_sl(self, data: Tuple[DataLoader, DataLoader], **kwargs) -> TrainingResult:
        """
        监督学习训练逻辑。
        
        Args:
            data: (train_loader, val_loader) 元组
            
        Returns:
            TrainingResult: 训练结果
        """
        try:
            train_loader, val_loader = data
            
            # 执行监督学习训练
            result = self._execute_sl_training(train_loader, val_loader, **kwargs)
            return result
            
        except Exception as e:
            return TrainingResult(
                success=False,
                error_message=f"监督学习训练失败: {str(e)}"
            )

    def _train_hybrid(self, data: Any, **kwargs) -> TrainingResult:
        """
        混合训练逻辑。
        子类可以重写此方法实现自定义的混合训练策略。
        
        Args:
            data: 训练数据
            
        Returns:
            TrainingResult: 训练结果
        """
        # 默认实现：先监督学习预训练，再强化学习微调
        logger.info("执行混合训练：监督学习预训练 + 强化学习微调")
        
        # 这里需要子类提供具体实现
        return TrainingResult(
            success=False,
            error_message="混合训练模式需要子类实现具体逻辑"
        )

    @abstractmethod
    def _execute_rl_training(self, **kwargs) -> TrainingResult:
        """
        执行强化学习训练的具体实现。
        子类必须实现此方法。
        """
        pass

    @abstractmethod
    def _execute_sl_training(self, train_loader: DataLoader, val_loader: DataLoader, **kwargs) -> TrainingResult:
        """
        执行监督学习训练的具体实现。
        子类必须实现此方法。
        """
        pass

    # ==================== 评估和预测接口 ====================
    
    @abstractmethod
    def evaluate(self, test_data: Any, **kwargs) -> Dict[str, float]:
        """
        评估模型性能。
        
        Args:
            test_data: 测试数据
            
        Returns:
            Dict[str, float]: 评估指标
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
    
    def get_model_info(self) -> Dict[str, Any]:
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
                "device": self.config.device
            }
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
        return (f"UnifiedTrainingEngine(trader_id={self.trader_id}, "
                f"mode={self.config.mode.value}, trained={self.is_trained})")

    def __repr__(self) -> str:
        return self.__str__()
