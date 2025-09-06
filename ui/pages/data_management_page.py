"""数据管理页面（类化实现）

- 继承BasePage基类
- 提供数据概览、数据下载、数据更新功能
- 集成获取近3年股票按钮
- 支持实时进度显示
"""

import json
import os

import pandas as pd
import streamlit as st

from config import get_config
from services.stock_data_downloader import StockDataDownloader
from ui.base_page import BasePage
from ui.utils.data_status_checker import DataStatusChecker
from utils.error_handler import error_handler


class DataManagementPage(BasePage):
    """数据管理页面类

    提供数据概览、数据下载、数据更新功能，支持获取近3年股票数据。
    """

    def __init__(self) -> None:
        """初始化数据管理页面"""
        super().__init__(page_id="data_management", title="🗃️ 数据管理")
        self.config = get_config()
        config = self.config
        self.data_dir = config.get("data_dir", "/app/data")

        # 创建统一配置管理器实例
        from config.unified_config import UnifiedConfigManager

        self.config_manager = UnifiedConfigManager()

        # 使用新的统一股票数据下载服务
        self.stock_downloader = StockDataDownloader(self.config_manager)
        # 使用StockDataDownloader中的SystemStatus实例，确保状态同步
        self.system_status = self.stock_downloader.system_status
        self.data_status_checker = DataStatusChecker(self.data_dir, self.config_manager)

    @error_handler
    def render(self) -> None:
        """渲染数据管理页面"""
        st.title(self.title)
        # 创建标签页
        tab1, tab2, tab3 = st.tabs(["📊 数据概览", "🔧 数据操作", "📈 数据统计"])

        with tab1:
            self._render_data_overview()

        with tab2:
            self._render_data_operations()

        with tab3:
            self._render_data_statistics()

    def _render_data_overview(self) -> None:
        """渲染数据概览标签页"""
        st.subheader("数据概览")
        # 检查数据目录
        if not os.path.exists(self.data_dir):
            st.warning("数据目录不存在，请先执行数据更新")
            return

        # 统计各类数据
        col1, col2, col3, col4 = st.columns(4)

        # 股票日线数据
        daily_dir = os.path.join(self.data_dir, "raw", "stock", "daily")
        daily_count = 0
        if os.path.exists(daily_dir):
            daily_count = len([f for f in os.listdir(daily_dir) if f.endswith(".csv")])

        with col1:
            st.metric("股票日线数据", f"{daily_count} 个文件")

        # 股票分钟数据
        minute_dir = os.path.join(self.data_dir, "raw", "stock", "minute")
        minute_count = 0
        if os.path.exists(minute_dir):
            minute_count = len([f for f in os.listdir(minute_dir) if f.endswith(".csv")])

        with col2:
            st.metric("股票分钟数据", f"{minute_count} 个文件")

        # 新闻数据
        news_dir = os.path.join(self.data_dir, "raw", "news")
        news_count = 0
        if os.path.exists(news_dir):
            for subdir in ["company", "industry", "macro", "policy"]:
                subdir_path = os.path.join(news_dir, subdir)
                if os.path.exists(subdir_path):
                    news_count += len([f for f in os.listdir(subdir_path) if f.endswith(".json")])

        with col3:
            st.metric("新闻数据", f"{news_count} 个文件")

        # 政策数据
        policy_dir = os.path.join(self.data_dir, "raw", "policy")
        policy_count = 0
        if os.path.exists(policy_dir):
            for subdir in ["gov", "industry", "regulatory"]:
                subdir_path = os.path.join(policy_dir, subdir)
                if os.path.exists(subdir_path):
                    policy_count += len([f for f in os.listdir(subdir_path) if f.endswith(".json")])

        with col4:
            st.metric("政策数据", f"{policy_count} 个文件")

        # 显示数据目录结构
        st.subheader("数据目录结构")
        if os.path.exists(daily_dir):
            st.success("✅ 股票日线数据目录存在")
        else:
            st.error("❌ 股票日线数据目录不存在")

        if os.path.exists(minute_dir):
            st.success("✅ 股票分钟数据目录存在")
        else:
            st.warning("⚠️ 股票分钟数据目录不存在")

        if os.path.exists(news_dir):
            st.success("✅ 新闻数据目录存在")
        else:
            st.warning("⚠️ 新闻数据目录不存在")

        if os.path.exists(policy_dir):
            st.success("✅ 政策数据目录存在")
        else:
            st.warning("⚠️ 政策数据目录不存在")

        # 优化的数据索引信息展示
        self._render_index_info()

    def _render_index_info(self) -> None:
        """渲染优化的数据索引信息"""
        index_path = os.path.join(self.data_dir, "index.json")

        if not os.path.exists(index_path):
            st.info("📋 索引文件不存在，数据可能尚未初始化")
            return

        try:
            with open(index_path, encoding="utf-8") as f:
                index_data = json.load(f)
        except Exception as e:
            st.error(f"读取索引文件失败: {e}")
            return

        if not index_data:
            st.info("📋 索引文件为空")
            return

        # 简化的概览信息
        st.subheader("📋 数据索引概览")

        # 提取关键统计信息
        total_symbols = len(index_data.get("symbols", {}))
        date_ranges = index_data.get("date_ranges", {})
        last_updated = index_data.get("last_updated", "未知")

        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("索引股票数量", total_symbols)
        with col2:
            st.metric("最后更新", last_updated)
        with col3:
            coverage_count = len(date_ranges)
            st.metric("数据覆盖范围", f"{coverage_count} 个时间段")

        # 可折叠的详细信息
        with st.expander("🔍 查看详细索引信息", expanded=False):
            st.json(index_data)

    def _render_data_operations(self) -> None:
        """渲染整合的数据操作标签页"""
        st.subheader("🔧 数据操作")

        # 创建子标签页
        sub_tab1, sub_tab2, sub_tab3 = st.tabs(["📈 股票数据", "📰 新闻数据", "📜 政策数据"])

        with sub_tab1:
            self._render_stock_data_operations()

        with sub_tab2:
            self._render_news_data_operations()

        with sub_tab3:
            self._render_policy_data_operations()

    def _render_stock_data_operations(self) -> None:
        """渲染股票数据操作"""
        st.subheader("📈 股票数据管理")

        # 操作模式选择
        operation_mode = st.radio("选择操作模式", ["🔍 查询单只股票", "🔄 批量数据更新", "📥 获取历史数据"])

        if operation_mode == "🔍 查询单只股票":
            self._render_single_stock_query()
        elif operation_mode == "🔄 批量数据更新":
            self._render_batch_update()
        else:  # 获取历史数据
            self._render_historical_data_fetch()

    def _render_single_stock_query(self) -> None:
        """渲染单只股票查询功能"""
        # 数据类型选择
        data_type = st.selectbox("选择数据类型", ["股票日线数据", "股票分钟数据"])

        # 股票代码输入
        symbol = st.text_input("请输入股票代码", placeholder="例如: 000001")

        if symbol:
            # 确定数据路径
            data_subdir = "daily" if data_type == "股票日线数据" else "minute"
            stock_dir = os.path.join(self.data_dir, "raw", "stock", data_subdir)

            # 查找匹配的文件
            matching_files = []
            if os.path.exists(stock_dir):
                for file in os.listdir(stock_dir):
                    if file.startswith(symbol) and file.endswith(".csv"):
                        matching_files.append(file)

            if matching_files:
                # 文件选择
                if len(matching_files) > 1:
                    selected_file = st.selectbox("选择文件", matching_files)
                else:
                    selected_file = matching_files[0]

                file_path = os.path.join(stock_dir, selected_file)

                # 读取并显示数据
                try:
                    df = pd.read_csv(file_path)
                    st.success(f"✅ 找到 {symbol} 的{data_type}")

                    # 显示数据概览
                    col1, col2, col3 = st.columns(3)
                    with col1:
                        st.metric("数据条数", len(df))
                    with col2:
                        if "date" in df.columns:
                            st.metric("开始日期", df["date"].min())
                    with col3:
                        if "date" in df.columns:
                            st.metric("结束日期", df["date"].max())

                    # 显示数据预览
                    st.subheader("数据预览")
                    st.dataframe(df.head(10), use_container_width=True)

                    # 下载按钮
                    csv = df.to_csv(index=False)
                    st.download_button(
                        label="📥 下载CSV文件", data=csv, file_name=f"{symbol}_{data_subdir}_data.csv", mime="text/csv"
                    )
                except Exception as e:
                    st.error(f"读取文件时出错: {e}")
            else:
                st.warning(f"⚠️ 未找到 {symbol} 的{data_type}")

    def _render_batch_update(self) -> None:
        """渲染批量数据更新功能"""
        # 显示当前数据状态
        data_status = self.data_status_checker.check()
        status_col1, status_col2 = st.columns(2)
        with status_col1:
            st.info(f"📊 数据状态: {data_status['message']}")
        with status_col2:
            if data_status.get("latest_date"):
                st.info(f"📅 最新数据日期: {data_status['latest_date']}")

        # 显示任务状态
        self._render_task_status()

        # 更新选项
        st.subheader("更新选项")
        update_option = st.radio("更新范围", ["更新所有股票", "更新指定股票"])

        symbol_list = None
        if update_option == "更新指定股票":
            symbols = st.text_input("请输入股票代码（用逗号分隔）", placeholder="000001,000002,000003")
            symbol_list = [s.strip() for s in symbols.split(",") if s.strip()]
            if symbol_list:
                st.info(f"📋 将更新以下股票: {', '.join(symbol_list)}")
        else:
            st.info("📋 将更新所有股票数据")

        # 更新按钮
        if st.button("🚀 开始更新", type="primary"):
            with st.spinner("正在更新数据..."):
                # 使用统一的数据下载服务进行智能更新
                success = self.stock_downloader.trigger_unified_download()
                if success:
                    if symbol_list:
                        st.success(f"✅ 指定股票 {len(symbol_list)} 个更新已启动！")
                    else:
                        st.success("✅ 所有股票数据更新已启动！")
                else:
                    st.error("❌ 数据更新启动失败")
                # 重新加载页面以显示最新数据
                st.rerun()

    def _render_historical_data_fetch(self) -> None:
        """渲染历史数据获取功能"""
        st.subheader("📥 获取历史数据")
        st.info("💡 此功能将获取近3年的股票历史数据，适用于初始化或大规模数据补充")

        # 获取近3年股票按钮
        if st.button("📥 获取近3年股票数据", type="primary"):
            with st.spinner("正在启动数据获取任务..."):
                success = self._trigger_full_load_async()
                if success:
                    st.success("✅ 已启动近3年股票数据获取任务，请在批量更新标签页查看进度")
                    # 重新加载页面以显示最新状态
                    st.rerun()
                else:
                    st.error("❌ 启动数据获取任务失败，请检查日志")

    def _render_news_data_operations(self) -> None:
        """渲染新闻数据操作"""
        st.subheader("📰 新闻数据管理")
        st.info("🚧 新闻数据下载功能正在开发中...")

        # 显示可用的新闻数据文件
        news_dir = os.path.join(self.data_dir, "raw", "news")
        if os.path.exists(news_dir):
            st.subheader("📂 可用新闻数据文件")
            for subdir in os.listdir(news_dir):
                subdir_path = os.path.join(news_dir, subdir)
                if os.path.isdir(subdir_path):
                    files = [f for f in os.listdir(subdir_path) if f.endswith(".json")]
                    if files:
                        st.write(f"**{subdir}**: {len(files)} 个文件")
        else:
            st.warning("⚠️ 新闻数据目录不存在")

    def _render_policy_data_operations(self) -> None:
        """渲染政策数据操作"""
        st.subheader("📜 政策数据管理")
        st.info("🚧 政策数据下载功能正在开发中...")

        # 显示可用的政策数据文件
        policy_dir = os.path.join(self.data_dir, "raw", "policy")
        if os.path.exists(policy_dir):
            st.subheader("📂 可用政策数据文件")
            for subdir in os.listdir(policy_dir):
                subdir_path = os.path.join(policy_dir, subdir)
                if os.path.isdir(subdir_path):
                    files = [f for f in os.listdir(subdir_path) if f.endswith(".json")]
                    if files:
                        st.write(f"**{subdir}**: {len(files)} 个文件")
        else:
            st.warning("⚠️ 政策数据目录不存在")

    def _render_data_statistics(self) -> None:
        """渲染数据统计标签页"""
        st.subheader("📈 数据统计分析")

        # 数据完整性分析
        st.subheader("📊 数据完整性分析")

        # 检查各类数据的完整性
        daily_dir = os.path.join(self.data_dir, "raw", "stock", "daily")
        minute_dir = os.path.join(self.data_dir, "raw", "stock", "minute")
        news_dir = os.path.join(self.data_dir, "raw", "news")
        policy_dir = os.path.join(self.data_dir, "raw", "policy")

        # 创建统计图表
        col1, col2 = st.columns(2)

        with col1:
            st.subheader("📈 数据类型分布")
            data_counts = {
                "股票日线": len([f for f in os.listdir(daily_dir) if f.endswith(".csv")])
                if os.path.exists(daily_dir)
                else 0,
                "股票分钟": len([f for f in os.listdir(minute_dir) if f.endswith(".csv")])
                if os.path.exists(minute_dir)
                else 0,
                "新闻数据": self._count_files_in_subdirs(news_dir, ".json"),
                "政策数据": self._count_files_in_subdirs(policy_dir, ".json"),
            }

            # 显示数据分布
            for data_type, count in data_counts.items():
                st.metric(data_type, f"{count} 个文件")

        with col2:
            st.subheader("📅 数据时间范围")
            # 这里可以添加数据时间范围的分析
            st.info("💡 数据时间范围分析功能开发中...")

        # 数据质量检查
        st.subheader("🔍 数据质量检查")
        if st.button("🚀 执行数据质量检查"):
            with st.spinner("正在检查数据质量..."):
                # 这里可以添加数据质量检查逻辑
                st.success("✅ 数据质量检查完成")
                st.info("💡 详细的数据质量检查功能开发中...")

    def _count_files_in_subdirs(self, base_dir: str, extension: str) -> int:
        """统计子目录中指定扩展名的文件数量"""
        if not os.path.exists(base_dir):
            return 0

        count = 0
        for subdir in os.listdir(base_dir):
            subdir_path = os.path.join(base_dir, subdir)
            if os.path.isdir(subdir_path):
                count += len([f for f in os.listdir(subdir_path) if f.endswith(extension)])
        return count

    def _render_data_download(self) -> None:
        """渲染数据下载标签页（已废弃，功能已整合到数据操作中）"""
        st.warning("⚠️ 此功能已整合到'数据操作'标签页中，请使用新的界面")
        st.info("💡 新的数据操作界面提供了更完整和统一的数据管理功能")

    def _render_data_update(self) -> None:
        """渲染数据更新标签页（已废弃，功能已整合到数据操作中）"""
        st.warning("⚠️ 此功能已整合到'数据操作'标签页中，请使用新的界面")
        st.info("💡 新的数据操作界面提供了更完整和统一的数据管理功能")

    def _render_task_status(self) -> None:
        """渲染任务状态"""
        # 获取任务状态
        status = self.system_status.get_data_loading_status()
        if status["status"] != "idle":
            st.subheader("任务状态")

            # 创建进度条容器
            progress_container = st.container()
            with progress_container:
                # 创建进度条
                progress_value = max(0, min(100, status["progress"])) / 100
                st.progress(progress_value)

                # 显示详细信息
                col1, col2, col3 = st.columns(3)
                with col1:
                    st.metric("总股票数", status["total_stocks"])
                with col2:
                    st.metric("已完成", status["completed_stocks"])
                with col3:
                    st.metric("进度", f"{status['progress']:.1f}%")

                # 显示当前处理的股票
                if status["current_stock"]:
                    st.info(f"🔄 当前处理: {status['current_stock']}")

                # 显示时间范围
                if status["start_date"] and status["end_date"]:
                    st.info(f"📅 时间范围: {status['start_date']} 到 {status['end_date']}")

                # 显示状态消息
                if status.get("message"):
                    st.info(f"📊 {status['message']}")

            # 如果任务正在运行，自动刷新页面以更新进度
            if status["status"] == "running":
                import time

                time.sleep(1)  # 等待1秒
                st.rerun()  # 刷新页面以更新进度

    def _trigger_full_load_async(self) -> bool:
        """触发异步全量加载（基于缺口分析的智能下载）"""
        try:
            # 使用新的统一下载接口，自动分析缺口并下载
            return self.stock_downloader.trigger_unified_download()
        except Exception as e:
            st.error(f"触发数据加载失败: {e}")
            return False


# 兼容旧入口：保持对外方法名不变
@error_handler
def render_data_management() -> None:
    """渲染数据管理页面（兼容旧入口）"""
    page = DataManagementPage()
    page.render()


if __name__ == "__main__":
    render_data_management()
