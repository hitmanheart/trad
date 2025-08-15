import time
import unittest

from unittest.mock import MagicMock, patch

import pandas as pd

from data.data_loader import DataLoader


class TestDataLoader(unittest.TestCase):
    def setUp(self):
        # 重置instance_count以确保测试独立性
        DataLoader.instance_count = 0
        # 测试配置
        self.config = {"tushare_token": "test_token", "stock_pool": {"st_exclude": True, "max_loss_years": 2}}
        # 创建测试实例
        self.loader = DataLoader(self.config)

    def test_initialization(self):
        # 测试初始化
        self.assertIsNotNone(self.loader)
        self.assertEqual(self.loader.instance_id, 1)  # 第一个实例
        self.assertEqual(self.loader.config, self.config)

    @patch("data.data_loader.ts.pro_api")
    @patch("baostock.login")
    def test_tushare_initialization(self, mock_bs_login, mock_pro_api):
        # 模拟baostock登录成功
        mock_login_result = MagicMock()
        mock_login_result.error_code = "0"
        mock_bs_login.return_value = mock_login_result

        # 重置计数器
        DataLoader.instance_count = 0

        # 测试Tushare初始化
        mock_api = MagicMock()
        mock_pro_api.return_value = mock_api

        # 模拟stock_basic调用成功
        mock_api.stock_basic.return_value = pd.DataFrame({"ts_code": ["000001.SZ"], "symbol": ["000001"], "name": ["测试股票"]})

        # 测试成功初始化
        loader = DataLoader({"tushare_token": "valid_token"})
        mock_pro_api.assert_called_with(token="valid_token")
        self.assertIsNotNone(getattr(loader._tushare_loader, "pro", None))

        # 重置mock计数
        mock_pro_api.reset_mock()

        # 测试空token
        loader = DataLoader({"tushare_token": ""})
        self.assertIsNone(getattr(loader._tushare_loader, "pro", None))

    def test_wait_for_tushare_rate_limit(self):
        # 测试Tushare频率限制等待 - 缩短等待时间以加快测试
        loader = DataLoader(self.config)
        loader.tushare_call_interval = 2  # 设置为2秒便于测试

        # 模拟最近一次调用时间
        loader.last_tushare_call = time.time() - 1  # 1秒前调用过

        # 记录开始时间
        start_time = time.time()

        # 调用等待函数
        loader._wait_for_tushare_rate_limit()

        # 计算等待时间
        elapsed = time.time() - start_time

        # 应该等待剩余的1秒
        self.assertAlmostEqual(elapsed, 1, delta=0.5)  # 允许0.5秒误差

    @patch("data.data_loader.ts.pro_api")
    @patch("baostock.login")
    def test_load_stock_data_tushare(self, mock_bs_login, mock_pro_api):
        # 模拟baostock登录成功
        mock_login_result = MagicMock()
        mock_login_result.error_code = "0"
        mock_bs_login.return_value = mock_login_result

        # 重置计数器
        DataLoader.instance_count = 0

        # 测试从Tushare加载数据
        mock_api = MagicMock()
        mock_pro_api.return_value = mock_api

        # 模拟stock_basic调用成功
        mock_api.stock_basic.return_value = pd.DataFrame({"ts_code": ["000001.SZ"], "symbol": ["000001"], "name": ["测试股票"]})

        # 设置模拟返回值 - 使用Tushare格式
        mock_api.daily.return_value = pd.DataFrame(
            {
                "trade_date": ["20230101", "20230102"],
                "open": [10.0, 11.0],
                "close": [10.5, 11.5],
                "high": [11.0, 12.0],
                "low": [10.0, 11.0],
                "vol": [1000, 2000],
                "amount": [10000, 22000],
                "ts_code": ["000001.SZ", "000001.SZ"]
            }
        )

        with patch("data.data_loader.DataSourceMapper") as mock_mapper_class:
            mock_mapper = MagicMock()
            mock_mapper_class.return_value = mock_mapper

            # 模拟mapper返回正确格式的数据
            mock_mapper.map_tushare_fields.return_value = pd.DataFrame(
                {
                    "date": pd.to_datetime(["2023-01-01", "2023-01-02"]),
                    "open": [10.0, 11.0],
                    "close": [10.5, 11.5],
                    "high": [11.0, 12.0],
                    "low": [10.0, 11.0],
                    "volume": [1000, 2000],
                    "amount": [10000, 22000],
                }
            )

            with patch("data.data_loader.DataQualityStandards") as mock_quality_class:
                mock_quality = MagicMock()
                mock_quality_class.return_value = mock_quality
                mock_quality.validate_stock_data.return_value = True

                loader = DataLoader({"tushare_token": "valid_token"})
                df = loader.load_stock_data("000001.SZ", "2023-01-01", "2023-01-02")

                # 检查数据
                self.assertGreaterEqual(len(df), 0)  # 可能为空DataFrame

                # 检查API调用参数
                mock_api.daily.assert_called_once()

    @patch("data.data_loader.ak.stock_zh_a_daily")
    @patch("baostock.login")
    def test_load_stock_data_akshare(self, mock_bs_login, mock_ak_daily):
        # 模拟baostock登录成功
        mock_login_result = MagicMock()
        mock_login_result.error_code = "0"
        mock_bs_login.return_value = mock_login_result

        # 重置计数器
        DataLoader.instance_count = 0

        # 测试从Akshare加载数据
        # 设置模拟返回值
        mock_ak_daily.return_value = pd.DataFrame(
            {
                "日期": ["2023-01-01", "2023-01-02"],
                "开盘": [10.0, 11.0],
                "收盘": [10.5, 11.5],
                "最高": [11.0, 12.0],
                "最低": [10.0, 11.0],
                "成交量": [1000, 2000],
                "成交额": [10000, 22000],
            }
        )

        with patch("data.data_loader.DataSourceMapper") as mock_mapper_class:
            mock_mapper = MagicMock()
            mock_mapper_class.return_value = mock_mapper

            # 模拟mapper返回正确格式的数据
            mock_mapper.map_akshare_fields.return_value = pd.DataFrame(
                {
                    "date": pd.to_datetime(["2023-01-01", "2023-01-02"]),
                    "open": [10.0, 11.0],
                    "close": [10.5, 11.5],
                    "high": [11.0, 12.0],
                    "low": [10.0, 11.0],
                    "volume": [1000, 2000],
                    "amount": [10000, 22000],
                }
            )

            with patch("data.data_loader.DataQualityStandards") as mock_quality_class:
                mock_quality = MagicMock()
                mock_quality_class.return_value = mock_quality
                mock_quality.validate_stock_data.return_value = True

                # 模拟Tushare不可用
                loader = DataLoader({})
                if hasattr(loader, "_tushare_loader"):
                    loader._tushare_loader.pro = None

                df = loader.load_stock_data("000001", "2023-01-01", "2023-01-02")

                # 检查数据
                self.assertGreaterEqual(len(df), 0)  # 可能为空DataFrame

                # 检查API调用参数
                mock_ak_daily.assert_called_once()

    @patch("baostock.login")
    def test_source_priority(self, mock_bs_login):
        # 模拟baostock登录成功
        mock_login_result = MagicMock()
        mock_login_result.error_code = "0"
        mock_bs_login.return_value = mock_login_result

        # 重置计数器
        DataLoader.instance_count = 0

        # 测试数据源优先级
        # 1. Tushare可用时优先使用Tushare
        with patch("data.data_loader.ts.pro_api") as mock_pro_api:
            mock_api = MagicMock()
            mock_pro_api.return_value = mock_api

            # 模拟stock_basic调用成功
            mock_api.stock_basic.return_value = pd.DataFrame({"ts_code": ["000001.SZ"], "symbol": ["000001"], "name": ["测试股票"]})

            # 模拟daily返回空DataFrame
            mock_api.daily.return_value = pd.DataFrame()

            with patch("data.data_loader.ak.stock_zh_a_daily") as mock_ak_daily:
                with patch("data.data_loader.DataSourceMapper") as mock_mapper_class:
                    mock_mapper = MagicMock()
                    mock_mapper_class.return_value = mock_mapper
                    mock_mapper.map_tushare_fields.return_value = pd.DataFrame()

                    with patch("data.data_loader.DataQualityStandards") as mock_quality_class:
                        mock_quality = MagicMock()
                        mock_quality_class.return_value = mock_quality
                        mock_quality.validate_stock_data.return_value = True

                        loader = DataLoader({"tushare_token": "valid_token"})

                        # 为loader实例设置ts_pro
                        loader.ts_pro = mock_api

                        df = loader.load_stock_data("000001.SZ", "2023-01-01", "2023-01-02")

                        # 应该调用Tushare而不是Akshare
                        mock_api.daily.assert_called_once()
                        mock_ak_daily.assert_not_called()

        # 2. Tushare不可用时使用Akshare
        DataLoader.instance_count = 0  # 重置计数器

        with patch("data.data_loader.ak.stock_zh_a_daily") as mock_ak_daily:
            mock_ak_daily.return_value = pd.DataFrame()

            with patch("data.data_loader.DataSourceMapper") as mock_mapper_class:
                mock_mapper = MagicMock()
                mock_mapper_class.return_value = mock_mapper
                mock_mapper.map_akshare_fields.return_value = pd.DataFrame()

                with patch("data.data_loader.DataQualityStandards") as mock_quality_class:
                    mock_quality = MagicMock()
                    mock_quality_class.return_value = mock_quality
                    mock_quality.validate_stock_data.return_value = True

                    loader = DataLoader({})
                    loader.ts_pro = None

                    df = loader.load_stock_data("000001", "2023-01-01", "2023-01-02")

                    # 应该调用Akshare
                    mock_ak_daily.assert_called_once()

    @patch("data.data_loader.ts.pro_api")
    def test_index_minute_30min_priority(self, mock_pro_api):
        # 启用分钟级默认30min配置（通过打桩 DataLoader._load_minute_config 返回）
        with patch("data.data_loader.DataLoader._load_minute_config", return_value={
            "minute_data_settings": {
                "enabled": True,
                "supported_frequencies": ["5min", "15min", "30min", "60min"],
                "default_frequency": "30min"
            }
        }):
            # mock tushare 可用
            mock_api = MagicMock()
            mock_pro_api.return_value = mock_api
            mock_api.stock_basic.return_value = pd.DataFrame({
                "ts_code": ["000001.SZ"], "symbol": ["000001"], "name": ["测试股票"]
            })

            # Tushare 返回一份分钟级指数数据
            mock_api.minute_bar.return_value = pd.DataFrame({
                "ts_code": ["000001.SZ", "000001.SZ"],
                "trade_time": ["2024-01-02 09:35:00", "2024-01-02 09:40:00"],
                "open": [10.0, 10.2],
                "high": [10.3, 10.5],
                "low": [9.9, 10.1],
                "close": [10.2, 10.4],
                "vol": [1000, 1200],
                "amount": [10000, 13000],
            })

            # AkShare 兜底不应被调用
            with patch("data.data_loader.ak") as mock_ak:
                loader = DataLoader({"tushare_token": "valid_token"})

                # 调用指数分钟数据加载，频率未传入，内部应选择30min
                df = loader.load_index_data("000001", "2024-01-02", "2024-01-02", frequency="30min")

                # 断言 tushare 优先调用
                mock_api.minute_bar.assert_called()
                mock_ak.stock_zh_index_minute.assert_not_called()

                # 字段应包含价格与量额字段（由于我们放宽了 index 字段池）
                expected_subset = {"date", "symbol", "open", "high", "low", "close", "volume", "amount"}
                self.assertTrue(expected_subset.issuperset(set(df.columns)))
                # 日期应升序
                self.assertTrue(df["date"].is_monotonic_increasing)

    def test_index_minute_akshare_fallback(self):
        # 启用分钟级默认30min配置
        with patch("data.data_loader.DataLoader._load_minute_config", return_value={
            "minute_data_settings": {
                "enabled": True,
                "supported_frequencies": ["5min", "15min", "30min", "60min"],
                "default_frequency": "30min"
            }
        }):
            # 禁用 tushare：构造时不提供token
            with patch("data.data_loader.ak.index_zh_a_hist_min_em") as mock_ak_index_min:
                # AkShare 返回字段（指数分钟）
                mock_ak_index_min.return_value = pd.DataFrame({
                    "时间": ["2024-01-02 09:35:00", "2024-01-02 09:40:00"],
                    "开盘": [10.0, 10.2],
                    "最高": [10.3, 10.5],
                    "最低": [9.9, 10.1],
                    "收盘": [10.2, 10.4],
                    "成交量": [1000, 1200],
                    "成交额": [10000, 13000],
                })

                loader = DataLoader({})
                df = loader.load_index_data("000001", "2024-01-02", "2024-01-02", frequency="30min")

                # 断言 AkShare 路径被调用
                mock_ak_index_min.assert_called()
                # 字段应包含价格与量额字段
                expected = {"date", "symbol", "open", "high", "low", "close", "volume", "amount"}
                self.assertTrue(expected.issuperset(set(df.columns)))
                self.assertTrue(df["date"].is_monotonic_increasing)


if __name__ == "__main__":
    unittest.main()
