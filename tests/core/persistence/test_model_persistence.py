#!/usr/bin/env python3
"""
模型持久化架构单元测试

测试覆盖：
1. IModelPersistence接口规范
2. FileSystemModelPersistence实现
3. MongoDBModelPersistence实现
4. ModelPersistenceFactory工厂
5. BaseEnvTrader集成
"""

import os
import shutil
import tempfile
from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from core.persistence.filesystem_model_persistence import FileSystemModelPersistence

# 导入被测试的模块
from core.persistence.i_model_persistence import (
    IModelPersistence,
    ModelNotFoundError,
)
from core.persistence.model_persistence_factory import ModelPersistenceFactory, PersistenceType
from core.persistence.mongodb_model_persistence import MongoDBModelPersistence


class MockModel:
    """模拟模型类，用于测试"""

    def __init__(self, data: str = "test_model_data"):
        self.data = data
        self.trained = True

    def save(self, path: str) -> None:
        """模拟保存方法 - 兼容pickle格式"""
        import pickle

        with open(path, "wb") as f:
            pickle.dump(self, f)

    @classmethod
    def load(cls, path: str) -> "MockModel":
        """模拟加载方法 - 兼容pickle格式"""
        import pickle

        with open(path, "rb") as f:
            return pickle.load(f)  # noqa: S301 # 测试用的模拟加载方法

    def __eq__(self, other):
        return isinstance(other, MockModel) and self.data == other.data


class TestIModelPersistence:
    """测试IModelPersistence接口规范"""

    def test_interface_is_abstract(self):
        """测试接口是抽象的，不能直接实例化"""
        with pytest.raises(TypeError):
            IModelPersistence()

    def test_interface_methods_exist(self):
        """测试接口定义了所有必需的方法"""
        required_methods = [
            "save_model",
            "load_model",
            "delete_model",
            "exists",
            "get_metadata",
            "list_models",
        ]

        for method_name in required_methods:
            assert hasattr(IModelPersistence, method_name)
            assert callable(getattr(IModelPersistence, method_name))


