"""模型持久化工厂
根据配置自动选择和创建合适的持久化策略
"""

import os
from collections.abc import Mapping
from enum import Enum
from pathlib import Path
from typing import Protocol, cast

from zinfra.config.mongo_settings import (
    DEFAULT_MONGO_URI,
    mongo_db_name_from_env,
    mongo_uri_from_env,
    resolve_mongo_uri,
)
from zinfra.logging.log_config import get_logger

from .filesystem_model_persistence import FileSystemModelPersistence
from .i_model_persistence import IModelPersistence, ModelPersistenceError
from .mongodb_model_persistence import MongoDBModelPersistence

logger = get_logger(__name__)

JsonDict = dict[str, object]


class ModelPersistenceFactoryLike(Protocol):
    def get_filesystem_persistence(self, **kwargs: object) -> FileSystemModelPersistence:
        ...

    def get_mongodb_persistence(self, **kwargs: object) -> MongoDBModelPersistence:
        ...

    def get_default_persistence(self) -> IModelPersistence:
        ...

    def create_persistence(
        self,
        config: Mapping[str, object] | None = None,
        persistence_type: "PersistenceType | None" = None,
        instance_name: str = "default",
    ) -> IModelPersistence:
        ...


class PersistenceType(Enum):
    """持久化类型枚举"""

    FILESYSTEM = "filesystem"
    MONGODB = "mongodb"
    AUTO = "auto"


