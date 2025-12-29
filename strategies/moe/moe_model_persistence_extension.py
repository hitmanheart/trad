#!/usr/bin/env python3
"""MoE模型持久化扩展

扩展现有ModelPersistenceManager，添加MoE模型的专用序列化支持。
基于现有基础设施，零技术债实现MoE模型的完整持久化。

设计原则：
- 直接扩展现有ModelPersistenceManager，无适配层
- 支持MoE组件的独立序列化和整体序列化
- 保持与现有持久化体系的完全兼容
- 提供MoE特有的元数据管理
"""

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, cast

from strategies.ai_traders.model_persistence_manager import (
    ModelMetadata,
    ModelPersistenceManager,
)
from strategies.moe.gating_network import GatingNetwork
from strategies.moe.moe_coordinator import MoECoordinator
from zinfra.logging.log_config import get_logger
from zinfra.persistence.i_model_persistence import ModelPersistenceError

logger = get_logger(__name__)


class MoEModelFormat(Enum):
    """MoE模型格式枚举"""

    MOE_COORDINATOR = "moe_coordinator"  # MoE协调器完整模型
    GATING_NETWORK = "gating_network"  # 门控网络独立模型
    EXPERT_ENSEMBLE = "expert_ensemble"  # 专家模型集合
    MOE_COMPONENTS = "moe_components"  # MoE组件分离存储


@dataclass
class MoEModelMetadata:
    """MoE模型专用元数据"""

    # MoE架构信息
    num_experts: int
    expert_types: list[str]
    gating_strategy: str
    input_dim: int

    # 组件信息
    gating_network_config: dict[str, Any]
    expert_configs: dict[str, dict[str, Any]]
    coordinator_config: dict[str, Any]

    # 训练信息
    training_mode: str  # joint, staged, expert_only
    joint_training_epochs: int
    gating_training_epochs: int
    expert_training_epochs: int

    # 性能指标
    gating_metrics: dict[str, float]
    expert_metrics: dict[str, dict[str, float]]
    joint_metrics: dict[str, float]

    # 组件路径（用于分离存储）
    gating_model_path: str | None = None
    expert_model_paths: dict[str, str] | None = None

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MoEModelMetadata":
        """从字典创建实例"""
        return cls(**data)