class TestFileSystemModelPersistence:
    """测试文件系统模型持久化实现"""

    @pytest.fixture(autouse=True)
    def setup_method(self):
        """设置测试环境"""
        self.temp_dir = tempfile.mkdtemp()

        # 创建测试模型
        self.test_model = Mock()
        self.test_model.save = Mock()
        self.test_model_id = "test_model_123"
        self.test_metadata = {
            "model_type": "test",
            "version": "1.0",
            "created_at": datetime.now().isoformat(),
        }

        # 使用真实的临时目录创建持久化实例
        self.persistence = FileSystemModelPersistence(base_dir=self.temp_dir)

        yield

        # 清理测试环境
        if hasattr(self, "temp_dir") and os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_save_model_success(self):
        """测试成功保存模型"""
        model = MockModel("test_data")
        model_id = "test_model_001"
        metadata = {"version": "1.0", "created_by": "test"}

        result = self.persistence.save_model(model, model_id, metadata)

        # save_model返回文件路径
        assert isinstance(result, str)
        assert model_id in result

        # 验证模型存在
        assert self.persistence.exists(model_id)

    def test_save_model_with_compression(self):
        """测试压缩保存模型"""
        model = MockModel("large_test_data" * 100)
        model_id = "test_model_compressed"

        result = self.persistence.save_model(model, model_id, metadata={"compress": True})

        # save_model返回文件路径
        assert isinstance(result, str)
        assert model_id in result

        # 验证模型存在
        assert self.persistence.exists(model_id)

    def test_load_model_success(self):
        """测试成功加载模型"""
        # 先保存模型
        original_model = MockModel("load_test_data")
        model_id = "test_load_model"

        self.persistence.save_model(original_model, model_id)

        # 加载模型
        loaded_model = self.persistence.load_model(model_id)

        # 验证加载的模型数据
        assert isinstance(loaded_model, MockModel)
        assert loaded_model.data == original_model.data

    def test_load_model_not_found(self):
        """测试加载不存在的模型"""
        with pytest.raises(ModelNotFoundError):
            self.persistence.load_model("nonexistent_model")

    def test_delete_model_success(self):
        """测试成功删除模型"""
        # 先保存模型
        model = MockModel("delete_test")
        model_id = "test_delete_model"

        self.persistence.save_model(model, model_id)

        # 验证文件存在
        assert self.persistence.exists(model_id)

        # 删除模型
        result = self.persistence.delete_model(model_id)

        assert result is True
        assert not self.persistence.exists(model_id)

    def test_exists_method(self):
        """测试exists方法"""
        model_id = "test_exists_model"

        # 模型不存在
        assert not self.persistence.exists(model_id)

        # 保存模型后存在
        model = MockModel("exists_test")
        self.persistence.save_model(model, model_id)

        assert self.persistence.exists(model_id)

    def test_get_metadata(self):
        """测试获取元数据"""
        model = MockModel("metadata_test")
        model_id = "test_metadata_model"
        original_metadata = {
            "version": "2.0",
            "description": "测试模型",
            "parameters": {"lr": 0.001},
        }

        self.persistence.save_model(model, model_id, original_metadata)

        retrieved_metadata = self.persistence.get_metadata(model_id)

        # 验证核心元数据
        assert retrieved_metadata["version"] == "2.0"
        assert retrieved_metadata["description"] == "测试模型"
        assert retrieved_metadata["parameters"]["lr"] == 0.001

        # 验证自动添加的元数据
        assert "saved_at" in retrieved_metadata
        assert "model_id" in retrieved_metadata

    def test_list_models(self):
        """测试列出模型"""
        # 保存多个模型
        models_data = [
            ("model_001", {"type": "classifier", "accuracy": 0.95}),
            ("model_002", {"type": "regressor", "rmse": 0.1}),
            ("model_003", {"type": "classifier", "accuracy": 0.88}),
        ]

        for model_id, metadata in models_data:
            model = MockModel(f"data_{model_id}")
            self.persistence.save_model(model, model_id, metadata)

        # 列出所有模型
        all_models = self.persistence.list_models()
        assert len(all_models) == 3

        # 按条件过滤
        classifiers = self.persistence.list_models({"type": "classifier"})
        assert len(classifiers) == 2

        # 验证返回的模型信息
        for _model_id, model_info in all_models.items():
            assert "model_id" in model_info
            assert "saved_at" in model_info
            assert "model_type" in model_info

    def test_cleanup_old_versions(self):
        """测试清理旧版本"""
        base_id = "test_model"

        # 创建多个版本
        for i in range(10):
            model = MockModel(f"version_{i}")
            model_id = f"{base_id}_v{i}"
            self.persistence.save_model(model, model_id, {"version": i})

        # 清理，只保留3个最新版本
        deleted_count = self.persistence.cleanup_old_versions(base_id, keep_count=3)

        assert deleted_count == 7

        # 验证只剩下3个模型
        remaining_models = self.persistence.list_models()
        matching_models = [mid for mid in remaining_models.keys() if mid.startswith(base_id)]
        assert len(matching_models) == 3


