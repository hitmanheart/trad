#!/usr/bin/env python3
"""测试重构后的页面功能"""

from zui.pages.alert_center_page import AlertCenterPage
from zui.pages.background_service_page import BackgroundServicePage
from zui.pages.data_management_page import DataManagementPage
from zui.pages.stock_pool_stats_page import StockPoolStatsPage


def test_pages():
    """测试所有重构页面的基本功能"""
    # 测试 BackgroundServicePage
    bg_page = BackgroundServicePage()
    print(f"✅ BackgroundServicePage - 标题: {bg_page.title}")
    print(f"   日志器: {type(bg_page.logger)}")
    print(f"   性能管理器: {type(bg_page.web_performance_manager)}")

    # 测试 AlertCenterPage
    alert_page = AlertCenterPage()
    print(f"✅ AlertCenterPage - 标题: {alert_page.title}")
    print(f"   日志器: {type(alert_page.logger)}")
    print(f"   性能管理器: {type(alert_page.web_performance_manager)}")

    # 测试 DataManagementPage
    data_page = DataManagementPage()
    print(f"✅ DataManagementPage - 标题: {data_page.title}")
    print(f"   日志器: {type(data_page.logger)}")
    print(f"   性能管理器: {type(data_page.web_performance_manager)}")

    # 测试 StockPoolStatsPage
    stats_page = StockPoolStatsPage()
    print(f"✅ StockPoolStatsPage - 标题: {stats_page.title}")
    print(f"   日志器: {type(stats_page.logger)}")
    print(f"   性能管理器: {type(stats_page.web_performance_manager)}")

    print("\n🎉 所有重构页面测试通过！")

if __name__ == "__main__":
    test_pages()
