"""
通用进度渲染组件

统一处理所有类型的下载进度显示，消除重复代码。
支持单进度条、双进度条、多进度条等多种布局。
"""
from typing import Any

import streamlit as st


class ProgressRenderer:
    """通用进度渲染组件"""

    @staticmethod
    def render_single_progress(
        progress_key: str, 
        data_name: str,
        show_clear_button: bool = False,
        clear_button_key: str | None = None
    ) -> None:
        """
        渲染单个进度条
        
        Args:
            progress_key: session_state中的进度数据键名
            data_name: 数据类型显示名称
            show_clear_button: 是否显示清除按钮
            clear_button_key: 清除按钮的唯一键名
        """
        # 契约验证
        if not data_name or not data_name.strip():
            raise ValueError("data_name 不能为空")
        
        if show_clear_button and clear_button_key is None:
            raise ValueError("当 show_clear_button=True 时，clear_button_key 不能为 None")
        
        if progress_key not in st.session_state:
            return

        progress_info = st.session_state[progress_key]
        status = progress_info.get("status", "unknown")
        current_step = progress_info.get("current_step", "未知状态")
        progress = progress_info.get("progress", 0)
        retry_count = progress_info.get("retry_count", 0)
        max_retries = progress_info.get("max_retries", 3)

        # 渲染状态指示器和进度条
        ProgressRenderer._render_status_indicator(
            status, current_step, progress, retry_count, max_retries
        )

        # 渲染详细信息
        ProgressRenderer._render_progress_details(progress_info)

        # 渲染清除按钮
        if show_clear_button and clear_button_key:
            ProgressRenderer._render_clear_button(
                progress_key, clear_button_key, status
            )

    @staticmethod
    def render_dual_progress(
        stock_progress_key: str = "stock_download_progress",
        fund_progress_key: str = "fund_download_progress",
        clear_button_key: str = "clear_dual_progress"
    ) -> None:
        """
        渲染双进度条布局
        
        Args:
            stock_progress_key: 股票进度数据键名
            fund_progress_key: 基金进度数据键名
            clear_button_key: 清除按钮键名
        """
        st.subheader("📊 数据更新进度")

        # 创建两列布局
        col1, col2 = st.columns(2)

        with col1:
            st.write("**📈 股票数据:**")
            if stock_progress_key in st.session_state:
                ProgressRenderer.render_single_progress(
                    stock_progress_key, "股票数据"
                )
            else:
                st.info("未启动")

        with col2:
            st.write("**💰 资金数据:**")
            if fund_progress_key in st.session_state:
                ProgressRenderer.render_single_progress(
                    fund_progress_key, "资金数据"
                )
            else:
                st.info("未启动")

        # 统一清除按钮
        ProgressRenderer._render_dual_clear_button(
            stock_progress_key, fund_progress_key, clear_button_key
        )

    @staticmethod
    def render_news_progress(
        progress_key: str = "news_download_progress",
        clear_button_key: str = "clear_news_progress"
    ) -> None:
        """
        渲染新闻下载进度（三列布局）
        
        Args:
            progress_key: session_state中的进度数据键名
            clear_button_key: 清除按钮的键名
        """
        if progress_key not in st.session_state:
            return
        
        progress_data = st.session_state[progress_key]
        
        st.write("**下载进度**")
        
        # 进度条
        st.progress(progress_data["progress"] / 100)
        
        # 状态信息 - 三列布局
        col1, col2, col3 = st.columns(3)
        
        with col1:
            if progress_data["status"] == "running":
                st.info(f"🔄 进行中: {progress_data['progress']}%")
            elif progress_data["status"] == "completed":
                st.success(f"✅ 已完成: {progress_data['progress']}%")
            else:
                st.error(f"❌ 失败: {progress_data['progress']}%")
        
        with col2:
            st.write(f"**已下载**: {progress_data.get('downloaded', 0)} 条")
        
        with col3:
            if st.button("清除进度", key=clear_button_key):
                del st.session_state[progress_key]
                st.rerun()
        
        # 当前步骤
        st.write(f"**当前步骤**: {progress_data['current_step']}")

    @staticmethod
    def _render_status_indicator(
        status: str, 
        current_step: str, 
        progress: int,
        retry_count: int,
        max_retries: int
    ) -> None:
        """渲染状态指示器和进度条"""
        if status == "running":
            st.info(f"⏳ {current_step}")
            if progress > 0:
                st.progress(progress / 100.0)
                st.text(f"进度: {progress}%")
            else:
                st.progress(0.5)
                st.text("处理中...")

        elif status == "retrying":
            st.warning(f"🔄 下载失败,重试中 {retry_count}/{max_retries}")
            if progress > 0:
                st.progress(progress / 100.0)
                st.text(f"失败前进度: {progress}%")
            else:
                st.progress(0.3)
                st.text(f"准备第 {retry_count} 次重试...")

        elif status == "completed":
            st.success(f"✅ {current_step}")
            st.progress(1.0)

        elif status == "error":
            if retry_count >= max_retries:
                st.error("❌ 重试失败，切换到容错模式")
            else:
                st.error(f"❌ {current_step}")
            
            if progress > 0:
                st.progress(progress / 100.0)
                st.text(f"失败前进度: {progress}%")

        elif status == "tolerance_mode":
            st.warning("⚠️ 容错模式下载中...")
            if progress > 0:
                st.progress(progress / 100.0)
                st.text(f"容错进度: {progress}%")

        elif status == "skipped":
            st.success(f"✅ {current_step}")

        elif status == "pending":
            st.info(f"⏳ {current_step}")

    @staticmethod
    def _render_progress_details(progress_info: dict[str, Any]) -> None:
        """渲染进度详细信息"""
        downloaded = progress_info.get("downloaded", 0)
        total = progress_info.get("total", 0)
        retry_count = progress_info.get("retry_count", 0)
        max_retries = progress_info.get("max_retries", 3)
        status = progress_info.get("status", "unknown")

        # 显示完成数量
        if total > 0:
            st.text(f"已完成: {downloaded}/{total}")

        # 显示重试信息
        if retry_count > 0 and status not in ["completed", "skipped"]:
            st.text(f"重试次数: {retry_count}/{max_retries}")

    @staticmethod
    def _render_clear_button(
        progress_key: str, 
        clear_button_key: str,
        status: str
    ) -> None:
        """渲染单个清除按钮"""
        if status in ["completed", "error", "skipped"]:
            if st.button("清除进度", key=clear_button_key):
                if progress_key in st.session_state:
                    del st.session_state[progress_key]
                st.rerun()

    @staticmethod
    def _render_dual_clear_button(
        stock_progress_key: str,
        fund_progress_key: str,
        clear_button_key: str
    ) -> None:
        """渲染双进度条的统一清除按钮"""
        stock_status = st.session_state.get(stock_progress_key, {}).get("status")
        fund_status = st.session_state.get(fund_progress_key, {}).get("status")

        # 只有当两个任务都完成时才显示清除按钮
        if (stock_status in ["completed", "error", "skipped"] and 
            fund_status in ["completed", "error", "skipped"]):
            
            if st.button("清除进度信息", key=clear_button_key):
                if stock_progress_key in st.session_state:
                    del st.session_state[stock_progress_key]
                if fund_progress_key in st.session_state:
                    del st.session_state[fund_progress_key]
                st.rerun()