class TestMongoDBModelPersistence:
    """测试MongoDB模型持久化实现"""

    @pytest.fixture
    def mock_mongo_adapter(self):
        """模拟MongoPersistenceAdapter"""
        mock_adapter = Mock()
        mock_adapter.save_data.return_value = True
        mock_adapter.load_data.return_value = {"model_data": "serialized_data"}
        mock_adapter.delete_data.return_value = True
        mock_adapter.exists.return_value = True
        mock_adapter.list_data.return_value = {"model_001": {"metadata": {"version": "1.0"}}}
        return mock_adapter

    @pytest.fixture
    def persistence(self, mock_mongo_adapter):
        """创建MongoDBModelPersistence实例"""
        with patch("core.persistence.mongodb_model_persistence.MongoClient") as mock_client:
            # 模拟MongoDB客户端和相关对象
            mock_client.return_value = mock_mongo_adapter
            # 正确配置__getitem__方法
            mock_mongo_adapter.__getitem__ = Mock(return_value=mock_mongo_adapter)  # database
            mock_mongo_adapter.list_collection_names.return_value = []
            mock_mongo_adapter.create_index = Mock()
            # 配置collection的count_documents方法返回整数
            mock_mongo_adapter.count_documents = Mock(return_value=1)

            # 配置delete_one方法返回有deleted_count属性的Mock对象
            delete_result = Mock()
            delete_result.deleted_count = 1
            mock_mongo_adapter.delete_one = Mock(return_value=delete_result)

            # 模拟GridFS
            with patch("core.persistence.mongodb_model_persistence.gridfs.GridFS") as mock_gridfs:
                mock_gridfs.return_value = Mock()
                return MongoDBModelPersistence()

    def test_save_model_success(self, persistence, mock_mongo_adapter):
        """测试MongoDB保存模型"""
        model = MockModel("mongo_test_data")
        model_id = "mongo_test_model"
        metadata = {"database": "test", "collection": "models"}

        with patch("pickle.dumps") as mock_pickle:
            mock_pickle.return_value = b"serialized_data"

            result = persistence.save_model(model, model_id, metadata)

            assert result is not None  # 返回doc_id，不是True
            # 验证调用了insert_one而不是save_data
            mock_mongo_adapter.insert_one.assert_called_once()

    def test_load_model_success(self, persistence, mock_mongo_adapter):
        """测试MongoDB加载模型"""
        model_id = "mongo_load_test"

        # 模拟find_one返回的文档结构
        mock_document = {
            "model_id": model_id,
            "storage_info": {"storage_type": "gridfs", "file_id": "mock_file_id"},
            "metadata": {"version": "1.0"},
        }
        mock_mongo_adapter.find_one.return_value = mock_document

        # 模拟GridFS检索
        with (
            patch.object(persistence, "_retrieve_model_data") as mock_retrieve,
            patch.object(persistence, "_deserialize_model") as mock_deserialize,
        ):
            mock_model = MockModel("loaded_data")
            mock_retrieve.return_value = b"serialized_data"
            mock_deserialize.return_value = mock_model

            loaded_model = persistence.load_model(model_id, MockModel)

            assert loaded_model == mock_model
            mock_mongo_adapter.find_one.assert_called_once_with({"model_id": model_id})
            mock_retrieve.assert_called_once_with(mock_document["storage_info"])
            mock_deserialize.assert_called_once_with(b"serialized_data", MockModel)

    def test_delete_model_success(self, persistence, mock_mongo_adapter):
        """测试MongoDB删除模型"""
        model_id = "mongo_delete_test"

        result = persistence.delete_model(model_id)

        assert result is True
        mock_mongo_adapter.delete_one.assert_called_once_with({"model_id": model_id})

    def test_exists_method(self, persistence, mock_mongo_adapter):
        """测试MongoDB exists方法"""
        model_id = "mongo_exists_test"

        result = persistence.exists(model_id)

        assert result is True
        # 验证count_documents被调用而不是exists方法
        mock_mongo_adapter.count_documents.assert_called_once_with({"model_id": model_id})


