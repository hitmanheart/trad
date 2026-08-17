"""基于MongoDB的模型持久化实现

支持分布式存储、高级查询和GridFS大文件存储
"""

import pickle
from collections.abc import Callable, Mapping
from datetime import datetime
from types import TracebackType
from typing import cast

import gridfs
from bson import ObjectId
from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from share.utils.json_mapping import as_json_dict
from zinfra.config.mongo_settings import DEFAULT_MONGO_URI, mongo_uri_from_env
from zinfra.logging.log_config import get_logger

from .i_model_persistence import IModelPersistence, JsonDict, ModelListing, ModelNotFoundError, ModelPersistenceError

logger = get_logger(__name__)


class MongoDBModelPersistence(IModelPersistence):
    """基于MongoDB的模型持久化实现

    特点:
    - 使用GridFS存储大型模型文件
    - 支持复杂查询和索引
    - 支持分布式存储和副本集
    - 自动处理模型序列化和反序列化
    - 支持事务和原子操作
    """

    def __init__(
        self,
        connection_string: str = DEFAULT_MONGO_URI,
        database_name: str = "trading_models",
        collection_name: str = "model_metadata",
        gridfs_bucket: str = "model_files",
        use_gridfs_threshold: int = 16 * 1024 * 1024,
    ) -> None:  # 16MB
        """初始化MongoDB持久化器

        Args:
            connection_string: MongoDB连接字符串
            database_name: 数据库名称
            collection_name: 元数据集合名称
            gridfs_bucket: GridFS存储桶名称
            use_gridfs_threshold: 使用GridFS的文件大小阈值（字节）

        """
        env_mongo_uri = mongo_uri_from_env()
        if env_mongo_uri and connection_string == DEFAULT_MONGO_URI:
            connection_string = env_mongo_uri

        self.connection_string = connection_string
        self.database_name = database_name
        self.collection_name = collection_name
        self.gridfs_bucket = gridfs_bucket
        self.use_gridfs_threshold = use_gridfs_threshold

        # 初始化连接
        self._client: MongoClient | None = None
        self._database: Database | None = None
        self._collection: Collection[JsonDict] | None = None
        self._gridfs: gridfs.GridFS | None = None

        self._connect()
        self._ensure_indexes()

        logger.info("MongoDBModelPersistence初始化完成: %s.%s", database_name, collection_name)

    def _client_or_raise(self) -> MongoClient:
        client = self._client
        if client is None:
            raise ModelPersistenceError("MongoDB client 未初始化（连接未建立或已关闭）")
        return client

    def _database_or_raise(self) -> Database:
        database = self._database
        if database is None:
            raise ModelPersistenceError("MongoDB database 未初始化（连接未建立或已关闭）")
        return database

    def _collection_or_raise(self) -> Collection[JsonDict]:
        collection = self._collection
        if collection is None:
            raise ModelPersistenceError("MongoDB collection 未初始化（连接未建立或已关闭）")
        return collection

    @classmethod
    def _metadata_document(cls, raw: object) -> JsonDict:
        document = as_json_dict(raw)
        if "_id" in document:
            document["_id"] = str(document["_id"])
        for field in ["saved_at", "updated_at"]:
            value = document.get(field)
            if isinstance(value, datetime):
                document[field] = value.isoformat()
        return document

    def _gridfs_or_raise(self) -> gridfs.GridFS:
        fs = self._gridfs
        if fs is None:
            raise ModelPersistenceError("MongoDB GridFS 未初始化（连接未建立或已关闭）")
        return fs

    def _connect(self) -> None:
        """建立MongoDB连接"""
        try:
            self._client = MongoClient(self.connection_string)
            self._database = self._client[self.database_name]
            self._collection = self._database[self.collection_name]
            self._gridfs = gridfs.GridFS(self._database, collection=self.gridfs_bucket)

            # 测试连接
            self._client_or_raise().admin.command("ping")
            logger.info("MongoDB连接成功")

        except (PyMongoError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("MongoDB连接失败: %s", e)
            raise ModelPersistenceError(f"MongoDB连接失败: {e}") from e

    def _ensure_indexes(self) -> None:
        """确保必要的索引存在"""
        try:
            # 为model_id创建唯一索引
            collection = self._collection_or_raise()
            collection.create_index("model_id", unique=True)

            # 为常用查询字段创建索引
            collection.create_index("model_type")
            collection.create_index("saved_at")
            collection.create_index("tags")
            collection.create_index("version")

            # 复合索引
            collection.create_index([("model_type", 1), ("saved_at", -1)])

            logger.debug("MongoDB索引创建完成")

        except (ModelPersistenceError, PyMongoError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.warning("创建MongoDB索引失败: %s", e)

    def _serialize_model(self, model: object) -> bytes:
        """序列化模型"""
        try:
            if hasattr(model, "save"):
                # 对于支持save方法的模型，先尝试使用其原生方法
                import os
                import tempfile

                with tempfile.NamedTemporaryFile(delete=False) as tmp_file:
                    try:
                        model.save(tmp_file.name)
                        with open(tmp_file.name, "rb") as f:
                            return f.read()
                    finally:
                        os.unlink(tmp_file.name)
            else:
                # 使用pickle序列化
                return pickle.dumps(model)

        except (OSError, pickle.PickleError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.warning("模型原生序列化失败，使用pickle: %s", e)
            return pickle.dumps(model)

    def _deserialize_model(self, data: bytes, model_class: type | None = None) -> object:
        """反序列化模型"""
        try:
            if model_class and hasattr(model_class, "load"):
                # 对于支持load方法的模型类
                import os
                import tempfile

                with tempfile.NamedTemporaryFile(delete=False) as tmp_file:
                    try:
                        tmp_file.write(data)
                        tmp_file.flush()
                        load_model = cast(Callable[..., object], model_class.load)
                        return load_model(tmp_file.name)
                    finally:
                        os.unlink(tmp_file.name)
            else:
                # 使用pickle反序列化
                return pickle.loads(data)  # noqa: S301 # 反序列化内部保存的可信模型数据
        except (OSError, pickle.PickleError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.warning("模型原生反序列化失败，使用pickle: %s", e)
            return pickle.loads(data)  # noqa: S301 # 反序列化内部保存的可信模型数据

    def _store_model_data(self, model: object, model_id: str) -> JsonDict:
        """存储模型数据"""
        model_data = self._serialize_model(model)
        model_size = len(model_data)

        storage_info: JsonDict = {
            "size_bytes": model_size,
            "storage_type": "gridfs" if model_size > self.use_gridfs_threshold else "inline",
        }

        if model_size > self.use_gridfs_threshold:
            # 使用GridFS存储大文件
            file_id = self._gridfs_or_raise().put(
                model_data,
                filename=f"{model_id}.pkl",
                metadata={"model_id": model_id, "created_at": datetime.now()},
            )
            storage_info["gridfs_id"] = str(file_id)
        else:
            # 直接存储在文档中
            storage_info["data"] = model_data

        return storage_info

    def _retrieve_model_data(self, storage_info: Mapping[str, object]) -> bytes:
        """检索模型数据"""
        if storage_info["storage_type"] == "gridfs":
            # 从GridFS读取
            file_id = ObjectId(str(storage_info["gridfs_id"]))
            grid_out = self._gridfs_or_raise().get(file_id)
            return grid_out.read()
        # 从文档中读取
        data = storage_info["data"]
        if not isinstance(data, bytes):
            raise ModelPersistenceError("inline model data is not bytes")
        return data

    def save_model(
        self,
        model: object,
        model_id: str,
        metadata: JsonDict | None = None,
        **kwargs: object,
    ) -> str:
        """保存模型"""
        try:
            # 存储模型数据
            storage_info = self._store_model_data(model, model_id)

            # 准备元数据文档
            metadata_to_save: JsonDict = dict(metadata or {})

            document: JsonDict = {
                "model_id": model_id,
                "model_type": type(model).__name__,
                "saved_at": datetime.now(),
                "storage_info": storage_info,
                "metadata": metadata_to_save,
                "version": kwargs.get("version", "1.0.0"),
                "tags": kwargs.get("tags", []),
                "description": kwargs.get("description", ""),
                "created_by": kwargs.get("created_by", "system"),
            }

            # 插入或更新文档
            try:
                collection = self._collection_or_raise()
                result = collection.insert_one(document)
                doc_id = str(result.inserted_id)
            except DuplicateKeyError:
                # 模型已存在，更新
                collection = self._collection_or_raise()
                existing_doc = collection.find_one({"model_id": model_id})
                if existing_doc:
                    # 清理旧的GridFS文件
                    old_storage = as_json_dict(existing_doc.get("storage_info", {}))
                    if old_storage.get("storage_type") == "gridfs":
                        try:
                            self._gridfs_or_raise().delete(ObjectId(str(old_storage["gridfs_id"])))
                        except (ModelPersistenceError, PyMongoError, RuntimeError, TypeError, ValueError, KeyError) as e:
                            logger.warning("清理旧GridFS文件失败: %s", e)

                document["updated_at"] = datetime.now()
                # 移除_id字段以避免更新immutable字段的错误
                update_doc = {k: v for k, v in document.items() if k != "_id"}
                collection.update_one({"model_id": model_id}, {"$set": update_doc})
                doc_id = model_id

            logger.info("模型 %s 保存成功到MongoDB", model_id)
            return doc_id

        except (ModelPersistenceError, PyMongoError, pickle.PickleError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("模型 %s 保存失败: %s", model_id, e)
            raise ModelPersistenceError(f"模型保存失败: {e}") from e

    def load_model(self, model_id: str, model_class: type | None = None, **kwargs: object) -> object:
        """加载模型"""
        if not self.exists(model_id):
            raise ModelNotFoundError(f"模型 {model_id} 不存在")

        try:
            # 获取文档
            document = self._collection_or_raise().find_one({"model_id": model_id})
            if not document:
                raise ModelNotFoundError(f"模型 {model_id} 不存在")

            # 检索模型数据
            storage_info = as_json_dict(document["storage_info"])
            model_data = self._retrieve_model_data(storage_info)

            # 反序列化模型
            model = self._deserialize_model(model_data, model_class)

            logger.info("模型 %s 从MongoDB加载成功", model_id)
            return model

        except (ModelPersistenceError, ModelNotFoundError, PyMongoError, pickle.PickleError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("模型 %s 加载失败: %s", model_id, e)
            raise ModelPersistenceError(f"模型加载失败: {e}") from e

    def get_metadata(self, model_id: str) -> JsonDict:
        """获取模型元数据"""
        if not self.exists(model_id):
            raise ModelNotFoundError(f"模型 {model_id} 不存在")

        try:
            document = self._collection_or_raise().find_one(
                {"model_id": model_id},
                {"storage_info.data": 0},  # 排除大数据字段
            )

            if not document:
                raise ModelNotFoundError(f"模型 {model_id} 不存在")

            return self._metadata_document(document)

        except (ModelPersistenceError, PyMongoError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            raise ModelPersistenceError(f"元数据读取失败: {e}") from e

    def update_metadata(self, model_id: str, metadata: JsonDict) -> None:
        """更新模型元数据"""
        if not self.exists(model_id):
            raise ModelNotFoundError(f"模型 {model_id} 不存在")

        try:
            metadata_updates = {
                f"metadata.{str(key)}": value
                for key, value in metadata.items()
            }
            update_doc: JsonDict = {
                "$set": {
                    **metadata_updates,
                    "updated_at": datetime.now(),
                }
            }

            result = self._collection_or_raise().update_one({"model_id": model_id}, update_doc)

            if int(result.matched_count) == 0:
                raise ModelPersistenceError(f"模型 {model_id} 元数据更新未匹配任何文档")
            if result.modified_count == 0:
                logger.warning("模型 %s 元数据未发生变化", model_id)
            else:
                logger.debug("模型 %s 元数据更新成功", model_id)

        except (ModelPersistenceError, PyMongoError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            raise ModelPersistenceError(f"元数据更新失败: {e}") from e

    def exists(self, model_id: str) -> bool:
        """检查模型是否存在"""
        try:
            count = self._collection_or_raise().count_documents({"model_id": model_id})
            return count > 0
        except (ModelPersistenceError, PyMongoError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("检查模型存在性失败: %s", e)
            return False

    def delete_model(self, model_id: str) -> bool:
        """删除模型"""
        if not self.exists(model_id):
            raise ModelNotFoundError(f"模型 {model_id} 不存在")

        try:
            # 获取文档以清理GridFS文件
            collection = self._collection_or_raise()
            document = collection.find_one({"model_id": model_id})

            # 清理GridFS文件
            if document:
                storage_info = as_json_dict(document.get("storage_info", {}))
                if storage_info.get("storage_type") == "gridfs":
                    try:
                        self._gridfs_or_raise().delete(ObjectId(str(storage_info["gridfs_id"])))
                    except (ModelPersistenceError, PyMongoError, RuntimeError, TypeError, ValueError, KeyError) as e:
                        logger.warning("清理GridFS文件失败: %s", e)

            # 删除文档
            result = collection.delete_one({"model_id": model_id})

            if result.deleted_count > 0:
                logger.info("模型 %s 删除成功", model_id)
                return True
            logger.warning("模型 %s 删除失败: 未找到文档", model_id)
            return False

        except (ModelPersistenceError, ModelNotFoundError, PyMongoError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("模型 %s 删除失败: %s", model_id, e)
            return False

    def list_models(
        self,
        filter_criteria: JsonDict | None = None,
    ) -> ModelListing:
        """列出所有模型"""
        try:
            # 构建查询条件
            query: JsonDict = {}
            if filter_criteria:
                for key, value in filter_criteria.items():
                    if key == "model_type":
                        query["model_type"] = value
                    elif key == "tags":
                        query["tags"] = {"$in": value if isinstance(value, list) else [value]}
                    elif key == "created_by":
                        query["created_by"] = value
                    elif key == "version":
                        query["version"] = value
                    else:
                        query[f"metadata.{key}"] = value

            # 查询文档（排除大数据字段）
            cursor = self._collection_or_raise().find(query, {"storage_info.data": 0}).sort(
                "saved_at",
                -1,
            )

            models: ModelListing = {}
            for document in cursor:
                metadata = self._metadata_document(document)
                model_id = str(metadata["model_id"])

                models[model_id] = metadata

            return models

        except (ModelPersistenceError, PyMongoError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("列出模型失败: %s", e)
            raise ModelPersistenceError(f"列出模型失败: {e}") from e

    def get_model_versions(self, base_model_id: str) -> ModelListing:
        """获取模型的所有版本"""
        try:
            # 使用正则表达式匹配版本
            import re

            pattern = f"^{re.escape(base_model_id)}"

            cursor = self._collection_or_raise().find(
                {"model_id": {"$regex": pattern}},
                {"storage_info.data": 0},
            ).sort("saved_at", -1)

            versions: ModelListing = {}
            for document in cursor:
                metadata = self._metadata_document(document)
                model_id = str(metadata["model_id"])

                versions[model_id] = metadata

            return versions

        except (ModelPersistenceError, PyMongoError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("获取模型版本失败: %s", e)
            raise ModelPersistenceError(f"获取模型版本失败: {e}") from e

    def cleanup_old_versions(self, base_model_id: str, keep_count: int = 5) -> int:
        """清理旧版本模型"""
        try:
            versions = self.get_model_versions(base_model_id)

            if len(versions) <= keep_count:
                return 0

            # 按保存时间排序
            sorted_versions = sorted(
                versions.items(),
                key=lambda x: str(x[1].get("saved_at", "")),
                reverse=True,
            )

            # 删除多余的版本
            deleted_count = 0
            for model_id, _ in sorted_versions[keep_count:]:
                try:
                    if self.delete_model(model_id):
                        deleted_count += 1
                except (ModelPersistenceError, ModelNotFoundError, PyMongoError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                    logger.warning("清理模型版本 %s 失败: %s", model_id, e)

            logger.info("清理了 %s 个旧版本模型（基础ID: %s）", deleted_count, base_model_id)
            return deleted_count

        except (ModelPersistenceError, PyMongoError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("清理旧版本失败: %s", e)
            raise ModelPersistenceError(f"清理旧版本失败: {e}") from e

    def close(self) -> None:
        """关闭连接"""
        if self._client:
            self._client.close()
            logger.info("MongoDB连接已关闭")

    def __enter__(self) -> "MongoDBModelPersistence":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()
