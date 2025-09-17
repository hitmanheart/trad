#!/usr/bin/env python3
"""
策略注册表增强测试模块

测试StrategyRegistry类的核心功能，包括策略注册、查询、状态管理等。
"""

import json
import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

from strategies.strategy_registry import (
    StrategyMetadata,
    StrategyRegistry,
    StrategyStatus,
    StrategyType,
    get_registry,
    get_strategy,
    list_pending_strategies,
    register_strategy,
    update_strategy_status,
)


class TestStrategyRegistry(unittest.TestCase):
    """策略注册表测试类"""

    def setUp(self):
        """测试前准备"""
        # 创建临时目录用于测试
        self.temp_dir = tempfile.mkdtemp()
        self.registry_path = os.path.join(self.temp_dir, "test_registry.json")

        # 创建测试用的策略元数据
        self.test_metadata = StrategyMetadata(
            strategy_id="test_strategy_001",
            name="测试策略",
            description="这是一个测试策略",
            type=StrategyType.EXPERIMENTAL.value,
            status=StrategyStatus.PENDING.value,
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            version="1.0",
            tags=["test", "experimental"],
            parameters={"param1": 1, "param2": "test"},
            performance_metrics={"sharpe_ratio": 1.5, "return": 0.15},
            environment_affinity={"bull": 0.8, "bear": 0.3},
        )

    def tearDown(self):
        """测试后清理"""
        # 清理临时文件
        if os.path.exists(self.registry_path):
            os.remove(self.registry_path)
        os.rmdir(self.temp_dir)

    def test_init_creates_registry_file(self):
        """测试初始化时创建注册表文件"""
        registry = StrategyRegistry(self.registry_path)

        self.assertTrue(os.path.exists(self.registry_path))

        # 验证文件内容
        with open(self.registry_path, encoding="utf-8") as f:
            data = json.load(f)

        self.assertIn("strategies", data)
        self.assertIn("metadata", data)
        self.assertEqual(data["metadata"]["version"], "1.0")

    def test_register_strategy_success(self):
        """测试成功注册策略"""
        registry = StrategyRegistry(self.registry_path)

        strategy_id = registry.register_strategy(self.test_metadata)

        self.assertIsNotNone(strategy_id)
        self.assertEqual(strategy_id, self.test_metadata.strategy_id)

        # 验证策略被保存
        retrieved = registry.get_strategy(strategy_id)
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.name, self.test_metadata.name)

    def test_register_strategy_duplicate_id(self):
        """测试注册重复ID的策略"""
        registry = StrategyRegistry(self.registry_path)

        # 第一次注册
        strategy_id = registry.register_strategy(self.test_metadata)
        self.assertIsNotNone(strategy_id)

        # 第二次注册相同ID
        duplicate_metadata = StrategyMetadata(
            strategy_id="test_strategy_001",  # 相同ID
            name="重复策略",
            description="重复的策略",
            type=StrategyType.MANUAL.value,
            status=StrategyStatus.PENDING.value,
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            version="2.0",
        )

        # 应该更新现有策略而不是创建新的
        updated_id = registry.register_strategy(duplicate_metadata)
        self.assertEqual(updated_id, strategy_id)

        # 验证策略被更新
        retrieved = registry.get_strategy(strategy_id)
        self.assertEqual(retrieved.name, "重复策略")
        self.assertEqual(retrieved.version, "2.0")

    def test_get_strategy_existing(self):
        """测试获取存在的策略"""
        registry = StrategyRegistry(self.registry_path)

        # 注册策略
        strategy_id = registry.register_strategy(self.test_metadata)

        # 获取策略
        retrieved = registry.get_strategy(strategy_id)

        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.strategy_id, strategy_id)
        self.assertEqual(retrieved.name, self.test_metadata.name)
        self.assertEqual(retrieved.type, self.test_metadata.type)

    def test_get_strategy_nonexistent(self):
        """测试获取不存在的策略"""
        registry = StrategyRegistry(self.registry_path)

        retrieved = registry.get_strategy("nonexistent_id")

        self.assertIsNone(retrieved)

    def test_update_strategy_status_success(self):
        """测试成功更新策略状态"""
        registry = StrategyRegistry(self.registry_path)

        # 注册策略
        strategy_id = registry.register_strategy(self.test_metadata)

        # 更新状态
        result = registry.update_strategy_status(strategy_id, StrategyStatus.ACTIVE)

        self.assertTrue(result)

        # 验证状态被更新
        retrieved = registry.get_strategy(strategy_id)
        self.assertEqual(retrieved.status, StrategyStatus.ACTIVE.value)

    def test_update_strategy_status_nonexistent(self):
        """测试更新不存在策略的状态"""
        registry = StrategyRegistry(self.registry_path)

        result = registry.update_strategy_status("nonexistent_id", StrategyStatus.ACTIVE)

        self.assertFalse(result)

    def test_list_strategies_all(self):
        """测试列出所有策略"""
        registry = StrategyRegistry(self.registry_path)

        # 注册多个策略
        strategy1 = self.test_metadata
        strategy2 = StrategyMetadata(
            strategy_id="test_strategy_002",
            name="第二个策略",
            description="第二个测试策略",
            type=StrategyType.MANUAL.value,
            status=StrategyStatus.ACTIVE.value,
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            version="1.0",
        )

        registry.register_strategy(strategy1)
        registry.register_strategy(strategy2)

        # 列出所有策略
        all_strategies = registry.list_strategies()

        self.assertEqual(len(all_strategies), 2)
        strategy_ids = [s.strategy_id for s in all_strategies]
        self.assertIn("test_strategy_001", strategy_ids)
        self.assertIn("test_strategy_002", strategy_ids)

    def test_list_strategies_by_status(self):
        """测试按状态筛选策略"""
        registry = StrategyRegistry(self.registry_path)

        # 注册不同状态的策略
        pending_strategy = self.test_metadata
        active_strategy = StrategyMetadata(
            strategy_id="test_strategy_002",
            name="活跃策略",
            description="活跃的策略",
            type=StrategyType.MANUAL.value,
            status=StrategyStatus.ACTIVE.value,
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            version="1.0",
        )

        registry.register_strategy(pending_strategy)
        registry.register_strategy(active_strategy)

        # 按状态筛选
        pending_strategies = registry.list_strategies(status=StrategyStatus.PENDING)
        active_strategies = registry.list_strategies(status=StrategyStatus.ACTIVE)

        self.assertEqual(len(pending_strategies), 1)
        self.assertEqual(len(active_strategies), 1)
        self.assertEqual(pending_strategies[0].strategy_id, "test_strategy_001")
        self.assertEqual(active_strategies[0].strategy_id, "test_strategy_002")

    def test_list_strategies_by_type(self):
        """测试按类型筛选策略"""
        registry = StrategyRegistry(self.registry_path)

        # 注册不同类型的策略
        experimental_strategy = self.test_metadata
        manual_strategy = StrategyMetadata(
            strategy_id="test_strategy_002",
            name="手动策略",
            description="手动创建的策略",
            type=StrategyType.MANUAL.value,
            status=StrategyStatus.PENDING.value,
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            version="1.0",
        )

        registry.register_strategy(experimental_strategy)
        registry.register_strategy(manual_strategy)

        # 按类型筛选
        experimental_strategies = registry.list_strategies(strategy_type=StrategyType.EXPERIMENTAL)
        manual_strategies = registry.list_strategies(strategy_type=StrategyType.MANUAL)

        self.assertEqual(len(experimental_strategies), 1)
        self.assertEqual(len(manual_strategies), 1)
        self.assertEqual(experimental_strategies[0].strategy_id, "test_strategy_001")
        self.assertEqual(manual_strategies[0].strategy_id, "test_strategy_002")

    def test_get_pending_strategies(self):
        """测试获取待验证策略"""
        registry = StrategyRegistry(self.registry_path)

        # 注册待验证策略
        registry.register_strategy(self.test_metadata)

        pending_strategies = registry.get_pending_strategies()

        self.assertEqual(len(pending_strategies), 1)
        self.assertEqual(pending_strategies[0].strategy_id, "test_strategy_001")

    def test_get_active_strategies(self):
        """测试获取活跃策略"""
        registry = StrategyRegistry(self.registry_path)

        # 注册并激活策略
        strategy_id = registry.register_strategy(self.test_metadata)
        registry.update_strategy_status(strategy_id, StrategyStatus.ACTIVE)

        active_strategies = registry.get_active_strategies()

        self.assertEqual(len(active_strategies), 1)
        self.assertEqual(active_strategies[0].strategy_id, "test_strategy_001")

    def test_delete_strategy_success(self):
        """测试成功删除策略（软删除）"""
        registry = StrategyRegistry(self.registry_path)

        # 注册策略
        strategy_id = registry.register_strategy(self.test_metadata)

        # 删除策略（实际是软删除，状态变为RETIRED）
        result = registry.delete_strategy(strategy_id)

        self.assertTrue(result)

        # 验证策略状态变为RETIRED（软删除）
        retrieved = registry.get_strategy(strategy_id)
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.status, StrategyStatus.RETIRED.value)

    def test_delete_strategy_nonexistent(self):
        """测试删除不存在的策略"""
        registry = StrategyRegistry(self.registry_path)

        result = registry.delete_strategy("nonexistent_id")

        self.assertFalse(result)

    def test_register_generated_strategy(self):
        """测试注册生成的策略"""
        registry = StrategyRegistry(self.registry_path)

        strategy_data = {
            "name": "生成的策略",
            "description": "自动生成的策略",
            "parameters": {"param1": "value1"},
            "performance_metrics": {"sharpe_ratio": 2.0},
            "environment_affinity": {"bull": 0.9},
        }

        strategy_id = registry.register_generated_strategy(strategy_data)

        self.assertIsNotNone(strategy_id)

        # 验证策略被注册
        retrieved = registry.get_strategy(strategy_id)
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.name, "生成的策略")
        self.assertEqual(retrieved.type, StrategyType.GENERATED.value)
        self.assertEqual(retrieved.status, StrategyStatus.PENDING.value)


