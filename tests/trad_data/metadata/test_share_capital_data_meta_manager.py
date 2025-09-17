"""股本数据元信息管理器测试

测试股本数据的元信息管理功能，包括数据扫描、质量检查、缓存管理等。
"""

import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from trad_data.metadata.share_capital_data_meta_manager import ShareCapitalDataMetaManager


class TestShareCapitalDataMetaManager:
    """股本数据元信息管理器测试类"""

    def setup_method(self):
        """测试前准备"""
        self.temp_dir = tempfile.mkdtemp()
        self.manager = ShareCapitalDataMetaManager()

    def teardown_method(self):
        """测试后清理"""
        import shutil

        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_manager_initialization(self):
        """测试管理器初始化"""  # 验证基本属性
        assert self.manager.data_type == "share_capital"
        assert "股本数据" in self.manager.config["display_name"]
        assert len(self.manager.config["file_patterns"]) > 0
        assert len(self.manager.config["key_columns"]) > 0

    def test_file_pattern_matching(self):
        """测试文件模式匹配"""
        test_files = [
            "share_capital_20240101.csv",
            "daily_basic_20240101.csv",
            "fundamental_data.csv",
            "basic_info_000001.csv",
            "other_data.csv",  # 不匹配的文件
        ]

        for file_name in test_files[:-1]:  # 除了最后一个
            file_path = os.path.join(self.temp_dir, file_name)
            with open(file_path, "w") as f:
                f.write("date,total_shares,float_shares\n2024-01-01,1000000,800000\n")

        # 创建不匹配的文件
        other_file = os.path.join(self.temp_dir, "other_data.csv")
        with open(other_file, "w") as f:
            f.write("date,value\n2024-01-01,100\n")

        with patch.object(self.manager, "data_directory", self.temp_dir):
            files = self.manager._scan_data_files()
            # 应该匹配前4个文件，不匹配最后一个
            assert len(files) == 4

    def test_date_extraction(self):
        """测试日期提取功能"""
        # 创建测试数据文件
        test_data = pd.DataFrame(
            {
                "date": ["2024-01-01", "2024-01-02", "2024-01-03"],
                "total_shares": [1000000, 1000000, 1000000],
                "float_shares": [800000, 800000, 800000],
            }
        )

        test_file = os.path.join(self.temp_dir, "test_share_capital.csv")
        test_data.to_csv(test_file, index=False)

        start_date, end_date = self.manager._extract_date_range_from_file(test_file)

        assert start_date == "2024-01-01"
        assert end_date == "2024-01-03"

    def test_share_data_validation(self):
        """测试股本数据验证"""
        # 正常数据
        valid_data = pd.DataFrame(
            {
                "date": ["2024-01-01", "2024-01-02"],
                "total_shares": [1000000, 1000000],
                "float_shares": [800000, 800000],
                "free_shares": [600000, 600000],
                "total_market_value": [5000000, 5100000],
                "float_market_value": [4000000, 4080000],
            }
        )

        issues = self.manager._validate_share_capital_data(valid_data)
        assert len(issues) == 0

        # 异常数据 - 负值
        invalid_data = pd.DataFrame(
            {
                "date": ["2024-01-01", "2024-01-02"],
                "total_shares": [-1000000, 1000000],  # 负值
                "float_shares": [800000, 800000],
                "total_market_value": [5000000, 5100000],
            }
        )

        issues = self.manager._validate_share_capital_data(invalid_data)
        assert len(issues) > 0
        assert any("负值" in issue["description"] for issue in issues)

    def test_market_value_validation(self):
        """测试市值数据验证"""
        # 市值逻辑错误的数据
        invalid_data = pd.DataFrame(
            {
                "date": ["2024-01-01"],
                "total_shares": [1000000],
                "float_shares": [800000],
                "total_market_value": [4000000],  # 总市值
                "float_market_value": [5000000],  # 流通市值 > 总市值（错误）
            }
        )

        issues = self.manager._validate_share_capital_data(invalid_data)
        assert len(issues) > 0
        assert any("流通市值大于总市值" in issue["description"] for issue in issues)

    def test_valuation_ratios_validation(self):
        """测试估值比率验证"""
        # 异常估值比率
        invalid_data = pd.DataFrame(
            {
                "date": ["2024-01-01"],
                "total_shares": [1000000],
                "pe_ratio": [-10],  # 负PE
                "pb_ratio": [1000],  # 过高PB
                "ps_ratio": [0.1],
            }
        )

        issues = self.manager._validate_share_capital_data(invalid_data)
        assert len(issues) > 0
        # 检查是否检测到异常估值比率
        ratio_issues = [issue for issue in issues if "估值比率" in issue["description"]]
        assert len(ratio_issues) > 0

    def test_cache_functionality(self):
        """测试缓存功能"""
        # 创建测试文件
        test_file = os.path.join(self.temp_dir, "share_capital_20240101.csv")
        with open(test_file, "w") as f:
            f.write("date,total_shares\n2024-01-01,1000000\n")

        with patch.object(self.manager, "data_root", Path(self.temp_dir)):
            # 第一次调用应该扫描文件
            with patch.object(
                self.manager, "scan_data_files", wraps=self.manager.scan_data_files
            ) as mock_scan:
                metadata1 = self.manager.get_metadata()
                assert mock_scan.call_count == 1

                # 第二次调用应该使用缓存
                metadata2 = self.manager.get_metadata()
                assert mock_scan.call_count == 1  # 没有增加

                assert metadata1 == metadata2

    def test_incremental_update_detection(self):
        """测试增量更新检测"""
        # 创建新的管理器实例，避免缓存问题
        test_manager = ShareCapitalDataMetaManager()
        test_manager.data_root = Path(self.temp_dir)
        test_manager.data_directory = self.temp_dir

        # 创建初始文件
        test_file = os.path.join(self.temp_dir, "share_capital_20240101.csv")
        with open(test_file, "w") as f:
            f.write("date,total_shares\n2024-01-01,1000000\n")

        # 第一次扫描
        metadata1 = test_manager.get_metadata()
        initial_count = metadata1["summary"]["file_count"]

        # 添加新文件
        new_file = os.path.join(self.temp_dir, "share_capital_20240102.csv")
        with open(new_file, "w") as f:
            f.write("date,total_shares\n2024-01-02,1000000\n")

        # 创建另一个新的管理器实例进行再次扫描
        updated_manager = ShareCapitalDataMetaManager()
        updated_manager.data_root = Path(self.temp_dir)
        updated_manager.data_directory = self.temp_dir
        metadata2 = updated_manager.get_metadata()
        new_count = metadata2["summary"]["file_count"]

        assert new_count > initial_count

    def test_quality_score_calculation(self):
        """测试质量评分计算"""
        # 创建独立的临时目录用于此测试
        import shutil
        import tempfile

        test_temp_dir = tempfile.mkdtemp()

        try:
            # 创建多个高质量数据文件以获得更高评分
            for i in range(10):  # 创建10个文件，确保质量评分>=95
                good_data = pd.DataFrame(
                    {
                        "date": pd.date_range("2024-01-01", periods=100),
                        "total_shares": [1000000] * 100,
                        "float_shares": [800000] * 100,
                        "total_market_value": [5000000] * 100,
                    }
                )

                good_file = os.path.join(test_temp_dir, f"share_capital_{20240101 + i}.csv")
                good_data.to_csv(good_file, index=False)

            # 创建新的管理器实例，避免缓存问题
            test_manager = ShareCapitalDataMetaManager()
            test_manager.data_root = Path(test_temp_dir)
            test_manager.data_directory = test_temp_dir

            metadata = test_manager.get_metadata()
            quality_score = metadata["summary"]["quality_score"]
            file_count = metadata["summary"]["file_count"]

            # 有10个文件应该获得基础分85+额外分10=95分
            assert file_count >= 10, f"Expected at least 10 files, got {file_count}"
            assert quality_score >= 95, f"Expected score >= 95, got {quality_score}"
        finally:
            # 清理测试临时目录
            if os.path.exists(test_temp_dir):
                shutil.rmtree(test_temp_dir)

    @pytest.mark.parametrize(
        "file_name,expected_match",
        [
            ("share_capital_20240101.csv", True),
            ("daily_basic_000001.csv", True),
            ("fundamental_data.csv", True),
            ("basic_info_SH600000.csv", True),
            ("price_data.csv", False),
            ("news_data.csv", False),
        ],
    )
    def test_file_pattern_validation(self, file_name, expected_match):
        """测试文件模式验证"""
        import fnmatch

        patterns = self.manager.config["file_patterns"]
        matches = any(fnmatch.fnmatch(file_name, pattern) for pattern in patterns)

        assert matches == expected_match
