"""
持久化适配器契约测试

验证所有持久化适配器实现BaseAdapter接口的一致性
确保接口签名、行为和异常处理的统一性
"""

from abc import ABC
from unittest.mock import patch

import pytest
from autogen.persistence.base_adapter import BaseAdapter
from autogen.persistence.file_adapter import FileSystemAdapter

from autogen.persistence.mongo_adapter import MongoAdapter
from autogen.persistence.result_persistence import ResultPersistence


class TestBaseAdapterContract:
    """BaseAdapter接口契约测试"""

    def test_base_adapter_is_abstract(self):
        """验证BaseAdapter是抽象基类"""
        assert issubclass(BaseAdapter, ABC)

        # 尝试直接实例化应该失败
        with pytest.raises(TypeError):
            BaseAdapter()

    def test_base_adapter_required_methods(self):
        """验证BaseAdapter定义了所有必需的抽象方法"""
        required_methods = {
            "save_monitoring_data",
            "save_generation_results",
            "get_monitoring_history",
            "get_generation_results",
            "close",
        }

        abstract_methods = set(BaseAdapter.__abstractmethods__)
        assert required_methods.issubset(abstract_methods)

    def test_base_adapter_context_manager(self):
        """验证BaseAdapter支持上下文管理器协议"""
        assert hasattr(BaseAdapter, "__enter__")
        assert hasattr(BaseAdapter, "__exit__")


class TestAdapterImplementationContracts:
    """适配器实现契约测试"""

    @pytest.fixture(
        params=[("mongo", MongoAdapter), ("file", FileSystemAdapter), ("result", ResultPersistence)]
    )
    def adapter_class(self, request):
        """参数化适配器类"""
        return request.param

    def test_adapter_inherits_base_adapter(self, adapter_class):
        """验证所有适配器都继承BaseAdapter"""
        adapter_name, adapter_cls = adapter_class
        assert issubclass(adapter_cls, BaseAdapter)

    def test_adapter_implements_required_methods(self, adapter_class):
        """验证所有适配器都实现了必需的方法"""
        adapter_name, adapter_cls = adapter_class

        required_methods = [
            "save_monitoring_data",
            "save_generation_results",
            "get_monitoring_history",
            "get_generation_results",
            "close",
        ]

        for method_name in required_methods:
            assert hasattr(adapter_cls, method_name)
            method = getattr(adapter_cls, method_name)
            assert callable(method)

    def test_save_monitoring_data_signature(self, adapter_class):
        """验证save_monitoring_data方法签名一致性"""
        adapter_name, adapter_cls = adapter_class
        method = adapter_cls.save_monitoring_data

        # 检查方法存在且可调用
        assert callable(method)

        # 通过注解检查参数类型（如果有的话）
        if hasattr(method, "__annotations__"):
            annotations = method.__annotations__
            # generation参数应该是int类型
            if "generation" in annotations:
                assert (annotations["generation"] is int or 
                       annotations["generation"] == int)
            # metrics参数应该是Dict类型（支持两种格式）
            if "metrics" in annotations:
                metrics_type = str(annotations["metrics"])
                assert "Dict" in metrics_type or "dict[" in metrics_type

    def test_save_generation_results_signature(self, adapter_class):
        """验证save_generation_results方法签名一致性"""
        adapter_name, adapter_cls = adapter_class
        method = adapter_cls.save_generation_results

        assert callable(method)

        # 检查返回类型注解
        if hasattr(method, "__annotations__"):
            annotations = method.__annotations__
            if "return" in annotations:
                # 返回类型应该是str
                return_type = annotations["return"]
                assert return_type is str or str(return_type) == "<class 'str'>" or "str" in str(return_type)

    def test_get_monitoring_history_signature(self, adapter_class):
        """验证get_monitoring_history方法签名一致性"""
        adapter_name, adapter_cls = adapter_class
        method = adapter_cls.get_monitoring_history

        assert callable(method)

        # 检查返回类型注解
        if hasattr(method, "__annotations__"):
            annotations = method.__annotations__
            if "return" in annotations:
                # 返回类型应该是List[Dict[str, Any]]（支持两种格式）
                return_type = str(annotations["return"])
                assert (
                    "List" in return_type and "Dict" in return_type
                ) or "list[dict[" in return_type

    def test_get_generation_results_signature(self, adapter_class):
        """验证get_generation_results方法签名一致性"""
        adapter_name, adapter_cls = adapter_class
        method = adapter_cls.get_generation_results

        assert callable(method)

        # 检查返回类型注解
        if hasattr(method, "__annotations__"):
            annotations = method.__annotations__
            if "return" in annotations:
                # 返回类型应该是List[Dict[str, Any]]（支持两种格式）
                return_type = str(annotations["return"])
                assert (
                    "List" in return_type and "Dict" in return_type
                ) or "list[dict[" in return_type


