#!/usr/bin/env python3
"""数据流端到端验证测试

验证数据类型注册、数据处理器工作状态、数据下载存储和AI角色数据访问
"""

import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from config.path_manager import get_path_manager
from zservices.data.data_download_service_impl import DataType, UnifiedDataDownloadService
from zservices.data.data_type_registry import get_global_registry

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_E2E_DATA_FLOW_TESTS") != "1",
    reason=(
        "该用例会触发真实下载/写盘，默认跳过以避免污染生产数据目录；"
        "如需手工验证请设置 RUN_E2E_DATA_FLOW_TESTS=1"
    ),
)


class TestDataFlowValidation:
    """数据流端到端验证测试类"""

    @pytest.fixture
    def registry(self):
        """获取数据类型注册表"""
        return get_global_registry()

    @pytest.fixture
    def download_service(self):
        """获取统一数据下载服务"""
        return UnifiedDataDownloadService()

    @pytest.fixture
    def test_symbols(self):
        """测试用股票代码"""
        return ["000001", "000002", "600000"]

    @pytest.fixture
    def test_date_range(self):
        """测试用日期范围"""
        end_date = datetime.now()
        start_date = end_date - timedelta(days=30)
        return start_date, end_date

    def test_data_type_registration(self, registry):
        """验证数据类型注册和识别正确"""
        # 验证DRAGON_TIGER_LIST数据类型已注册
        registered_types = registry.get_registered_types()
        assert DataType.DRAGON_TIGER_LIST in registered_types, "龙虎榜数据类型未注册"

        # 验证数据类型配置存在
        config = registry.get_config(DataType.DRAGON_TIGER_LIST)
        assert config is not None, "龙虎榜数据类型配置不存在"

        # 验证显示名称正确
        assert config.display_name == "龙虎榜数据", "龙虎榜数据类型显示名称不正确"

    def test_data_handler_availability(self, registry):
        """验证数据处理器正常工作"""
        # 获取龙虎榜数据处理器
        handler = registry.get_handler(DataType.DRAGON_TIGER_LIST)
        assert handler is not None, "龙虎榜数据处理器不存在"

        # 验证处理器必需方法存在
        required_methods = [
            "download_data",
            "validate_data",
            "get_data_gaps",
            "get_coverage_status",
            "get_data_summary",
        ]
        for method_name in required_methods:
            assert hasattr(handler, method_name), f"处理器缺少方法: {method_name}"
            assert callable(getattr(handler, method_name)), f"处理器方法不可调用: {method_name}"

    @pytest.mark.asyncio
    async def test_data_download_and_storage(self, download_service, test_symbols, test_date_range):
        """验证数据下载和存储成功"""
        start_date, end_date = test_date_range

        # 执行数据下载
        result = await download_service.download_data(
            data_type=DataType.DRAGON_TIGER_LIST,
            symbols=test_symbols,
            start_date=start_date,
            end_date=end_date,
        )

        # 验证下载结果
        assert result is not None, "数据下载结果为空"
        assert "status" in result, "下载结果缺少状态字段"

        # 如果下载成功，验证数据存储
        if result.get("status") == "completed":
            assert "downloaded_symbols" in result, "下载结果缺少成功符号列表"
            assert len(result["downloaded_symbols"]) > 0, "没有成功下载的股票数据"

        # 验证数据文件存在（如果下载成功）
        if result.get("status") == "completed":
            data_dir = get_path_manager().get_data_dir("raw/fund/dragon_tiger_list/daily")
            if data_dir.exists():
                csv_files = list(data_dir.glob("*.csv"))
                assert len(csv_files) > 0, "数据目录中没有找到CSV文件"

    def test_ai_role_data_access(self, registry):
        """验证AI角色能够访问和使用新数据"""
        # 验证AI角色数据需求配置
        from zservices.ai.ai_role_manager import get_ai_role_manager

        role_manager = get_ai_role_manager()

        # 获取支持龙虎榜数据的AI角色
        roles_with_dragon_tiger = []
        for role_name in role_manager.get_available_roles():
            role_config = role_manager.get_role_config(role_name)
            if role_config and "data_requirements" in role_config:
                data_reqs = role_config["data_requirements"]
                if DataType.DRAGON_TIGER_LIST.value in data_reqs:
                    roles_with_dragon_tiger.append(role_name)

        # 验证至少有一个AI角色支持龙虎榜数据
        assert len(roles_with_dragon_tiger) > 0, "没有AI角色配置使用龙虎榜数据"

        # 验证AI角色能够获取数据类型信息
        for role_name in roles_with_dragon_tiger[:1]:  # 测试第一个角色
            role = role_manager.get_role(role_name)
            if role and hasattr(role, "get_required_data_types"):
                required_types = role.get_required_data_types()
                assert DataType.DRAGON_TIGER_LIST in required_types, (
                    f"AI角色 {role_name} 未正确配置龙虎榜数据需求"
                )

    def test_data_validation_pipeline(self, registry):
        """验证数据验证管道正常工作"""
        handler = registry.get_handler(DataType.DRAGON_TIGER_LIST)

        # 执行数据验证
        validation_result = handler.validate_data()

        # 验证结果结构
        assert isinstance(validation_result, dict), "验证结果应为字典类型"

        required_fields = [
            "total_files",
            "passed_files",
            "warning_files",
            "error_files",
            "success_rate",
            "has_errors",
            "has_warnings",
            "is_valid",
        ]
        for field in required_fields:
            assert field in validation_result, f"验证结果缺少字段: {field}"

    def test_data_gap_analysis(self, registry, test_symbols, test_date_range):
        """验证数据缺口分析功能"""
        handler = registry.get_handler(DataType.DRAGON_TIGER_LIST)
        start_date, end_date = test_date_range

        # 执行缺口分析
        gap_result = handler.get_data_gaps(
            symbols=test_symbols,
            start_date=start_date,
            end_date=end_date,
        )

        # 验证缺口分析结果
        assert isinstance(gap_result, dict), "缺口分析结果应为字典类型"
        assert "gaps_by_symbol" in gap_result, "缺口分析结果缺少按股票分组的缺口信息"
        assert "summary" in gap_result, "缺口分析结果缺少汇总信息"

    def test_data_coverage_status(self, registry, test_symbols):
        """验证数据覆盖状态检查"""
        handler = registry.get_handler(DataType.DRAGON_TIGER_LIST)

        # 获取数据覆盖状态
        coverage_result = handler.get_coverage_status(symbols=test_symbols)

        # 验证覆盖状态结果
        assert isinstance(coverage_result, dict), "覆盖状态结果应为字典类型"
        assert "coverage_by_symbol" in coverage_result, "覆盖状态结果缺少按股票分组的覆盖信息"
        assert "overall_coverage" in coverage_result, "覆盖状态结果缺少整体覆盖信息"

    def test_registry_validation(self, registry):
        """验证注册表配置正确性"""
        # 执行注册表验证
        validation_result = registry.validate_registry()

        # 验证结果结构
        assert isinstance(validation_result, dict), "注册表验证结果应为字典类型"
        assert "is_valid" in validation_result, "验证结果缺少有效性标志"
        assert "issues" in validation_result, "验证结果缺少问题列表"
        assert "warnings" in validation_result, "验证结果缺少警告列表"

        # 如果有问题，记录详细信息
        if not validation_result["is_valid"]:
            issues = validation_result.get("issues", [])
            warnings = validation_result.get("warnings", [])
            print(f"注册表验证发现问题: {len(issues)} 个错误, {len(warnings)} 个警告")
            for issue in issues:
                print(f"  错误: {issue}")
            for warning in warnings:
                print(f"  警告: {warning}")

    def test_end_to_end_data_flow(self, registry, download_service, test_symbols, test_date_range):
        """端到端数据流验证"""
        start_date, end_date = test_date_range

        # 1. 验证数据类型注册
        assert DataType.DRAGON_TIGER_LIST in registry.get_registered_types()

        # 2. 获取数据处理器
        handler = registry.get_handler(DataType.DRAGON_TIGER_LIST)
        assert handler is not None

        # 3. 检查数据覆盖状态
        coverage_before = handler.get_coverage_status(symbols=test_symbols[:1])  # 只测试一个股票

        # 4. 执行数据下载（异步）
        import asyncio

        download_result = asyncio.run(
            download_service.download_data(
                data_type=DataType.DRAGON_TIGER_LIST,
                symbols=test_symbols[:1],  # 只测试一个股票
                start_date=start_date,
                end_date=end_date,
            )
        )

        # 5. 验证下载结果
        assert download_result is not None
        assert "status" in download_result

        # 6. 如果下载成功，验证数据质量
        if download_result.get("status") == "completed":
            validation_result = handler.validate_data()
            assert validation_result["is_valid"] or validation_result["success_rate"] > 0.5

        # 7. 检查数据覆盖状态变化
        coverage_after = handler.get_coverage_status(symbols=test_symbols[:1])

        # 验证数据流完整性
        assert coverage_before is not None
        assert coverage_after is not None
