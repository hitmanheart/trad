#!/usr/bin/env python3
"""
路径口径一致性测试
验证状态服务和缺口分析服务的路径配置一致性
"""

import pytest

from config.path_manager import PathManager
from services.gap_analysis_service import GapAnalysisService
from services.unified_data_status_service import UnifiedDataStatusService


class TestPathConsistency:
    """路径口径一致性测试类"""

    def setup_method(self):
        """测试前准备"""
        self.path_manager = PathManager()

    def test_data_root_path_consistency(self):
        """测试数据根路径一致性"""
        # 获取缺口分析服务使用的路径
        gap_service = GapAnalysisService()
        gap_data_root = str(gap_service.data_root)  # 转换为字符串

        # 验证缺口分析服务使用预期的数据根路径
        expected_path = "/app/data/trad_data/unified/raw"
        assert gap_data_root == expected_path, (
            f"缺口分析服务数据根路径不符合预期: 实际={gap_data_root}, 预期={expected_path}"
        )

    def test_path_manager_integration(self):
        """测试PathManager集成一致性"""
        # 验证GapAnalysisService正确使用PathManager
        gap_service = GapAnalysisService()
        gap_data_root = str(gap_service.data_root)  # 转换为字符串

        # 验证data_root路径格式正确
        assert gap_data_root.startswith("/app/"), f"数据根路径格式不正确: {gap_data_root}"

        # 验证路径不包含双斜杠等异常
        assert "//" not in gap_data_root, f"数据根路径包含双斜杠: {gap_data_root}"

    def test_gap_analysis_service_initialization(self):
        """测试缺口分析服务初始化"""
        # 验证GapAnalysisService能正确初始化
        gap_service = GapAnalysisService()

        # 验证关键属性存在
        assert hasattr(gap_service, "data_root"), "缺口分析服务缺少data_root属性"
        assert hasattr(gap_service, "meta_factory"), "缺口分析服务缺少meta_factory属性"
        assert hasattr(gap_service, "data_baseline_service"), (
            "缺口分析服务缺少data_baseline_service属性"
        )

        # 验证data_root不为空
        assert gap_service.data_root, "缺口分析服务data_root为空"

    def test_unified_data_status_service_initialization(self):
        """测试统一数据状态服务初始化"""
        # 验证UnifiedDataStatusService能正确初始化
        status_service = UnifiedDataStatusService()

        # 验证关键属性存在
        assert hasattr(status_service, "gap_analysis_service"), (
            "状态服务缺少gap_analysis_service属性"
        )
        assert hasattr(status_service, "logger"), "状态服务缺少logger属性"

        # 验证gap_analysis_service不为空
        assert status_service.gap_analysis_service, "状态服务gap_analysis_service为空"

    def test_services_integration_consistency(self):
        """测试服务集成一致性"""
        # 创建多个服务实例
        status_service1 = UnifiedDataStatusService()
        status_service2 = UnifiedDataStatusService()
        gap_service1 = GapAnalysisService()
        gap_service2 = GapAnalysisService()

        # 验证所有缺口分析服务实例使用相同的数据根路径
        gap_paths = [
            str(gap_service1.data_root),  # 转换为字符串
            str(gap_service2.data_root),  # 转换为字符串
        ]

        # 所有缺口分析服务路径应该相同
        assert len(set(gap_paths)) == 1, (
            f"缺口分析服务路径不一致，发现多个不同路径: {set(gap_paths)}"
        )

        # 验证状态服务都能正确获取缺口分析服务
        assert status_service1.gap_analysis_service is not None
        assert status_service2.gap_analysis_service is not None

    def test_expected_data_root_path(self):
        """测试预期的数据根路径"""
        expected_path = "/app/data/trad_data/unified/raw"

        # 验证缺口分析服务使用预期路径
        gap_service = GapAnalysisService()
        gap_path = str(gap_service.data_root)  # 转换为字符串
        assert gap_path == expected_path, (
            f"缺口分析服务数据根路径不符合预期: 实际={gap_path}, 预期={expected_path}"
        )

    def test_path_manager_import_consistency(self):
        """测试PathManager导入一致性"""
        # 验证PathManager能正确导入和使用
        from config.path_manager import get_path_manager

        path_manager = get_path_manager()
        data_dir = str(path_manager.get_data_dir("raw"))  # 转换为字符串

        # 验证路径格式正确
        assert data_dir.startswith("/app/"), f"PathManager返回路径格式不正确: {data_dir}"
        assert "raw" in data_dir, f"PathManager未正确处理raw子目录: {data_dir}"

    def test_service_interaction_consistency(self):
        """测试服务交互一致性"""
        # 创建状态服务，它内部会使用缺口分析服务
        status_service = UnifiedDataStatusService()

        # 验证状态服务能正确调用缺口分析服务
        gap_service = status_service.gap_analysis_service

        # 验证缺口分析服务的关键属性
        assert hasattr(gap_service, "data_root"), "缺口分析服务缺少data_root属性"
        assert gap_service.data_root, "缺口分析服务data_root为空"

        gap_data_root = str(gap_service.data_root)  # 转换为字符串

        # 验证路径格式正确
        assert gap_data_root.startswith("/app/"), f"缺口分析服务路径格式不正确: {gap_data_root}"

        # 验证路径不包含双斜杠等异常
        assert "//" not in gap_data_root, f"缺口分析服务路径包含双斜杠: {gap_data_root}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