class ModelPersistenceFactory:
    """模型持久化工厂
    负责根据配置创建合适的持久化实例
    - 支持多种持久化策略
    - 自动检测最佳策略
    - 统一配置管理
    - 连接池和缓存管理
    """

    _instances: dict[str, IModelPersistence] = {}
    _default_config: JsonDict = {
        "type": PersistenceType.AUTO,
        "filesystem": {
            "base_dir": None,  # 使用PathManager默认路径
            "compress_models": True,
            "auto_backup": True,
        },
        "mongodb": {
            "connection_string": DEFAULT_MONGO_URI,
            "database_name": "trading_models",
            "collection_name": "model_metadata",
            "gridfs_bucket": "model_files",
            "use_gridfs_threshold": 16 * 1024 * 1024,  # 16MB
        },
    }

    @classmethod
    def create_persistence(
        cls,
        config: Mapping[str, object] | None = None,
        persistence_type: PersistenceType | None = None,
        instance_name: str = "default",
    ) -> IModelPersistence:
        """创建持久化实例
        Args:
            config: 配置字典
            persistence_type: 强制指定的持久化类型
            instance_name: 实例名称（用于缓存）

        Returns:
            持久化实例

        """
        # 检查缓存
        cache_key = f"{instance_name}_{persistence_type or 'auto'}"
        if cache_key in cls._instances:
            return cls._instances[cache_key]

        # 合并配置
        final_config = cls._merge_config(config)

        # 确定持久化类型
        if persistence_type:
            target_type = persistence_type
        else:
            target_type = cls._determine_persistence_type(final_config)

        # 创建实例
        try:
            instance: IModelPersistence
            if target_type == PersistenceType.FILESYSTEM:
                instance = cls._create_filesystem_persistence(
                    cls._nested_config(final_config, "filesystem")
                )
            elif target_type == PersistenceType.MONGODB:
                instance = cls._create_mongodb_persistence(
                    cls._nested_config(final_config, "mongodb")
                )
            else:
                raise ModelPersistenceError(f"不支持的持久化类型: {target_type}")

            # 缓存实例
            cls._instances[cache_key] = instance

            logger.info("创建持久化实例成功: %s (%s)", target_type.value, instance_name)
            return instance

        except (ModelPersistenceError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("创建持久化实例失败: %s", e)
            raise ModelPersistenceError(f"创建持久化实例失败: {e}") from e

    @classmethod
    def _merge_config(cls, user_config: Mapping[str, object] | None) -> JsonDict:
        """合并用户配置和默认配置"""
        config: JsonDict = {
            key: dict(value) if isinstance(value, Mapping) else value
            for key, value in cls._default_config.items()
        }

        if user_config:
            # 深度合并配置
            for key, value in user_config.items():
                str_key = str(key)
                if str_key in config and isinstance(config[str_key], dict) and isinstance(value, Mapping):
                    cast(JsonDict, config[str_key]).update(dict(value))
                else:
                    config[str_key] = value

        # 从环境变量读取配置
        cls._load_env_config(config)

        return config

    @classmethod
    def _load_env_config(cls, config: JsonDict) -> None:
        """从环境变量加载配置"""
        # 持久化类型
        env_type = os.getenv("MODEL_PERSISTENCE_TYPE")
        if env_type:
            try:
                config["type"] = PersistenceType(env_type.lower())
            except ValueError:
                logger.warning("无效的持久化类型环境变量: %s", env_type)

        # MongoDB配置
        env_mongo_uri = mongo_uri_from_env()
        if env_mongo_uri:
            cls._mutable_nested_config(config, "mongodb")["connection_string"] = env_mongo_uri

        env_mongo_db = mongo_db_name_from_env()
        if env_mongo_db:
            cls._mutable_nested_config(config, "mongodb")["database_name"] = env_mongo_db

        # 文件系统配置
        fs_base_dir = os.getenv("MODEL_BASE_DIR")
        if fs_base_dir:
            cls._mutable_nested_config(config, "filesystem")["base_dir"] = fs_base_dir

        compress_models = os.getenv("MODEL_COMPRESS")
        if compress_models:
            cls._mutable_nested_config(config, "filesystem")["compress_models"] = compress_models.lower() in (
                "true",
                "1",
                "yes",
            )

    @classmethod
    def _determine_persistence_type(cls, config: Mapping[str, object]) -> PersistenceType:
        """自动确定最佳持久化类型"""
        config_type = config.get("type", PersistenceType.AUTO)

        # 如果是字符串, 转换为枚举
        if isinstance(config_type, str):
            try:
                config_type = PersistenceType(config_type)
            except ValueError:
                logger.warning("未知的持久化类型: %s, 使用AUTO模式", config_type)
                config_type = PersistenceType.AUTO

        if isinstance(config_type, PersistenceType) and config_type != PersistenceType.AUTO:
            return config_type
        config_type = PersistenceType.AUTO

        # 自动检测逻辑
        try:
            # 优先尝试MongoDB（如果在Docker环境中）
            if cls._is_mongodb_available(cls._nested_config(config, "mongodb")):
                logger.info("检测到MongoDB可用, 使用MongoDB持久化")
                return PersistenceType.MONGODB
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.debug("MongoDB不可用: %s", e)

        # 回退到文件系统
        logger.info("使用文件系统持久化")
        return PersistenceType.FILESYSTEM

    @classmethod
    def _nested_config(cls, config: Mapping[str, object], key: str) -> JsonDict:
        value = config.get(key, {})
        return dict(value) if isinstance(value, Mapping) else {}

    @classmethod
    def _mutable_nested_config(cls, config: JsonDict, key: str) -> JsonDict:
        value = config.get(key)
        if isinstance(value, dict):
            return cast(JsonDict, value)
        nested: JsonDict = {}
        config[key] = nested
        return nested

    @classmethod
    def _str_config_value(cls, config: Mapping[str, object], key: str, default: str) -> str:
        value = config.get(key, default)
        return value if isinstance(value, str) else default

    @classmethod
    def _bool_config_value(cls, config: Mapping[str, object], key: str, default: bool) -> bool:
        value = config.get(key, default)
        return value if isinstance(value, bool) else default

    @classmethod
    def _int_config_value(cls, config: Mapping[str, object], key: str, default: int) -> int:
        value = config.get(key, default)
        return value if isinstance(value, int) and not isinstance(value, bool) else default

    @classmethod
    def _path_config_value(cls, config: Mapping[str, object], key: str) -> str | Path | None:
        value = config.get(key)
        return value if isinstance(value, str | Path) else None

    @classmethod
    def _is_mongodb_available(cls, mongo_config: Mapping[str, object]) -> bool:
        """检测MongoDB是否可用"""
        try:
            from pymongo import MongoClient
            from pymongo.errors import PyMongoError

            client: MongoClient[dict[str, object]] = MongoClient(
                cls._str_config_value(mongo_config, "connection_string", DEFAULT_MONGO_URI),
                serverSelectionTimeoutMS=3000,  # 3秒超时
            )

            # 尝试ping服务器
            client.admin.command("ping")
            client.close()
            return True

        except (ImportError, PyMongoError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
            return False

    @classmethod
    def _create_filesystem_persistence(cls, config: Mapping[str, object]) -> FileSystemModelPersistence:
        """创建文件系统持久化实例"""
        return FileSystemModelPersistence(
            base_dir=cls._path_config_value(config, "base_dir"),
            compress_models=cls._bool_config_value(config, "compress_models", True),
            auto_backup=cls._bool_config_value(config, "auto_backup", True),
        )

    @classmethod
    def _create_mongodb_persistence(cls, config: Mapping[str, object]) -> MongoDBModelPersistence:
        """创建MongoDB持久化实例"""
        return MongoDBModelPersistence(
            connection_string=cls._str_config_value(config, "connection_string", "")
            or resolve_mongo_uri(default=DEFAULT_MONGO_URI),
            database_name=cls._str_config_value(config, "database_name", "trading_models"),
            collection_name=cls._str_config_value(config, "collection_name", "model_metadata"),
            gridfs_bucket=cls._str_config_value(config, "gridfs_bucket", "model_files"),
            use_gridfs_threshold=cls._int_config_value(
                config,
                "use_gridfs_threshold",
                16 * 1024 * 1024,
            ),
        )

    @classmethod
    def create(cls, config: Mapping[str, object] | None = None) -> IModelPersistence:
        """创建持久化实例的简化接口（兼容测试）"""
        return cls.create_persistence(config=config)

    @classmethod
    def _detect_type(cls, config: Mapping[str, object]) -> PersistenceType:
        """从配置检测持久化类型（兼容测试）"""
        # 检测MongoDB配置
        if "connection_string" in config or "mongodb" in config:
            return PersistenceType.MONGODB

        # 检测文件系统配置
        if "base_path" in config or "base_dir" in config or "filesystem" in config:
            return PersistenceType.FILESYSTEM

        # 默认返回文件系统
        return PersistenceType.FILESYSTEM

    @classmethod
    def get_default_persistence(cls) -> IModelPersistence:
        """获取默认持久化实例"""
        return cls.create_persistence()

    @classmethod
    def get_filesystem_persistence(cls, **kwargs) -> FileSystemModelPersistence:
        """获取文件系统持久化实例"""
        filesystem_kwargs = dict(kwargs)
        instance_name = str(filesystem_kwargs.pop("instance_name", "filesystem") or "filesystem")
        config = {"filesystem": filesystem_kwargs} if filesystem_kwargs else None
        return cast(
            FileSystemModelPersistence,
            cls.create_persistence(
                config=config,
                persistence_type=PersistenceType.FILESYSTEM,
                instance_name=instance_name,
            ),
        )

    @classmethod
    def get_mongodb_persistence(cls, **kwargs) -> MongoDBModelPersistence:
        """获取MongoDB持久化实例"""
        config = {"mongodb": kwargs} if kwargs else None
        return cast(
            MongoDBModelPersistence,
            cls.create_persistence(
                config=config,
                persistence_type=PersistenceType.MONGODB,
                instance_name="mongodb",
            ),
        )

    @classmethod
    def clear_cache(cls) -> None:
        """清理实例缓存"""
        # 关闭所有连接
        for instance in cls._instances.values():
            if hasattr(instance, "close"):
                try:
                    instance.close()
                except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
                    logger.warning("关闭持久化实例失败: %s", e)

        cls._instances.clear()
        logger.info("持久化实例缓存已清理")

    @classmethod
    def get_available_types(cls) -> list[PersistenceType]:
        """获取可用的持久化类型"""
        available = [PersistenceType.FILESYSTEM]  # 文件系统总是可用

        # 检查MongoDB
        try:
            if cls._is_mongodb_available(cls._nested_config(cls._default_config, "mongodb")):
                available.append(PersistenceType.MONGODB)
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.debug("MongoDB不可用: %s", e)

        return available

    @classmethod
    def get_config_template(cls) -> JsonDict:
        """获取配置模板"""
        return {
            key: dict(value) if isinstance(value, Mapping) else value
            for key, value in cls._default_config.items()
        }


def resolve_model_persistence_factory(
    model_persistence_factory: ModelPersistenceFactoryLike | None = None,
    *,
    owner: object | None = None,
) -> ModelPersistenceFactoryLike:
    """Resolve the model-persistence factory: injected, owner, then default class."""
    if model_persistence_factory is not None:
        return model_persistence_factory

    if owner is not None:
        injected = getattr(owner, "model_persistence_factory", None)
        if injected is not None:
            return cast(ModelPersistenceFactoryLike, injected)
        injected_private = getattr(owner, "_model_persistence_factory", None)
        if injected_private is not None:
            return cast(ModelPersistenceFactoryLike, injected_private)

    return cast(ModelPersistenceFactoryLike, ModelPersistenceFactory)


# 便捷函数
def get_model_persistence(
    config: Mapping[str, object] | None = None,
    persistence_type: str | None = None,
) -> IModelPersistence:
    """获取模型持久化实例的便捷函数

    Args:
        config: 配置字典
        persistence_type: 持久化类型字符串

    Returns:
        持久化实例

    """
    # 转换字符串类型
    enum_type = None
    if persistence_type:
        try:
            enum_type = PersistenceType(persistence_type.lower())
        except ValueError:
            logger.warning("无效的持久化类型: %s", persistence_type)

    return ModelPersistenceFactory.create_persistence(config=config, persistence_type=enum_type)


def get_default_model_persistence() -> IModelPersistence:
    """获取默认模型持久化实例"""
    return ModelPersistenceFactory.get_default_persistence()


def cleanup_model_persistence() -> None:
    """清理模型持久化资源"""
    ModelPersistenceFactory.clear_cache()