class MoEModelPersistenceExtension:
    """MoE模型持久化扩展

    为现有ModelPersistenceManager添加MoE特有的序列化能力：
    - 支持MoE组件的独立和整体序列化
    - 提供MoE特有的元数据管理
    - 保持与现有体系的完全兼容
    """

    def __init__(self, base_manager: ModelPersistenceManager):
        """初始化MoE持久化扩展

        Args:
            base_manager: 基础模型持久化管理器

        """
        self.base_manager = base_manager
        logger.info("MoE模型持久化扩展初始化完成")

    def save_moe_coordinator(
        self,
        coordinator: MoECoordinator,
        model_id: str,
        trainer_id: str,
        training_config: dict[str, Any],
        moe_metadata: MoEModelMetadata,
        storage_mode: str = "unified",  # unified, separated
        **kwargs,
    ) -> str:
        """保存MoE协调器模型

        Args:
            coordinator: MoE协调器实例
            model_id: 模型ID
            trainer_id: 训练器ID
            training_config: 训练配置
            moe_metadata: MoE专用元数据
            storage_mode: 存储模式（unified=整体存储，separated=组件分离）
            **kwargs: 额外参数

        Returns:
            str: 保存路径或标识符

        """
        try:
            logger.info(f"开始保存MoE协调器模型: {model_id} (模式: {storage_mode})")

            if storage_mode == "unified":
                return self._save_unified_coordinator(
                    coordinator,
                    model_id,
                    trainer_id,
                    training_config,
                    moe_metadata,
                    **kwargs,
                )
            if storage_mode == "separated":
                return self._save_separated_coordinator(
                    coordinator,
                    model_id,
                    trainer_id,
                    training_config,
                    moe_metadata,
                    **kwargs,
                )
            raise ValueError(f"不支持的存储模式: {storage_mode}")

        except Exception as e:
            error_msg = f"MoE协调器保存失败: {model_id}, 错误: {e}"
            logger.error(error_msg, exc_info=True)
            raise ModelPersistenceError(error_msg) from e

    def load_moe_coordinator(
        self,
        model_id: str,
        device: str | None = None,
    ) -> tuple[MoECoordinator, MoEModelMetadata]:
        """加载MoE协调器模型

        Args:
            model_id: 模型ID
            device: 设备（用于PyTorch模型）

        Returns:
            Tuple[MoECoordinator, MoEModelMetadata]: 协调器实例和元数据

        """
        try:
            logger.info(f"开始加载MoE协调器模型: {model_id}")

            model_obj, base_metadata = self.base_manager.load_model(
                model_id=model_id,
                model_class=None,
                device=device,
            )

            moe_metadata_dict = base_metadata.training_config.get("moe_metadata", {})
            moe_metadata = MoEModelMetadata.from_dict(moe_metadata_dict)

            storage_mode = base_metadata.training_config.get("storage_mode")
            if (
                storage_mode == "separated"
                or moe_metadata.gating_model_path
                or moe_metadata.expert_model_paths
            ):
                coordinator = self._load_separated_coordinator(model_id, moe_metadata, device)
            else:
                if isinstance(model_obj, MoECoordinator):
                    coordinator = model_obj
                else:
                    coordinator = self._load_unified_coordinator(model_id, device)

            logger.info(f"MoE协调器模型加载成功: {model_id}")
            return coordinator, moe_metadata

        except Exception as e:
            error_msg = f"MoE协调器加载失败: {model_id}, 错误: {e}"
            logger.error(error_msg, exc_info=True)
            raise ModelPersistenceError(error_msg) from e

    def save_gating_network(
        self,
        gating_network: GatingNetwork,
        model_id: str,
        trainer_id: str,
        training_config: dict[str, Any],
        **kwargs,
    ) -> str:
        """独立保存门控网络

        Args:
            gating_network: 门控网络实例
            model_id: 模型ID
            trainer_id: 训练器ID
            training_config: 训练配置
            **kwargs: 额外参数

        Returns:
            str: 保存路径或标识符

        """
        try:
            logger.info(f"开始保存门控网络: {model_id}")

            # 创建门控网络专用元数据
            gating_metadata = {
                "model_type": "GatingNetwork",
                "input_dim": gating_network.input_dim,
                "num_experts": gating_network.num_experts,
                "hidden_dims": gating_network.hidden_dims,
                "gating_strategy": gating_network.gating_strategy.value,
                "architecture_config": {
                    "top_k": gating_network.top_k,
                    "sparse_threshold": gating_network.sparse_threshold,
                    "dropout_rate": gating_network.dropout_rate,
                    "temperature": getattr(gating_network, "temperature", 1.0),
                    "enable_attention": getattr(gating_network, "enable_attention", True),
                },
            }

            # 使用基础管理器保存
            return self.base_manager.save_model(
                model=gating_network,
                model_id=model_id,
                trainer_id=trainer_id,
                trainer_class="GatingNetworkTrainer",
                training_config=training_config,
                tags=["gating_network", "moe_component"],
                description="MoE门控网络独立模型",
                gating_metadata=gating_metadata,
                **kwargs,
            )

        except Exception as e:
            error_msg = f"门控网络保存失败: {model_id}, 错误: {e}"
            logger.error(error_msg, exc_info=True)
            raise ModelPersistenceError(error_msg) from e

    def load_gating_network(
        self,
        model_id: str,
        device: str | None = None,
    ) -> tuple[GatingNetwork, dict[str, Any]]:
        """独立加载门控网络

        Args:
            model_id: 模型ID
            device: 设备

        Returns:
            Tuple[GatingNetwork, dict]: 门控网络实例和元数据

        """
        try:
            logger.info(f"开始加载门控网络: {model_id}")

            # 使用基础管理器加载
            gating_network, base_metadata = self.base_manager.load_model(
                model_id=model_id,
                model_class=GatingNetwork,
                device=device,
            )

            # 提取门控网络专用元数据
            gating_metadata = base_metadata.training_config.get("gating_metadata", {})

            logger.info(f"门控网络加载成功: {model_id}")
            return cast(GatingNetwork, gating_network), cast(dict[str, Any], gating_metadata)

        except Exception as e:
            error_msg = f"门控网络加载失败: {model_id}, 错误: {e}"
            logger.error(error_msg, exc_info=True)
            raise ModelPersistenceError(error_msg) from e

    def save_expert_model(
        self,
        expert: Any,
        expert_id: str,
        model_id: str,
        trainer_id: str,
        training_config: dict[str, Any],
        training_metrics: dict[str, float] | None = None,
        **kwargs,
    ) -> str:
        """独立保存专家模型

        Args:
            expert: 专家模型实例
            expert_id: 专家ID（如"expert_0", "stable"等）
            model_id: 模型ID
            trainer_id: 训练器ID
            training_config: 训练配置
            training_metrics: 训练指标
            **kwargs: 额外参数

        Returns:
            str: 保存路径或标识符

        """
        try:
            logger.info(f"开始保存专家模型: {expert_id} (model_id={model_id})")

            # 创建专家专用元数据
            expert_metadata = {
                "expert_id": expert_id,
                "expert_type": getattr(expert, "expert_name", expert_id),
                "model_architecture": type(expert).__name__,
            }

            # 使用基础管理器保存
            return self.base_manager.save_model(
                model=expert,
                model_id=model_id,
                trainer_id=trainer_id,
                trainer_class=f"{expert_id.title()}Expert",
                training_config={**training_config, "expert_metadata": expert_metadata},
                training_metrics=training_metrics,
                tags=["expert", "moe_component", expert_id],
                description=f"MoE专家模型: {expert_id}",
                **kwargs,
            )

        except Exception as e:
            error_msg = f"专家模型保存失败: {expert_id}, 错误: {e}"
            logger.error(error_msg, exc_info=True)
            raise ModelPersistenceError(error_msg) from e

    def load_expert_model(
        self,
        model_id: str,
        expert_class: Any | None = None,
        device: str | None = None,
    ) -> tuple[Any, dict[str, Any]]:
        """独立加载专家模型

        Args:
            model_id: 模型ID
            expert_class: 专家类（可选）
            device: 设备

        Returns:
            Tuple[Any, dict]: 专家模型实例和元数据

        """
        try:
            logger.info(f"开始加载专家模型: {model_id}")

            # 使用基础管理器加载
            expert_model, base_metadata = self.base_manager.load_model(
                model_id=model_id,
                model_class=expert_class,
                device=device,
            )

            # 提取专家专用元数据
            expert_metadata = base_metadata.training_config.get("expert_metadata", {})

            logger.info(f"专家模型加载成功: {model_id}")
            return expert_model, expert_metadata

        except Exception as e:
            error_msg = f"专家模型加载失败: {model_id}, 错误: {e}"
            logger.error(error_msg, exc_info=True)
            raise ModelPersistenceError(error_msg) from e

    def list_moe_models(
        self,
        trainer_id: str | None = None,
        model_format: MoEModelFormat | None = None,
        **kwargs,
    ) -> dict[str, dict[str, Any]]:
        """列出MoE模型

        Args:
            trainer_id: 训练器ID过滤
            model_format: MoE模型格式过滤
            **kwargs: 其他过滤条件

        Returns:
            Dict[str, dict]: 模型ID到信息的映射

        """
        try:
            # 获取所有模型
            all_models = self.base_manager.list_models(
                trainer_id=trainer_id,
                tags=["moe", "moe_component"],
                **kwargs,
            )

            # 过滤MoE模型
            moe_models = {}
            for model_id, metadata in all_models.items():
                # 检查是否为MoE模型
                if self._is_moe_model(metadata):
                    # 应用MoE格式过滤
                    if model_format:
                        model_moe_format = self._detect_moe_format(metadata)
                        if model_moe_format != model_format:
                            continue

                    moe_models[model_id] = {
                        "base_metadata": metadata,
                        "moe_format": self._detect_moe_format(metadata),
                        "moe_metadata": self._extract_moe_metadata(metadata),
                    }

            return moe_models

        except Exception as e:
            logger.error(f"列出MoE模型失败: {e}")
            return {}

    def _save_unified_coordinator(
        self,
        coordinator: MoECoordinator,
        model_id: str,
        trainer_id: str,
        training_config: dict[str, Any],
        moe_metadata: MoEModelMetadata,
        **kwargs,
    ) -> str:
        """统一存储MoE协调器"""
        # 合并元数据
        unified_metadata = {
            **training_config,
            "moe_metadata": moe_metadata.to_dict(),
            "storage_mode": "unified",
        }

        return self.base_manager.save_model(
            model=coordinator,
            model_id=model_id,
            trainer_id=trainer_id,
            trainer_class="MoETrainingEngine",
            training_config=unified_metadata,
            tags=["moe", "coordinator", "unified"],
            description="MoE协调器统一模型",
            **kwargs,
        )

    def _save_separated_coordinator(
        self,
        coordinator: MoECoordinator,
        model_id: str,
        trainer_id: str,
        training_config: dict[str, Any],
        moe_metadata: MoEModelMetadata,
        **kwargs,
    ) -> str:
        """分离存储MoE协调器组件"""
        # 保存门控网络
        gating_model_id = f"{model_id}_gating"
        gating_path = self.save_gating_network(
            coordinator.gating_network,
            gating_model_id,
            trainer_id,
            training_config,
        )
        moe_metadata.gating_model_path = gating_path

        # 保存专家模型
        expert_paths = {}
        for expert_name, expert_model in coordinator.experts.items():
            expert_model_id = f"{model_id}_expert_{expert_name}"
            expert_path = self.base_manager.save_model(
                model=expert_model,
                model_id=expert_model_id,
                trainer_id=trainer_id,
                trainer_class=f"{expert_name.title()}Expert",
                training_config=training_config,
                tags=["moe_component", "expert", expert_name],
                description=f"MoE专家模型: {expert_name}",
            )
            expert_paths[expert_name] = expert_path
        moe_metadata.expert_model_paths = expert_paths

        # 保存协调器配置（不含具体模型）
        coordinator_config = {
            "config": coordinator.config,
            "current_mode": coordinator.current_mode.value,
            "fallback_mode": coordinator.fallback_mode.value,
            "rollout_percentage": coordinator.rollout_percentage,
            "use_moe_v2": coordinator.use_moe_v2,
        }

        separated_metadata = {
            **training_config,
            "moe_metadata": moe_metadata.to_dict(),
            "coordinator_config": coordinator_config,
            "storage_mode": "separated",
        }

        return self.base_manager.save_model(
            model=coordinator_config,  # 只保存配置
            model_id=model_id,
            trainer_id=trainer_id,
            trainer_class="MoETrainingEngine",
            training_config=separated_metadata,
            tags=["moe", "coordinator", "separated"],
            description="MoE协调器分离模型（仅配置）",
            **kwargs,
        )

    def _load_unified_coordinator(
        self,
        model_id: str,
        device: str | None = None,
    ) -> MoECoordinator:
        """加载统一存储的协调器"""
        coordinator, _ = self.base_manager.load_model(
            model_id=model_id,
            model_class=MoECoordinator,
            device=device,
        )
        return cast(MoECoordinator, coordinator)

    def _load_separated_coordinator(
        self,
        model_id: str,
        moe_metadata: MoEModelMetadata,
        device: str | None = None,
    ) -> MoECoordinator:
        """加载分离存储的协调器"""
        # 加载门控网络
        if moe_metadata.gating_model_path:
            gating_network, _ = self.load_gating_network(
                moe_metadata.gating_model_path,
                device,
            )
        else:
            raise ModelPersistenceError("分离存储模式下门控网络路径缺失")

        # 加载专家模型
        experts: dict[str, Any] = {}
        if moe_metadata.expert_model_paths:
            for expert_name, expert_path in moe_metadata.expert_model_paths.items():
                expert_model, _ = self.base_manager.load_model(
                    model_id=expert_path,
                    device=device,
                )
                experts[expert_name] = cast(Any, expert_model)
        else:
            raise ModelPersistenceError("分离存储模式下专家模型路径缺失")

        # 重建协调器
        coordinator_config, _ = self.base_manager.load_model(model_id=model_id)

        # 创建新的协调器实例
        from strategies.moe.moe_coordinator import create_moe_coordinator
        from strategies.moe.expert_models import BaseExpert, IExpertModel

        coordinator = create_moe_coordinator(
            config=cast(dict[str, Any], coordinator_config).get("config", {}),
            gating_network=gating_network,
            experts=cast(dict[str, BaseExpert | IExpertModel], experts),
        )

        return coordinator

    def _is_moe_model(self, metadata: ModelMetadata) -> bool:
        """检查是否为MoE模型"""
        return (
            "moe" in metadata.tags
            or "moe_component" in metadata.tags
            or metadata.trainer_class == "MoETrainingEngine"
            or "moe_metadata" in metadata.training_config
        )

    def _detect_moe_format(self, metadata: ModelMetadata) -> MoEModelFormat:
        """检测MoE模型格式"""
        if "coordinator" in metadata.tags:
            if metadata.training_config.get("storage_mode") == "separated":
                return MoEModelFormat.MOE_COMPONENTS
            return MoEModelFormat.MOE_COORDINATOR
        if "gating_network" in metadata.tags:
            return MoEModelFormat.GATING_NETWORK
        if "expert" in metadata.tags:
            return MoEModelFormat.EXPERT_ENSEMBLE
        return MoEModelFormat.MOE_COORDINATOR

    def _extract_moe_metadata(self, metadata: ModelMetadata) -> dict[str, Any]:
        """提取MoE专用元数据"""
        return metadata.training_config.get("moe_metadata", {})


