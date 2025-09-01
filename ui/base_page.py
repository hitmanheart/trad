"""
基础页面模板系统
提供统一的页面布局和样式规范、服务依赖注入和错误处理机制
"""

import time

from abc import ABC, abstractmethod
from functools import wraps
from typing import Any, Callable

import streamlit as st

from core.logging.log_config import get_logger
from ui.service_container import service_container

logger = get_logger("base_page")


# 统一的错误处理装饰器
def error_handler(func: Callable) -> Callable:
    """统一的错误处理装饰器，用于捕获和处理页面方法执行过程中的异常

    兼容两类使用场景：
    1）实例方法：第一个参数为 self
    2）普通函数：无 self 参数
    """

    @wraps(func)
    def wrapper(*args, **kwargs):
        # 兼容：实例方法与普通函数
        self = args[0] if len(args) > 0 else None
        try:
            return func(*args, **kwargs)
        except Exception as e:
            func_name = getattr(func, "__name__", str(func))
            # 当为实例方法时获取类名；否则使用模块名/限定名
            owner_name = self.__class__.__name__ if self is not None else getattr(func, "__module__", "<module>")
            error_msg = f"{owner_name}.{func_name} 执行错误: {e!s}"
            logger.error(error_msg, exc_info=True)

            # 针对页面渲染的特殊处理：仅当为 BasePage 实例且渲染方法异常时展示统一错误页
            if self is not None and func_name == "_render_content":
                try:
                    self._show_error_page(str(e))  # type: ignore[attr-defined]
                except Exception:
                    # 回退到通用错误展示
                    st.error(str(e))
            else:
                # 普通函数或其他方法：
                # - 若有页面实例：记录到 session_state 供页面统一提示
                # - 若无页面实例：直接在界面上提示错误（不中断进程）
                try:
                    if self is not None:
                        st.session_state.setdefault("page_errors", {})
                        st.session_state["page_errors"][f"{owner_name}.{func_name}"] = str(e)
                    else:
                        st.error(f"函数 {getattr(func, '__qualname__', func_name)} 执行错误: {e}")
                except Exception:
                    # 最后保底：仅写日志
                    logger.exception("错误处理显示阶段发生异常")
            return None

    return wrapper


class BasePage(ABC):
    """基础页面类，所有页面都应该继承此类"""

    def __init__(self, page_id: str, title: str, icon: str = "📊"):
        self.page_id = page_id
        self.title = title
        self.icon = icon
        self._render_time: float | None = None
        self._initialized = False
        self._initialization_error: str | None = None
        self._is_loading = False

    def initialize(self) -> bool:
        """
        初始化页面（可在首次渲染前或后台异步执行）

        Returns:
            是否初始化成功
        """
        if self._initialized:
            return True

        try:
            self._initialize_services()
            self._initialized = True
            return True
        except Exception as e:
            self._initialization_error = str(e)
            logger.error(f"页面 {self.page_id} 初始化失败: {e}")
            return False

    @abstractmethod
    def _initialize_services(self) -> None:
        """初始化页面所需服务，子类必须重写此方法"""

    @error_handler
    def render(self) -> None:
        """统一的页面渲染入口"""
        # 设置页面配置（只调用一次）
        self._setup_page_config()

        # 开始计时
        start_time = time.time()

        try:
            # 渲染页面头部
            self._render_header()

            # 检查是否有初始化错误
            if self._initialization_error:
                self._show_error_page(self._initialization_error)
                return

            # 检查是否需要初始化
            if not self._initialized and not self._is_loading:
                with self.show_loading_spinner(f"初始化{self.title}页面..."):
                    self._is_loading = True
                    success = self.initialize()
                    self._is_loading = False

                    if not success:
                        self._show_error_page(self._initialization_error or "页面初始化失败")
                        return

            # 检查是否有之前记录的错误
            if st.session_state.get("page_errors"):
                with st.expander("⚠️ 系统提示", expanded=True):
                    for error_key, error_msg in st.session_state["page_errors"].items():
                        st.warning(f"{error_key}: {error_msg}")

                # 提供清除错误按钮
                if st.button("清除错误提示"):
                    st.session_state["page_errors"] = {}
                    st.rerun()

            # 渲染主要内容
            with st.container():
                self._render_content()

        except Exception as e:
            error_msg = str(e)
            logger.error(f"页面 {self.page_id} 渲染错误: {error_msg}")
            self._show_error_page(error_msg)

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
    @error_handler
    def _render_content(self) -> None:
        """抽象方法：渲染页面主要内容"""

    def _show_error_page(self, error_message: str) -> None:
        """显示统一的错误页面"""
        with st.container():
            st.markdown("""<div class="error-container">""", unsafe_allow_html=True)
            st.error("⚠️ 页面加载失败")

            # 显示错误信息的可折叠区域
            with st.expander("详细错误信息", expanded=False):
                st.code(error_message, language="text")

                # 显示建议的解决方案
                st.info("建议的解决方案：")
                st.markdown("""
                - 刷新页面重试
                - 检查网络连接
                - 如果问题持续，请联系系统管理员
                """)

            st.markdown("""</div>""", unsafe_allow_html=True)

            # 添加返回主页按钮
            if st.button("返回系统概览"):
                from ui.router import PageType, router

                router.navigate_to(PageType.DASHBOARD)
                st.rerun()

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

    # 服务依赖注入相关方法
    def get_service(self, name: str, default: Any = None, wait: bool = False, timeout: float = 5.0) -> Any:
        """
        从服务容器获取服务

        Args:
            name: 服务名称
            default: 服务不存在时的默认值
            wait: 是否等待服务初始化完成
            timeout: 等待超时时间（秒）

        Returns:
            服务实例或默认值
        """
        return service_container.get(name, default=default, wait=wait, timeout=timeout)

    def has_service(self, name: str) -> bool:
        """
        检查服务是否存在

        Args:
            name: 服务名称

        Returns:
            服务是否存在
        """
        return service_container.has(name)


class PageStateManager:
    """页面状态管理器 - 结合Streamlit session state和服务容器"""

    @staticmethod
    def get_state(key: str, default: Any = None) -> Any:
        """获取页面状态"""
        # 首先尝试从服务容器获取全局服务
        if service_container.has(key):
            return service_container.get(key)
        # 然后尝试从session state获取页面级状态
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
        return key in st.session_state or service_container.has(key)

    @staticmethod
    def register_global_service(name: str, service: Any) -> None:
        """注册全局服务到服务容器"""
        service_container.register(name, service)

    @staticmethod
    def get_global_service(name: str, default: Any = None) -> Any:
        """从服务容器获取全局服务"""
        return service_container.get(name, default)

    @staticmethod
    def initialize_page_from_services(page: BasePage) -> bool:
        """
        从服务容器初始化页面

        Args:
            page: 页面实例

        Returns:
            初始化是否成功
        """
        try:
            return page.initialize()
        except Exception as e:
            logger.error(f"初始化页面 {page.page_id} 失败: {e}")
            return False
