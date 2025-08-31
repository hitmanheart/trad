import json
import logging

from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List

import pandas as pd
import streamlit as st

from streamlit_autorefresh import st_autorefresh

from ui.base_page import BasePage

logger = logging.getLogger(__name__)


class DataStatusChecker:
    """数据状态检查器"""

    def __init__(self):
        self.data_path = Path("/app/trad_data/unified/raw/stock/daily")
        self.metadata_path = self.data_path / "metadata.json"

    def check_data_status(self) -> Dict:
        """检查股票数据状态"""
        status = {
            "has_data": False,
            "total_stocks": 0,
            "oldest_date": None,
            "latest_date": None,
            "total_days": 0,
            "message": "",
            "data_coverage": 0.0,
            "downloading_progress": 0.0,
        }

        # 检查metadata.json获取下载进度
        downloading_progress = self._get_downloading_progress()
        status["downloading_progress"] = downloading_progress

        # 检查CSV文件
        if not self.data_path.exists():
            status["message"] = "数据目录不存在"
            if downloading_progress > 0:
                status["message"] = f"正在下载数据中... {downloading_progress:.1f}%"
                status["data_coverage"] = downloading_progress
            return status

        # 扫描CSV文件
        csv_files = list(self.data_path.glob("*.csv"))
        if not csv_files:
            status["message"] = "未找到股票数据文件，需要全量加载"
            if downloading_progress > 0:
                status["message"] = f"正在下载数据中... {downloading_progress:.1f}%"
                status["data_coverage"] = downloading_progress
            return status

        # 分析CSV文件
        stock_count = 0
        all_dates = []

        for csv_file in csv_files:
            if csv_file.name == "metadata.json":
                continue

            try:
                # 从文件名提取股票代码
                symbol = csv_file.stem

                # 读取CSV文件
                df = pd.read_csv(csv_file)
                if "trade_date" not in df.columns:
                    continue

                # 解析日期
                df["trade_date"] = pd.to_datetime(df["trade_date"])
                dates = df["trade_date"].dt.date.unique()

                if len(dates) > 0:
                    stock_count += 1
                    all_dates.extend(dates)

            except Exception as e:
                logger.warning(f"处理文件 {csv_file} 时出错: {e}")
                continue

        if not all_dates:
            status["message"] = "未找到有效的日期数据"
            return status

        # 计算统计数据
        all_dates = sorted(set(all_dates))
        status["has_data"] = True
        status["total_stocks"] = stock_count
        status["oldest_date"] = all_dates[0].strftime("%Y-%m-%d")
        status["latest_date"] = all_dates[-1].strftime("%Y-%m-%d")
        status["total_days"] = len(all_dates)

        # 计算数据覆盖率
        try:
            from config.config_manager import ConfigManager
            from trad_data.stock_pool_manager import StockPoolManager

            cm = ConfigManager()
            spm = StockPoolManager(cm)
            all_stocks = spm.get_all_stocks()

            if not all_stocks.empty:
                total_expected = len(all_stocks)
                status["data_coverage"] = (stock_count / total_expected) * 100
            else:
                status["data_coverage"] = 0.0

        except Exception:
            status["data_coverage"] = 0.0

        # 检查数据完整性
        min_required_days = 365 * 3  # 至少3年数据
        if status["total_days"] < min_required_days:
            status["message"] = f"数据不完整，仅有{status['total_days']}天数据，建议全量加载"
        else:
            # 检查数据时效性
            latest_date = datetime.strptime(status["latest_date"], "%Y-%m-%d").date()
            yesterday = datetime.now().date() - timedelta(days=1)

            if latest_date < yesterday:
                days_gap = (yesterday - latest_date).days
                status["message"] = f"数据滞后{days_gap}天，建议增量更新"
            else:
                status["message"] = "数据完整且最新"

        return status

    def _get_downloading_progress(self) -> float:
        """获取实时下载进度"""
        try:
            # 优先从SystemStatus获取实时进度
            from core.system_status import SystemStatus

            system_status = SystemStatus()

            if system_status.data_loading_status.get("is_loading", False):
                progress_data = system_status.data_loading_status
                total_stocks = progress_data.get("total_stocks", 5427)
                completed_stocks = progress_data.get("completed_stocks", 0)

                if total_stocks > 0:
                    return (completed_stocks / total_stocks) * 100

            # 如果没有实时进度，从metadata.json获取
            if not self.metadata_path.exists():
                return 0.0

            with open(self.metadata_path, encoding="utf-8") as f:
                metadata = json.load(f)

            # 获取下载进度
            total_stocks = metadata.get("total_stocks", 5427)  # 默认A股总数
            downloaded_stocks = metadata.get("downloaded_stocks", 0)

            if total_stocks > 0:
                return (downloaded_stocks / total_stocks) * 100

            return 0.0

        except Exception:
            return 0.0

    def get_recommended_action_text(self, status: Dict) -> tuple[str, str]:
        """获取推荐操作的按钮文本和提示"""
        if status.get("downloading_progress", 0) > 0 and status.get("downloading_progress", 0) < 100:
            return "正在下载中...", f"当前进度: {status['downloading_progress']:.1f}%"

        if not status["has_data"]:
            return "获取近3年数据", "开始下载所有A股股票近3年的历史数据"

        # 检查是否需要增量更新
        if "数据滞后" in status["message"]:
            return "增量更新", "只下载缺失的最新数据"

        if "数据不完整" in status["message"]:
            return "全量重新加载", "重新下载所有股票的历史数据"

        return "刷新状态", "检查数据状态并更新显示"