class TestModelPersistenceFactory:
    """测试模型持久化工厂"""

    def test_create_filesystem_persistence(self):
        """测试创建文件系统持久化"""
        # 清理缓存确保测试独立性
        ModelPersistenceFactory._instances.clear()

        config = {"type": "filesystem", "base_path": os.path.join(tempfile.gettempdir(), "models")}  # noqa: S108 # 测试用临时目录

        with patch.object(ModelPersistenceFactory, "_create_filesystem_persistence") as mock_create:
            mock_instance = Mock()
            mock_create.return_value = mock_instance

            persistence = ModelPersistenceFactory.create(config)

            assert persistence == mock_instance
            mock_create.assert_called_once()

    def test_create_mongodb_persistence(self):
        """测试创建MongoDB持久化"""
        # 清理缓存确保测试独立性
        ModelPersistenceFactory._instances.clear()

        config = {
            "type": "mongodb",
            "connection_string": "mongodb://localhost:27017",
            "database": "trading",
            "collection": "models",
        }

        with patch.object(ModelPersistenceFactory, "_create_mongodb_persistence") as mock_create:
            mock_instance = Mock()
            mock_create.return_value = mock_instance

            persistence = ModelPersistenceFactory.create(config)

            assert persistence == mock_instance
            mock_create.assert_called_once()

    def test_create_with_invalid_type(self):
        """测试使用无效类型创建持久化实例（应该回退到AUTO模式）"""

        # 创建一个无效的枚举值（通过字符串模拟）
        config = {"type": "invalid_type"}

        # 工厂应该使用回退机制，不抛出异常
        persistence = ModelPersistenceFactory.create(config)
        assert persistence is not None
        # 应该回退到可用的持久化类型（MongoDB或FileSystem）
        assert hasattr(persistence, "save_model") and hasattr(persistence, "load_model")

    def test_factory_caching(self):
        """测试工厂缓存机制"""
        config = {"type": "filesystem", "base_path": os.path.join(tempfile.gettempdir(), "models")}  # noqa: S108 # 测试用临时目录

        # 清理缓存确保测试独立性
        ModelPersistenceFactory._instances.clear()

        persistence1 = ModelPersistenceFactory.create(config)
        persistence2 = ModelPersistenceFactory.create(config)

        # 应该返回相同的实例（缓存）
        assert persistence1 is persistence2

    def test_detect_type_from_config(self):
        """测试从配置自动检测类型"""
        # 文件系统配置
        fs_config = {"base_path": os.path.join(tempfile.gettempdir(), "models")}  # noqa: S108 # 测试用临时目录
        detected_type = ModelPersistenceFactory._detect_type(fs_config)
        assert detected_type == PersistenceType.FILESYSTEM

        # MongoDB配置
        mongo_config = {"connection_string": "mongodb://localhost"}
        detected_type = ModelPersistenceFactory._detect_type(mongo_config)
        assert detected_type == PersistenceType.MONGODB

        # 无法检测的配置
        unknown_config = {"unknown_key": "value"}
        detected_type = ModelPersistenceFactory._detect_type(unknown_config)
        assert detected_type == PersistenceType.FILESYSTEM  # 默认值