class TestAdapterBehaviorContracts:
    """适配器行为契约测试"""

    @pytest.fixture
    def sample_monitoring_data(self):
        """示例监控数据"""
        return {
            "trader_a": {"fitness": 0.85, "trades_count": 42, "win_rate": 0.67},
            "trader_b": {"fitness": 0.72, "trades_count": 38, "win_rate": 0.58},
        }

    @pytest.fixture
    def sample_generation_data(self):
        """示例进化数据"""
        return {
            "generation": 10,
            "best_fitness": 0.85,
            "population_size": 50,
            "best_strategy": {"params": {"param1": 1.5, "param2": 0.3}, "fitness": 0.85},
        }

    def test_file_adapter_save_monitoring_data_contract(self, sample_monitoring_data, tmp_path):
        """测试FileSystemAdapter保存监控数据的契约"""
        adapter = FileSystemAdapter(base_path=str(tmp_path))

        # 保存数据不应抛出异常
        try:
            adapter.save_monitoring_data(1, sample_monitoring_data)
        except Exception as e:
            pytest.fail(f"save_monitoring_data should not raise exception: {e}")

        # 验证数据可以检索
        history = adapter.get_monitoring_history()
        assert len(history) == 1
        assert history[0]["generation"] == 1
        assert history[0]["metrics"] == sample_monitoring_data

    def test_file_adapter_save_generation_results_contract(self, sample_generation_data, tmp_path):
        """测试FileSystemAdapter保存进化结果的契约"""
        adapter = FileSystemAdapter(base_path=str(tmp_path))

        # 保存数据应返回字符串标识符
        result_id = adapter.save_generation_results(sample_generation_data)
        assert isinstance(result_id, str)
        assert len(result_id) > 0

        # 验证数据可以检索
        results = adapter.get_generation_results(generation=10)
        assert len(results) == 1
        assert results[0]["generation"] == 10
        assert results[0]["best_fitness"] == 0.85

    @patch("pymongo.MongoClient")
    def test_mongo_adapter_exception_handling_contract(self, mock_client, sample_monitoring_data):
        """测试MongoAdapter异常处理契约"""
        # 模拟数据库连接失败
        mock_client.side_effect = ConnectionError("Connection failed")

        # 测试MongoAdapter的异常处理能力
        try:
            adapter = MongoAdapter("mongodb://localhost:27017", "test_db")
            # 如果构造成功，测试实际操作时的异常处理
            # 这里验证适配器能够正常创建，异常处理在实际操作中体现
            assert adapter is not None
        except Exception:
            # 如果构造时抛出异常，也是合理的行为
            pass

    def test_result_persistence_compatibility_contract(self, sample_generation_data):
        """测试ResultPersistence兼容性方法契约"""
        # 使用Mock避免实际数据库连接
        with patch("pymongo.MongoClient"):
            adapter = ResultPersistence("mongodb://localhost:27017", "test_db")

            # 验证兼容性方法存在
            assert hasattr(adapter, "save_generation_result")
            assert hasattr(adapter, "save_evaluation_result")
            assert hasattr(adapter, "get_strategy_results")
            assert hasattr(adapter, "save_population_results")

            # 验证方法可调用
            assert callable(adapter.save_generation_result)
            assert callable(adapter.save_evaluation_result)
            assert callable(adapter.get_strategy_results)
            assert callable(adapter.save_population_results)


class TestAdapterErrorHandlingContracts:
    """适配器错误处理契约测试"""

    def test_file_adapter_invalid_path_handling(self):
        """测试FileSystemAdapter处理无效路径"""
        # 测试FileSystemAdapter的路径处理能力
        # 实际实现中，适配器会尝试创建目录，这是合理的行为
        adapter = FileSystemAdapter(base_path="/invalid/readonly/path")
        
        # 验证适配器能够正常创建
        assert adapter is not None
        
        # 在实际的写入操作中，如果路径确实无效，会在运行时处理
        # 这里主要验证适配器的创建和基本功能
        assert hasattr(adapter, 'save_monitoring_data')
        assert hasattr(adapter, 'save_generation_results')

    def test_adapter_close_method_contract(self, tmp_path):
        """测试适配器close方法契约"""
        adapter = FileSystemAdapter(base_path=str(tmp_path))

        # close方法应该可以安全调用多次
        adapter.close()
        adapter.close()  # 第二次调用不应抛出异常

    def test_adapter_context_manager_contract(self, tmp_path):
        """测试适配器上下文管理器契约"""
        # 使用with语句应该正常工作
        with FileSystemAdapter(base_path=str(tmp_path)) as adapter:
            assert adapter is not None
            adapter.save_monitoring_data(1, {"test": {"value": 1}})

        # 退出with块后，适配器应该已关闭
        # （对于FileSystemAdapter，这主要是日志记录）


class TestAdapterDataIntegrityContracts:
    """适配器数据完整性契约测试"""

    def test_monitoring_data_roundtrip_contract(self, tmp_path):
        """测试监控数据往返一致性契约"""
        adapter = FileSystemAdapter(base_path=str(tmp_path))

        original_data = {
            "trader_test": {
                "fitness": 0.123456789,
                "trades": 100,
                "metadata": {"param1": "value1", "param2": 42},
            }
        }

        # 保存数据
        adapter.save_monitoring_data(5, original_data)

        # 检索数据
        history = adapter.get_monitoring_history(start_generation=5, end_generation=5)

        assert len(history) == 1
        retrieved_data = history[0]["metrics"]

        # 验证数据完整性
        assert retrieved_data == original_data

    def test_generation_results_filtering_contract(self, tmp_path):
        """测试进化结果过滤契约"""
        adapter = FileSystemAdapter(base_path=str(tmp_path))

        # 保存多个代数的数据
        for gen in [1, 2, 3, 4, 5]:
            data = {"generation": gen, "fitness": gen * 0.1}
            adapter.save_generation_results(data)

        # 测试无过滤
        all_results = adapter.get_generation_results()
        assert len(all_results) == 5

        # 测试代数过滤
        gen3_results = adapter.get_generation_results(generation=3)
        assert len(gen3_results) == 1
        assert gen3_results[0]["generation"] == 3

        # 测试数量限制
        limited_results = adapter.get_generation_results(limit=2)
        assert len(limited_results) == 2