class TestStrategyRegistryGlobalFunctions(unittest.TestCase):
    """测试策略注册表全局函数"""

    def setUp(self):
        """测试前准备"""
        self.temp_dir = tempfile.mkdtemp()
        self.registry_path = os.path.join(self.temp_dir, "global_test_registry.json")

        # 创建测试用的策略元数据
        self.test_metadata = StrategyMetadata(
            strategy_id="global_test_001",
            name="全局测试策略",
            description="用于测试全局函数的策略",
            type=StrategyType.EXPERIMENTAL.value,
            status=StrategyStatus.PENDING.value,
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            version="1.0",
        )

    def tearDown(self):
        """测试后清理"""
        if os.path.exists(self.registry_path):
            os.remove(self.registry_path)
        os.rmdir(self.temp_dir)

    @patch("strategies.strategy_registry._registry_instance", None)
    @patch("strategies.strategy_registry.StrategyRegistry")
    def test_get_registry_singleton(self, mock_registry_class):
        """测试获取注册表单例"""
        mock_instance = MagicMock()
        mock_registry_class.return_value = mock_instance

        # 第一次调用
        registry1 = get_registry()

        # 第二次调用
        registry2 = get_registry()

        # 应该返回同一个实例
        self.assertEqual(registry1, registry2)
        # 构造函数只应该被调用一次
        mock_registry_class.assert_called_once()

    @patch("strategies.strategy_registry.get_registry")
    def test_register_strategy_global(self, mock_get_registry):
        """测试全局注册策略函数"""
        mock_registry = MagicMock()
        mock_registry.register_strategy.return_value = "test_id"
        mock_get_registry.return_value = mock_registry

        result = register_strategy(self.test_metadata)

        self.assertEqual(result, "test_id")
        mock_registry.register_strategy.assert_called_once_with(self.test_metadata)

    @patch("strategies.strategy_registry.get_registry")
    def test_get_strategy_global(self, mock_get_registry):
        """测试全局获取策略函数"""
        mock_registry = MagicMock()
        mock_registry.get_strategy.return_value = self.test_metadata
        mock_get_registry.return_value = mock_registry

        result = get_strategy("test_id")

        self.assertEqual(result, self.test_metadata)
        mock_registry.get_strategy.assert_called_once_with("test_id")

    @patch("strategies.strategy_registry.get_registry")
    def test_list_pending_strategies_global(self, mock_get_registry):
        """测试全局列出待验证策略函数"""
        mock_registry = MagicMock()
        mock_registry.get_pending_strategies.return_value = [self.test_metadata]
        mock_get_registry.return_value = mock_registry

        result = list_pending_strategies()

        self.assertEqual(result, [self.test_metadata])
        mock_registry.get_pending_strategies.assert_called_once()

    @patch("strategies.strategy_registry.get_registry")
    def test_update_strategy_status_global(self, mock_get_registry):
        """测试全局更新策略状态函数"""
        mock_registry = MagicMock()
        mock_registry.update_strategy_status.return_value = True
        mock_get_registry.return_value = mock_registry

        result = update_strategy_status("test_id", StrategyStatus.ACTIVE)

        self.assertTrue(result)
        mock_registry.update_strategy_status.assert_called_once_with(
            "test_id", StrategyStatus.ACTIVE
        )


if __name__ == "__main__":
    unittest.main()
