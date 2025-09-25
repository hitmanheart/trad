import logging

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple, Union

import torch

from stable_baselines3.common.base_class import BaseAlgorithm
from torch import nn

from core.persistence.i_model_persistence import IModelPersistence, ModelNotFoundError, ModelPersistenceError
from core.persistence.model_persistence_factory import get_default_model_persistence

logger = logging.getLogger(__name__)


class ModelFormat(Enum):
    """模型格式枚举"""
    PYTORCH_STATE_DICT = "pytorch_state_dict"  # PyTorch状态字典
    PYTORCH_FULL_MODEL = "pytorch_full_model"  # PyTorch完整模型
    STABLE_BASELINES = "stable_baselines"      # Stable-Baselines3模型
    PICKLE = "pickle"                          # Pickle序列化
    CUSTOM = "custom"                          # 自定义格式


@dataclass
class ModelMetadata:
    """统一的模型元数据结构"""
    model_id: str
    trainer_id: str
    trainer_class: str
    model_type: str
    model_format: ModelFormat
    version: str
    training_mode: str  # rl, sl, hybrid
    created_at: datetime
    updated_at: datetime
    
    # 训练相关信息
    training_config: Dict[str, Any]
    training_metrics: Dict[str, float]
    training_history: Dict[str, List[float]]
    
    # 模型性能信息
    validation_metrics: Dict[str, float]
    test_metrics: Dict[str, float]
    
    # 文件信息
    file_size: int
    checksum: Optional[str]
    
    # 兼容性信息
    pytorch_version: Optional[str]
    python_version: Optional[str]
    dependencies: Dict[str, str]
    
    # 业务信息
    tags: List[str]
    description: Optional[str]
    is_production: bool
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        return {
            "model_id": self.model_id,
            "trainer_id": self.trainer_id,
            "trainer_class": self.trainer_class,
            "model_type": self.model_type,
            "model_format": self.model_format.value,
            "version": self.version,
            "training_mode": self.training_mode,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "training_config": self.training_config,
            "training_metrics": self.training_metrics,
            "training_history": self.training_history,
            "validation_metrics": self.validation_metrics,
            "test_metrics": self.test_metrics,
            "file_size": self.file_size,
            "checksum": self.checksum,
            "pytorch_version": self.pytorch_version,
            "python_version": self.python_version,
            "dependencies": self.dependencies,
            "tags": self.tags,
            "description": self.description,
            "is_production": self.is_production
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ModelMetadata':
        """从字典创建实例"""
        return cls(
            model_id=data["model_id"],
            trainer_id=data["trainer_id"],
            trainer_class=data["trainer_class"],
            model_type=data["model_type"],
            model_format=ModelFormat(data["model_format"]),
            version=data["version"],
            training_mode=data["training_mode"],
            created_at=datetime.fromisoformat(data["created_at"]),
            updated_at=datetime.fromisoformat(data["updated_at"]),
            training_config=data.get("training_config", {}),
            training_metrics=data.get("training_metrics", {}),
            training_history=data.get("training_history", {}),
            validation_metrics=data.get("validation_metrics", {}),
            test_metrics=data.get("test_metrics", {}),
            file_size=data.get("file_size", 0),
            checksum=data.get("checksum"),
            pytorch_version=data.get("pytorch_version"),
            python_version=data.get("python_version"),
            dependencies=data.get("dependencies", {}),
            tags=data.get("tags", []),
            description=data.get("description"),
            is_production=data.get("is_production", False)
        )


class ModelPersistenceManager:
    """
    统一的模型持久化管理器。
    
    整合BaseEnvTrader和news/ml/ModelTrainer的模型保存/加载逻辑，
    提供统一的模型文件管理、元数据管理和版本控制功能。
    """

    def __init__(self, persistence: Optional[IModelPersistence] = None):
        """
        初始化模型持久化管理器。

        Args:
            persistence: 持久化接口实例，如果为None则使用默认实例
        """
        self._persistence = persistence or get_default_model_persistence()
        logger.info("初始化统一模型持久化管理器")

    def save_model(
        self,
        model: Union[BaseAlgorithm, nn.Module, Any],
        model_id: str,
        trainer_id: str,
        trainer_class: str,
        training_config: Dict[str, Any],
        training_metrics: Optional[Dict[str, float]] = None,
        training_history: Optional[Dict[str, List[float]]] = None,
        validation_metrics: Optional[Dict[str, float]] = None,
        test_metrics: Optional[Dict[str, float]] = None,
        tags: Optional[List[str]] = None,
        description: Optional[str] = None,
        is_production: bool = False,
        **kwargs
    ) -> str:
        """
        保存模型及其完整元数据。

        Args:
            model: 要保存的模型对象
            model_id: 模型唯一标识符
            trainer_id: 训练器ID
            trainer_class: 训练器类名
            training_config: 训练配置
            training_metrics: 训练指标
            training_history: 训练历史
            validation_metrics: 验证指标
            test_metrics: 测试指标
            tags: 标签列表
            description: 模型描述
            is_production: 是否为生产模型
            **kwargs: 额外参数

        Returns:
            str: 保存路径或标识符
        """
        try:
            # 检测模型格式
            model_format = self._detect_model_format(model)
            
            # 获取系统信息
            import sys
            
            pytorch_version = None
            if hasattr(torch, '__version__'):
                pytorch_version = torch.__version__
            
            # 创建统一元数据
            now = datetime.now()
            metadata = ModelMetadata(
                model_id=model_id,
                trainer_id=trainer_id,
                trainer_class=trainer_class,
                model_type=type(model).__name__,
                model_format=model_format,
                version=training_config.get("version", "1.0.0"),
                training_mode=training_config.get("training_mode", "unknown"),
                created_at=now,
                updated_at=now,
                training_config=training_config,
                training_metrics=training_metrics or {},
                training_history=training_history or {},
                validation_metrics=validation_metrics or {},
                test_metrics=test_metrics or {},
                file_size=0,  # 将在保存后更新
                checksum=None,  # 将在保存后更新
                pytorch_version=pytorch_version,
                python_version=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
                dependencies=self._get_dependencies(),
                tags=tags or [],
                description=description,
                is_production=is_production
            )
            
            # 保存模型
            result = self._persistence.save_model(
                model=model,
                model_id=model_id,
                metadata=metadata.to_dict(),
                **kwargs
            )
            
            logger.info(f"模型保存成功: {model_id} ({trainer_id})")
            return result
            
        except Exception as e:
            logger.error(f"模型保存失败: {model_id}, 错误: {e}")
            raise ModelPersistenceError(f"模型保存失败: {e}") from e

    def load_model(
        self,
        model_id: str,
        model_class: Optional[Any] = None,
        device: Optional[str] = None
    ) -> Tuple[Union[BaseAlgorithm, nn.Module, Any], ModelMetadata]:
        """
        加载模型及其元数据。

        Args:
            model_id: 模型ID
            model_class: 模型类（用于类型检查）
            device: 设备（用于PyTorch模型）

        Returns:
            Tuple[模型对象, 模型元数据]
        """
        try:
            if not self._persistence.exists(model_id):
                raise ModelNotFoundError(f"模型不存在: {model_id}")
            
            # 加载模型
            model = self._persistence.load_model(model_id=model_id, model_class=model_class)
            
            # 获取元数据
            metadata_dict = self._persistence.get_metadata(model_id)
            metadata = ModelMetadata.from_dict(metadata_dict)
            
            # 处理PyTorch模型的设备设置
            if isinstance(model, nn.Module) and device:
                model = model.to(device)
            
            logger.info(f"模型加载成功: {model_id}")
            return model, metadata
            
        except ModelNotFoundError:
            logger.warning(f"模型未找到: {model_id}")
            raise
        except Exception as e:
            logger.error(f"模型加载失败: {model_id}, 错误: {e}")
            raise ModelPersistenceError(f"模型加载失败: {e}") from e

    def list_models(
        self,
        trainer_id: Optional[str] = None,
        trainer_class: Optional[str] = None,
        model_format: Optional[ModelFormat] = None,
        training_mode: Optional[str] = None,
        tags: Optional[List[str]] = None,
        is_production: Optional[bool] = None
    ) -> Dict[str, ModelMetadata]:
        """
        列出符合条件的模型。

        Args:
            trainer_id: 训练器ID过滤
            trainer_class: 训练器类过滤
            model_format: 模型格式过滤
            training_mode: 训练模式过滤
            tags: 标签过滤
            is_production: 是否生产模型过滤

        Returns:
            Dict[str, ModelMetadata]: 模型ID到元数据的映射
        """
        try:
            # 构建过滤条件
            filter_criteria = {}
            if trainer_id:
                filter_criteria["trainer_id"] = trainer_id
            if trainer_class:
                filter_criteria["trainer_class"] = trainer_class
            if model_format:
                filter_criteria["model_format"] = model_format.value
            if training_mode:
                filter_criteria["training_mode"] = training_mode
            if is_production is not None:
                filter_criteria["is_production"] = is_production
            
            # 获取所有模型
            all_models = self._persistence.list_models(filter_criteria)
            
            # 转换为ModelMetadata对象并进一步过滤
            result = {}
            for model_id, model_info in all_models.items():
                try:
                    metadata = ModelMetadata.from_dict(model_info.get("metadata", {}))
                    
                    # 标签过滤
                    if tags and not any(tag in metadata.tags for tag in tags):
                        continue
                    
                    result[model_id] = metadata
                except Exception as e:
                    logger.warning(f"解析模型元数据失败: {model_id}, 错误: {e}")
                    continue
            
            return result
            
        except Exception as e:
            logger.error(f"列出模型失败: {e}")
            return {}

    def delete_model(self, model_id: str) -> bool:
        """
        删除模型。

        Args:
            model_id: 模型ID

        Returns:
            bool: 删除是否成功
        """
        try:
            success = self._persistence.delete_model(model_id)
            if success:
                logger.info(f"模型删除成功: {model_id}")
            else:
                logger.warning(f"模型删除失败: {model_id}")
            return success
        except Exception as e:
            logger.error(f"删除模型异常: {model_id}, 错误: {e}")
            return False

    def update_metadata(
        self,
        model_id: str,
        updates: Dict[str, Any]
    ) -> bool:
        """
        更新模型元数据。

        Args:
            model_id: 模型ID
            updates: 要更新的字段

        Returns:
            bool: 更新是否成功
        """
        try:
            if not self._persistence.exists(model_id):
                raise ModelNotFoundError(f"模型不存在: {model_id}")
            
            # 获取当前元数据
            current_metadata = self._persistence.get_metadata(model_id)
            
            # 更新字段
            current_metadata.update(updates)
            current_metadata["updated_at"] = datetime.now().isoformat()
            
            # 保存更新后的元数据
            success = self._persistence.update_metadata(model_id, current_metadata)
            
            if success:
                logger.info(f"模型元数据更新成功: {model_id}")
            else:
                logger.warning(f"模型元数据更新失败: {model_id}")
            
            return success
            
        except Exception as e:
            logger.error(f"更新模型元数据异常: {model_id}, 错误: {e}")
            return False

    def cleanup_old_models(
        self,
        trainer_id: str,
        keep_count: int = 5,
        keep_production: bool = True
    ) -> int:
        """
        清理指定训练器的旧模型。

        Args:
            trainer_id: 训练器ID
            keep_count: 保留的模型数量
            keep_production: 是否保留生产模型

        Returns:
            int: 清理的模型数量
        """
        try:
            # 获取该训练器的所有模型
            trainer_models = self.list_models(trainer_id=trainer_id)
            
            if len(trainer_models) <= keep_count:
                logger.info(f"训练器 {trainer_id} 的模型数量 ({len(trainer_models)}) 未超过保留数量 ({keep_count})")
                return 0
            
            # 分离生产模型和非生产模型
            production_models = {k: v for k, v in trainer_models.items() if v.is_production}
            non_production_models = {k: v for k, v in trainer_models.items() if not v.is_production}
            
            # 按创建时间排序非生产模型
            sorted_models = sorted(
                non_production_models.items(),
                key=lambda x: x[1].created_at,
                reverse=True
            )
            
            # 确定要删除的模型
            models_to_delete = []
            if keep_production:
                # 保留所有生产模型，只清理非生产模型
                if len(sorted_models) > keep_count:
                    models_to_delete = [model_id for model_id, _ in sorted_models[keep_count:]]
            else:
                # 不区分生产模型，按时间排序所有模型
                all_sorted = sorted(
                    trainer_models.items(),
                    key=lambda x: x[1].created_at,
                    reverse=True
                )
                if len(all_sorted) > keep_count:
                    models_to_delete = [model_id for model_id, _ in all_sorted[keep_count:]]
            
            # 删除模型
            deleted_count = 0
            for model_id in models_to_delete:
                try:
                    if self.delete_model(model_id):
                        deleted_count += 1
                except Exception as e:
                    logger.warning(f"清理模型 {model_id} 失败: {e}")
            
            logger.info(f"训练器 {trainer_id} 清理了 {deleted_count} 个旧模型")
            return deleted_count
            
        except Exception as e:
            logger.error(f"清理旧模型失败: {e}")
            return 0

    def get_model_info(self, model_id: str) -> Optional[ModelMetadata]:
        """
        获取模型详细信息。

        Args:
            model_id: 模型ID

        Returns:
            Optional[ModelMetadata]: 模型元数据，如果不存在则返回None
        """
        try:
            if not self._persistence.exists(model_id):
                return None
            
            metadata_dict = self._persistence.get_metadata(model_id)
            return ModelMetadata.from_dict(metadata_dict)
            
        except Exception as e:
            logger.error(f"获取模型信息失败: {model_id}, 错误: {e}")
            return None

    def _detect_model_format(self, model: Any) -> ModelFormat:
        """
        检测模型格式。

        Args:
            model: 模型对象

        Returns:
            ModelFormat: 模型格式
        """
        if isinstance(model, BaseAlgorithm):
            return ModelFormat.STABLE_BASELINES
        elif isinstance(model, nn.Module):
            return ModelFormat.PYTORCH_FULL_MODEL
        elif isinstance(model, dict) and 'state_dict' in str(type(model)).lower():
            return ModelFormat.PYTORCH_STATE_DICT
        else:
            return ModelFormat.CUSTOM

    def _get_dependencies(self) -> Dict[str, str]:
        """
        获取当前环境的依赖版本信息。

        Returns:
            Dict[str, str]: 依赖名称到版本的映射
        """
        dependencies = {}
        
        try:
            import torch
            dependencies['torch'] = torch.__version__
        except ImportError:
            pass
        
        try:
            import stable_baselines3
            dependencies['stable-baselines3'] = stable_baselines3.__version__
        except ImportError:
            pass
        
        try:
            import numpy
            dependencies['numpy'] = numpy.__version__
        except ImportError:
            pass
        
        try:
            import pandas
            dependencies['pandas'] = pandas.__version__
        except ImportError:
            pass
        
        return dependencies


# 全局实例
_global_persistence_manager: Optional[ModelPersistenceManager] = None


def get_model_persistence_manager() -> ModelPersistenceManager:
    """
    获取全局模型持久化管理器实例。

    Returns:
        ModelPersistenceManager: 全局实例
    """
    global _global_persistence_manager
    if _global_persistence_manager is None:
        _global_persistence_manager = ModelPersistenceManager()
    return _global_persistence_manager


def set_model_persistence_manager(manager: ModelPersistenceManager) -> None:
    """
    设置全局模型持久化管理器实例。

    Args:
        manager: 管理器实例
    """
    global _global_persistence_manager
    _global_persistence_manager = manager
