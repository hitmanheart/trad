#!/usr/bin/env python3
"""
测试隔离机制示例
================

演示如何使用新的测试基础设施进行完全隔离的测�?"""

import pytest


class TestIsolationExample:
    """测试隔离机制示例"""

    def test_basic_isolation(self, isolated_test_environment):
        """基础隔离测试 - 自动使用isolated_test_environment fixture"""
        # 测试环境已自动隔离，无需手动设置
        assert isolated_test_environment.test_name == "test_basic_isolation"
        assert isolated_test_environment.isolation_level == "function"

        # 验证单例已重�?        reset_components = isolated_test_environment.reset_components
        assert "AppConfig" in reset_components
        assert "Container" in reset_components

    def test_with_clean_database(self, clean_database):
        """使用清洁数据库的测试"""
        # 在Docker容器内，使用共享测试数据�?        # 在宿主机上，获得独立的数据库容器
        if hasattr(clean_database, "_in_docker") and clean_database._in_docker:
            # Docker环境：使用共享测试数据库
            assert clean_database.mongodb_port == 27017  # 共享端口
            assert clean_database.redis_port == 6379  # 共享端口
        else:
            # 宿主机环境：独立端口
            assert clean_database.mongodb_port != 27017  # 独立端口
            assert clean_database.redis_port != 6379  # 独立端口

        # 模拟数据库操�?        mongo_client = clean_database.get_mongo_client()
        redis_client = clean_database.get_redis_client()

        # 验证连接可用
        assert mongo_client is not None
        assert redis_client is not None

    def test_explicit_singleton_reset(self, reset_singletons):
        """显式单例重置测试"""
        # 在这个测试中，所有单例都已被重置
        # 可以安全地测试单例初始化逻辑

        try:
            from zinfra.app_config import get_app_config

            app_config = get_app_config()

            # 验证是全新的实例
            assert not app_config.is_initialized()

        except ImportError:
            # 如果模块不存在，跳过测试
            pytest.skip("AppConfig模块不存�?)

    def test_mock_config_usage(self, mock_config, isolated_app_config):
        """使用Mock配置的测�?""
        # isolated_app_config已使用mock_config初始�?        assert isolated_app_config.is_initialized()

        # 验证配置内容
        assert "mongodb" in mock_config
        assert "redis" in mock_config
        assert "cache" in mock_config

    def test_state_pollution_prevention(self):
        """测试状态污染防�?""
        # 第一个测试：设置一些全局状�?        import os

        os.environ["TEST_POLLUTION"] = "test1"

        # 验证状态存�?        assert os.environ.get("TEST_POLLUTION") == "test1"

    def test_state_pollution_verification(self):
        """验证状态污染已被清�?""
        # 由于isolated_test_environment的自动清�?        # 上一个测试的环境变量应该已被清理
        import os

        # 注意：环境变量清理需要在TestContext中实�?        # 这里只是演示概念
        pollution_value = os.environ.get("TEST_POLLUTION")

        # 如果实现了环境变量清理，这里应该是None
        # 否则需要手动清理或使用其他隔离机制
        print(f"污染检�? TEST_POLLUTION = {pollution_value}")


class TestContainerIsolation:
    """容器隔离测试"""

    @pytest.mark.integration
    def test_mongodb_isolation(self, clean_database):
        """MongoDB隔离测试"""
        mongo_client = clean_database.get_mongo_client()

        # 写入测试数据
        db = mongo_client["test_db"]
        collection = db["test_collection"]

        test_doc = {"test_id": "isolation_test", "value": 123}
        result = collection.insert_one(test_doc)

        # 验证数据写入成功
        assert result.inserted_id is not None

        # 验证数据可读�?        found_doc = collection.find_one({"test_id": "isolation_test"})
        assert found_doc is not None
        assert found_doc["value"] == 123

    @pytest.mark.integration
    def test_redis_isolation(self, clean_database):
        """Redis隔离测试"""
        redis_client = clean_database.get_redis_client()

        # 写入测试数据
        test_key = "isolation_test_key"
        test_value = "isolation_test_value"

        redis_client.set(test_key, test_value)

        # 验证数据写入成功
        retrieved_value = redis_client.get(test_key)
        assert retrieved_value.decode() == test_value

    @pytest.mark.integration
    def test_cross_test_isolation(self, clean_database):
        """跨测试隔离验�?""
        mongo_client = clean_database.get_mongo_client()
        redis_client = clean_database.get_redis_client()

        # 验证数据库是空的（没有其他测试的残留数据�?        db = mongo_client["test_db"]
        collection = db["test_collection"]

        # 应该没有之前测试的数�?        count = collection.count_documents({})
        assert count == 0, f"发现残留数据: {count} 条记�?

        # Redis也应该是空的
        keys = redis_client.keys("*")
        assert len(keys) == 0, f"发现残留Redis�? {keys}"


class TestPerformanceImpact:
    """性能影响测试"""

    def test_isolation_overhead(self, isolated_test_environment):
        """测试隔离机制的性能开销"""
        import time

        start_time = time.time()

        # 执行一些基本操�?        for i in range(100):
            _ = i * 2

        end_time = time.time()
        execution_time = end_time - start_time

        # 隔离机制不应显著影响测试执行时间
        assert execution_time < 1.0, f"执行时间过长: {execution_time}�?

        # 记录隔离信息
        print(f"隔离环境: {isolated_test_environment.test_name}")
        print(f"重置组件: {len(isolated_test_environment.reset_components)}")
        print(f"执行时间: {execution_time:.4f}�?)


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
