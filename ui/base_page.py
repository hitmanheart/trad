"""
基础页面模板系统
提供统一的页面布局和样式规范
"""

import time

from abc import ABC, abstractmethod
from typing import Any

import streamlit as st


class BasePage(ABC):
    """基础页面类，所有页面都应该继承此类"""

    def __init__(self, page_id: str, title: str, icon: str = "📊"):
        self.page_id = page_id
        self.title = title
        self.icon = icon
        self._render_time = None

    def render(self) -> None:
        """统一的页面渲染入口"""
        # 设置页面配置（只调用一次）
        self._setup_page_config()

        # 开始计时
        start_time = time.time()

        try:
            # 渲染页面头部
            self._render_header()

            # 渲染主要内容
            with st.container():
                self._render_content()

        except Exception as e:
            self._render_error(str(e))

        finally:
            # 计算渲染时间
            self._render_time = time.time() - start_time
            self._render_footer()

    def _setup_page_config(self) -> None:
        """设置页面配置 - 每个页面只调用一次"""
        # 使用统一的页面配置策略
        st.set_page_config(
            page_title=f"{self.icon} {self.title} - 量化交易系统",
            page_icon=self.icon,
            layout="wide",
            initial_sidebar_state="expanded",
        )

        # 添加统一的CSS样式
        self._add_custom_css()

    def _add_custom_css(self) -> None:
        """添加统一的CSS样式"""
        st.markdown(
            """
        <style>
        /* 统一的页面样式 */
        .main-header {
            padding: 1rem 0;
            border-bottom: 2px solid #f0f2f6;
            margin-bottom: 2rem;
        }

        .page-title {
            color: #1f77b4;
            font-weight: 600;
            margin-bottom: 0.5rem;
        }

        .page-description {
            color: #666;
            font-size: 0.9rem;
        }

        .metric-card {
            background: white;
            padding: 1.5rem;
            border-radius: 8px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            border-left: 4px solid #1f77b4;
        }

        .status-success {
            color: #28a745;
        }

        .status-warning {
            color: #ffc107;
        }

        .status-error {
            color: #dc3545;
        }

        /* 响应式设计 */
        @media (max-width: 768px) {
            .main-header {
                padding: 0.5rem 0;
            }

            .metric-card {
                padding: 1rem;
            }
        }
        </style>
        """,
            unsafe_allow_html=True,
        )

    def _render_header(self) -> None:
        """渲染页面头部"""
        st.markdown(
            f"""
        <div class="main-header">
            <h1 class="page-title">{self.icon} {self.title}</h1>
            <p class="page-description">{self._get_description()}</p>
        </div>
        """,
            unsafe_allow_html=True,
        )

    def _render_footer(self) -> None:
        """渲染页面底部"""
        if self._render_time:
            st.markdown(
                f"""
            <div style='text-align: center; color: #666; font-size: 0.8rem; margin-top: 2rem;'>
                页面渲染时间: {self._render_time:.2f}s
            </div>
            """,
                unsafe_allow_html=True,
            )

    def _render_error(self, error_msg: str) -> None:
        """渲染错误信息"""
        st.error(f"""
        ### ❌ 页面加载错误

        **错误信息**: {error_msg}

        **建议操作**:
        1. 刷新页面重试
        2. 检查网络连接
        3. 联系系统管理员
        """)

    @abstractmethod
    def _render_content(self) -> None:
        """抽象方法：渲染页面主要内容"""

    @abstractmethod
    def _get_description(self) -> str:
        """抽象方法：获取页面描述"""

    def show_loading_spinner(self, text: str = "加载中..."):
        """统一的加载提示"""
        return st.spinner(text)

    def show_success_message(self, text: str, duration: int = 3):
        """统一的成功提示"""
        success_placeholder = st.empty()
        success_placeholder.success(text)
        time.sleep(duration)
        success_placeholder.empty()

    def show_error_message(self, text: str):
        """统一的错误提示"""
        st.error(text)

    def create_metric_card(self, title: str, value: str, delta: str = "", status: str = "normal"):
        """创建统一的指标卡片"""
        status_class = f"status-{status}"

        st.markdown(
            f"""
        <div class="metric-card">
            <h4>{title}</h4>
            <h2 class="{status_class}">{value}</h2>
            <p style="color: #666; margin: 0;">{delta}</p>
        </div>
        """,
            unsafe_allow_html=True,
        )


class PageStateManager:
    """页面状态管理器"""

    @staticmethod
    def get_state(key: str, default: Any = None) -> Any:
        """获取页面状态"""
        return st.session_state.get(key, default)

    @staticmethod
    def set_state(key: str, value: Any) -> None:
        """设置页面状态"""
        st.session_state[key] = value

    @staticmethod
    def clear_state(key: str) -> None:
        """清除页面状态"""
        if key in st.session_state:
            del st.session_state[key]

    @staticmethod
    def has_state(key: str) -> bool:
        """检查是否存在状态"""
        return key in st.session_state
