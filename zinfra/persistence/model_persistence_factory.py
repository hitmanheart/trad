"""模型持久化工厂
根据配置自动选择和创建合适的持久化策略
"""

import os
from enum import Enum
from typing import Any, cast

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
    _default_config: dict[str, Any] = {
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
        config: dict[str, Any] | None = None,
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
                instance = cls._create_filesystem_persistence(final_config["filesystem"])
            elif target_type == PersistenceType.MONGODB:
                instance = cls._create_mongodb_persistence(final_config["mongodb"])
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
    def _merge_config(cls, user_config: dict[str, Any] | None) -> dict[str, Any]:
        """合并用户配置和默认配置"""
        config: dict[str, Any] = cls._default_config.copy()

        if user_config:
            # 深度合并配置
                for key, value in user_config.items():
                    if key in config and isinstance(config[key], dict) and isinstance(value, dict):
                        cast(dict[str, Any], config[key]).update(value)
                    else:
                        config[key] = value

        # 从环境变量读取配置
        cls._load_env_config(config)

        return config

    @classmethod
    def _load_env_config(cls, config: dict[str, Any]) -> None:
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
            cast(dict[str, Any], config["mongodb"])["connection_string"] = env_mongo_uri

        env_mongo_db = mongo_db_name_from_env()
        if env_mongo_db:
            cast(dict[str, Any], config["mongodb"])["database_name"] = env_mongo_db

        # 文件系统配置
        fs_base_dir = os.getenv("MODEL_BASE_DIR")
        if fs_base_dir:
            cast(dict[str, Any], config["filesystem"])["base_dir"] = fs_base_dir

        compress_models = os.getenv("MODEL_COMPRESS")
        if compress_models:
            cast(dict[str, Any], config["filesystem"])["compress_models"] = compress_models.lower() in (
                "true",
                "1",
                "yes",
            )

    @classmethod
    def _determine_persistence_type(cls, config: dict[str, Any]) -> PersistenceType:
        """自动确定最佳持久化类型"""
        config_type = config.get("type", PersistenceType.AUTO)

        # 如果是字符串, 转换为枚举
        if isinstance(config_type, str):
            try:
                config_type = PersistenceType(config_type)
            except ValueError:
                logger.warning("未知的持久化类型: %s, 使用AUTO模式", config_type)
                config_type = PersistenceType.AUTO

        if config_type != PersistenceType.AUTO:
            return config_type

        # 自动检测逻辑
        try:
            # 优先尝试MongoDB（如果在Docker环境中）
            if cls._is_mongodb_available(config["mongodb"]):
                logger.info("检测到MongoDB可用, 使用MongoDB持久化")
                return PersistenceType.MONGODB
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.debug("MongoDB不可用: %s", e)

        # 回退到文件系统
        logger.info("使用文件系统持久化")
        return PersistenceType.FILESYSTEM

    @classmethod
    def _is_mongodb_available(cls, mongo_config: dict[str, Any]) -> bool:
        """检测MongoDB是否可用"""
        try:
            from pymongo import MongoClient
            from pymongo.errors import PyMongoError

            client: Any = MongoClient(
                mongo_config["connection_string"],
                serverSelectionTimeoutMS=3000,  # 3秒超时
            )

            # 尝试ping服务器
            client.admin.command("ping")
            client.close()
            return True

        except (ImportError, PyMongoError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
            return False

    @classmethod
    def _create_filesystem_persistence(cls, config: dict[str, Any]) -> FileSystemModelPersistence:
        """创建文件系统持久化实例"""
        return FileSystemModelPersistence(
            base_dir=config.get("base_dir"),
            compress_models=config.get("compress_models", True),
            auto_backup=config.get("auto_backup", True),
        )

    @classmethod
    def _create_mongodb_persistence(cls, config: dict[str, Any]) -> MongoDBModelPersistence:
        """创建MongoDB持久化实例"""
        return MongoDBModelPersistence(
            connection_string=config.get("connection_string")
            or resolve_mongo_uri(default=DEFAULT_MONGO_URI),
            database_name=config.get("database_name", "trading_models"),
            collection_name=config.get("collection_name", "model_metadata"),
            gridfs_bucket=config.get("gridfs_bucket", "model_files"),
            use_gridfs_threshold=config.get("use_gridfs_threshold", 16 * 1024 * 1024),
        )

    @classmethod
    def create(cls, config: dict[str, Any] | None = None) -> IModelPersistence:
        """创建持久化实例的简化接口（兼容测试）"""
        return cls.create_persistence(config=config)

    @classmethod
    def _detect_type(cls, config: dict[str, Any]) -> PersistenceType:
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
        config = {"filesystem": kwargs} if kwargs else None
        return cast(
            FileSystemModelPersistence,
            cls.create_persistence(
                config=config,
                persistence_type=PersistenceType.FILESYSTEM,
                instance_name="filesystem",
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
            if cls._is_mongodb_available(cast(dict[str, Any], cls._default_config["mongodb"])):
                available.append(PersistenceType.MONGODB)
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.debug("MongoDB不可用: %s", e)

        return available

    @classmethod
    def get_config_template(cls) -> dict[str, Any]:
        """获取配置模板"""
        return cls._default_config.copy()


# 便捷函数
def get_model_persistence(
    config: dict[str, Any] | None = None,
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
