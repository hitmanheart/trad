"""
ProgressRenderer 组件契约定义

定义进度渲染组件的接口契约和数据结构。
"""
from typing import Any, Dict, Literal, Optional, TypedDict


class ProgressInfo(TypedDict, total=False):
    """进度信息数据结构"""
    status: Literal["pending", "running", "retrying", "completed", "error", "tolerance_mode", "skipped"]
    current_step: str
    progress: int  # 0-100
    downloaded: int
    total: int
    retry_count: int
    max_retries: int


class ProgressRendererContract:
    """ProgressRenderer 契约接口"""
    
    @staticmethod
    def render_single_progress(
        progress_key: str, 
        data_name: str,
        show_clear_button: bool = False,
        clear_button_key: Optional[str] = None
    ) -> None:
        """
        渲染单个进度条
        
        契约要求:
        - progress_key 必须是有效的 session_state 键名
        - data_name 用于显示标识，不能为空
        - 如果 show_clear_button=True，则 clear_button_key 不能为 None
        - 必须处理 progress_key 不存在的情况（静默返回）
        """
        ...

    @staticmethod
    def render_dual_progress(
        stock_progress_key: str = "stock_download_progress",
        fund_progress_key: str = "fund_download_progress", 
        clear_button_key: str = "clear_dual_progress"
    ) -> None:
        """
        渲染双进度条布局
        
        契约要求:
        - 必须创建两列布局
        - 每列独立渲染对应的进度
        - 统一清除按钮只在两个任务都完成时显示
        """
        ...

    @staticmethod
    def render_news_progress(
        progress_key: str = "news_download_progress",
        clear_button_key: str = "clear_news_progress"
    ) -> None:
        """
        渲染新闻下载进度
        
        契约要求:
        - 保持与原有新闻进度渲染的UI布局一致
        - 必须包含三列布局：状态、下载数量、清除按钮
        - 必须显示当前步骤信息
        """
        ...


# I/O 对齐矩阵
PROGRESS_RENDERER_IO_MATRIX = {
    "render_single_progress": {
        "inputs": {
            "progress_key": "str - session_state键名",
            "data_name": "str - 显示名称", 
            "show_clear_button": "bool - 是否显示清除按钮",
            "clear_button_key": "Optional[str] - 清除按钮键名"
        },
        "outputs": {
            "return": "None - 直接渲染到streamlit",
            "side_effects": "可能删除session_state中的进度数据"
        }
    },
    "render_dual_progress": {
        "inputs": {
            "stock_progress_key": "str - 股票进度键名",
            "fund_progress_key": "str - 基金进度键名",
            "clear_button_key": "str - 清除按钮键名"
        },
        "outputs": {
            "return": "None - 直接渲染到streamlit",
            "side_effects": "可能删除session_state中的进度数据"
        }
    },
    "render_news_progress": {
        "inputs": {
            "progress_key": "str - 新闻进度键名",
            "clear_button_key": "str - 清除按钮键名"
        },
        "outputs": {
            "return": "None - 直接渲染到streamlit", 
            "side_effects": "可能删除session_state中的进度数据"
        }
    }
}