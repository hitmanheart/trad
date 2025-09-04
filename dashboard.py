"""
Streamlit 主入口：简化且稳健的 Dashboard
- 负责渲染导航与当前页面
- 避免复杂路径与外部依赖导致的启动失败
"""

import streamlit as st

from ui.page_factory import page_factory


def main() -> None:
    """应用主函数：渲染导航与当前页面"""
    st.set_page_config(page_title="量化交易仪表盘", page_icon="📊", layout="wide")

    # 左侧导航
    page_factory.render_navigation()

    # 顶部标题区
    st.title("📊 仪表盘")
    st.caption("量化系统运行态监控与操作入口")

    # 渲染当前页面
    page_factory.render_current_page()


if __name__ == "__main__":
    main()
