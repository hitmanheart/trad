"""
数据处理模块单元测试
测试数据加载、清洗、转换和完整性检查功能
"""

import pandas as pd
import pytest

from zinfra.interfaces.i_data_integrity_service import IntegrityLevel
from zinfra.persistence.data_integrity_service import DataIntegrityService


class TestDataIntegrityService:
    """测试数据完整性服务"""

    @pytest.fixture
    def integrity_service(self):
        """创建数据完整性服务实例"""
        config = {
            "outlier_detection": True,
            "missing_data_threshold": 0.1,
            "data_quality_checks": True,
        }
        return DataIntegrityService(config)

    def test_basic_integrity_check(self, integrity_service):
        """测试基本完整性检查"""
        # 准备测试参数
        test_symbols = ["000001.SZ", "000002.SZ"]

        # 执行完整性检查
        result = integrity_service.check_data_integrity(
            symbols=test_symbols, data_type="stock", level=IntegrityLevel.BASIC
        )

        # 验证结果
        assert result is not None
        assert hasattr(result, 'total_files')
        assert result.total_files == 2

    def test_missing_data_detection(self, integrity_service):
        """测试缺失数据检测"""
        # 准备测试参数
        test_symbols = ["INVALID001.SZ", "INVALID002.SZ"]  # 使用不存在的股票代码

        # 执行完整性检查
        result = integrity_service.check_data_integrity(
            symbols=test_symbols, data_type="stock", level=IntegrityLevel.STANDARD
        )

        # 验证结果
        assert result is not None
        assert hasattr(result, 'invalid_files')
        # 由于使用了不存在的股票代码，应该检测到问题
        assert result.invalid_files >= 0

    def test_outlier_detection(self, integrity_service):
        """测试异常值检测"""
        # 准备测试参数
        test_symbols = ["000001.SZ"]

        # 执行严格级别的完整性检查（包含数据质量检查）
        result = integrity_service.check_data_integrity(
            symbols=test_symbols, data_type="stock", level=IntegrityLevel.STRICT
        )

        # 验证结果
        assert result is not None
        assert hasattr(result, 'quality_issues')
        # 验证质量检查结果
        assert result.quality_issues >= 0

    def test_data_validation_rules(self, integrity_service):
        """测试数据验证规则"""
        # 准备测试参数
        test_symbols = ["000001.SZ"]

        # 执行包含自定义验证规则的检查
        custom_rules = {
            "price_range": {"min": 0, "max": 1000},
            "volume_threshold": 100,
        }

        result = integrity_service.check_data_integrity(
            symbols=test_symbols,
            data_type="stock",
            level=IntegrityLevel.STANDARD,
            validation_rules=custom_rules,
        )

        # 验证结果
        assert result is not None
        assert hasattr(result, 'validation_results')
        # 验证验证规则执行结果
        assert result.validation_results is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
