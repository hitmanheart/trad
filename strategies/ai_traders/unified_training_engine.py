"""统一训练引擎 - 多算法训练支持

提供统一的训练接口，支持多种机器学习算法：
- 强化学习算法 (PPO, SAC, DQN等)
- 监督学习算法
- 混合学习算法
- 迁移学习算法
"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

import numpy as np
import pandas as pd

# torch / stable_baselines3 属于训练域可选依赖：
# - 在“只跑交易计划生成/治理/CI 单测”的环境里可能缺失；
# - 缺失时允许 import 通过（不阻断非训练链路），真正训练时再显式失败并提示安装依赖。
try:  # pragma: no cover - optional external dependency
    import torch  # type: ignore
except Exception:  # pragma: no cover
    torch = None  # type: ignore[assignment]

try:  # pragma: no cover - optional external dependency
    from stable_baselines3.common.base_class import BaseAlgorithm
except Exception:  # pragma: no cover
    BaseAlgorithm = Any  # type: ignore[assignment]

try:  # pragma: no cover - optional external dependency
    from torch import nn  # type: ignore
    from torch.utils.data import DataLoader  # type: ignore
except Exception:  # pragma: no cover
    nn = None  # type: ignore[assignment]
    DataLoader = Any  # type: ignore[assignment]

from share.contracts.training_contracts import TrainingResult

# Migrated to share.types.training_types - 2024-12-19
from share.types.training_types import ModelType
from share.utils.trace_utils import generate_trace_id

# Backward compatibility imports

logger = logging.getLogger(__name__)

# Supervised training data can be provided either as torch DataLoaders or as
# pre-split pandas DataFrames (some legacy engines return (features, labels)).
SupervisedTrainingData = (
    tuple[Any, Any] | tuple[pd.DataFrame, pd.DataFrame]
)


def _audit_log(event: str, *, trace_id: str, data: dict[str, Any] | None = None) -> None:
    """训练域内审计日志（最小实现）：不依赖 zinfra.audit，保持零下游依赖。"""
    payload = {"trace_id": trace_id, "event": event, **(data or {})}
    logger.info("audit:%s", event, extra=payload)


class TrainingMode(Enum):
    """训练模式枚举"""

    REINFORCEMENT_LEARNING = "rl"  # 强化学习模式
    SUPERVISED_LEARNING = "sl"  # 监督学习模式
    HYBRID = "hybrid"  # 混合模式

    @classmethod
    def from_string(cls, value: str) -> "TrainingMode":
        """从字符串创建 TrainingMode 实例"""
        # 标准化输入：转小写并处理常见别名
        normalized_value = value.lower().strip()

        for mode in cls:
            if mode.value == normalized_value:
                return mode
        alias_mapping = {
            "rl": cls.REINFORCEMENT_LEARNING,
            "reinforcement_learning": cls.REINFORCEMENT_LEARNING,
            "sl": cls.SUPERVISED_LEARNING,
            "supervised": cls.SUPERVISED_LEARNING,
            "hybrid": cls.HYBRID,
        }
        if normalized_value in alias_mapping:
            return alias_mapping[normalized_value]

        # 如果都不匹配，抛出异常
        valid_values = [mt.value for mt in cls] + list(alias_mapping.keys())
        raise ValueError(f"无效的训练模式: '{value}'. 有效值: {valid_values}")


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




class UnifiedTrainingEngine(ABC):
    """统一训练引擎抽象类，支持强化学习和监督学习的训练流程。
    这个类继承了BaseEnvTrader和news/ml/ModelTrainer的功能，
    提供了统一的训练接口和多种训练模式的支持。
    """

    def __init__(self, config: TrainingConfig, trader_id: str | None = None):
        """初始化统一训练引擎。
        Args:
            config: 训练配置
            trader_id: 交易ID，可选
        """
        # 验证config参数
        if config is None:
            raise TypeError("config参数不能为None，必须提供有效的TrainingConfig实例")

        if not isinstance(config, TrainingConfig):
            # Compatibility adapter: accept contract-style TrainingConfig (share.contracts)
            # and coerce to the local TrainingConfig dataclass used by training engines.
            mode_value = getattr(config, "mode", None)
            if mode_value is None:
                mode_value = getattr(config, "training_mode", None)
            raw_mode = str(getattr(mode_value, "value", mode_value)).lower()
            if "reinforcement" in raw_mode or raw_mode in ("rl",):
                mode = TrainingMode.REINFORCEMENT_LEARNING
            elif "supervised" in raw_mode or raw_mode in ("sl",):
                mode = TrainingMode.SUPERVISED_LEARNING
            else:
                mode = TrainingMode.HYBRID

            model_type = getattr(config, "model_type", None)
            if model_type is None:
                model_type = ModelType.NEURAL_NETWORK
            elif isinstance(model_type, str):
                try:
                    model_type = ModelType(model_type)
                except Exception:
                    model_type = ModelType.NEURAL_NETWORK

            random_seed = getattr(config, "random_seed", None)
            if random_seed is None:
                random_seed = getattr(config, "seed", None)

            config = TrainingConfig(
                mode=mode,
                model_type=model_type,
                epochs=int(getattr(config, "epochs", 100) or 100),
                batch_size=int(getattr(config, "batch_size", 32) or 32),
                learning_rate=float(getattr(config, "learning_rate", 0.001) or 0.001),
                validation_split=float(getattr(config, "validation_split", 0.2) or 0.2),
                device=str(getattr(config, "device", "cpu") or "cpu"),
                random_seed=int(random_seed) if random_seed is not None else None,
                custom_params=dict(getattr(config, "custom_params", {}) or {}),
            )

        if not isinstance(config, TrainingConfig):
            raise TypeError(f"config参数必须是TrainingConfig类型，实际类型: {type(config)}")

        self.config = config
        self.trader_id = trader_id or self.__class__.__name__
        if not hasattr(self, "service_name"):
            self.service_name = self.__class__.__name__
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

        random.seed(seed)
        np.random.seed(seed)
        if torch.cuda.is_available():
            torch.manual_seed(seed)
            torch.cuda.manual_seed(seed)
            torch.cuda.manual_seed_all(seed)

    # ==================== 数据准备接口 ====================

    @abstractmethod
    def prepare_training_data(
        self, **kwargs
    ) -> pd.DataFrame | SupervisedTrainingData:
        """准备训练数据。
        对于强化学习模式，返回DataFrame用于构建环境。
        对于监督学习模式，返回(train_loader, val_loader)元组。
        Returns:
            Union[pd.DataFrame, Tuple[DataLoader, DataLoader]]: 准备好的训练数据
        """

    def _get_base_training_data(self, **kwargs) -> pd.DataFrame:
        """Hook for engines to pull their own base dataset.

        Contract tests patch this method to provide deterministic data.

        Legacy callers often pass `data=...` (e.g. Trader.train(data=...)).
        For backward compatibility, this default implementation accepts either:
        - `raw_data`: canonical name for training engines
        - `data`: legacy alias used by some traders/tests
        """
        raw_data = kwargs.get("raw_data")
        if raw_data is None:
            raw_data = kwargs.get("data")

        if raw_data is None:
            raise RuntimeError(
                "raw_data (or data) is required unless _get_base_training_data is implemented",
            )

        return raw_data

    @abstractmethod
    def create_model(self, **kwargs) -> BaseAlgorithm | nn.Module:
        """构建模型实例。
        根据配置的模型类型来构建相应的模型。
        Returns:
            Union[BaseAlgorithm, nn.Module]: 构建的模型实例
        """

    def create_environment(self, data: pd.DataFrame, **kwargs):
        """构建训练环境，用于强化学习模式。
        Args:
            data: 训练数据
        """
        if self.config.mode == TrainingMode.REINFORCEMENT_LEARNING:
            self.environment = self._create_rl_environment(data, **kwargs)
        else:
            logger.info(f"模式 {self.config.mode.value} 无需构建环境")

    @abstractmethod
    def _create_rl_environment(self, data: pd.DataFrame, **kwargs):
        """构建强化学习环境（统一实现，使用角色默认参数）

        子类通过重写 _get_rl_environment_defaults() 提供角色特定的默认参数

        Args:
            data: 市场数据
            **kwargs: 额外参数（可覆盖默认值）

        Returns:
            创建的RL环境实例
        """
        from share.contracts.rl_environment_contracts import RLEnvironmentConfig, RLEnvironmentType

        # 获取角色默认值
        defaults = self._get_rl_environment_defaults()

        # 创建RL环境配置（kwargs 覆盖默认值）
        config = RLEnvironmentConfig(
            env_type=RLEnvironmentType.TRADING,
            market_data=data,
            initial_capital=kwargs.get("initial_capital", defaults["initial_capital"]),
            lookback_window=kwargs.get("lookback_window", defaults["lookback_window"]),
            max_position=kwargs.get("max_position", defaults["max_position"]),
            transaction_cost=kwargs.get("transaction_cost", defaults["transaction_cost"]),
            features=kwargs.get("features", defaults["features"]),
            reward_scaling=kwargs.get("reward_scaling", defaults["reward_scaling"]),
            action_space_type=kwargs.get("action_space_type", defaults["action_space_type"]),
            custom_params={
                "trader_type": defaults.get("trader_type", "generic"),
                **defaults.get("custom_params", {}),
                **kwargs.get("custom_params", {}),
            },
        )

        # 训练域不允许依赖 zcore 实现层的环境工厂：必须通过外部注入创建环境
        env_factory = getattr(self, "_rl_environment_factory", None)
        if env_factory is None:
            raise RuntimeError(
                "RL environment factory is not injected; "
                "pass a callable via UnifiedTrainingEngine.set_rl_environment_factory()."
            )
        environment = env_factory(config)

        logger.info(
            f"{self.__class__.__name__} RL环境创建成功，数据长度: {len(data)}, "
            f"回溯窗口: {config.lookback_window}"
        )
        return environment

    def set_rl_environment_factory(self, factory) -> None:
        """注入 RL 环境工厂（B4：训练域仅持有 callable，不依赖实现层）。"""
        if factory is None or not callable(factory):
            raise ValueError("factory must be a callable")
        self._rl_environment_factory = factory

    # ==================== 训练执行接口 ====================

    def train(self, **kwargs) -> TrainingResult:
        """统一训练入口，根据配置的训练模式执行相应的训练流程。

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
            error_msg = f"训练过程中发生异常: {e!s}"
            logger.error(error_msg, exc_info=True)
            return TrainingResult(success=False, error_message=error_msg)

    def _train_rl(self, data: pd.DataFrame, **kwargs) -> TrainingResult:
        """强化学习训练流程"""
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
            #
            # 兼容：部分角色引擎覆盖 _execute_rl_training(config, **kwargs) 并在 kwargs
            # 中读取训练数据（key 为 data）。这里统一补齐 config/data，避免签名不匹配。
            return self._execute_rl_training(config=self.config, data=data, **kwargs)

        except Exception as e:
            error_msg = f"强化学习训练失败: {e!s}"
            logger.error(error_msg, exc_info=True)
            return TrainingResult(success=False, error_message=error_msg)

    def _train_sl(self, data: SupervisedTrainingData, **kwargs) -> TrainingResult:
        """监督学习训练流程"""
        try:
            logger.info("执行监督学习训练")

            train_loader, val_loader = data

            # 创建模型
            if self.model is None:
                self.model = self.create_model(**kwargs)

            # 执行监督学习训练
            return self._execute_sl_training(train_loader, val_loader, **kwargs)

        except Exception as e:
            error_msg = f"监督学习训练失败: {e!s}"
            logger.error(error_msg, exc_info=True)
            return TrainingResult(success=False, error_message=error_msg)

    def _train_hybrid(self, data: Any, **kwargs) -> TrainingResult:
        """混合训练流程：监督学习预训练 + 强化学习微调"""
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
                    # RL失败，返回SL结果
                    logger.warning("强化学习微调失败，返回监督学习结果")
                    return sl_result
                logger.warning("无法从监督学习数据中提取RL数据，仅使用监督学习结果")
                return sl_result
            return TrainingResult(
                success=False,
                error_message="混合训练模式需要监督学习格式的数据",
            )

        except Exception as e:
            error_msg = f"混合训练失败: {e!s}"
            logger.error(error_msg, exc_info=True)
            return TrainingResult(success=False, error_message=error_msg)

    def _extract_rl_data_from_sl(
        self,
        sl_data: tuple[DataLoader, DataLoader],
        **kwargs,
    ) -> pd.DataFrame | None:
        """从监督学习数据中提取强化学习所需的DataFrame数据
        子类可以重写此方法以实现特定的数据转换逻辑
        """
        logger.info("从监督学习数据中提取强化学习数据（默认实现返回None）")
        return None

    @abstractmethod
    def _execute_rl_training(self, **kwargs) -> TrainingResult:
        """执行强化学习训练的抽象方法。
        子类必须实现此方法。
        """

    @abstractmethod
    def _execute_sl_training(
        self,
        train_loader: DataLoader[Any] | pd.DataFrame,
        val_loader: DataLoader[Any] | pd.DataFrame,
        **kwargs,
    ) -> TrainingResult:
        """执行监督学习训练的抽象方法。
        子类必须实现此方法。
        """

    # ==================== 评估预测接口 ====================

    @abstractmethod
    def evaluate(self, test_data: Any, **kwargs) -> dict[str, float]:
        """评估模型性能。
        Args:
            test_data: 测试数据

        Returns:
            Dict[str, float]: 评估结果

        """

    @abstractmethod
    def predict(self, input_data: Any, **kwargs) -> Any:
        """使用训练好的模型进行预测。
        Args:
            input_data: 输入数据

        Returns:
            Any: 预测结果

        """

    # ==================== 模型管理接口 ====================

    def save_model(self, model_path: str, **kwargs) -> bool:
        """保存训练好的模型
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
            logger.error(f"保存模型失败: {e!s}", exc_info=True)
            return False

    def load_model(self, model_path: str, **kwargs) -> bool:
        """加载训练好的模型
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
                if hasattr(self.model, "load_state_dict") and isinstance(checkpoint, dict):
                    self.model.load_state_dict(checkpoint.get("model_state_dict", checkpoint))
                self.training_history = checkpoint.get("training_history", {}) if isinstance(checkpoint, dict) else {}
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
            logger.error(f"加载模型失败: {e!s}", exc_info=True)
            return False

    def get_model_info(self) -> dict[str, Any]:
        """获取模型信息。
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
        """重置训练引擎状态。"""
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

    # ==================== 治理功能接口 ====================

    def _perform_health_check(self) -> dict[str, Any]:
        """执行治理健康检查逻辑（统一实现）

        Returns:
            Dict[str, Any]: 健康检查结果
        """

        service_name = getattr(self, "service_name", self.__class__.__name__)
        health_info: dict[str, Any] = {
            "status": "healthy",
            "check_time": datetime.now().isoformat(),
            "service_name": service_name,
            "details": {},
        }

        try:
            # 检查模型持久化
            if getattr(self, "model_persistence", None):
                health_info["details"]["model_persistence"] = "available"
            else:
                health_info["details"]["model_persistence"] = "unavailable"
                health_info["status"] = "degraded"

            # 检查配置
            if getattr(self, "config", None):
                health_info["details"]["config"] = "loaded"
            else:
                health_info["details"]["config"] = "missing"
                health_info["status"] = "degraded"

            # 审计日志
            audit_operation = getattr(self, "audit_operation", None)
            if callable(audit_operation):
                audit_operation(
                    operation="health_check",
                    result="completed",
                    data={
                        "status": health_info["status"],
                        "details": health_info["details"],
                    },
                )

            logger.info(f"健康检查完成: {service_name}, 状态: {health_info['status']}")
            return health_info

        except Exception as e:
            logger.error(f"健康检查失败: {e}", exc_info=True)
            health_info["status"] = "unhealthy"
            health_info["details"]["error"] = str(e)
            return health_info

    def _perform_shutdown(self):
        """执行治理的关闭逻辑（统一实现）"""
        audit_operation = getattr(self, "audit_operation", None)
        audit_exception = getattr(self, "audit_exception", None)
        service_name = getattr(self, "service_name", self.__class__.__name__)

        try:
            if callable(audit_operation):
                audit_operation(
                    operation="shutdown_start",
                    result="initiated",
                    data={"service_name": service_name},
                )

            # 清理模型持久化资源
            if hasattr(self, "model_persistence") and self.model_persistence:
                pass  # 模型持久化资源清理（如需要）

            # 清理配置
            if hasattr(self, "config"):
                self.config = None

            if callable(audit_operation):
                audit_operation(
                    operation="shutdown_complete",
                    result="success",
                    data={"service_name": service_name},
                )

            logger.info(f"服务关闭完成: {service_name}")

        except Exception as e:
            logger.error(f"关闭服务时发生错误: {e}", exc_info=True)
            if callable(audit_exception):
                audit_exception(
                    operation="shutdown",
                    error=str(e),
                    data={"service_name": service_name},
                )

    # ==================== 监督学习参数提取接口 ====================

    def _extract_sl_params(self, config: TrainingConfig) -> dict[str, Any]:
        """从统一配置中提取监督学习参数（统一实现）

        Args:
            config: 统一训练配置

        Returns:
            Dict[str, Any]: 监督学习专用参数
        """
        trace_id = generate_trace_id()
        service_name = getattr(self, "service_name", self.__class__.__name__)

        logger.debug(
            "开始提取监督学习参数",
            extra={
                "trace_id": trace_id,
                "service_name": service_name,
                "training_mode": "sl",
                "optimizer": getattr(config, "optimizer", "adam"),
                "epochs": config.epochs,
            },
        )

        # 基础参数
        optimizer_name = str(getattr(config, "optimizer", "adam"))
        loss_name = str(getattr(config, "loss_function", "mse"))
        sl_params = {
            "optimizer": optimizer_name,
            "learning_rate": config.learning_rate,
            "batch_size": getattr(config, "batch_size", 32),
            "epochs": config.epochs,
            "loss_function": loss_name,
            "early_stopping": getattr(config, "early_stopping", True),
            "patience": getattr(config, "patience", 10),
            "min_delta": getattr(config, "min_delta", 0.001),
            "validation_split": getattr(config, "validation_split", 0.2),
        }

        # 从 sl_params 字段中提取额外参数
        if hasattr(config, "sl_params") and config.sl_params:
            sl_params.update(config.sl_params)

        # 优化器特定参数
        optimizer_lower = optimizer_name.lower()
        if optimizer_lower == "adam":
            sl_params.setdefault("beta1", 0.9)
            sl_params.setdefault("beta2", 0.999)
            sl_params.setdefault("eps", 1e-8)
            sl_params.setdefault("weight_decay", 0.0)
        elif optimizer_lower == "sgd":
            sl_params.setdefault("momentum", 0.9)
            sl_params.setdefault("weight_decay", 0.0)
            sl_params.setdefault("nesterov", False)

        # 损失函数特定参数
        loss_lower = loss_name.lower()
        if loss_lower == "crossentropy":
            sl_params.setdefault("label_smoothing", 0.0)
        elif loss_lower == "bce":
            sl_params.setdefault("pos_weight", None)

        # 获取角色特定参数
        role_specific = self._get_role_specific_sl_params(config)
        sl_params.update(role_specific)

        # 审计日志：参数提取完成
        _audit_log(
            "监督学习参数提取完成",
            trace_id=trace_id,
            data={
                "stage": "parameter_extraction",
                "service_name": service_name,
                "training_mode": "sl",
                "extracted_params_count": len(sl_params),
                "optimizer": sl_params["optimizer"],
                "loss_function": sl_params["loss_function"],
                "epochs": sl_params["epochs"],
            },
        )

        logger.debug(f"提取的监督学习参数: {sl_params}")
        return sl_params

    def _get_role_specific_sl_params(self, config: TrainingConfig) -> dict[str, Any]:
        """获取角色特定的监督学习参数（钩子方法，子类可重写）

        Args:
            config: 训练配置

        Returns:
            Dict[str, Any]: 角色特定参数
        """
        return {}

    # ==================== 强化学习环境创建接口 ====================

    def _get_rl_environment_defaults(self) -> dict[str, Any]:
        """获取角色特定的RL环境默认参数（钩子方法，子类应重写）

        Returns:
            Dict[str, Any]: RL环境默认参数
        """
        return {
            "initial_capital": 1000000,
            "lookback_window": 60,
            "max_position": 1.0,
            "reward_scaling": 1.0,
            "transaction_cost": 0.001,
            "features": ["open", "high", "low", "close", "volume"],
            "trader_type": "generic",
            "action_space_type": "discrete",
        }

    # ==================== 数据准备统一实现 ====================

    def _prepare_role_training_data(
        self,
        raw_data: pd.DataFrame,
        feature_engineering_fn: Any,
        role_label: str,
    ) -> pd.DataFrame | tuple[pd.DataFrame, pd.DataFrame]:
        """准备角色训练数据（统一实现）

        Args:
            raw_data: 原始数据
            feature_engineering_fn: 特征工程函数
            role_label: 角色标签

        Returns:
            - 强化学习模式：返回处理后的 DataFrame（用于构建环境）
            - 监督学习模式：返回 (训练数据, 验证数据)
        """
        logger.info(f"开始准备{role_label}训练数据")

        processed_data = feature_engineering_fn(raw_data)

        if self.config.mode == TrainingMode.REINFORCEMENT_LEARNING:
            logger.info(f"训练数据准备完成（RL），样本数: {len(processed_data)}")
            return processed_data

        train_size = int(len(processed_data) * (1 - self.config.validation_split))
        train_data = processed_data[:train_size]
        val_data = processed_data[train_size:]

        logger.info(f"训练数据准备完成，训练集: {len(train_data)}, 验证集: {len(val_data)}")
        return train_data, val_data
