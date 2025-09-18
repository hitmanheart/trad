#!/usr/bin/env python3
"""
Catalog UI集成测试

测试Catalog服务与UI组件的集成：
- 数据状态页面显示
- 实时数据更新
- 用户交互响应
"""

import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd
import pytest

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from config.path_manager import PathManager  # noqa: E402
from core.data.catalog_service import CatalogService  # noqa: E402


class TestCatalogUIIntegration:
    """Catalog UI集成测试类"""

    @pytest.fixture
    def temp_data_dir(self):
        """创建临时数据目录"""
        temp_dir = tempfile.mkdtemp(prefix="catalog_ui_test_")
        yield Path(temp_dir)
        shutil.rmtree(temp_dir, ignore_errors=True)

    @pytest.fixture
    def mock_path_manager(self, temp_data_dir):
        """模拟路径管理器"""
        with patch("config.path_manager.PathManager") as mock_pm:
            mock_instance = Mock()
            mock_instance.get_data_dir.return_value = temp_data_dir
            mock_instance.get_unified_data_dir.return_value = temp_data_dir / "unified"
            mock_instance.ensure_dir.return_value = None
            mock_pm.get_instance.return_value = mock_instance
            yield mock_instance

    @pytest.fixture
    def catalog_service_with_data(self, temp_data_dir):
        """创建包含测试数据的Catalog服务"""
        # 确保数据目录存在
        unified_dir = temp_data_dir / "unified"
        unified_dir.mkdir(parents=True, exist_ok=True)

        # 创建各类型数据目录和文件
        self._create_test_data_files(unified_dir)

        # 创建Catalog服务并构建快照
        # 同时mock PathManager和get_data_type_config
        with (
            patch.object(PathManager, "get_data_dir") as mock_get_data_dir,
            patch("core.data.catalog_service.get_data_type_config") as mock_get_config,
        ):
            mock_get_data_dir.return_value = unified_dir

            # Mock get_data_type_config返回测试数据目录
            def mock_config_side_effect(data_type):
                return {"data_directory": str(unified_dir / data_type)}

            mock_get_config.side_effect = mock_config_side_effect

            path_manager = PathManager()
            catalog_service = CatalogService(path_manager=path_manager)
            catalog_service.build_snapshot()

            return catalog_service

    def _create_test_data_files(self, unified_dir):
        """创建测试数据文件"""
        # 股票数据
        stock_dir = unified_dir / "stock"
        stock_dir.mkdir(exist_ok=True)

        stock_symbols = ["000001.SZ", "000002.SZ", "600000.SH"]
        for symbol in stock_symbols:
            stock_data = pd.DataFrame(
                {
                    "ts_code": [symbol] * 100,
                    "trade_date": [f"2024{i:04d}" for i in range(101, 201)],
                    "open": [10.0 + i * 0.1 for i in range(100)],
                    "close": [10.1 + i * 0.1 for i in range(100)],
                    "vol": [1000000 + i * 1000 for i in range(100)],
                }
            )
            stock_data.to_csv(stock_dir / f"{symbol}.csv", index=False)

        # 资金数据
        fund_dir = unified_dir / "fund"
        fund_dir.mkdir(exist_ok=True)

        fund_codes = ["110001", "110002", "110003", "110004"]
        for fund_code in fund_codes:
            fund_data = pd.DataFrame(
                {
                    "fund_code": [fund_code] * 50,
                    "trade_date": [f"2024{i:04d}" for i in range(101, 151)],
                    "net_value": [1.0 + i * 0.01 for i in range(50)],
                    "total_value": [1.0 + i * 0.01 for i in range(50)],
                }
            )
            fund_data.to_csv(fund_dir / f"{fund_code}.csv", index=False)

        # 新闻数据
        news_dir = unified_dir / "news"
        news_dir.mkdir(exist_ok=True)

        news_files = ["news_001.csv", "news_002.csv"]
        for news_file in news_files:
            news_data = pd.DataFrame(
                {
                    "news_id": [f"news_{i:04d}" for i in range(80)],
                    "publish_date": [f"2024{i:04d}" for i in range(101, 181)],
                    "title": [f"新闻标题_{i}" for i in range(80)],
                    "content": [f"新闻内容_{i}" for i in range(80)],
                }
            )
            news_data.to_csv(news_dir / news_file, index=False)

    def test_data_status_display_integration(self, catalog_service_with_data):
        """测试数据状态显示集成"""

        # 模拟UI数据状态组件
        class MockDataStatusUI:
            def __init__(self, catalog_service):
                self.catalog_service = catalog_service
                self.data_summary = None

            def refresh_data_summary(self):
                """刷新数据摘要"""
                self.data_summary = {
                    "stock": self._get_stock_summary(),
                    "fund": self._get_fund_summary(),
                    "news": self._get_news_summary(),
                    "total_files": len(self.catalog_service.get_current_snapshot().entries),
                    "last_update": datetime.now(),
                }
                return self.data_summary

            def _get_stock_summary(self):
                entries = self.catalog_service.get_entries_by_data_type("stock")
                return {
                    "symbols": len(set(e.symbol for e in entries)),
                    "total_records": sum(e.records for e in entries),
                    "date_range": self._get_date_range(entries),
                }

            def _get_fund_summary(self):
                entries = self.catalog_service.get_entries_by_data_type("fund")
                return {
                    "funds": len(set(e.symbol for e in entries)),
                    "total_records": sum(e.records for e in entries),
                }

            def _get_news_summary(self):
                entries = self.catalog_service.get_entries_by_data_type("news")
                return {"files": len(entries), "total_records": sum(e.records for e in entries)}

            def _get_date_range(self, entries):
                if not entries:
                    return None
                dates = [(e.date_start, e.date_end) for e in entries if e.date_start and e.date_end]
                if not dates:
                    return None
                min_date = min(d[0] for d in dates)
                max_date = max(d[1] for d in dates)
                return (min_date, max_date)

        # 创建UI组件并测试
        ui_component = MockDataStatusUI(catalog_service_with_data)
        summary = ui_component.refresh_data_summary()

        # 验证数据摘要
        assert summary is not None
        assert "stock" in summary
        assert "fund" in summary
        assert "news" in summary

        # 验证股票数据摘要
        stock_summary = summary["stock"]
        assert stock_summary["symbols"] == 3  # 3个股票标的
        assert stock_summary["total_records"] == 300  # 每个100条记录

        # 验证资金数据摘要
        fund_summary = summary["fund"]
        assert fund_summary["funds"] == 4  # 4个基金
        assert fund_summary["total_records"] == 200  # 每个50条记录

        # 验证新闻数据摘要
        news_summary = summary["news"]
        assert news_summary["files"] == 2  # 2个新闻文件
        assert news_summary["total_records"] == 160  # 每个80条记录

    def test_real_time_data_update_integration(self, catalog_service_with_data, temp_data_dir):
        """测试实时数据更新集成"""

        # 模拟实时更新UI组件
        class MockRealTimeUI:
            def __init__(self, catalog_service):
                self.catalog_service = catalog_service
                self.update_callbacks = []
                self.last_update_count = 0

            def register_update_callback(self, callback):
                """注册更新回调"""
                self.update_callbacks.append(callback)

            def check_for_updates(self):
                """检查数据更新"""
                current_count = len(self.catalog_service.get_current_snapshot().entries)
                if current_count != self.last_update_count:
                    self.last_update_count = current_count
                    for callback in self.update_callbacks:
                        callback(current_count)
                    return True
                return False

            def simulate_new_data_arrival(self, symbol, data_type):
                """模拟新数据到达"""
                # 创建新数据文件
                data_dir = temp_data_dir / "unified" / data_type
                data_dir.mkdir(exist_ok=True)

                new_file = data_dir / f"{symbol}_new.csv"
                new_data = pd.DataFrame(
                    {
                        "ts_code": [symbol] * 10,
                        "trade_date": ["20241201"] * 10,
                        "close": [15.0] * 10,
                    }
                )
                new_data.to_csv(new_file, index=False)

                # 触发Catalog更新
                self.catalog_service.refresh_snapshot(force=True)

                # 检查UI更新
                return self.check_for_updates()

        # 创建实时UI组件
        realtime_ui = MockRealTimeUI(catalog_service_with_data)

        # 注册更新回调
        update_notifications = []
        realtime_ui.register_update_callback(
            lambda count: update_notifications.append(f"更新通知: {count}个条目")
        )

        # 记录初始状态
        initial_count = len(catalog_service_with_data.get_current_snapshot().entries)

        # 模拟新数据到达
        updated = realtime_ui.simulate_new_data_arrival("000003.SZ", "stock")

        # 验证更新检测
        assert updated is True
        assert len(update_notifications) > 0

        # 验证数据确实增加
        final_count = len(catalog_service_with_data.get_current_snapshot().entries)
        assert final_count > initial_count

    def test_user_interaction_response_integration(self, catalog_service_with_data):
        """测试用户交互响应集成"""

        # 模拟用户交互UI组件
        class MockInteractiveUI:
            def __init__(self, catalog_service):
                self.catalog_service = catalog_service
                self.selected_filters = {"data_type": None, "symbol": None, "date_range": None}

            def apply_data_type_filter(self, data_type):
                """应用数据类型过滤"""
                self.selected_filters["data_type"] = data_type
                return self.catalog_service.get_entries_by_data_type(data_type)

            def apply_symbol_filter(self, symbol):
                """应用标的过滤"""
                self.selected_filters["symbol"] = symbol
                return self.catalog_service.get_entries_by_symbol(symbol)

            def apply_date_range_filter(self, start_date, end_date):
                """应用日期范围过滤"""
                self.selected_filters["date_range"] = (start_date, end_date)
                return self.catalog_service.get_entries_by_date_range(start_date, end_date)

            def get_filtered_summary(self):
                """获取过滤后的摘要"""
                entries = self.catalog_service.get_current_snapshot().entries

                # 应用过滤器
                if self.selected_filters["data_type"]:
                    entries = [
                        e for e in entries if e.data_type == self.selected_filters["data_type"]
                    ]

                if self.selected_filters["symbol"]:
                    entries = [e for e in entries if e.symbol == self.selected_filters["symbol"]]

                if self.selected_filters["date_range"]:
                    start_date, end_date = self.selected_filters["date_range"]
                    entries = [
                        e
                        for e in entries
                        if e.date_start
                        and e.date_end
                        and e.date_start >= start_date
                        and e.date_end <= end_date
                    ]

                return {
                    "total_entries": len(entries),
                    "total_records": sum(e.records for e in entries),
                    "data_types": list(set(e.data_type for e in entries)),
                    "symbols": list(set(e.symbol for e in entries if e.symbol)),
                }

        # 创建交互UI组件
        interactive_ui = MockInteractiveUI(catalog_service_with_data)

        # 测试数据类型过滤
        stock_entries = interactive_ui.apply_data_type_filter("stock")
        assert len(stock_entries) == 3  # 3个股票文件

        summary = interactive_ui.get_filtered_summary()
        assert summary["total_entries"] == 3
        assert "stock" in summary["data_types"]

        # 测试标的过滤
        interactive_ui.selected_filters = {
            "data_type": None,
            "symbol": None,
            "date_range": None,
        }  # 重置
        symbol_entries = interactive_ui.apply_symbol_filter("000001.SZ")
        assert len(symbol_entries) == 1
        assert symbol_entries[0].symbol == "000001.SZ"

        # 测试组合过滤
        interactive_ui.selected_filters["data_type"] = "stock"
        combined_summary = interactive_ui.get_filtered_summary()
        assert combined_summary["total_entries"] == 1  # 只有一个符合条件的条目
        assert "000001.SZ" in combined_summary["symbols"]

    def test_error_handling_ui_integration(self, catalog_service_with_data):
        """测试错误处理UI集成"""

        # 模拟错误处理UI组件
        class MockErrorHandlingUI:
            def __init__(self, catalog_service):
                self.catalog_service = catalog_service
                self.error_messages = []
                self.warning_messages = []

            def safe_get_entries(self, **kwargs):
                """安全获取条目"""
                try:
                    if "data_type" in kwargs:
                        return self.catalog_service.get_entries_by_data_type(kwargs["data_type"])
                    elif "symbol" in kwargs:
                        return self.catalog_service.get_entries_by_symbol(kwargs["symbol"])
                    else:
                        return self.catalog_service.get_current_snapshot().entries
                except Exception as e:
                    self.error_messages.append(f"获取数据失败: {str(e)}")
                    return []

            def validate_data_integrity(self):
                """验证数据完整性"""
                issues = []
                entries = self.catalog_service.get_current_snapshot().entries

                for entry in entries:
                    # 检查文件是否存在
                    if not Path(entry.file_path).exists():
                        issues.append(f"文件不存在: {entry.file_path}")

                    # 检查记录数是否合理
                    if entry.records <= 0:
                        issues.append(f"记录数异常: {entry.symbol} - {entry.records}")

                    # 检查日期范围
                    if entry.date_start and entry.date_end and entry.date_start > entry.date_end:
                        issues.append(
                            f"日期范围异常: {entry.symbol} - {entry.date_start} > {entry.date_end}"
                        )

                if issues:
                    self.warning_messages.extend(issues)

                return len(issues) == 0

        # 创建错误处理UI组件
        error_ui = MockErrorHandlingUI(catalog_service_with_data)

        # 测试正常情况
        entries = error_ui.safe_get_entries(data_type="stock")
        assert len(entries) > 0
        assert len(error_ui.error_messages) == 0

        # 测试异常情况
        entries = error_ui.safe_get_entries(data_type="nonexistent_type")
        assert len(entries) == 0  # 应该返回空列表而不是抛出异常

        # 测试数据完整性验证
        is_valid = error_ui.validate_data_integrity()
        # 由于我们创建的是有效的测试数据，应该通过验证
        assert is_valid is True or len(error_ui.warning_messages) == 0

    def test_performance_monitoring_integration(self, catalog_service_with_data):
        """测试性能监控集成"""
        import time

        # 模拟性能监控UI组件
        class MockPerformanceUI:
            def __init__(self, catalog_service):
                self.catalog_service = catalog_service
                self.performance_metrics = []

            def measure_operation(self, operation_name, operation_func, *args, **kwargs):
                """测量操作性能"""
                start_time = time.time()
                try:
                    result = operation_func(*args, **kwargs)
                    success = True
                    error = None
                except Exception as e:
                    result = None
                    success = False
                    error = str(e)

                end_time = time.time()
                duration = end_time - start_time

                metric = {
                    "operation": operation_name,
                    "duration": duration,
                    "success": success,
                    "error": error,
                    "timestamp": datetime.now(),
                }
                self.performance_metrics.append(metric)

                return result, metric

            def get_performance_summary(self):
                """获取性能摘要"""
                if not self.performance_metrics:
                    return None

                successful_ops = [m for m in self.performance_metrics if m["success"]]
                failed_ops = [m for m in self.performance_metrics if not m["success"]]

                return {
                    "total_operations": len(self.performance_metrics),
                    "successful_operations": len(successful_ops),
                    "failed_operations": len(failed_ops),
                    "average_duration": sum(m["duration"] for m in successful_ops)
                    / len(successful_ops)
                    if successful_ops
                    else 0,
                    "max_duration": max(m["duration"] for m in successful_ops)
                    if successful_ops
                    else 0,
                    "min_duration": min(m["duration"] for m in successful_ops)
                    if successful_ops
                    else 0,
                }

        # 创建性能监控UI组件
        perf_ui = MockPerformanceUI(catalog_service_with_data)

        # 测量各种操作的性能
        operations = [
            ("get_current_snapshot", catalog_service_with_data.get_current_snapshot),
            (
                "get_stock_entries",
                catalog_service_with_data.get_entries_by_data_type,
                "stock_daily",
            ),
            ("get_fund_entries", catalog_service_with_data.get_entries_by_data_type, "fund_flow"),
            (
                "get_index_entries",
                catalog_service_with_data.get_entries_by_data_type,
                "index_daily",
            ),
        ]

        for op_name, op_func, *args in operations:
            result, metric = perf_ui.measure_operation(op_name, op_func, *args)
            assert metric["success"] is True
            assert metric["duration"] >= 0
            assert result is not None

        # 获取性能摘要
        summary = perf_ui.get_performance_summary()
        assert summary is not None
        assert summary["total_operations"] == len(operations)
        assert summary["successful_operations"] == len(operations)
        assert summary["failed_operations"] == 0
        assert summary["average_duration"] >= 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
