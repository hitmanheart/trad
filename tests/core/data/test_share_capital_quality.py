"""股本数据质量检查测试"""

import numpy as np
import pandas as pd

from trad_data.data_interface import DataQualityStandards


class TestShareCapitalDataQuality:
    """股本数据质量检查测试类"""

    def test_validate_share_capital_data_valid_data(self):
        """测试有效股本数据的验证"""
        # 创建有效的股本数据
        valid_data = pd.DataFrame(
            {
                "symbol": ["000001", "000002", "000003"],
                "date": ["2024-01-01", "2024-01-02", "2024-01-03"],
                "total_shares": [1000000000, 2000000000, 1500000000],  # 总股本
                "float_shares": [800000000, 1600000000, 1200000000],  # 流通股本
                "total_market_value": [50000000000, 80000000000, 60000000000],  # 总市值
                "float_market_value": [40000000000, 64000000000, 48000000000],  # 流通市值
                "pe_ratio": [15.5, 12.3, 18.7],
                "pb_ratio": [1.2, 0.9, 1.5],
            }
        )

        result = DataQualityStandards.validate_share_capital_data(valid_data)

        assert result["is_valid"] is True
        assert result["quality_score"] > 0.8  # 高质量数据应该有高评分
        assert len(result["issues"]) == 0
        assert "statistics" in result

    def test_validate_share_capital_data_missing_required_fields(self):
        """测试缺少必要字段的数据验证"""
        # 缺少symbol字段
        invalid_data = pd.DataFrame({"date": ["2024-01-01", "2024-01-02"], "total_shares": [1000000000, 2000000000]})

        result = DataQualityStandards.validate_share_capital_data(invalid_data)

        assert result["is_valid"] is False
        assert any("symbol" in issue for issue in result["issues"])

    def test_validate_share_capital_data_invalid_share_values(self):
        """测试无效股本数值的验证"""
        # 包含负数和零值的股本数据
        invalid_data = pd.DataFrame(
            {
                "symbol": ["000001", "000002", "000003"],
                "date": ["2024-01-01", "2024-01-02", "2024-01-03"],
                "total_shares": [-1000000, 0, 1000000000],  # 负数和零值
                "float_shares": [800000000, 1600000000, 1200000000],
            }
        )

        result = DataQualityStandards.validate_share_capital_data(invalid_data)

        # 应该有异常值警告
        assert len(result["warnings"]) > 0
        assert any("异常小值" in warning for warning in result["warnings"])

    def test_validate_share_capital_data_inconsistent_logic(self):
        """测试逻辑不一致的数据验证"""
        # 流通股本大于总股本的情况
        inconsistent_data = pd.DataFrame(
            {
                "symbol": ["000001", "000002"],
                "date": ["2024-01-01", "2024-01-02"],
                "total_shares": [1000000000, 2000000000],
                "float_shares": [1200000000, 1600000000],  # 流通股本 > 总股本
                "total_market_value": [50000000000, 80000000000],
                "float_market_value": [60000000000, 64000000000],  # 流通市值 > 总市值
            }
        )

        result = DataQualityStandards.validate_share_capital_data(inconsistent_data)

        assert result["is_valid"] is False
        # 检查是否有股本或市值逻辑错误的问题
        assert any("流通股本大于总股本" in issue or "流通市值大于总市值" in issue for issue in result["issues"])

    def test_validate_share_capital_data_invalid_date_format(self):
        """测试无效日期格式的验证"""
        # 包含无效日期格式的数据
        invalid_date_data = pd.DataFrame(
            {
                "symbol": ["000001", "000002"],
                "date": ["invalid-date", "2024-13-45"],  # 无效日期格式
                "total_shares": [1000000000, 2000000000],
                "float_shares": [800000000, 1600000000],
            }
        )

        result = DataQualityStandards.validate_share_capital_data(invalid_date_data)

        assert result["is_valid"] is False
        assert any("日期格式" in issue for issue in result["issues"])

    def test_validate_share_capital_data_high_missing_values(self):
        """测试高缺失值比例的数据验证"""
        # 创建高缺失值比例的数据
        high_missing_data = pd.DataFrame(
            {
                "symbol": ["000001", "000002", "000003", "000004", "000005"],
                "date": ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"],
                "total_shares": [1000000000, np.nan, np.nan, np.nan, np.nan],  # 80%缺失
                "float_shares": [800000000, np.nan, np.nan, np.nan, np.nan],
            }
        )

        result = DataQualityStandards.validate_share_capital_data(high_missing_data)

        # 检查是否有缺失值相关的警告
        assert any("缺失率" in warning for warning in result["warnings"])

    def test_validate_share_capital_data_empty_dataframe(self):
        """测试空数据框的验证"""
        empty_data = pd.DataFrame()

        result = DataQualityStandards.validate_share_capital_data(empty_data)

        assert result["is_valid"] is False
        assert result["quality_score"] == 0.0
        assert any("数据为空" in issue for issue in result["issues"])

    def test_validate_share_capital_data_statistics(self):
        """测试统计信息的正确性"""
        test_data = pd.DataFrame(
            {
                "symbol": ["000001", "000002", "000003"],
                "date": ["2024-01-01", "2024-01-02", "2024-01-03"],
                "total_shares": [1000000000, 2000000000, 1500000000],
                "float_shares": [800000000, 1600000000, 1200000000],
                "total_market_value": [50000000000, 80000000000, 60000000000],
                "float_market_value": [40000000000, 64000000000, 48000000000],
            }
        )

        result = DataQualityStandards.validate_share_capital_data(test_data)

        stats = result["statistics"]
        assert stats["total_records"] == 3
        assert "total_checks" in stats
        assert "passed_checks" in stats
        assert "issues_count" in stats
        assert "warnings_count" in stats

    def test_validate_share_capital_data_partial_fields(self):
        """测试部分字段存在的数据验证"""
        # 只有基本字段的数据
        partial_data = pd.DataFrame(
            {
                "symbol": ["000001", "000002"],
                "date": ["2024-01-01", "2024-01-02"],
                "total_shares": [1000000000, 2000000000],
                # 缺少其他可选字段
            }
        )

        result = DataQualityStandards.validate_share_capital_data(partial_data)

        # 应该通过验证
        assert result["is_valid"] is True
        assert result["quality_score"] > 0.5  # 基本字段完整应该有合理评分

    def test_validate_share_capital_data_extreme_values(self):
        """测试极端数值的验证"""
        # 包含极端数值的数据
        extreme_data = pd.DataFrame(
            {
                "symbol": ["000001", "000002"],
                "date": ["2024-01-01", "2024-01-02"],
                "total_shares": [1e15, 1000000000],  # 极大值
                "float_shares": [1e15, 800000000],
                "pe_ratio": [1000, 15.5],  # 极高PE
                "pb_ratio": [-5, 1.2],  # 负PB
            }
        )

        result = DataQualityStandards.validate_share_capital_data(extreme_data)

        # 应该有警告
        assert len(result["warnings"]) > 0
        assert any("异常大值" in warning or "异常小值" in warning for warning in result["warnings"])
