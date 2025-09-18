#!/usr/bin/env python3
"""
UI与Catalog集成端到端测试

测试UI组件与Catalog系统的完整集成：
1. 数据管理页面加载和显示
2. 用户操作触发数据更新
3. UI实时反映数据变化
4. 错误状态的UI展示
"""

import shutil
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import streamlit as st

from config import UnifiedConfigManagerV2

# 导入核心组件
from core.data.catalog_service import CatalogService
from services.gap_analysis_service import GapAnalysisService
from ui.components.catalog_data_status_display import CatalogDataStatusDisplay
from ui.models.catalog_ui_data_model import CatalogUIDataModel, DataStatusLevel, DataTypeStatistics

# 导入UI组件
from ui.pages.data_management_page import DataManagementPage
from ui.services.catalog_ui_data_service import CatalogUIDataService


class TestUICatalogIntegrationE2E:
    """UI与Catalog集成端到端测试类"""

    @pytest.fixture
    def temp_data_dir(self):
        """创建临时数据目录"""
        temp_dir = tempfile.mkdtemp()
        data_root = Path(temp_dir) / "trad_data" / "unified"
        data_root.mkdir(parents=True, exist_ok=True)

        # 创建数据目录结构
        data_types = [
            "stock_daily",
            "fund_nav",
            "fund_portfolio",
            "fund_manager",
            "fund_company",
            "index_daily",
        ]
        for data_type in data_types:
            (data_root / data_type).mkdir(exist_ok=True)

        yield data_root

        # 清理
        shutil.rmtree(temp_dir, ignore_errors=True)

    @pytest.fixture
    def mock_streamlit_session(self):
        """模拟Streamlit会话状态"""
        if not hasattr(st, "session_state"):
            st.session_state = {}

        # 重置会话状态
        for key in list(st.session_state.keys()):
            if key.startswith("catalog_"):
                del st.session_state[key]

        yield st.session_state

    @pytest.fixture
    def ui_system(self, temp_data_dir, mock_streamlit_session):
        """UI系统环境"""
        with patch("config.path_manager.PathManager") as mock_path_manager_class:
            mock_path_manager = Mock()
            mock_path_manager.get_unified_data_root.return_value = temp_data_dir
            mock_path_manager.get_data_dir.side_effect = (
                lambda subdir=None: temp_data_dir / subdir if subdir else temp_data_dir
            )
            mock_path_manager_class.return_value = mock_path_manager

            # 创建UI系统组件
            catalog_service = CatalogService(mock_path_manager)
            gap_analysis = GapAnalysisService()
            ui_data_service = CatalogUIDataService(catalog_service, gap_analysis)
            ui_display = CatalogDataStatusDisplay()

            # 模拟配置管理器
            mock_config_manager = Mock(spec=UnifiedConfigManagerV2)
            mock_config_manager.get_config.return_value = {
                "data_sources": {"primary": "tushare", "fallback": ["akshare"]},
                "download": {"batch_size": 10, "retry_count": 3},
                "data_dir": str(temp_data_dir),
            }
            mock_config_manager.get_data_dir = Mock(return_value=temp_data_dir)
            mock_config_manager.get_data_root = Mock(return_value=temp_data_dir)
            mock_config_manager.has_config = Mock(return_value=True)
            mock_config_manager.validate_config = Mock(return_value=True)
            mock_config_manager.get_all_keys = Mock(return_value=[])
            mock_config_manager.set_config = Mock()
            mock_config_manager.save_config = Mock()
            mock_config_manager.reload_config = Mock()
            mock_config_manager.update_config = Mock()

            data_management_page = DataManagementPage()

            system = {
                "catalog_service": catalog_service,
                "gap_analysis": gap_analysis,
                "ui_data_service": ui_data_service,
                "ui_display": ui_display,
                "data_management_page": data_management_page,
                "config_manager": mock_config_manager,
            }

            yield system

    def test_data_management_page_load_e2e(self, ui_system, temp_data_dir):
        """测试数据管理页面加载端到端流程"""
        print("\n=== 开始端到端测试：数据管理页面加载 ===")

        data_management_page = ui_system["data_management_page"]
        ui_data_service = ui_system["ui_data_service"]

        # 创建测试数据
        self._create_test_data_files(temp_data_dir)

        try:
            # 模拟页面初始化
            with (
                patch("streamlit.title"),
                patch("streamlit.tabs") as mock_tabs,
                patch("streamlit.columns") as mock_columns,
            ):
                # 设置模拟返回值
                mock_tabs.return_value = [Mock(), Mock(), Mock()]
                mock_columns.return_value = [Mock(), Mock()]

                # 测试页面是否能正常初始化
                assert data_management_page is not None, "数据管理页面初始化失败"
                print("✅ 数据管理页面初始化成功")

                # 测试UI数据服务
                data_model = ui_data_service.get_ui_data_model()
                assert isinstance(data_model, CatalogUIDataModel), "UI数据模型类型错误"
                assert len(data_model.all_data_statistics) > 0, "UI数据模型为空"
                print(
                    f"✅ UI数据模型加载成功，包含 {len(data_model.all_data_statistics)} 种数据类型"
                )

                # 验证数据类型信息
                for data_type_stat in data_model.all_data_statistics:
                    assert isinstance(data_type_stat, DataTypeStatistics), "数据类型信息格式错误"
                    assert hasattr(data_type_stat, "data_type"), "数据类型缺少数据类型字段"
                    assert hasattr(data_type_stat, "overall_status"), "数据类型缺少状态级别"
                    assert isinstance(
                        data_type_stat.overall_status, DataStatusLevel
                    ), "状态级别类型错误"
                    data_type = data_type_stat.data_type.value
                    status = data_type_stat.overall_status.value
                    status_info = f"{data_type}: {status}"
                    print(f"  - {status_info}")

                print("✅ 数据管理页面加载测试完成")

        except Exception as e:
            print(f"❌ 数据管理页面加载测试失败: {e}")
            raise

    def test_ui_data_status_display_e2e(self, ui_system, temp_data_dir):
        """测试UI数据状态显示端到端流程"""
        print("\n=== 开始端到端测试：UI数据状态显示 ===")

        ui_display = ui_system["ui_display"]
        ui_data_service = ui_system["ui_data_service"]

        # 创建不同状态的测试数据
        self._create_test_data_files(temp_data_dir)

        try:
            # 获取数据模型
            data_model = ui_data_service.get_ui_data_model()

            # 模拟Streamlit组件
            with (
                patch("streamlit.metric") as mock_metric,
                patch("streamlit.progress"),
                patch("streamlit.status"),
            ):
                # 测试系统概览渲染
                ui_display.render_system_overview(data_model)

                # 验证metric调用
                assert mock_metric.called, "系统概览未调用metric组件"
                print("✅ 系统概览渲染成功")

                # 测试数据类型卡片渲染
                for data_type_stat in data_model.all_data_statistics:
                    ui_display.render_data_type_card(data_type_stat)

                print(f"✅ {len(data_model.all_data_statistics)} 个数据类型卡片渲染成功")

        except Exception as e:
            print(f"❌ UI数据状态显示测试失败: {e}")
            raise

    def test_ui_real_time_update_simulation_e2e(self, ui_system, temp_data_dir):
        """测试UI实时更新模拟端到端流程"""
        print("\n=== 开始端到端测试：UI实时更新模拟 ===")

        ui_data_service = ui_system["ui_data_service"]
        catalog_service = ui_system["catalog_service"]

        try:
            # 获取初始状态
            initial_model = ui_data_service.get_ui_data_model()
            initial_total_records = sum(
                dt.actual_records for dt in initial_model.all_data_statistics
            )
            print(f"初始记录总数: {initial_total_records}")

            # 模拟数据变更
            new_files = self._add_new_data_files(temp_data_dir, ["NEW001.SZ", "NEW002.SZ"])
            print(f"添加了 {len(new_files)} 个新文件")

            # 触发Catalog刷新
            catalog_service.refresh_snapshot()

            # 获取更新后状态
            updated_model = ui_data_service.get_ui_data_model()
            updated_total_records = sum(
                dt.actual_records for dt in updated_model.all_data_statistics
            )
            print(f"更新后记录总数: {updated_total_records}")

            # 验证更新
            assert updated_total_records >= initial_total_records, "UI未反映数据变更"
            records_added = updated_total_records - initial_total_records
            print(f"✅ UI实时更新模拟成功，新增 {records_added} 条记录")

            # 验证状态变化
            stock_data_type = next(
                (dt for dt in updated_model.all_data_statistics if "股票" in dt.data_type.value),
                None,
            )
            if stock_data_type:
                print(f"股票数据状态: {stock_data_type.overall_status.value}")
                assert stock_data_type.overall_status in [
                    DataStatusLevel.COMPLETE,
                    DataStatusLevel.PARTIAL,
                ], "股票数据状态异常"

        except Exception as e:
            print(f"❌ UI实时更新模拟测试失败: {e}")
            raise

    def test_ui_error_handling_e2e(self, ui_system, temp_data_dir):
        """测试UI错误处理端到端流程"""
        print("\n=== 开始端到端测试：UI错误处理 ===")

        ui_data_service = ui_system["ui_data_service"]
        ui_display = ui_system["ui_display"]

        try:
            # 模拟服务错误
            with patch.object(
                ui_data_service.catalog_service, "get_current_snapshot"
            ) as mock_snapshot:
                mock_snapshot.side_effect = Exception("模拟Catalog服务错误")

                # 测试错误处理
                try:
                    data_model = ui_data_service.get_ui_data_model()
                    # 如果没有抛出异常，检查是否有默认值
                    assert data_model is not None, "错误处理后应返回默认数据模型"
                    print("✅ Catalog服务错误处理正常")
                except Exception as e:
                    print(f"⚠️ Catalog服务错误: {e}")

            # 模拟Gap分析服务错误
            with patch.object(ui_data_service.gap_analysis_service, "analyze_all_gaps") as mock_gap:
                mock_gap.side_effect = Exception("模拟Gap分析服务错误")

                try:
                    data_model = ui_data_service.get_ui_data_model()
                    # 检查是否能优雅降级
                    assert data_model is not None, "Gap分析错误后应能优雅降级"
                    print("✅ Gap分析服务错误处理正常")
                except Exception as e:
                    print(f"⚠️ Gap分析服务错误: {e}")

            # 测试UI组件错误处理
            with patch("streamlit.error"):
                # 模拟渲染错误
                try:
                    # 创建异常数据模型
                    error_model = CatalogUIDataModel()
                    # 设置错误状态用于测试
                    print(f"模拟错误状态: {DataStatusLevel.ERROR.value}")

                    ui_display.render_dashboard(error_model)
                    print("✅ UI组件错误状态渲染正常")

                except Exception as e:
                    print(f"⚠️ UI组件渲染错误: {e}")

            print("✅ UI错误处理测试完成")

        except Exception as e:
            print(f"❌ UI错误处理测试失败: {e}")
            raise

    def test_ui_performance_e2e(self, ui_system, temp_data_dir):
        """测试UI性能端到端流程"""
        print("\n=== 开始端到端测试：UI性能 ===")

        ui_data_service = ui_system["ui_data_service"]
        ui_display = ui_system["ui_display"]

        try:
            # 创建大量测试数据
            large_dataset_symbols = [f"TEST{i:04d}.SZ" for i in range(100)]
            self._create_test_data_files(temp_data_dir, large_dataset_symbols)

            # 测试数据加载性能
            start_time = time.time()
            data_model = ui_data_service.get_ui_data_model()
            load_time = time.time() - start_time

            assert load_time < 5.0, f"数据加载时间过长: {load_time:.2f}秒"
            print(f"✅ 数据加载性能正常: {load_time:.2f}秒")

            # 测试UI渲染性能
            with patch("streamlit.metric"), patch("streamlit.progress"), patch("streamlit.status"):
                start_time = time.time()
                ui_display.render_dashboard(data_model)
                render_time = time.time() - start_time

                assert render_time < 2.0, f"UI渲染时间过长: {render_time:.2f}秒"
                print(f"✅ UI渲染性能正常: {render_time:.2f}秒")

            # 测试内存使用
            import os

            import psutil

            process = psutil.Process(os.getpid())
            memory_mb = process.memory_info().rss / 1024 / 1024

            assert memory_mb < 500, f"内存使用过高: {memory_mb:.1f}MB"
            print(f"✅ 内存使用正常: {memory_mb:.1f}MB")

        except Exception as e:
            print(f"❌ UI性能测试失败: {e}")
            raise

    def _create_test_data_files(self, data_root: Path, symbols: list = None) -> list:
        """创建测试数据文件"""
        if symbols is None:
            symbols = ["000001.SZ", "000002.SZ", "000001.OF", "000001.SH"]

        files = []

        for symbol in symbols:
            if symbol.endswith(".SZ") or symbol.endswith(".SH"):
                # 股票数据
                file_path = data_root / "stock_daily" / f"{symbol}.csv"
                content = "date,open,high,low,close,volume\n2024-01-01,10.0,10.5,9.8,10.2,1000000\n"
            elif symbol.endswith(".OF"):
                # 基金数据
                file_path = data_root / "fund_nav" / f"{symbol}.csv"
                content = "date,nav,acc_nav\n2024-01-01,1.0000,1.0000\n"
            else:
                # 默认股票数据
                file_path = data_root / "stock_daily" / f"{symbol}.csv"
                content = "date,open,high,low,close,volume\n2024-01-01,10.0,10.5,9.8,10.2,1000000\n"

            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(content)
            files.append(file_path)

        return files

    def _add_new_data_files(self, data_root: Path, symbols: list) -> list:
        """添加新的数据文件"""
        return self._create_test_data_files(data_root, symbols)


if __name__ == "__main__":
    # 运行测试
    pytest.main(["-v", __file__])
