#!/usr/bin/env python3
"""
测试 AccurateCoverageAnalyzer �?CatalogEntry 对象的正确处�?
验证修复后的 _get_file_entries 方法能够正确访问 CatalogEntry 的属性，
而不是使用错误的字典访问语法�?"""

import sys
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, "/app")

from zservices.services.accurate_coverage_analyzer import AccurateCoverageAnalyzer
from zinfra.persistence.catalog_service import CatalogEntry


class TestAccurateCoverageAnalyzerCatalogEntryFix:
    """测试 AccurateCoverageAnalyzer �?CatalogEntry 对象的正确处�?""

    def setup_method(self):
        """设置测试环境"""
        # 创建模拟的服�?        self.mock_catalog_service = MagicMock()
        self.mock_calendar_service = MagicMock()
        self.mock_data_baseline_service = MagicMock()

        # 创建分析器实�?        self.analyzer = AccurateCoverageAnalyzer(
            catalog_service=self.mock_catalog_service,
            calendar_service=self.mock_calendar_service,
            data_baseline_service=self.mock_data_baseline_service,
        )

    def test_get_file_entries_handles_catalog_entry_objects(self):
        """测试 _get_file_entries 正确处理 CatalogEntry 对象"""
        # 创建测试用的 CatalogEntry 对象
        test_entries = [
            CatalogEntry(
                symbol="000001.SZ",
                data_type="stock_daily",
                file_path="/data/stock_daily/000001.SZ_2023-01-01.csv",
                file_size=1024 * 1024,  # 1MB
                mtime=1640995200.0,
                fingerprint="test_fingerprint_1",
                date_start="2023-01-01",
                date_end="2023-01-01",
                records=100,
            ),
            CatalogEntry(
                symbol="000001.SZ",
                data_type="stock_daily",
                file_path="/data/stock_daily/000001.SZ_2023-01-02.csv",
                file_size=2048 * 1024,  # 2MB
                mtime=1641081600.0,
                fingerprint="test_fingerprint_2",
                date_start="2023-01-02",
                date_end="2023-01-02",
                records=200,
            ),
            CatalogEntry(
                symbol="000001.SZ",
                data_type="stock_daily",
                file_path="/data/stock_daily/000001.SZ_2023-01-05.csv",
                file_size=1536 * 1024,  # 1.5MB
                mtime=1641427200.0,
                fingerprint="test_fingerprint_3",
                date_start="2023-01-05",
                date_end="2023-01-05",
                records=150,
            ),
        ]

        # 模拟 catalog_service.get_entries_by_symbol 返回 CatalogEntry 对象
        self.mock_catalog_service.get_entries_by_symbol.return_value = test_entries

        # 调用 _get_file_entries 方法
        result = self.analyzer._get_file_entries(
            symbol="000001.SZ",
            data_type="stock_daily",
            start_date="2023-01-01",
            end_date="2023-01-05",
        )

        # 验证结果
        assert len(result) == 3, "应该返回3个有效的文件条目"

        # 验证第一个条目的字段转换
        entry1 = result[0]
        assert entry1['symbol'] == "000001.SZ"
        assert entry1['data_type'] == "stock_daily"
        assert entry1['file_path'] == "/data/stock_daily/000001.SZ_2023-01-01.csv"
        assert entry1['date'] == "2023-01-01"
        assert entry1['date_start'] == "2023-01-01"
        assert entry1['date_end'] == "2023-01-01"
        assert entry1['records_count'] == 100
        assert entry1['file_size_mb'] == 1.0  # 1MB 转换�?MB
        assert entry1['fingerprint'] == "test_fingerprint_1"
        assert entry1['mtime'] == 1640995200.0

        # 验证第二个条目的字段转换
        entry2 = result[1]
        assert entry2['records_count'] == 200
        assert entry2['file_size_mb'] == 2.0  # 2MB 转换�?MB

        # 验证第三个条目的字段转换
        entry3 = result[2]
        assert entry3['records_count'] == 150
        assert entry3['file_size_mb'] == 1.5  # 1.5MB 转换�?MB

    def test_get_file_entries_filters_by_date_range(self):
        """测试 _get_file_entries 正确按日期范围过�?""
        # 创建测试用的 CatalogEntry 对象（包含超出范围的条目�?        test_entries = [
            CatalogEntry(
                symbol="000001.SZ",
                data_type="stock_daily",
                file_path="/data/stock_daily/000001.SZ_2022-12-30.csv",
                file_size=1024 * 1024,
                mtime=1640995200.0,
                fingerprint="test_fingerprint_0",
                date_start="2022-12-30",  # 超出范围（早于开始日期）
                date_end="2022-12-30",
                records=100,
            ),
            CatalogEntry(
                symbol="000001.SZ",
                data_type="stock_daily",
                file_path="/data/stock_daily/000001.SZ_2023-01-01.csv",
                file_size=1024 * 1024,
                mtime=1640995200.0,
                fingerprint="test_fingerprint_1",
                date_start="2023-01-01",  # 在范围内
                date_end="2023-01-01",
                records=100,
            ),
            CatalogEntry(
                symbol="000001.SZ",
                data_type="stock_daily",
                file_path="/data/stock_daily/000001.SZ_2023-01-10.csv",
                file_size=1024 * 1024,
                mtime=1640995200.0,
                fingerprint="test_fingerprint_2",
                date_start="2023-01-10",  # 超出范围（晚于结束日期）
                date_end="2023-01-10",
                records=100,
            ),
        ]

        self.mock_catalog_service.get_entries_by_symbol.return_value = test_entries

        # 调用 _get_file_entries 方法（限制日期范围）
        result = self.analyzer._get_file_entries(
            symbol="000001.SZ",
            data_type="stock_daily",
            start_date="2023-01-01",
            end_date="2023-01-05",
        )

        # 验证只返回在范围内的条目
        assert len(result) == 1, "应该只返�?个在日期范围内的条目"
        assert result[0]['date'] == "2023-01-01"

    def test_get_file_entries_handles_missing_date_fields(self):
        """测试 _get_file_entries 处理缺少日期字段的条�?""
        # 创建缺少日期字段�?CatalogEntry 对象
        test_entries = [
            CatalogEntry(
                symbol="000001.SZ",
                data_type="stock_daily",
                file_path="/data/stock_daily/000001.SZ_invalid.csv",
                file_size=1024 * 1024,
                mtime=1640995200.0,
                fingerprint="test_fingerprint_invalid",
                date_start=None,  # 缺少日期信息
                date_end=None,
                records=100,
            ),
            CatalogEntry(
                symbol="000001.SZ",
                data_type="stock_daily",
                file_path="/data/stock_daily/000001.SZ_2023-01-01.csv",
                file_size=1024 * 1024,
                mtime=1640995200.0,
                fingerprint="test_fingerprint_1",
                date_start="2023-01-01",
                date_end="2023-01-01",
                records=100,
            ),
        ]

        self.mock_catalog_service.get_entries_by_symbol.return_value = test_entries

        # 调用 _get_file_entries 方法
        result = self.analyzer._get_file_entries(
            symbol="000001.SZ",
            data_type="stock_daily",
            start_date="2023-01-01",
            end_date="2023-01-05",
        )

        # 验证只返回有效的条目，跳过缺少日期信息的条目
        assert len(result) == 1, "应该只返�?个有效的条目，跳过缺少日期信息的条目"
        assert result[0]['date'] == "2023-01-01"

    def test_get_file_entries_handles_zero_file_size(self):
        """测试 _get_file_entries 正确处理零文件大�?""
        # 创建文件大小�?�?CatalogEntry 对象
        test_entries = [
            CatalogEntry(
                symbol="000001.SZ",
                data_type="stock_daily",
                file_path="/data/stock_daily/000001.SZ_2023-01-01.csv",
                file_size=0,  # 零文件大�?                mtime=1640995200.0,
                fingerprint="test_fingerprint_1",
                date_start="2023-01-01",
                date_end="2023-01-01",
                records=0,  # 零记录数
            ),
        ]

        self.mock_catalog_service.get_entries_by_symbol.return_value = test_entries

        # 调用 _get_file_entries 方法
        result = self.analyzer._get_file_entries(
            symbol="000001.SZ",
            data_type="stock_daily",
            start_date="2023-01-01",
            end_date="2023-01-05",
        )

        # 验证正确处理零�?        assert len(result) == 1
        entry = result[0]
        assert entry['file_size_mb'] == 0.0, "零文件大小应该转换为0.0 MB"
        assert entry['records_count'] == 0, "零记录数应该正确映射"

    def test_get_file_entries_handles_service_exception(self):
        """测试 _get_file_entries 处理服务异常"""
        # 模拟 catalog_service 抛出异常
        self.mock_catalog_service.get_entries_by_symbol.side_effect = Exception("Service unavailable")

        # 调用 _get_file_entries 方法
        result = self.analyzer._get_file_entries(
            symbol="000001.SZ",
            data_type="stock_daily",
            start_date="2023-01-01",
            end_date="2023-01-05",
        )

        # 验证异常时返回空列表
        assert result == [], "服务异常时应该返回空列表"

    @patch('zservices.services.accurate_coverage_analyzer.logger')
    def test_get_file_entries_logs_service_exception(self, mock_logger):
        """测试 _get_file_entries 记录服务异常日志"""
        # 模拟 catalog_service 抛出异常
        self.mock_catalog_service.get_entries_by_symbol.side_effect = Exception("Service unavailable")

        # 调用 _get_file_entries 方法
        self.analyzer._get_file_entries(
            symbol="000001.SZ",
            data_type="stock_daily",
            start_date="2023-01-01",
            end_date="2023-01-05",
        )

        # 验证记录了错误日�?        mock_logger.error.assert_called_once()
        args, kwargs = mock_logger.error.call_args
        assert "Failed to get file entries" in args[0]

    def test_create_coverage_range_handles_converted_entries(self):
        """测试 _create_coverage_range 正确处理转换后的条目字典"""
        # 使用已转换的字典格式（模�?_get_file_entries 的输出）
        converted_entries = [
            {
                'symbol': "000001.SZ",
                'data_type': "stock_daily",
                'file_path': "/data/stock_daily/000001.SZ_2023-01-01.csv",
                'date': "2023-01-01",
                'date_start': "2023-01-01",
                'date_end': "2023-01-01",
                'records_count': 100,
                'file_size_mb': 1.0,
                'fingerprint': "test_fingerprint_1",
                'mtime': 1640995200.0,
            },
            {
                'symbol': "000001.SZ",
                'data_type': "stock_daily",
                'file_path': "/data/stock_daily/000001.SZ_2023-01-02.csv",
                'date': "2023-01-02",
                'date_start': "2023-01-02",
                'date_end': "2023-01-02",
                'records_count': 200,
                'file_size_mb': 2.0,
                'fingerprint': "test_fingerprint_2",
                'mtime': 1641081600.0,
            },
        ]

        trading_days = ["2023-01-01", "2023-01-02"]

        # 调用 _create_coverage_range 方法
        coverage_range = self.analyzer._create_coverage_range(converted_entries, trading_days)

        # 验证结果
        assert coverage_range.date_range.start == "2023-01-01"
        assert coverage_range.date_range.end == "2023-01-02"
        assert coverage_range.records_count == 300  # 100 + 200
        assert coverage_range.file_count == 2
        assert coverage_range.file_size_mb == 3.0  # 1.0 + 2.0
        assert len(coverage_range.file_paths) == 2

    def test_create_coverage_range_handles_missing_dates_with_fallback(self):
        """测试 _create_coverage_range 处理缺少日期字段并使用后备日�?""
        # 创建缺少主要日期字段但有后备日期的条�?        entries_with_missing_dates = [
            {
                'symbol': "000001.SZ",
                'data_type': "stock_daily",
                'file_path': "/data/stock_daily/000001.SZ_2023-01-01.csv",
                'date': None,  # 主要日期字段缺失
                'date_start': "2023-01-01",  # 使用后备日期
                'date_end': "2023-01-01",
                'records_count': 100,
                'file_size_mb': 1.0,
                'fingerprint': "test_fingerprint_1",
                'mtime': 1640995200.0,
            },
        ]

        trading_days = ["2023-01-01"]

        # 调用 _create_coverage_range 方法
        coverage_range = self.analyzer._create_coverage_range(entries_with_missing_dates, trading_days)

        # 验证使用了后备日�?        assert coverage_range.date_range.start == "2023-01-01"
        assert coverage_range.date_range.end == "2023-01-01"

    def test_create_coverage_range_raises_on_invalid_dates(self):
        """测试 _create_coverage_range 在无效日期时抛出异常"""
        # 创建完全缺少日期信息的条�?        entries_without_dates = [
            {
                'symbol': "000001.SZ",
                'data_type': "stock_daily",
                'file_path': "/data/stock_daily/000001.SZ_invalid.csv",
                'date': None,
                'date_start': None,
                'date_end': None,
                'records_count': 100,
                'file_size_mb': 1.0,
                'fingerprint': "test_fingerprint_invalid",
                'mtime': 1640995200.0,
            },
        ]

        trading_days = ["2023-01-01"]

        # 验证抛出异常
        with pytest.raises(ValueError, match="Invalid date range"):
            self.analyzer._create_coverage_range(entries_without_dates, trading_days)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
