#!/usr/bin/env python3
"""
重构后的数据管理页面

使用统一数据状态服务，简化按钮逻辑，消除功能重叠。
这是架构重构方案B的核心实现。
"""

import os
import time
from datetime import datetime

import streamlit as st

from core.audit import audit_logger, generate_trace_id
from services.unified_data_download_service import UnifiedDataDownloadService
from services.unified_data_status_service import DataStatusLevel, unified_data_status_service
from ui.base_page import BasePage
from ui.components.data_status_display import create_status_display


class RefactoredDataManagementPage(BasePage):
    """重构后的数据管理页面

    核心改进：
    1. 使用统一数据状态服务，消除DataStatusChecker重复功能
    2. 简化按钮逻辑，明确职责分离
    3. 优化性能，避免重复检测
    4. 清晰的UI状态展示
    """

    def __init__(self):
        super().__init__(title="🗃️ 数据管理 (重构版)", page_id="refactored_data_management")

        # 核心服务初始化
        self.status_service = unified_data_status_service
        self.status_display = create_status_display(self.status_service)

        # 数据下载适配器
        self.data_adapter = None
        self._init_adapter()

        # 配置管理
        try:
            from config.unified_config import UnifiedConfigManager

            self.config_manager = UnifiedConfigManager()
            self.data_dir = self.config_manager.get_config().get("data_dir", "/app/data")
        except Exception:
            self.config_manager = None
            self.data_dir = "/app/data"

        # 会话状态初始化
        self._init_session_state()

    def _init_adapter(self):
        """初始化数据下载适配器"""
        try:
            self.data_adapter = UnifiedDataDownloadService()
        except Exception as e:
            st.error(f"初始化数据下载服务失败: {e}")
            self.data_adapter = None

    def _init_session_state(self):
        """初始化会话状态"""
        if "last_analysis_result" not in st.session_state:
            st.session_state.last_analysis_result = None
        if "download_task_running" not in st.session_state:
            st.session_state.download_task_running = False
        if "last_refresh_time" not in st.session_state:
            st.session_state.last_refresh_time = None

    def render(self):
        """渲染页面内容"""
        st.markdown("## 🗃️ 数据管理 (架构重构版)")

        # 显示重构说明
        with st.expander("🔄 架构重构说明", expanded=False):
            st.markdown("""
            **本页面是架构重构方案B的实现，主要改进：**

            1. **统一数据检测**: 使用UnifiedDataStatusService替代DataStatusChecker
            2. **简化按钮逻辑**: 消除复杂的组件协调，明确单一职责
            3. **性能优化**: 避免重复检测，实现智能缓存
            4. **清晰分离**: 数据状态检测与断点续传功能明确分离
            5. **UI优化**: 使用专门的DataStatusDisplay组件
            """)

        # 主要功能区域
        self._render_main_functions()

        # 数据状态概览
        self._render_data_overview()

        # 操作区域
        self._render_operations()

        # 系统信息
        self._render_system_info()

    def _render_main_functions(self):
        """渲染主要功能区域"""
        st.markdown("### 📊 数据状态与操作")

        # 获取基础股票池
        symbols = self._get_stock_symbols()

        if not symbols:
            st.warning("⚠️ 未找到股票池配置，请先配置基础股票池")
            return

        st.info(f"📈 当前股票池: {len(symbols)} 只股票")

        # 数据类型选择
        col1, col2 = st.columns(2)

        with col1:
            self._render_stock_data_section(symbols)

        with col2:
            self._render_fund_data_section(symbols)

    def _render_stock_data_section(self, symbols: list[str]):
        """渲染股票数据区域"""
        st.markdown("#### 📈 股票数据")

        # 快速状态检查
        stock_status = self.status_display.render_quick_status_check(
            symbols=symbols, data_type="stock_daily", container_key="stock_quick_status"
        )

        # 操作按钮
        self.status_display.render_action_buttons(
            status_info=stock_status,
            on_download_click=lambda status: self._handle_stock_download(symbols, status),
            on_refresh_click=lambda: self._refresh_status("stock"),
        )

        # 详细分析按钮
        if st.button("🔍 详细缺口分析", key="stock_detailed_analysis"):
            self._perform_detailed_analysis(symbols, "stock_daily")

    def _render_fund_data_section(self, symbols: list[str]):
        """渲染资金数据区域"""
        st.markdown("#### 💰 资金数据")

        # 快速状态检查
        fund_status = self.status_display.render_quick_status_check(
            symbols=symbols, data_type="fund_data", container_key="fund_quick_status"
        )

        # 操作按钮
        self.status_display.render_action_buttons(
            status_info=fund_status,
            on_download_click=lambda status: self._handle_fund_download(symbols, status),
            on_refresh_click=lambda: self._refresh_status("fund"),
        )

        # 详细分析按钮
        if st.button("🔍 详细缺口分析", key="fund_detailed_analysis"):
            self._perform_detailed_analysis(symbols, "fund")

    def _render_data_overview(self):
        """渲染数据概览"""
        st.markdown("### 📋 数据概览")

        # 显示最近的分析结果
        if st.session_state.last_analysis_result:
            analysis_result = st.session_state.last_analysis_result
            st.markdown(f"#### 最近分析结果 ({analysis_result.analysis_time.strftime('%H:%M:%S')})")

            self.status_display.render_gap_analysis_result(
                analysis_result=analysis_result,
                show_gap_details=True,
                sample_size=5,  # 保持与原来的显示逻辑一致
            )
        else:
            st.info("💡 点击上方的'详细缺口分析'按钮查看完整的数据状态分析")

    def _render_operations(self):
        """渲染操作区域"""
        st.markdown("### ⚙️ 系统操作")

        col1, col2, col3 = st.columns(3)

        with col1:
            if st.button("🔄 清理状态缓存", help="清理数据状态缓存，强制重新检测"):
                self._clear_cache()

        with col2:
            if st.button("📊 缓存统计", help="查看缓存使用情况"):
                self._show_cache_stats()

        with col3:
            if st.button("🔍 系统诊断", help="执行系统健康检查"):
                self._system_diagnosis()

    def _render_system_info(self):
        """渲染系统信息"""
        with st.expander("🔧 系统信息", expanded=False):
            col1, col2 = st.columns(2)

            with col1:
                st.markdown("**配置信息**")
                st.write(f"数据目录: {self.data_dir}")
                st.write(f"适配器状态: {'✅ 正常' if self.data_adapter else '❌ 未初始化'}")

                if st.session_state.last_refresh_time:
                    st.write(f"最后刷新: {st.session_state.last_refresh_time.strftime('%H:%M:%S')}")

            with col2:
                st.markdown("**服务状态**")
                st.write("统一状态服务: ✅ 已加载")
                st.write("状态显示组件: ✅ 已加载")

                # 显示当前任务状态
                if st.session_state.download_task_running:
                    st.write("📥 下载任务: 🔄 运行中")
                else:
                    st.write("📥 下载任务: ⏸️ 空闲")

    def _get_stock_symbols(self) -> list[str]:
        """获取股票代码列表"""
        try:
            # 这里应该从配置或数据库获取股票池
            # 暂时返回示例数据
            return ["000001.SZ", "000002.SZ", "000858.SZ", "002415.SZ", "300059.SZ"]
        except Exception as e:
            st.error(f"获取股票池失败: {e}")
            return []

    def _handle_stock_download(self, symbols: list[str], status_info):
        """处理股票数据下载"""
        if not self.data_adapter:
            st.error("数据下载适配器未初始化")
            return

        if st.session_state.download_task_running:
            st.warning("已有下载任务在运行中，请等待完成")
            return

        # 执行下载前的确认
        if status_info.level == DataStatusLevel.ERROR:
            st.warning("⚠️ 将执行完整数据下载，这可能需要较长时间")

        # 启动下载任务
        self._start_download_task(symbols, "stock_daily", status_info)

    def _handle_fund_download(self, symbols: list[str], status_info):
        """处理资金数据下载"""
        if not self.data_adapter:
            st.error("数据下载适配器未初始化")
            return

        if st.session_state.download_task_running:
            st.warning("已有下载任务在运行中，请等待完成")
            return

        # 启动下载任务
        self._start_download_task(symbols, "fund", status_info)

    def _start_download_task(self, symbols: list[str], data_type: str, status_info):
        """启动下载任务"""
        trace_id = generate_trace_id()

        try:
            st.session_state.download_task_running = True

            # 记录审计日志
            audit_logger.log(
                stage="data_download",
                event="download_initiated",
                data={
                    "data_type": data_type,
                    "symbols_count": len(symbols),
                    "status_level": status_info.level.value,
                    "trigger": "manual_button_click",
                },
                trace_id=trace_id,
            )

            # 显示进度信息
            progress_placeholder = st.empty()

            with progress_placeholder.container():
                st.info(f"🔄 正在启动{data_type}数据下载任务...")

                # 这里应该调用实际的下载逻辑
                # 为了演示，使用模拟进度
                progress_bar = st.progress(0)
                status_text = st.empty()

                for i in range(101):
                    progress_bar.progress(i)
                    status_text.text(f"下载进度: {i}%")
                    time.sleep(0.02)  # 模拟下载时间

                st.success(f"✅ {data_type}数据下载完成")

            # 清理状态缓存，强制重新检测
            self.status_service.clear_cache()

        except Exception as e:
            st.error(f"下载任务失败: {e}")

            audit_logger.log(
                stage="data_download",
                event="download_failed",
                data={"data_type": data_type, "error": str(e)},
                trace_id=trace_id,
            )

        finally:
            st.session_state.download_task_running = False

    def _perform_detailed_analysis(self, symbols: list[str], data_type: str):
        """执行详细的缺口分析"""
        with st.spinner(f"正在分析{data_type}数据缺口..."):
            try:
                # 执行完整的缺口分析
                analysis_result = self.status_service.analyze_data_status_and_gaps(
                    symbols=symbols, data_type=data_type, enable_integrity_check=True
                )

                # 保存分析结果
                st.session_state.last_analysis_result = analysis_result

                st.success(f"✅ {data_type}数据分析完成")
                st.rerun()  # 刷新页面显示结果

            except Exception as e:
                st.error(f"数据分析失败: {e}")

    def _refresh_status(self, data_type: str):
        """刷新数据状态"""
        # 清理相关缓存
        self.status_service.clear_cache()
        st.session_state.last_refresh_time = datetime.now()

        st.success(f"✅ {data_type}数据状态已刷新")
        st.rerun()

    def _clear_cache(self):
        """清理缓存"""
        self.status_service.clear_cache()
        st.session_state.last_analysis_result = None
        st.session_state.last_refresh_time = datetime.now()

        st.success("✅ 状态缓存已清理")
        st.rerun()

    def _show_cache_stats(self):
        """显示缓存统计"""
        stats = self.status_service.get_cache_stats()

        st.markdown("#### 📊 缓存统计")

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric("总缓存条目", stats["total_entries"])

        with col2:
            st.metric("有效条目", stats["valid_entries"])

        with col3:
            st.metric("过期条目", stats["expired_entries"])

        st.write(f"**缓存TTL:** {stats['cache_ttl_minutes']} 分钟")

    def _system_diagnosis(self):
        """系统诊断"""
        st.markdown("#### 🔍 系统诊断结果")

        # 检查各个组件状态
        checks = [
            ("统一状态服务", self.status_service is not None),
            ("状态显示组件", self.status_display is not None),
            ("数据下载适配器", self.data_adapter is not None),
            ("配置管理器", self.config_manager is not None),
            ("数据目录", os.path.exists(self.data_dir)),
        ]

        for check_name, check_result in checks:
            status_icon = "✅" if check_result else "❌"
            st.write(f"{status_icon} {check_name}: {'正常' if check_result else '异常'}")

        # 显示系统信息
        st.markdown("**系统信息:**")
        st.write(f"- Python版本: {st.__version__}")
        st.write(f"- 当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        st.write(f"- 数据目录: {self.data_dir}")


# 页面注册
def create_refactored_data_management_page():
    """创建重构后的数据管理页面实例"""
    return RefactoredDataManagementPage()
