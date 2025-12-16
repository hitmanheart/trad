"""新闻管理标签页渲染器

此模块负责渲染新闻管理标签页的UI界面。
采用纯函数设计，接收 page_instance 参数以访问页面状态。
"""

import logging
import time
from datetime import datetime

import streamlit as st

_module_logger = logging.getLogger(__name__)


def render_news_tab(page_instance) -> None:
    """渲染新闻管理标签页

    Args:
        page_instance: DataManagementPage 实例（访问其属性）
    """
    try:
        st.subheader("📰 新闻数据管理")
        st.markdown("管理新闻和政策数据的抓取、存储和分析")

        # ===== 数据源状态显示 =====
        with st.expander("🔌 数据源状态", expanded=True):
            st.markdown("### 可用数据源")
            col1, col2, col3 = st.columns(3)

            with col1:
                st.success("✅ 百度经济热点")
                st.caption("历史数据可用")

            with col2:
                st.info("ℹ️ 东方财富")
                st.caption("部分功能可用")

            with col3:
                st.info("ℹ️ 权威新闻源")
                st.caption("开发中")

        st.markdown("---")

        # ===== 新闻数据抓取 =====
        with st.expander("🚀 新闻数据抓取", expanded=True):
            st.markdown("### 抓取参数设置")

            col1, col2 = st.columns([2, 1])

            with col1:
                # 抓取数量
                news_limit = st.slider(
                    "抓取数量",
                    min_value=5,
                    max_value=200,
                    value=50,
                    step=5,
                    help="一次抓取的新闻数量",
                )

                # 数据源选择
                data_source = st.selectbox(
                    "选择数据源",
                    ["百度经济热点", "所有可用源"],
                    help="目前仅百度经济热点完全可用",
                )

                # 新闻类型
                news_types = st.multiselect(
                    "新闻类型",
                    ["经济热点", "政策新闻", "行业动态", "公司新闻"],
                    default=["经济热点"],
                    help="选择要抓取的新闻类型",
                )

            with col2:
                st.markdown("### 快速操作")
                if st.button(
                    "🚀 开始抓取",
                    type="primary",
                    use_container_width=True,
                    help="开始抓取新闻数据",
                ):
                    _start_news_download(page_instance, news_limit, data_source, news_types)

                if st.button("📊 查看历史", use_container_width=True, help="查看抓取历史记录"):
                    st.session_state["show_news_history"] = True

        # ===== 抓取进度显示 =====
        if "news_download_progress" in st.session_state:
            st.markdown("---")
            with st.expander("📈 抓取进度", expanded=True):
                _render_news_download_progress()

        # ===== 最近抓取记录 =====
        if st.session_state.get("show_news_history", False):
            st.markdown("---")
            with st.expander("📋 最近抓取记录", expanded=True):
                _render_news_history()

    except Exception as e:
        _module_logger.error(f"渲染新闻管理标签页失败: {e}", exc_info=True)
        st.error(f"新闻管理显示失败: {e!s}")


def _start_news_download(
    page_instance,
    news_limit: int,
    data_source: str,
    news_types: list[str],
) -> None:
    """开始新闻数据下载

    Args:
        page_instance: DataManagementPage 实例
        news_limit: 抓取数量
        data_source: 数据源
        news_types: 新闻类型列表
    """
    try:
        import threading

        def download_worker():
            try:
                st.session_state["news_download_progress"] = {
                    "status": "running",
                    "progress": 0,
                    "current": "初始化中...",
                    "start_time": datetime.now().isoformat(),
                }

                # 模拟下载过程（实际应调用NewsDataDownloader）
                for i in range(1, 11):
                    time.sleep(0.5)
                    st.session_state["news_download_progress"]["progress"] = i * 10
                    st.session_state["news_download_progress"]["current"] = (
                        f"正在抓取新闻 {i * news_limit // 10}/{news_limit}"
                    )

                st.session_state["news_download_progress"]["status"] = "completed"

                # 添加到历史记录
                if "news_download_history" not in st.session_state:
                    st.session_state["news_download_history"] = []

                st.session_state["news_download_history"].append(
                    {
                        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "source": data_source,
                        "count": news_limit,
                        "status": "成功",
                        "types": news_types,
                    }
                )

            except Exception as e:
                st.session_state["news_download_progress"]["status"] = "failed"
                st.session_state["news_download_progress"]["error"] = str(e)

        # 启动后台线程
        thread = threading.Thread(target=download_worker, daemon=True)
        thread.start()

        st.success(f"✅ 新闻抓取任务已启动（{news_limit}条，来源：{data_source}）")
        st.info("请稍等片刻查看进度...")
        time.sleep(1)
        st.rerun()

    except Exception as e:
        _module_logger.error(f"启动新闻下载失败: {e}", exc_info=True)
        st.error(f"启动新闻下载失败: {e}")


def _render_news_download_progress() -> None:
    """渲染新闻下载进度"""
    try:
        progress_info = st.session_state.get("news_download_progress", {})
        status = progress_info.get("status", "idle")

        if status == "running":
            progress = progress_info.get("progress", 0)
            current = progress_info.get("current", "处理中...")

            st.info(f"🔄 {current}")
            st.progress(progress / 100)
            st.write(f"进度: {progress}%")

            # 自动刷新
            time.sleep(2)
            st.rerun()

        elif status == "completed":
            st.success("✅ 新闻抓取完成！")
            if st.button("关闭进度"):
                del st.session_state["news_download_progress"]
                st.rerun()

        elif status == "failed":
            error = progress_info.get("error", "未知错误")
            st.error(f"❌ 新闻抓取失败: {error}")
            if st.button("关闭"):
                del st.session_state["news_download_progress"]
                st.rerun()

    except Exception as e:
        _module_logger.error(f"显示新闻下载进度失败: {e}", exc_info=True)
        st.error(f"显示进度失败: {e}")


def _render_news_history() -> None:
    """渲染新闻抓取历史"""
    try:
        history = st.session_state.get("news_download_history", [])

        if not history:
            st.info("暂无抓取记录")
            return

        # 显示最近10条记录
        recent_history = list(reversed(history[-10:]))

        for _i, record in enumerate(recent_history):
            with st.expander(f"📅 {record['time']} - {record['source']} ({record['count']}条)"):
                col1, col2 = st.columns(2)
                with col1:
                    st.write(f"**状态**: {record['status']}")
                    st.write(f"**数量**: {record['count']}条")
                with col2:
                    st.write(f"**数据源**: {record['source']}")
                    if "types" in record:
                        st.write(f"**类型**: {', '.join(record['types'])}")

                if "error" in record:
                    st.error(f"错误: {record['error']}")

        # 清空历史按钮
        if st.button("🗑️ 清空历史记录", key="clear_news_history"):
            st.session_state["news_download_history"] = []
            st.success("历史记录已清空")
            st.rerun()

    except Exception as e:
        _module_logger.error(f"显示新闻抓取历史失败: {e}", exc_info=True)
        st.error(f"显示历史记录失败: {e}")
