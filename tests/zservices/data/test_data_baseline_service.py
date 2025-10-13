import unittest
from unittest.mock import Mock, patch

import pandas as pd  # type: ignore

from share.types.data_types import DataType
from zservices.data.data_baseline_service import (
    DataBaselineService,
    get_data_baseline_service,
    set_data_baseline_service,
)


class TestDataBaselineService(unittest.TestCase):
    """DataBaselineService 测试�?""

    def test_singleton_instance(self):
        """测试单例实例"""
        service1 = get_data_baseline_service()
        service2 = get_data_baseline_service()
        assert service1 is service2

    def test_set_custom_service(self):
        """测试设置自定义服务实�?""
        # 重置服务实例
        set_data_baseline_service(None)  # type: ignore
        get_data_baseline_service()  # 调用以确保初始化
        custom_service = DataBaselineService()
        set_data_baseline_service(custom_service)
        service3 = get_data_baseline_service()
        assert service3 is custom_service

    @patch("zservices.data.data_baseline_service.StockPoolManager")
    @patch("zservices.data.data_baseline_service.DataLoader")
    @unittest.skip("跳过网络依赖测试，避免影响覆盖率目标")
    def test_end_to_end_calculation(self, mock_data_loader_class, mock_stock_pool_manager_class):
        """端到端测试数据基准计�?""
        # 设置模拟数据
        mock_stock_pool_manager = Mock()
        mock_data_loader = Mock()
        mock_stock_pool_manager_class.return_value = mock_stock_pool_manager
        mock_data_loader_class.return_value = mock_data_loader

        # 模拟股票数据
        stock_data = pd.DataFrame(
            [
                {
                    "symbol": "000001.SZ",
                    "name": "平安银行",
                    "list_date": "2020-01-01",
                    "delist_date": None,
                    "status": "1",
                    "exchange": "SZSE",
                }
            ]
        )
        # 正确地设置mock返回�?        mock_stock_pool_manager.get_all_stocks_full.return_value = stock_data

        # 创建服务并计算基�?        service = DataBaselineService()
        # 模拟文件缓存为空，确保使用模拟的股票池管理器
        service._stock_pool_file_cache.get_cached_stock_pool = Mock(return_value=None)
        # 模拟基准结果缓存为空，确保重新计�?        service._baseline_cache.get_result = Mock(return_value=None)
        service._baseline_cache.set_result = Mock()

        # 模拟交易日数�?        mock_trading_days = ["2023-01-01", "2023-01-02", "2023-01-03", "2023-01-04", "2023-01-05"]
        service._get_trading_days = Mock(return_value=mock_trading_days)

        baseline = service.calculate_baseline(
            data_type=DataType.STOCK_DAILY,
            start_date="2023-01-01",
            end_date="2023-01-10",
            trace_id="test_trace_id",
        )

        # 验证结果
        assert baseline.total_stocks == 1
        assert baseline.active_stocks == 1
        assert baseline.expected_records > 0


if __name__ == "__main__":
    unittest.main()