class TestBaseEnvTraderIntegration:
    """测试BaseEnvTrader与模型持久化的集成"""

    @pytest.fixture
    def mock_persistence(self):
        """模拟持久化器"""
        mock_p = Mock()
        mock_p.save_model.return_value = True
        mock_p.load_model.return_value = MockModel("loaded_model")
        mock_p.exists.return_value = True
        mock_p.get_metadata.return_value = {"version": "1.0", "trader_id": "test_trader"}
        mock_p.list_models.return_value = {
            "test_trader_1.0_001": {
                "metadata": {"trader_id": "test_trader", "version": "1.0"},
                "saved_at": "2024-01-01T10:00:00",
            }
        }
        mock_p.delete_model.return_value = True
        return mock_p

    @pytest.fixture
    def mock_trader(self, mock_persistence):
        """模拟交易者"""
        from strategies.ai_traders.ai_base_trader import BaseEnvTrader

        # 创建一个具体的子类用于测试
        class TestTrader(BaseEnvTrader):
            def prepare_data(self, **kwargs):
                return Mock(shape=(100, 10))

            def create_environment(self, data, **kwargs):
                pass

            def train_model(self, data, **kwargs):
                self.model = MockModel("trained_model")
                self.is_trained = True

            def predict(self, data, **kwargs):
                return [0.1, 0.2, 0.3]

        trader = TestTrader(
            config={
                "trader_id": "test_trader",
                "version": "1.0",
                "model_persistence": {"type": "filesystem"},
            }
        )

        # 注入模拟的持久化器
        trader._persistence = mock_persistence

        # 同时mock模型管理器，因为save_model实际使用的是_model_manager
        mock_model_manager = Mock()
        mock_model_manager.save_model.return_value = "test_trader_1.0_20240101_120000"
        mock_model_manager.cleanup_old_models.return_value = 0
        trader._model_manager = mock_model_manager

        return trader

    def test_save_model_integration(self, mock_trader, mock_persistence):
        """测试保存模型集成"""
        # 设置模型
        mock_trader.model = MockModel("integration_test")
        mock_trader.is_trained = True

        # 保存模型
        result = mock_trader.save_model(metadata={"test": "integration"})

        assert result == "test_trader_1.0_20240101_120000"
        mock_trader._model_manager.save_model.assert_called_once()

    def test_load_model_integration(self, mock_trader, mock_persistence):
        """测试加载模型集成"""
        # 创建mock metadata对象
        mock_metadata = Mock()
        mock_metadata.trainer_class = "TestTrader"
        mock_metadata.trainer_id = "test_trader"

        # 设置mock_model_manager的load_model返回值
        mock_trader._model_manager.load_model.return_value = (
            MockModel("loaded_model"),
            mock_metadata,
        )

        # 加载模型
        result = mock_trader.load_model(MockModel)

        assert result is True
        assert mock_trader.model is not None
        assert mock_trader.is_trained is True
        mock_trader._model_manager.load_model.assert_called_once()

    def test_list_saved_models_integration(self, mock_trader, mock_persistence):
        """测试列出保存的模型集成"""
        # 创建mock metadata对象
        mock_metadata = Mock()
        mock_metadata.to_dict.return_value = {"trainer_id": "test_trader", "version": "1.0"}
        mock_metadata.trainer_id = "test_trader"
        mock_metadata.created_at = Mock()
        mock_metadata.created_at.isoformat.return_value = "2024-01-01T10:00:00"
        mock_metadata.model_type = "test_model"

        # 设置mock_model_manager的list_models返回值
        mock_trader._model_manager.list_models.return_value = {"test_trader_1.0_001": mock_metadata}

        models = mock_trader.list_saved_models()

        assert len(models) == 1
        assert "test_trader_1.0_001" in models
        mock_trader._model_manager.list_models.assert_called_once()

    def test_delete_model_integration(self, mock_trader, mock_persistence):
        """测试删除模型集成"""
        # 设置当前模型
        mock_trader.model = MockModel("to_be_deleted")
        mock_trader.is_trained = True

        # 设置mock_model_manager的delete_model返回值
        mock_trader._model_manager.delete_model.return_value = True

        # 删除当前模型
        result = mock_trader.delete_model()

        assert result is True
        assert mock_trader.model is None
        assert mock_trader.is_trained is False
        mock_trader._model_manager.delete_model.assert_called_once()

    def test_auto_save_after_training(self, mock_trader, mock_persistence):
        """测试训练后自动保存"""
        # 设置训练好的模型
        mock_trader.model = MockModel("auto_save_test")
        mock_trader.is_trained = True

        # 自动保存
        with patch("datetime.datetime") as mock_datetime:
            mock_datetime.now.return_value.strftime.return_value = "20240101_120000"
            mock_datetime.now.return_value.isoformat.return_value = "2024-01-01T12:00:00"

            saved_id = mock_trader.auto_save_after_training({"training_loss": 0.05})

            assert saved_id == "test_trader_1.0_20240101_120000"
            mock_trader._model_manager.save_model.assert_called()

    def test_run_full_cycle_with_auto_save(self, mock_trader, mock_persistence):
        """测试完整流程包含自动保存"""
        with patch("datetime.datetime") as mock_datetime:
            mock_datetime.now.return_value.strftime.return_value = "20240101_120000"
            mock_datetime.now.return_value.isoformat.return_value = "2024-01-01T12:00:00"

            # 执行完整流程
            mock_trader.run_full_cycle()

            # 验证模型被训练和保存
            assert mock_trader.model is not None
            assert mock_trader.is_trained is True
            mock_trader._model_manager.save_model.assert_called()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
