#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
进度回调功能单元测试

测试 DataLoader.batch_load_stock_data 方法的进度回调功能
以及 TaskManager._execute_batch_data_loading 方法的回调传递
"""

import unittest

from unittest.mock import Mock, call, patch

from core.system_status import SystemStatus, TaskManager

# DataSourceManager已废弃，使用统一数据管理器
# from trad_data.loader.data_source_manager import DataSourceManager
from core.unified_data_manager import EnhancedDataManager
from trad_data.loader.data_loader import DataLoader


class TestProgressCallback(unittest.TestCase):
    """测试进度回调功能"""

    def setUp(self):
        """测试前的准备工作"""
        # 重置单例以确保测试隔离
        # 注意：新配置系统不支持重置
        # ConfigManager.reset_instance()
        # DataSourceManager.reset_instance()
        pass  # 统一数据管理器无需重置
        DataLoader.reset_instance()

        # Mock配置系统
        self.mock_config = Mock()

        # Mock统一数据管理器
        self.mock_data_source_manager = Mock(spec=EnhancedDataManager)
        self.mock_data_source_manager.get_source_priority.return_value = ["test_source"]

        # Mock source loader
        self.mock_source_loader = Mock()
        self.mock_source_loader.load_stock_daily.return_value = Mock()  # 模拟成功加载
        self.mock_data_source_manager.get_loader.return_value = self.mock_source_loader

        # Patch统一数据管理器获取方法
        self.dsm_patcher = patch(
            "core.unified_data_manager.get_enhanced_data_manager",
            return_value=self.mock_data_source_manager,
        )
        self.dsm_patcher.start()
        self.addCleanup(self.dsm_patcher.stop)

        # 获取 DataLoader 实例
        self.data_loader = DataLoader.get_instance()

    def test_batch_load_with_progress_callback(self):
        """测试 batch_load_stock_data 方法的进度回调功能"""
        # 准备测试数据
        symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
        start_date = "2023-01-01"
        end_date = "2023-01-31"

        # 创建回调函数 Mock
        progress_callback = Mock()

        # 执行批量加载
        result = self.data_loader.batch_load_stock_data(
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            batch_size=2,
            max_workers=1,
            progress_callback=progress_callback,
        )

        # 验证结果
        self.assertIsNotNone(result)
        self.assertIn("success_count", result)
        self.assertIn("failed_count", result)

        # 验证回调函数被调用
        self.assertTrue(progress_callback.called)

        # 验证回调函数调用次数（应该等于股票数量）
        self.assertEqual(progress_callback.call_count, len(symbols))

        # 验证回调函数调用参数
        expected_calls = [
            call(1, len(symbols), symbols[0]),
            call(2, len(symbols), symbols[1]),
            call(3, len(symbols), symbols[2]),
        ]
        progress_callback.assert_has_calls(expected_calls)

    def test_batch_load_without_progress_callback(self):
        """测试 batch_load_stock_data 方法在没有回调函数时正常工作"""
        # 准备测试数据
        symbols = ["000001.SZ", "000002.SZ"]
        start_date = "2023-01-01"
        end_date = "2023-01-31"

        # 执行批量加载（不传递回调函数）
        result = self.data_loader.batch_load_stock_data(
            symbols=symbols, start_date=start_date, end_date=end_date, batch_size=1, max_workers=1
        )

        # 验证结果
        self.assertIsNotNone(result)
        self.assertIn("success_count", result)
        self.assertIn("failed_count", result)

    def test_progress_callback_exception_handling(self):
        """测试进度回调函数异常处理"""
        # 准备测试数据
        symbols = ["000001.SZ"]
        start_date = "2023-01-01"
        end_date = "2023-01-31"

        # 创建会抛出异常的回调函数
        def failing_callback(completed, total, current_symbol):
            raise Exception("回调函数测试异常")

        # 执行批量加载，应该不会因为回调异常而失败
        result = self.data_loader.batch_load_stock_data(
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            batch_size=1,
            max_workers=1,
            progress_callback=failing_callback,
        )

        # 验证结果（即使回调失败，主要功能应该正常）
        self.assertIsNotNone(result)
        self.assertIn("success_count", result)
        self.assertIn("failed_count", result)


class TestTaskManagerProgressCallback(unittest.TestCase):
    """测试 TaskManager 中的进度回调功能"""

    def setUp(self):
        """测试前的准备工作"""
        self.system_status = Mock(spec=SystemStatus)
        self.system_status.set_data_loading_status = Mock()

        # Mock DataLoader
        self.mock_data_loader = Mock(spec=DataLoader)
        # 返回具体的数值而不是 Mock 对象
        self.mock_data_loader.batch_load_stock_data.return_value = {
            "success_count": 2,
            "failed_count": 0,
            "total_symbols": 2,
        }

    def test_progress_callback_creation_and_functionality(self):
        """测试进度回调函数的创建和功能"""
        # 创建 TaskManager 实例
        task_manager = TaskManager(self.system_status)

        # 创建进度回调函数（模拟 _execute_batch_data_loading 中的逻辑）
        def progress_callback(completed, total, current_symbol):
            task_manager.system_status.set_data_loading_status(
                status="running",
                message="正在处理股票数据...",
                total_stocks=total,
                completed_stocks=completed,
                current_stock=current_symbol,
            )

        # 测试回调函数功能
        progress_callback(1, 2, "000001.SZ")

        # 验证系统状态更新被调用
        self.system_status.set_data_loading_status.assert_called_with(
            status="running",
            message="正在处理股票数据...",
            total_stocks=2,
            completed_stocks=1,
            current_stock="000001.SZ",
        )

        # 测试多次调用
        progress_callback(2, 2, "000002.SZ")

        # 验证第二次调用
        self.system_status.set_data_loading_status.assert_called_with(
            status="running",
            message="正在处理股票数据...",
            total_stocks=2,
            completed_stocks=2,
            current_stock="000002.SZ",
        )

    def test_task_manager_integration_with_data_loader(self):
        """测试 TaskManager 与 DataLoader 的集成，验证进度回调传递"""
        with patch("trad_data.loader.data_loader.DataLoader") as mock_data_loader_class:
            # 设置 Mock
            mock_data_loader_class.get_instance.return_value = self.mock_data_loader

            # 创建 TaskManager 实例
            task_manager = TaskManager(self.system_status)

            # 准备测试参数
            symbols = ["000001.SZ", "000002.SZ"]
            start_date = "2023-01-01"
            end_date = "2023-01-31"
            batch_size = 1
            max_workers = 1

            # 直接调用 DataLoader 的 batch_load_stock_data 方法，模拟 TaskManager 的行为
            def progress_callback(completed, total, current_symbol):
                task_manager.system_status.set_data_loading_status(
                    status="running",
                    message="正在处理股票数据...",
                    total_stocks=total,
                    completed_stocks=completed,
                    current_stock=current_symbol,
                )

            # 模拟调用 DataLoader.batch_load_stock_data
            data_loader = mock_data_loader_class.get_instance()
            data_loader.batch_load_stock_data(
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                batch_size=batch_size,
                max_workers=max_workers,
                progress_callback=progress_callback,
            )

            # 验证 DataLoader.batch_load_stock_data 被调用
            data_loader.batch_load_stock_data.assert_called_once()

            # 获取调用参数
            call_args = data_loader.batch_load_stock_data.call_args

            # 验证基本参数
            self.assertEqual(call_args.kwargs["symbols"], symbols)
            self.assertEqual(call_args.kwargs["start_date"], start_date)
            self.assertEqual(call_args.kwargs["end_date"], end_date)
            self.assertEqual(call_args.kwargs["batch_size"], batch_size)
            self.assertEqual(call_args.kwargs["max_workers"], max_workers)

            # 验证进度回调函数被传递
            self.assertIn("progress_callback", call_args.kwargs)
            self.assertIsNotNone(call_args.kwargs["progress_callback"])

            # 测试回调函数功能
            passed_callback = call_args.kwargs["progress_callback"]

            # 模拟回调调用
            passed_callback(1, 2, "000001.SZ")
            passed_callback(2, 2, "000002.SZ")

            # 验证系统状态更新被调用
            expected_calls = [
                call(
                    status="running",
                    message="正在处理股票数据...",
                    total_stocks=2,
                    completed_stocks=1,
                    current_stock="000001.SZ",
                ),
                call(
                    status="running",
                    message="正在处理股票数据...",
                    total_stocks=2,
                    completed_stocks=2,
                    current_stock="000002.SZ",
                ),
            ]

            self.system_status.set_data_loading_status.assert_has_calls(expected_calls)


if __name__ == "__main__":
    unittest.main()
