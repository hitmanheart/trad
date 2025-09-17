from datetime import datetime
from unittest.mock import Mock, patch

import pandas as pd

from services.handlers.index_data_handler import IndexDataHandler
from trad_data.data_type_definitions import DataType


class TestIndexDataHandler:
    """指数数据处理器测试类"""

    def setup_method(self):
        """测试前置设置"""
        self.handler = IndexDataHandler()
        self.test_symbols = ["000001.SH", "399001.SZ", "000300.SH"]
        self.start_date = datetime(2024, 1, 1)
        self.end_date = datetime(2024, 1, 31)

    def test_init(self):
        """测试初始化"""
        assert self.handler.data_type == DataType.INDEX_DAILY
        assert hasattr(self.handler, "logger")

    def test_get_supported_symbols(self):
        """测试获取支持的指数符号"""
        # 直接mock universe_resolver的get_major_indices方法
        self.handler.universe_resolver.get_major_indices = Mock(
            return_value=["000001.SH", "399001.SZ", "000300.SH", "399006.SZ", "000905.SH"]
        )

        symbols = self.handler.get_supported_symbols()

        self.handler.universe_resolver.get_major_indices.assert_called_once()
        assert isinstance(symbols, list)
        assert len(symbols) > 0
        assert "000001.SH" in symbols

    def test_get_supported_symbols_fallback(self):
        """测试获取支持的指数代码列表 - 异常回退"""
        with patch(
            "services.universe_resolver.UniverseResolver", side_effect=Exception("Mock error")
        ):
            symbols = self.handler.get_supported_symbols()

            # 应该返回默认列表
            assert isinstance(symbols, list)
            assert len(symbols) > 0
            assert "000001.SH" in symbols

    def test_download_data_success(self):
        """测试数据下载成功"""
        # 模拟data_loader返回数据
        mock_data = pd.DataFrame(
            {
                "日期": ["2024-01-01", "2024-01-02"],
                "开盘": [3000.0, 3010.0],
                "收盘": [3005.0, 3015.0],
                "最高": [3008.0, 3018.0],
                "最低": [2998.0, 3008.0],
                "成交量": [1000000, 1100000],
                "成交额": [50000000, 55000000],
            }
        )
        self.handler.data_loader.get_index_data = Mock(return_value=mock_data)

        result = self.handler.download_data(
            symbols=self.test_symbols, start_date=self.start_date, end_date=self.end_date
        )

        assert result["success"] is True
        assert "data" in result
        assert len(result["data"]) == len(self.test_symbols)

    def test_download_data_failure(self):
        """测试数据下载失败"""
        self.handler.data_loader.get_index_data = Mock(side_effect=Exception("网络错误"))

        result = self.handler.download_data(
            symbols=self.test_symbols, start_date=self.start_date, end_date=self.end_date
        )

        assert result["success"] is False
        assert "error" in result

    @patch("os.path.exists")
    @patch("pandas.read_csv")
    def test_get_coverage_status_with_data(self, mock_read_csv, mock_exists):
        """测试获取覆盖状态 - 有数据"""
        mock_exists.return_value = True
        mock_data = pd.DataFrame(
            {"date": ["2024-01-01", "2024-01-02", "2024-01-03"], "close": [3000.0, 3010.0, 3020.0]}
        )
        mock_read_csv.return_value = mock_data

        with patch.object(self.handler, "_get_data_file_path", return_value="/mock/path.csv"):
            status = self.handler.get_coverage_status(
                symbol="000001.SH", start_date=self.start_date, end_date=self.end_date
            )

        assert status["has_data"] is True
        assert status["coverage_ratio"] > 0
        assert "date_range" in status

    @patch("os.path.exists")
    def test_get_coverage_status_no_data(self, mock_exists):
        """测试获取覆盖状态 - 无数据"""
        mock_exists.return_value = False

        with patch.object(self.handler, "_get_data_file_path", return_value="/mock/path.csv"):
            status = self.handler.get_coverage_status(
                symbol="000001.SH", start_date=self.start_date, end_date=self.end_date
            )

        assert status["has_data"] is False
        assert status["coverage_ratio"] == 0.0

    @patch("os.path.exists")
    @patch("pandas.read_csv")
    def test_get_data_summary_with_data(self, mock_read_csv, mock_exists):
        """测试获取数据概要 - 有数据"""
        mock_exists.return_value = True
        mock_data = pd.DataFrame(
            {
                "date": ["2024-01-01", "2024-01-02", "2024-01-03"],
                "close": [3000.0, 3010.0, 3020.0],
                "volume": [1000000, 1100000, 1200000],
            }
        )
        mock_read_csv.return_value = mock_data

        with patch.object(self.handler, "_get_data_file_path", return_value="/mock/path.csv"):
            summary = self.handler.get_data_summary("000001.SH")

        assert summary["total_records"] == 3
        assert summary["date_range"]["start"] == "2024-01-01"
        assert summary["date_range"]["end"] == "2024-01-03"
        assert "avg_close" in summary
        assert "avg_volume" in summary

    @patch("os.path.exists")
    def test_get_data_summary_no_data(self, mock_exists):
        """测试获取数据概要 - 无数据"""
        mock_exists.return_value = False

        with patch.object(self.handler, "_get_data_file_path", return_value="/mock/path.csv"):
            summary = self.handler.get_data_summary("000001.SH")

        assert summary["total_records"] == 0
        assert summary["has_data"] is False

    def test_validate_data_format_valid(self):
        """测试数据格式验证 - 有效数据"""
        valid_data = pd.DataFrame(
            {
                "date": ["2024-01-01", "2024-01-02"],
                "open": [3000.0, 3010.0],
                "close": [3005.0, 3015.0],
                "high": [3008.0, 3018.0],
                "low": [2998.0, 3008.0],
                "volume": [1000000, 1100000],
            }
        )

        result = self.handler.validate_data_format(valid_data)
        assert result["is_valid"] is True
        assert len(result["errors"]) == 0

    def test_validate_data_format_invalid(self):
        """测试数据格式验证 - 无效数据"""
        invalid_data = pd.DataFrame(
            {
                "date": ["2024-01-01", "2024-01-02"],
                "close": [3005.0, 3015.0],
                # 缺少必需字段
            }
        )

        result = self.handler.validate_data_format(invalid_data)
        assert result["is_valid"] is False
        assert len(result["errors"]) > 0

    def test_get_data_file_path(self):
        """测试获取数据文件路径"""
        with patch.object(self.handler, "data_dir", "/app/data"):
            path = self.handler._get_data_file_path("000001.SH")

            assert "/app/data" in path
            assert "index" in path
            assert "000001.SH" in path
            assert path.endswith(".csv")

    @patch("pandas.DataFrame.to_csv")
    @patch("os.makedirs")
    def test_save_data_success(self, mock_makedirs, mock_to_csv):
        """测试保存数据成功"""
        test_data = pd.DataFrame({"date": ["2024-01-01"], "close": [3000.0]})

        with patch.object(self.handler, "_get_data_file_path", return_value="/mock/path.csv"):
            result = self.handler.save_data("000001.SH", test_data)

        assert result["success"] is True
        mock_to_csv.assert_called_once()

    @patch("pandas.DataFrame.to_csv")
    def test_save_data_failure(self, mock_to_csv):
        """测试保存数据失败"""
        mock_to_csv.side_effect = Exception("写入失败")

        test_data = pd.DataFrame({"date": ["2024-01-01"], "close": [3000.0]})

        with patch.object(self.handler, "_get_data_file_path", return_value="/mock/path.csv"):
            result = self.handler.save_data("000001.SH", test_data)

        assert result["success"] is False
        assert "error" in result