# 工厂函数
def create_moe_persistence_extension(
    base_manager: ModelPersistenceManager | None = None,
) -> MoEModelPersistenceExtension:
    """创建MoE模型持久化扩展

    Args:
        base_manager: 基础持久化管理器，如果为None则使用全局实例

    Returns:
        MoEModelPersistenceExtension: MoE持久化扩展实例

    """
    if base_manager is None:
        from strategies.ai_traders.model_persistence_manager import get_model_persistence_manager

        base_manager = get_model_persistence_manager()

    return MoEModelPersistenceExtension(base_manager)


# 全局实例
_global_moe_persistence_extension: MoEModelPersistenceExtension | None = None


def get_moe_persistence_extension() -> MoEModelPersistenceExtension:
    """获取全局MoE持久化扩展实例

    Returns:
        MoEModelPersistenceExtension: 全局扩展实例

    """
    global _global_moe_persistence_extension
    if _global_moe_persistence_extension is None:
        _global_moe_persistence_extension = create_moe_persistence_extension()
    return _global_moe_persistence_extension


def get_moe_persistence() -> MoEModelPersistenceExtension:
    """兼容入口：历史调用方/测试 patch 的持久化获取函数。

    真实 SSOT 为 :func:`get_moe_persistence_extension`，此函数仅做薄转发。
    """
    return get_moe_persistence_extension()
