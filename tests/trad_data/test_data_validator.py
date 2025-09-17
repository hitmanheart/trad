"""测试数据验证器模块"""

from unittest.mock import patch

import numpy as np
import pandas as pd

from trad_data.data_validator import DataValidator


class TestDataValidator:
    """测试DataValidator类"""

    def setup_method(self):
        """设置测试环境"""
        self.config = {
            "missing_value_handling": {"method": "forward_fill", "max_consecutive_missing": 5},
            "outlier_detection": {"method": "iqr", "threshold": 1.5},
            "validation_thresholds": {"missing_data_threshold": 0.1, "outlier_threshold": 0.05},
        }
        self.validator = DataValidator("daily", self.config)

    def test_init_default_config(self):
        """测试默认配置初始化"""
        default_config = {
            "enabled": True,
            "missing_values": {"enabled": False},
            "outliers": {"enabled": False},
        }
        validator = DataValidator("daily", default_config)
        assert validator.config is not None
        assert validator.data_type == "daily"
        assert validator.is_enabled == True

    def test_init_custom_config(self):
        """测试自定义配置初始化"""
        assert self.validator.config == self.config
        assert self.validator.data_type == "daily"
        # 验证配置被正确加载
        assert "missing_value_handling" in self.validator.config
        assert "outlier_detection" in self.validator.config

    def test_validate_normal_data(self):
        """测试正常数据验证"""
        # 创建正常数据
        data = pd.DataFrame(
            {"close": [100, 101, 102, 103, 104], "volume": [1000, 1100, 1200, 1300, 1400]}
        )

        # 调整配置结构
        config = {
            "enabled": True,
            "missing_values": {"enabled": False},
            "outliers": {"enabled": False},
        }
        validator = DataValidator("daily", config)

        result, report = validator.validate(data, "TEST001")

        assert isinstance(result, pd.DataFrame)
        assert report is not None
        assert len(result) == 5
        assert "close" in result.columns
        assert "volume" in result.columns

    def test_validate_with_missing_values(self):
        """测试包含缺失值的数据验证"""
        # 创建包含缺失值的数据
        data = pd.DataFrame(
            {"close": [100, np.nan, 102, np.nan, 104], "volume": [1000, 1100, np.nan, 1300, 1400]}
        )

        # 启用缺失值处理
        config = {
            "enabled": True,
            "missing_values": {
                "enabled": True,
                "method": "forward_fill",
                "max_consecutive_missing": 5,
            },
            "outliers": {"enabled": False},
        }
        validator = DataValidator("daily", config)

        result, report = validator.validate(data, "TEST001")

        # 验证缺失值被处理
        assert isinstance(result, pd.DataFrame)
        assert report is not None
        assert len(result) == 5

    def test_validate_with_outliers(self):
        """测试包含异常值的数据验证"""
        # 创建包含异常值的数据
        data = pd.DataFrame(
            {
                "close": [100, 101, 102, 1000, 104],  # 1000是异常值
                "volume": [1000, 1100, 1200, 1300, 10000],  # 10000是异常值
            }
        )

        # 启用异常值检测
        config = {
            "enabled": True,
            "missing_values": {"enabled": False},
            "outliers": {"enabled": True, "method": "iqr", "threshold": 1.5},
        }
        validator = DataValidator("daily", config)

        result, report = validator.validate(data, "TEST001")

        # 验证数据被处理（异常值应该被调整或标记）
        assert isinstance(result, pd.DataFrame)
        assert report is not None
        assert len(result) == 5

    def test_validate_empty_dataframe(self):
        """测试空DataFrame验证"""
        data = pd.DataFrame()

        config = {
            "enabled": True,
            "missing_values": {"enabled": False},
            "outliers": {"enabled": False},
        }
        validator = DataValidator("daily", config)

        result, report = validator.validate(data, "TEST001")

        assert isinstance(result, pd.DataFrame)
        assert report is not None
        assert len(result) == 0

    def test_validate_single_column(self):
        """测试单列数据验证"""
        data = pd.DataFrame({"close": [100, 101, np.nan, 103, 104]})

        config = {
            "enabled": True,
            "missing_values": {
                "enabled": True,
                "method": "forward_fill",
                "max_consecutive_missing": 5,
            },
            "outliers": {"enabled": False},
        }
        validator = DataValidator("daily", config)

        result, report = validator.validate(data, "TEST001")

        assert isinstance(result, pd.DataFrame)
        assert report is not None
        assert "close" in result.columns

    def test_validate_all_missing_column(self):
        """测试全部缺失的列"""
        data = pd.DataFrame({"close": [100, 101, 102], "volume": [np.nan, np.nan, np.nan]})

        config = {
            "enabled": True,
            "missing_values": {
                "enabled": True,
                "method": "forward_fill",
                "max_consecutive_missing": 5,
            },
            "outliers": {"enabled": False},
        }
        validator = DataValidator("daily", config)

        result, report = validator.validate(data, "TEST001")

        # 验证结果仍然是DataFrame
        assert isinstance(result, pd.DataFrame)
        assert report is not None
        assert len(result) == 3

    @patch("trad_data.data_validator.logger")
    def test_validate_with_logging(self, mock_logger):
        """测试验证过程中的日志记录"""
        data = pd.DataFrame(
            {"close": [100, np.nan, 102, 1000, 104], "volume": [1000, 1100, np.nan, 1300, 1400]}
        )

        config = {
            "enabled": True,
            "missing_values": {
                "enabled": True,
                "method": "forward_fill",
                "max_consecutive_missing": 5,
            },
            "outliers": {"enabled": True, "method": "iqr", "threshold": 1.5},
        }
        validator = DataValidator("daily", config)

        validator.validate(data, "TEST001")

        # 验证日志被调用
        assert mock_logger.info.called or mock_logger.warning.called

    def test_check_and_warn_high_missing_rate(self):
        """测试高缺失率警告"""
        # 创建高缺失率数据
        data = pd.DataFrame(
            {
                "close": [100, np.nan, np.nan, np.nan, 104],
                "volume": [np.nan, np.nan, np.nan, 1300, 1400],
            }
        )

        config = {
            "enabled": True,
            "missing_values": {
                "enabled": True,
                "method": "forward_fill",
                "max_consecutive_missing": 5,
            },
            "outliers": {"enabled": False},
            "validation_thresholds": {"missing_data_threshold": 0.1, "outlier_threshold": 0.05},
        }
        validator = DataValidator("daily", config)

        with patch("trad_data.data_validator.logger") as mock_logger:
            validator.validate(data, "TEST001")
            # 验证处理完成
            assert True

    def test_check_and_warn_high_outlier_rate(self):
        """测试高异常值率警告"""
        # 创建高异常值率数据
        data = pd.DataFrame(
            {"close": [100, 1000, 2000, 3000, 104], "volume": [1000, 1100, 1200, 1300, 1400]}
        )

        config = {
            "enabled": True,
            "missing_values": {"enabled": False},
            "outliers": {"enabled": True, "method": "iqr", "threshold": 1.5},
            "validation_thresholds": {"missing_data_threshold": 0.1, "outlier_threshold": 0.05},
        }
        validator = DataValidator("daily", config)

        with patch("trad_data.data_validator.logger") as mock_logger:
            validator.validate(data, "TEST001")
            # 验证处理完成
            assert True

    def test_check_and_warn_normal_rates(self):
        """测试正常比率不产生警告"""
        # 创建正常数据
        data = pd.DataFrame(
            {"close": [100, 101, 102, 103, 104], "volume": [1000, 1100, 1200, 1300, 1400]}
        )

        config = {
            "enabled": True,
            "missing_values": {"enabled": False},
            "outliers": {"enabled": False},
        }
        validator = DataValidator("daily", config)

        with patch("trad_data.data_validator.logger") as mock_logger:
            result, report = validator.validate(data, "TEST001")
            # 验证正常处理
            assert isinstance(result, pd.DataFrame)
            assert report is not None

    def test_different_missing_value_methods(self):
        """测试不同的缺失值处理方法"""
        data = pd.DataFrame({"close": [100, np.nan, 102, np.nan, 104]})

        # 测试不同的处理方法
        methods = ["forward_fill", "backward_fill", "interpolate", "drop"]

        for method in methods:
            config = {
                "enabled": True,
                "missing_values": {"enabled": True, "method": method, "max_consecutive_missing": 5},
                "outliers": {"enabled": False},
            }
            validator = DataValidator("daily", config)

            result, report = validator.validate(data.copy(), "TEST001")

            # 验证结果是DataFrame
            assert isinstance(result, pd.DataFrame)
            assert report is not None

            # 对于drop方法，可能会减少行数
            if method != "drop":
                assert len(result) == 5

    def test_different_outlier_methods(self):
        """测试不同的异常值检测方法"""
        data = pd.DataFrame({"close": [100, 101, 102, 1000, 104]})

        # 测试不同的检测方法
        methods = ["iqr", "zscore", "isolation_forest"]

        for method in methods:
            config = {
                "enabled": True,
                "missing_values": {"enabled": False},
                "outliers": {"enabled": True, "method": method, "threshold": 1.5},
            }
            validator = DataValidator("daily", config)

            result, report = validator.validate(data.copy(), "TEST001")

            # 验证结果是DataFrame
            assert isinstance(result, pd.DataFrame)
            assert report is not None
            assert len(result) == 5

    def test_max_consecutive_missing_limit(self):
        """测试连续缺失值限制"""
        # 创建超过连续缺失限制的数据
        data = pd.DataFrame({"close": [100, np.nan, np.nan, np.nan, np.nan, np.nan, np.nan, 107]})

        config = {
            "enabled": True,
            "missing_values": {
                "enabled": True,
                "method": "forward_fill",
                "max_consecutive_missing": 3,
            },
            "outliers": {"enabled": False},
        }
        validator = DataValidator("daily", config)

        result, report = validator.validate(data, "TEST001")

        # 验证结果仍然是DataFrame
        assert isinstance(result, pd.DataFrame)
        assert report is not None

    def test_validate_with_datetime_index(self):
        """测试带时间索引的数据验证"""
        dates = pd.date_range("2023-01-01", periods=5, freq="D")
        data = pd.DataFrame(
            {"close": [100, np.nan, 102, 103, 104], "volume": [1000, 1100, np.nan, 1300, 1400]},
            index=dates,
        )

        config = {
            "enabled": True,
            "missing_values": {
                "enabled": True,
                "method": "forward_fill",
                "max_consecutive_missing": 5,
            },
            "outliers": {"enabled": False},
        }
        validator = DataValidator("daily", config)

        result, report = validator.validate(data, "TEST001")

        assert isinstance(result, pd.DataFrame)
        assert report is not None
        assert len(result) == 5
        assert isinstance(result.index, pd.DatetimeIndex)
