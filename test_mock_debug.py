#!/usr/bin/env python3

import sys

sys.path.insert(0, "/app")

from datetime import datetime
from unittest.mock import Mock

from services.data_baseline_service import DataBaseline, StockLifecycle, StockStatus
from trad_data.data_type_definitions import DataType


def test_mock_baseline():
    """测试mock baseline服务"""

    # 直接创建mock对象，模拟测试文件中的逻辑
    def mock_calculate_baseline(
        data_type,
        start_date,
        end_date,
        include_delisted=False,
        include_suspended=True,
        trace_id=None,
        **kwargs,
    ):
        """模拟获取基准数据"""
        trading_days = ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]

        # 使用真实的DataBaseline对象
        stock_details = {
            "000001.SZ": {
                "lifecycle": StockLifecycle(
                    symbol="000001.SZ",
                    name="平安银行",
                    list_date="2024-01-01",
                    delist_date=None,
                    status=StockStatus.LISTED,
                    exchange="SZ",
                ),
                "expected_records": 20,
                "active_trading_days": 20,
            }
        }

        baseline = DataBaseline(
            data_type=data_type,
            total_stocks=50,
            active_stocks=50,
            total_trading_days=len(trading_days),
            expected_records=100,
            start_date=start_date or "2024-01-01",
            end_date=end_date or "2024-01-31",
            calculation_time=datetime.now(),
            stock_details=stock_details,
            trading_days=trading_days,
        )

        return baseline

    # 创建mock服务
    mock_service = Mock()
    mock_service.calculate_baseline.side_effect = mock_calculate_baseline

    # 测试calculate_baseline方法
    result = mock_service.calculate_baseline(
        data_type=DataType.STOCK_TECHNICAL, start_date="2024-01-01", end_date="2024-01-31"
    )

    print(f"Result type: {type(result)}")
    print(f"Has expected_records: {hasattr(result, 'expected_records')}")
    if hasattr(result, "expected_records"):
        print(f"Expected records: {result.expected_records}")
    else:
        print("Expected records: NOT_FOUND")
        print(f"Available attributes: {dir(result)}")


if __name__ == "__main__":
    test_mock_baseline()