class DataManagementPage(BasePage):
    """数据管理子页面，展示各类数据存储情况和提供手动更新功能"""

    def __init__(self, system_status, task_manager, config):
        super().__init__(page_id="data_management", title="数据管理中心", icon="📊")
        self.system_status = system_status
        self.task_manager = task_manager
        self.config = config
        self.base_data_path = Path("/app/trad_data/unified")

    def _get_description(self) -> str:
        """获取页面描述"""
        return "管理股票、新闻、政策等各类数据源，监控数据质量和更新进度"

    def _render_content(self) -> None:
        """渲染页面主要内容"""
        # 添加返回按钮
        if st.button("← 返回主页面"):
            st.session_state.current_page = "overview"
            st.rerun()

        st.title("📊 数据管理中心")
        st.markdown("---")

        # 创建标签页
        tab1, tab2, tab3, tab4 = st.tabs(["📈 股票数据管理", "📰 新闻数据管理", "📋 政策数据管理", "⚙️ 更新配置"])

        with tab1:
            self.render_stock_data_management()

        with tab2:
            self.render_news_data_management()

        with tab3:
            self.render_policy_data_management()

        with tab4:
            self.render_update_configuration()

    def render_stock_data_management(self):
        """渲染股票数据管理界面"""
        st.header("📊 股票数据管理")

        # 添加自动刷新机制 - 每3秒自动更新进度
        st_autorefresh(interval=3000, key="data_progress_refresh")

        # 创建两列布局
        col1, col2 = st.columns([2, 1])

        with col1:
            # 检查数据状态 - 每次都会获取最新状态
            checker = DataStatusChecker()
            status = checker.check_data_status()

            # 显示数据状态卡片
            st.subheader("📈 数据状态概览")

            # 使用实时数据覆盖率
            coverage = status.get("data_coverage", 0.0)

            # 创建状态卡片
            col_stats1, col_stats2, col_stats3, col_stats4 = st.columns(4)

            with col_stats1:
                st.metric(
                    label="数据覆盖率", value=f"{coverage}%", delta=None, help="已下载股票数量占总股票数量的百分比"
                )

            with col_stats2:
                total_stocks = status.get("total_stocks", 0)
                st.metric(label="股票数量", value=f"{total_stocks}只", delta=None, help="已下载数据的股票总数")

            with col_stats3:
                oldest_date = status.get("oldest_date", "无")
                st.metric(label="最早数据日期", value=oldest_date, delta=None, help="数据中最早的交易日")

            with col_stats4:
                latest_date = status.get("latest_date", "无")
                st.metric(label="最新数据日期", value=latest_date, delta=None, help="数据中最近的交易日")

            # 显示详细状态信息
            st.subheader("📋 数据状态详情")

            # 获取推荐操作文本
            button_text, tooltip_text = checker.get_recommended_action_text(status)

            # 显示状态信息
            status_col1, status_col2 = st.columns([3, 1])

            with status_col1:
                st.info(f"**状态**: {status['message']}")

                # 显示下载进度条（如果正在下载）
                if status.get("downloading_progress", 0) > 0 and status.get("downloading_progress", 0) < 100:
                    progress = status["downloading_progress"] / 100
                    st.progress(progress)

                    # 显示详细进度信息
                    if "total_stocks" in status:
                        completed = int(status["total_stocks"] * progress)
                        st.text(f"已完成: {completed}/{status['total_stocks']} 只股票")

            with status_col2:
                # 获取近3年数据按钮
                if status.get("downloading_progress", 0) > 0 and status.get("downloading_progress", 0) < 100:
                    # 如果正在下载，禁用按钮
                    st.button(button_text, key="get_stock_data_btn", disabled=True, help=tooltip_text)
                else:
                    # 正常状态，可以获取数据
                    if st.button(button_text, key="get_stock_data_btn", help=tooltip_text):
                        self.handle_get_stock_data()

        with col2:
            # 显示更新进度
            self.render_update_progress()

            # 显示批量操作
            st.subheader("⚡ 批量操作")

            # 刷新状态按钮
            if st.button("🔄 刷新状态", key="refresh_status_btn"):
                st.rerun()

            # 清理缓存按钮
            if st.button("🧹 清理缓存", key="clear_cache_btn"):
                self.handle_clear_cache()

    def render_update_progress(self):
        """渲染更新进度 - 实时更新版本"""
        st.subheader("⏳ 实时更新进度")

        try:
            # 获取实时数据加载状态
            status = self.system_status.get_data_loading_status()

            # 创建实时状态容器
            status_container = st.container()

            with status_container:
                if status.get("status") == "running":
                    # 实时获取最新进度数据
                    total_stocks = status.get("total_stocks", 5427)
                    completed_stocks = status.get("completed_stocks", 0)
                    current_stock = status.get("current_stock", "")

                    # 计算实时进度
                    if total_stocks > 0:
                        progress_percent = (completed_stocks / total_stocks) * 100
                    else:
                        progress_percent = 0

                    # 创建实时更新的卡片布局
                    col1, col2, col3 = st.columns(3)

                    with col1:
                        st.metric(
                            label="📊 实时进度",
                            value=f"{progress_percent:.1f}%",
                            delta=f"+{progress_percent - st.session_state.get('last_progress', 0):.1f}%"
                            if "last_progress" in st.session_state
                            else None,
                        )

                    with col2:
                        st.metric(
                            label="✅ 已完成股票",
                            value=f"{completed_stocks}/{total_stocks}",
                            delta=f"+{completed_stocks - st.session_state.get('last_completed', 0)}"
                            if "last_completed" in st.session_state
                            else None,
                        )

                    with col3:
                        remaining = total_stocks - completed_stocks
                        st.metric(label="⏳ 剩余股票", value=remaining)

                    # 实时进度条
                    st.progress(progress_percent / 100)

                    # 当前处理信息
                    if current_stock:
                        st.info(f"🔄 正在处理: **{current_stock}**")

                    # 速度和时间信息
                    speed = status.get("download_speed", 0)
                    if speed > 0:
                        st.caption(f"⚡ 当前速度: **{speed:.1f} 股票/分钟**")

                    estimated = status.get("estimated_time_remaining", 0)
                    if estimated > 0:
                        minutes = estimated // 60
                        seconds = estimated % 60
                        st.caption(f"⏰ 预估剩余: **{minutes}分{seconds}秒**")

                    # 更新时间戳
                    st.caption(f"🕐 最后更新: **{datetime.now().strftime('%H:%M:%S')}**")

                    # 保存当前状态用于下次比较
                    st.session_state.last_progress = progress_percent
                    st.session_state.last_completed = completed_stocks

                elif status.get("status") == "completed":
                    st.success("🎉 数据下载完成！")
                    if st.session_state.get("download_active", False):
                        st.balloons()
                        st.session_state.download_active = False

                    # 显示最终统计
                    checker = DataStatusChecker()
                    final_status = checker.check_data_status()
                    st.metric("最终股票数", f"{final_status['total_stocks']}只")
                    st.metric("数据范围", f"{final_status['oldest_date']} 至 {final_status['latest_date']}")

                elif status.get("status") == "failed":
                    st.error(f"❌ 下载失败: {status.get('last_error', '未知错误')}")

                else:
                    # 空闲状态
                    checker = DataStatusChecker()
                    current_status = checker.check_data_status()

                    if current_status["has_data"]:
                        st.success("✅ 数据已是最新")
                        st.metric("股票总数", f"{current_status['total_stocks']}只")
                        st.metric("数据日期", f"{current_status['latest_date']}")
                    else:
                        st.info("📊 等待开始数据加载...")

                    # 重置状态
                    if "last_progress" in st.session_state:
                        del st.session_state.last_progress
                    if "last_completed" in st.session_state:
                        del st.session_state.last_completed

        except Exception as e:
            st.error(f"获取实时进度失败: {e!s}")
            # 降级到静态显示
            self.render_static_progress()

    def render_static_progress(self):
        """降级到静态进度显示"""
        try:
            checker = DataStatusChecker()
            status = checker.check_data_status()

            if status["has_data"]:
                st.success("✅ 数据已是最新")
                st.text(f"股票数量: {status['total_stocks']}只")
                st.text(f"数据日期: {status['oldest_date']} 至 {status['latest_date']}")
            else:
                st.info("📊 等待数据加载...")

        except Exception as e:
            st.error(f"获取数据状态失败: {e!s}")

    def render_detailed_progress(self):
        """渲染详细进度显示和预估"""
        status = self.system_status.data_loading_status

        if status["status"] == "running":
            # 获取当前任务信息
            total_stocks = status.get("total_stocks", 0)
            completed_stocks = status.get("completed_stocks", 0)
            current_stock = status.get("current_stock", "")
            status.get("start_time")
            download_speed = status.get("download_speed", 0)
            estimated_remaining = status.get("estimated_time_remaining", 0)

            # 计算进度和预估
            if total_stocks > 0:
                stock_progress = (completed_stocks / total_stocks) * 100
                total_stocks - completed_stocks

                # 格式化时间
                if estimated_remaining > 0:
                    if estimated_remaining < 60:
                        time_str = f"{estimated_remaining}秒"
                    elif estimated_remaining < 3600:
                        time_str = f"{estimated_remaining // 60}分{estimated_remaining % 60}秒"
                    else:
                        hours = estimated_remaining // 3600
                        minutes = (estimated_remaining % 3600) // 60
                        time_str = f"{hours}小时{minutes}分"
                else:
                    time_str = "计算中..."

                # 显示详细进度
                st.info("📊 数据获取进度详情")

                # 进度条
                st.progress(stock_progress / 100)

                # 详细信息卡片
                col1, col2, col3 = st.columns(3)
                with col1:
                    st.metric("总股票数", total_stocks)
                with col2:
                    st.metric("已完成", completed_stocks)
                with col3:
                    st.metric("剩余时间", time_str)

                # 当前处理的股票
                if current_stock:
                    st.write(f"🔄 正在处理: {current_stock}")

                # 速度信息
                if download_speed > 0:
                    st.caption(f"当前速度: 约{download_speed:.1f} 股票/分钟")

        elif status["status"] == "completed":
            st.success("✅ 数据获取完成！")
            if st.session_state.get("show_progress"):
                st.session_state["show_progress"] = False
                st.rerun()

        elif status["status"] == "failed":
            st.error(f"❌ 数据获取失败: {status.get('last_error', '未知错误')}")
            if st.session_state.get("show_progress"):
                st.session_state["show_progress"] = False

    def trigger_stock_incremental_update(self):
        """触发股票增量更新（已弃用，使用trigger_incremental_update代替）"""
        self.trigger_incremental_update()

    def trigger_full_load(self):
        """触发全量数据加载"""
        try:
            today = datetime.now().date()
            start_date = today - timedelta(days=365 * 3)  # 获取近3年数据

            # 获取所有A股股票
            from config.config_manager import ConfigManager
            from trad_data.loader.data_loader import DataLoader
            from trad_data.stock_pool_manager import StockPoolManager

            cm = ConfigManager()
            spm = StockPoolManager(cm)
            # 创建DataLoader并设置给StockPoolManager
            data_loader = DataLoader(cm)
            spm.set_data_loader(data_loader)
            all_stocks = spm.get_all_stocks()

            if not all_stocks.empty:
                symbols = all_stocks["ts_code"].tolist()
                self.task_manager.add_task(
                    "batch_data_loading",
                    symbols=symbols,
                    start_date=start_date.strftime("%Y-%m-%d"),
                    end_date=today.strftime("%Y-%m-%d"),
                )
                st.success(f"已启动全量数据加载任务: {len(symbols)}只A股股票，从{start_date}到{today}")
            else:
                # 降级到上证指数
                self.task_manager.add_task(
                    "data_loading",
                    symbol="000001.SH",
                    start_date=start_date.strftime("%Y-%m-%d"),
                    end_date=today.strftime("%Y-%m-%d"),
                )
                st.success(f"已启动数据加载任务: 上证指数，从{start_date}到{today}")

        except Exception as e:
            st.error(f"启动全量数据加载失败: {e}")

    def trigger_incremental_update(self):
        """触发增量更新"""
        try:
            today = datetime.now().date()

            # 检查最新数据日期
            from ui.utils.data_status_checker import DataStatusChecker

            status_checker = DataStatusChecker()
            data_status = status_checker.check_data_status()

            if data_status["latest_date"]:
                start_date = datetime.strptime(data_status["latest_date"], "%Y-%m-%d").date() + timedelta(days=1)
            else:
                start_date = today - timedelta(days=30)  # 如果没有数据，从30天前开始

            if start_date > today:
                st.info("数据已是最新，无需更新")
                return

            # 获取所有A股股票
            from config.config_manager import ConfigManager
            from trad_data.loader.data_loader import DataLoader
            from trad_data.stock_pool_manager import StockPoolManager

            cm = ConfigManager()
            spm = StockPoolManager(cm)
            # 创建DataLoader并设置给StockPoolManager
            data_loader = DataLoader(cm)
            spm.set_data_loader(data_loader)
            all_stocks = spm.get_all_stocks()

            if not all_stocks.empty:
                symbols = all_stocks["ts_code"].tolist()
                self.task_manager.add_task(
                    "batch_data_loading",
                    symbols=symbols,
                    start_date=start_date.strftime("%Y-%m-%d"),
                    end_date=today.strftime("%Y-%m-%d"),
                )
                st.success(f"已启动增量更新任务: {len(symbols)}只股票，从{start_date}到{today}")
            else:
                st.warning("无法获取股票列表")

        except Exception as e:
            st.error(f"启动增量更新失败: {e}")

    def trigger_news_incremental_update(self):
        """触发新闻增量更新"""
        try:
            self.task_manager.add_task("news_loading", incremental=True)
            st.success("已启动新闻增量更新任务")
        except Exception as e:
            st.error(f"启动新闻更新失败: {e}")

    def trigger_policy_incremental_update(self):
        """触发政策增量更新"""
        try:
            self.task_manager.add_task("policy_loading", incremental=True)
            st.success("已启动政策增量更新任务")
        except Exception as e:
            st.error(f"启动政策更新失败: {e}")

    def trigger_batch_update(self, symbols: List[str]):
        """触发批量股票更新"""
        try:
            today = datetime.now().date()
            start_date = today - timedelta(days=365)  # 更新最近1年

            for symbol in symbols:
                self.task_manager.add_task(
                    "data_loading",
                    symbol=symbol,
                    start_date=start_date.strftime("%Y-%m-%d"),
                    end_date=today.strftime("%Y-%m-%d"),
                    incremental=True,
                )
            st.success(f"已启动{len(symbols)}只股票的批量更新")
        except Exception as e:
            st.error(f"启动批量更新失败: {e}")

    def trigger_date_range_update(self, start_date, end_date):
        """触发日期范围更新"""
        try:
            # 使用上证指数作为示例，实际应该获取股票池
            symbols = ["000001.SH", "399001.SZ", "399006.SZ"]  # 示例股票

            for symbol in symbols:
                self.task_manager.add_task(
                    "data_loading",
                    symbol=symbol,
                    start_date=start_date.strftime("%Y-%m-%d"),
                    end_date=end_date.strftime("%Y-%m-%d"),
                    incremental=False,
                )
            st.success(f"已启动{len(symbols)}只股票的日期范围更新")
        except Exception as e:
            st.error(f"启动日期范围更新失败: {e}")

    def trigger_news_hourly_update(self, hours_back: int):
        """触发新闻小时范围更新"""
        try:
            st.info(f"新闻数据{hours_back}小时范围更新功能开发中...")
        except Exception as e:
            st.error(f"启动新闻小时更新失败: {e}")

    def handle_get_stock_data(self):
        """处理获取股票数据按钮点击"""
        try:
            today = datetime.now().date()
            start_date = today - timedelta(days=365 * 3)  # 获取近3年数据

            # 获取所有A股股票
            from config.config_manager import ConfigManager
            from trad_data.loader.data_loader import DataLoader
            from trad_data.stock_pool_manager import StockPoolManager

            cm = ConfigManager()
            spm = StockPoolManager(cm)
            # 创建DataLoader并设置给StockPoolManager
            data_loader = DataLoader(cm)
            spm.set_data_loader(data_loader)
            all_stocks = spm.get_all_stocks()

            if not all_stocks.empty:
                symbols = all_stocks["ts_code"].tolist()
                self.task_manager.add_task(
                    "batch_data_loading",
                    symbols=symbols,
                    start_date=start_date.strftime("%Y-%m-%d"),
                    end_date=today.strftime("%Y-%m-%d"),
                )
                st.success(f"已启动全量数据加载任务: {len(symbols)}只A股股票，从{start_date}到{today}")
                st.rerun()  # 刷新页面显示进度
            else:
                # 降级到上证指数
                self.task_manager.add_task(
                    "data_loading",
                    symbol="000001.SH",
                    start_date=start_date.strftime("%Y-%m-%d"),
                    end_date=today.strftime("%Y-%m-%d"),
                )
                st.success(f"已启动数据加载任务: 上证指数，从{start_date}到{today}")
                st.rerun()

        except Exception as e:
            st.error(f"启动数据加载失败: {e}")

    def render_news_data_management(self):
        """渲染新闻数据管理界面"""
        st.header("📰 新闻数据管理")

        col1, col2 = st.columns([2, 1])

        with col1:
            st.subheader("📊 新闻数据状态")

            # 模拟新闻数据状态
            news_status = {
                "total_articles": 12543,
                "latest_update": "2024-12-01 14:30:00",
                "sources": ["新浪财经", "东方财富", "网易财经", "腾讯财经"],
                "coverage": "2024-01-01 至 2024-12-01",
            }

            col_stats1, col_stats2 = st.columns(2)
            with col_stats1:
                st.metric("新闻总数", f"{news_status['total_articles']:,}")
            with col_stats2:
                st.metric("数据来源", f"{len(news_status['sources'])}个")

            st.info(f"**数据覆盖**: {news_status['coverage']}")
            st.text(f"**最后更新**: {news_status['latest_update']}")

            # 数据源列表
            st.subheader("📡 数据源")
            for source in news_status["sources"]:
                st.write(f"✅ {source}")

        with col2:
            st.subheader("⚡ 操作")

            # 新闻数据操作按钮
            if st.button("🔄 增量更新新闻", use_container_width=True):
                self.trigger_news_incremental_update()

            if st.button("📥 全量更新新闻", use_container_width=True):
                st.info("全量更新功能开发中...")

            hours_back = st.number_input("小时范围更新", min_value=1, max_value=168, value=24)
            if st.button("⏰ 指定小时范围更新", use_container_width=True):
                self.trigger_news_hourly_update(hours_back)

    def render_policy_data_management(self):
        """渲染政策数据管理界面"""
        st.header("📋 政策数据管理")

        col1, col2 = st.columns([2, 1])

        with col1:
            st.subheader("📊 政策数据状态")

            # 模拟政策数据状态
            policy_status = {
                "total_policies": 892,
                "latest_update": "2024-12-01 13:15:00",
                "categories": ["货币政策", "财政政策", "产业政策", "监管政策"],
                "sources": ["央行", "财政部", "证监会", "发改委"],
            }

            col_stats1, col_stats2 = st.columns(2)
            with col_stats1:
                st.metric("政策总数", f"{policy_status['total_policies']:,}")
            with col_stats2:
                st.metric("政策分类", f"{len(policy_status['categories'])}类")

            st.info("**政策分类**:")
            for category in policy_status["categories"]:
                st.write(f"📊 {category}")

            st.text(f"**最后更新**: {policy_status['latest_update']}")

        with col2:
            st.subheader("⚡ 操作")

            # 政策数据操作按钮
            if st.button("🔄 增量更新政策", use_container_width=True):
                self.trigger_policy_incremental_update()

            if st.button("📥 全量更新政策", use_container_width=True):
                st.info("全量更新功能开发中...")

            # 政策类型筛选
            selected_category = st.selectbox("选择政策类型", ["全部", "货币政策", "财政政策", "产业政策", "监管政策"])

            if st.button("🔍 按类型更新", use_container_width=True):
                st.info(f"{selected_category}政策更新功能开发中...")

    def render_update_configuration(self):
        """渲染更新配置界面"""
        st.header("⚙️ 更新配置")

        # 更新频率设置
        st.subheader("📅 更新频率")

        update_frequency = st.selectbox("选择更新频率", ["每小时", "每4小时", "每天", "每周", "手动"], index=2)

        # 自动更新开关
        auto_update = st.checkbox("启用自动更新", value=True)

        # 股票数据更新配置
        st.subheader("📈 股票数据配置")
        auto_stock_update = st.checkbox("自动更新股票数据", value=True)
        stock_update_time = st.time_input("股票更新时间", value=datetime.strptime("18:00", "%H:%M").time())

        # 新闻数据更新配置
        st.subheader("📰 新闻数据配置")
        auto_news_update = st.checkbox("自动更新新闻数据", value=True)
        news_update_interval = st.selectbox("新闻更新间隔", ["每1小时", "每2小时", "每4小时", "每8小时"], index=1)

        # 政策数据更新配置
        st.subheader("📋 政策数据配置")
        auto_policy_update = st.checkbox("自动更新政策数据", value=True)
        policy_update_time = st.time_input("政策更新时间", value=datetime.strptime("09:00", "%H:%M").time())

        if st.button("保存配置"):
            config_data = {
                "update_frequency": update_frequency,
                "auto_update": auto_update,
                "auto_stock_update": auto_stock_update,
                "stock_update_time": stock_update_time.strftime("%H:%M"),
                "auto_news_update": auto_news_update,
                "news_update_interval": news_update_interval,
                "auto_policy_update": auto_policy_update,
                "policy_update_time": policy_update_time.strftime("%H:%M"),
                "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }

            # 保存到配置文件
            try:
                config_path = Path("/app/config/update_config.json")
                with open(config_path, "w", encoding="utf-8") as f:
                    json.dump(config_data, f, ensure_ascii=False, indent=2)
                st.success("配置已保存！")
            except Exception as e:
                st.error(f"保存配置失败: {e}")

        # 显示当前配置
        st.subheader("📊 当前配置")
        try:
            config_path = Path("/app/config/update_config.json")
            if config_path.exists():
                with open(config_path, encoding="utf-8") as f:
                    current_config = json.load(f)
                st.json(current_config)
            else:
                st.info("暂无配置文件，将使用默认配置")
        except Exception as e:
            st.error(f"读取配置失败: {e}")

    def handle_clear_cache(self):
        """处理清理缓存按钮点击"""
        try:
            import os
            import shutil

            cache_dirs = [
                "/app/trad_data/unified/cache",
                "/app/__pycache__",
                "/app/ui/__pycache__",
                "/app/trad_data/__pycache__",
            ]

            cleared = 0
            for cache_dir in cache_dirs:
                if os.path.exists(cache_dir):
                    try:
                        if os.path.isdir(cache_dir):
                            shutil.rmtree(cache_dir)
                            os.makedirs(cache_dir, exist_ok=True)
                        else:
                            os.remove(cache_dir)
                        cleared += 1
                    except Exception as e:
                        st.warning(f"清理 {cache_dir} 失败: {e}")

            st.success(f"已清理 {cleared} 个缓存目录")
            st.rerun()

        except Exception as e:
            st.error(f"清理缓存失败: {e}")
