"""
MainUI类 - 兼容版本
使用新的统一路由系统，但保持向后兼容
"""

import json
import os

from datetime import datetime, timedelta

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st

from core.logging.log_config import get_logger

# 设置matplotlib中文字体
plt.rcParams["font.family"] = ["SimHei", "WenQuanYi Micro Hei", "Heiti TC"]
plt.rcParams["axes.unicode_minus"] = False  # 解决负号显示问题

# 配置日志
logger = get_logger("main_ui")


class MainUI:
    def __init__(self, system_status, task_manager, config):
        self.system_status = system_status
        self.task_manager = task_manager
        self.config = config
        self.project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        self.latest_trading_signals = None  # 存储最新交易信号

        # 初始化配置管理器和数据加载器
        from config.config_manager import ConfigManager
        from trad_data.loader.data_loader import DataLoader

        self.config_manager = ConfigManager.get_instance()
        self.data_loader = DataLoader()

        logger.info("MainUI初始化完成")

    def update_trading_signals(self):
        """更新交易信号"""
        # 这个方法会被dashboard.py中的update_trading_signals函数覆盖

    def periodic_update(self):
        """定期更新UI数据"""
        if hasattr(self, "update_trading_signals") and callable(self.update_trading_signals):
            try:
                # 获取最新交易信号
                signals = self.update_trading_signals()
                if signals:
                    self.latest_trading_signals = signals
                    logger.info(f"更新了 {len(signals)} 个交易信号")
                    # 更新系统状态
                    if hasattr(self, "system_status"):
                        self.system_status.trading_status["active_positions"] = len(signals)
                        self.system_status.trading_status["message"] = f"最新信号数量: {len(signals)}"
                else:
                    logger.info("未获取到新的交易信号")
                    # 更新系统状态
                    if hasattr(self, "system_status"):
                        self.system_status.trading_status["message"] = "未获取到新的交易信号"
            except Exception as e:
                error_msg = f"更新交易信号时发生错误: {e!s}"
                logger.error(error_msg)
                # 更新系统状态
                if hasattr(self, "system_status"):
                    self.system_status.trading_status["status"] = "error"
                    self.system_status.trading_status["message"] = error_msg
            finally:
                # 确保系统状态有最新更新时间
                if hasattr(self, "system_status") and hasattr(self.system_status, "last_updated"):
                    self.system_status.last_updated = datetime.now()

    def setup_page_config(self):
        """设置页面配置"""
        st.set_page_config(page_title="AI智能炒股系统", page_icon="📈", layout="wide")

    def render_header(self):
        """渲染页面标题"""
        st.title("AI智能炒股系统")

    def render_system_status_monitor(self):
        """渲染系统状态监控区域"""
        st.header("系统状态监控")

        # 创建状态卡片
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.subheader("数据加载状态")
            data_status = self.system_status.data_loading_status
            if data_status["status"] == "idle":
                st.info("🟡 空闲")
            elif data_status["status"] == "running":
                st.warning("🟠 加载中")
                st.progress(data_status["progress"])
            elif data_status["status"] == "completed":
                st.success("🟢 已完成")
            else:
                st.error("🔴 失败")
            st.write(f"进度: {data_status['progress']}%")
            st.write(f"消息: {data_status['message']}")

        with col2:
            st.subheader("回测状态")
            backtest_status = self.system_status.backtest_status
            if backtest_status["status"] == "idle":
                st.info("🟡 空闲")
            elif backtest_status["status"] == "running":
                st.warning("🟠 回测中")
                st.progress(backtest_status["progress"])
            elif backtest_status["status"] == "completed":
                st.success("🟢 已完成")
            else:
                st.error("🔴 失败")
            st.write(f"进度: {backtest_status['progress']}%")
            st.write(f"消息: {backtest_status['message']}")

        with col3:
            st.subheader("交易状态")
            trading_status = self.system_status.trading_status
            if trading_status["status"] == "idle":
                st.info("🟡 空闲")
            elif trading_status["status"] == "running":
                st.success("🟢 运行中")
            else:
                st.error("🔴 停止")
            st.write(f"持仓数量: {trading_status['active_positions']}")
            st.write(f"消息: {trading_status['message']}")

        with col4:
            st.subheader("模型训练状态")
            model_status = self.system_status.model_training_status
            if model_status["status"] == "idle":
                st.info("🟡 空闲")
            elif model_status["status"] == "running":
                st.warning("🟠 训练中")
                st.progress(model_status["progress"])
            elif model_status["status"] == "completed":
                st.success("🟢 已完成")
            else:
                st.error("🔴 失败")
            st.write(f"进度: {model_status['progress']}%")
            st.write(f"消息: {model_status['message']}")

        # 最后更新时间
        st.write(f"最后更新时间: {self.system_status.last_updated.strftime('%Y-%m-%d %H:%M:%S')}")

    def render_data_management(self):
        """渲染数据管理区域"""
        with st.expander("📊 数据管理", expanded=True):
            try:
                # 导入并使用完整的数据管理页面
                from ui.data_management_page import DataManagementPage

                data_page = DataManagementPage(self.system_status, self.task_manager, self.config)
                data_page.render()
            except ImportError as e:
                st.error(f"数据管理功能暂不可用: {e}")
                st.info("请检查ui/data_management_page.py文件是否存在")
            except Exception as e:
                st.error(f"渲染数据管理页面失败: {e}")
                st.exception(e)
            col1, col2, col3, col4 = st.columns(4)

            with col1:
                st.subheader("股票数据加载")
                symbol = st.text_input("股票代码", "600000.SH")

                # 日期选择器
                today = datetime.now().date()
                default_start_date = today - timedelta(days=365 * 3)  # 默认3年数据

                start_date = st.date_input("开始日期", default_start_date)
                end_date = st.date_input("结束日期", today)

                if st.button("加载数据"):
                    # 添加数据加载任务到队列
                    self.task_manager.add_task(
                        "data_loading",
                        symbol=symbol,
                        start_date=start_date.strftime("%Y-%m-%d"),
                        end_date=end_date.strftime("%Y-%m-%d"),
                    )
                    st.success(f"已提交数据加载任务: {symbol} 从 {start_date} 到 {end_date}")

            with col2:
                st.subheader("缓存管理")
                if st.button("查看缓存数据"):
                    try:
                        from trad_data.data_manager import DataManager

                        data_manager = DataManager()
                        cache_keys = data_manager.list_cache_keys()

                        if cache_keys:
                            st.write("缓存数据列表:")
                            for key in cache_keys:
                                st.write(f"- {key}")
                        else:
                            st.info("暂无缓存数据")
                    except Exception as e:
                        st.error(f"查看缓存失败: {e}")

                if st.button("清除缓存数据"):
                    try:
                        from trad_data.data_manager import DataManager

                        data_manager = DataManager()
                        data_manager.clear_cache()
                        st.success("已清除所有缓存数据")
                    except Exception as e:
                        st.error(f"清除缓存失败: {e}")

            with col3:
                st.subheader("数据源设置")
                preferred_source = next(iter(self.config["data_sources"]["source_priority"]["stock_daily"]), "tushare")
                st.write(f"当前数据源: {preferred_source}")

                data_source = st.selectbox(
                    "选择数据源",
                    ["tushare", "akshare", "baostock"],
                    index=["tushare", "akshare", "baostock"].index(preferred_source),
                )

                if data_source == "tushare":
                    api_key = st.text_input(
                        "Tushare API Key", self.config["data_sources"]["tushare"].get("api_key", "")
                    )

            with col4:
                st.subheader("股票池统计")
                try:
                    from ui.stock_pool_stats_ui import show_stock_pool_stats

                    show_stock_pool_stats()
                except ImportError as e:
                    st.error(f"股票池统计功能暂不可用: {e}")
                except Exception as e:
                    st.error(f"获取股票池统计失败: {e}")

            # 保存数据源配置
            if st.button("保存数据源配置"):
                try:
                    # 更新stock_daily的首选数据源
                    if "stock_daily" in self.config["data_sources"]["source_priority"]:
                        self.config["data_sources"]["source_priority"]["stock_daily"].insert(0, data_source)
                        # 去重保持优先级顺序
                        seen = set()
                        self.config["data_sources"]["source_priority"]["stock_daily"] = [
                            x
                            for x in self.config["data_sources"]["source_priority"]["stock_daily"]
                            if not (x in seen or seen.add(x))
                        ]

                    if data_source == "tushare":
                        self.config["data_sources"]["tushare"]["api_key"] = api_key

                    # 保存配置到文件
                    with open(
                        os.path.join(self.project_root, "..", "config", "config.json"), "w", encoding="utf-8"
                    ) as f:
                        json.dump(self.config, f, ensure_ascii=False, indent=4)

                    st.success("数据源配置已保存")
                except Exception as e:
                    st.error(f"保存配置失败: {e}")

    def render_strategy_management(self):
        """渲染策略管理区域"""
        with st.expander("📋 策略管理", expanded=True):
            col1, col2 = st.columns(2)

            with col1:
                st.subheader("策略选择")
                st.write(f"当前激活策略: {self.system_status.active_strategy}")

                strategy = st.selectbox(
                    "选择策略",
                    self.config["strategies"]["available"],
                    index=self.config["strategies"]["available"].index(self.system_status.active_strategy),
                )

                if st.button("激活策略"):
                    self.system_status.active_strategy = strategy
                    st.success(f"已激活策略: {strategy}")

            with col2:
                st.subheader("策略参数配置")
                st.info("参数配置功能将在未来版本中提供")
                # 这里可以添加策略参数配置表单

    def render_backtest_management(self):
        """渲染回测管理区域"""
        with st.expander("📈 回测管理", expanded=True):
            col1, col2 = st.columns(2)

            with col1:
                st.subheader("回测配置")
                backtest_strategy = st.selectbox(
                    "选择回测策略",
                    self.config["strategies"]["available"],
                    index=self.config["strategies"]["available"].index(self.config["strategies"]["default"]),
                )

                backtest_symbol = st.text_input("回测股票代码", "600000.SH")

                # 回测日期选择
                backtest_today = datetime.now().date()
                backtest_default_start = backtest_today - timedelta(days=365 * 3)  # 默认3年数据

                backtest_start_date = st.date_input("回测开始日期", backtest_default_start)
                backtest_end_date = st.date_input("回测结束日期", backtest_today)

            with col2:
                st.subheader("回测参数")
                initial_capital = st.number_input("初始资金", value=1000000, min_value=100000)
                risk_level = st.slider("风险等级", 1, 5, 3)

                if st.button("开始回测"):
                    # 添加回测任务到队列
                    self.task_manager.add_task(
                        "backtest",
                        strategy_name=backtest_strategy,
                        symbol=backtest_symbol,
                        start_date=backtest_start_date.strftime("%Y-%m-%d"),
                        end_date=backtest_end_date.strftime("%Y-%m-%d"),
                        initial_capital=initial_capital,
                        risk_level=risk_level,
                    )
                    st.success(
                        f"已提交回测任务: {backtest_strategy} 策略，{backtest_symbol} 从 {backtest_start_date} 到 {backtest_end_date}"
                    )

    def render_strategy_execution(self):
        """渲染策略执行区域"""
        with st.expander("🚀 策略执行", expanded=True):
            if self.system_status.trading_status["status"] == "running":
                if st.button("停止交易"):
                    self.system_status.set_trading_status("idle", 0, "交易已停止")
                    st.warning("交易已停止")
            else:
                if st.button("开始交易"):
                    self.system_status.set_trading_status("running", 0, "交易已启动")
                    st.success("交易已启动")

            # TODO: 将交易参数连接到实际的交易逻辑
            # trading_capital = st.number_input("交易资金", value=1000000, min_value=100000)
            # position_limit = st.slider("单股持仓限制 (%)", 1, 20, 10)

            st.info("注意: 实盘交易功能需要额外配置和授权")

    def render_model_training(self):
        """渲染模型训练区域"""
        with st.expander("🧠 模型训练", expanded=True):
            # 加载训练状态
            from services.service_health import load_training_status

            training_status = load_training_status(self.config["model_save_path"])

            # 显示训练状态
            st.subheader("训练状态")

            # 一阶段训练状态
            stage_one = training_status["stage_one"]
            st.write("### 一阶段训练")
            if stage_one["completed"]:
                st.success("✅ 已完成")
            else:
                st.warning(f"⏳ 进行中 - 进度: {stage_one['progress']}%")
                if stage_one["current_trader"]:
                    st.write(f"当前训练: {stage_one['current_trader']} 交易员模型")

            # 二阶段训练状态
            stage_two = training_status["stage_two"]
            st.write("### 二阶段训练")
            if stage_two["completed"]:
                st.success("✅ 已完成")
            elif stage_one["completed"]:  # 只有一阶段完成后才能显示二阶段状态
                st.warning(f"⏳ 进行中 - 进度: {stage_two['progress']}%")
                if stage_two["current_trader"]:
                    st.write(f"当前训练: {stage_two['current_trader']} 交易员模型")
                    st.write(f"当前轮次: {stage_two['round']}")
            else:
                st.info("等待一阶段训练完成后开始")

            if training_status["last_update"]:
                st.write(f"最后更新时间: {training_status['last_update']}")

            # 训练控制按钮
            col_control1, col_control2 = st.columns(2)
            with col_control1:
                if st.button("开始训练"):
                    # 检查是否已完成所有训练
                    if stage_one["completed"] and stage_two["completed"]:
                        st.info("所有训练阶段已完成，如需重新训练，请删除训练状态文件后再试")
                    else:
                        # 添加完整训练任务到队列
                        self.task_manager.add_task(
                            "model_training",
                            start_date=datetime.now().replace(year=datetime.now().year - 3).strftime("%Y-%m-%d"),
                            end_date=datetime.now().strftime("%Y-%m-%d"),
                        )
                        st.success("已提交训练任务")

            with col_control2:
                if st.button("继续训练"):
                    # 检查是否有未完成的训练
                    if not stage_one["completed"] or not stage_two["completed"]:
                        # 添加继续训练任务到队列
                        self.task_manager.add_task("model_training", continue_training=True)
                        st.success("已提交继续训练任务")
                    else:
                        st.info("所有训练阶段已完成，无需继续训练")

            st.markdown("---")

            # 训练成果可视化入口
            st.subheader("📊 训练成果分析")
            if st.button("查看详细训练成果"):
                st.info("正在跳转到训练成果可视化页面...")
                st.markdown("[📊 打开训练成果仪表板 →](news_policy_training_dashboard)")
                st.markdown(
                    """
                <script>
                window.open('/news_policy_training_dashboard', '_blank');
                </script>
                """,
                    unsafe_allow_html=True,
                )

            st.markdown("---")

            # 高级训练配置
            st.subheader("高级训练配置")
            col1, col2 = st.columns(2)

            with col1:
                train_strategy = st.selectbox("选择训练策略", self.config["strategies"]["available"], index=0)

                train_symbol = st.text_input("训练股票代码", "600000.SH")

                # 训练日期选择
                train_today = datetime.now().date()
                train_default_start = train_today - timedelta(days=365 * 3)  # 默认3年数据

                train_start_date = st.date_input("训练开始日期", train_default_start)
                train_end_date = st.date_input("训练结束日期", train_today)

            with col2:
                st.subheader("训练参数")
                epochs = st.number_input("训练轮数", value=100, min_value=10)
                batch_size = st.number_input("批次大小", value=64, min_value=16)
                learning_rate = st.number_input("学习率", value=0.001, min_value=0.0001, format="%g")

                if st.button("自定义训练"):
                    # 添加自定义训练任务到队列
                    self.task_manager.add_task(
                        "model_training",
                        strategy_name=train_strategy,
                        symbol=train_symbol,
                        start_date=train_start_date.strftime("%Y-%m-%d"),
                        end_date=train_end_date.strftime("%Y-%m-%d"),
                        epochs=epochs,
                        batch_size=batch_size,
                        learning_rate=learning_rate,
                        override_training=True,
                    )
                    st.success(
                        f"已提交自定义训练任务: {train_strategy} 模型，{train_symbol} 从 {train_start_date} 到 {train_end_date}"
                    )

    def render_sidebar(self):
        """渲染侧边栏"""
        # 侧边栏 - 系统导航
        st.sidebar.header("系统导航")

        # 页面导航
        st.sidebar.subheader("功能页面")
        if st.sidebar.button("系统概览"):
            st.session_state.current_page = "overview"
            st.rerun()

        if st.sidebar.button("📊 数据管理"):
            st.session_state.current_page = "data_management"
            st.rerun()

        st.sidebar.markdown("[回测专题](backtest_analysis.py)")
        st.sidebar.markdown("[📊 训练成果分析](news_policy_training_dashboard)")

        # 添加系统状态信息
        st.sidebar.subheader("当前状态")
        st.sidebar.write(f"策略运行状态: {self.system_status.trading_status['status']}")
        st.sidebar.write(f"激活策略: {self.system_status.active_strategy}")
        st.sidebar.write(f"数据加载状态: {self.system_status.data_loading_status['status']}")
        st.sidebar.write(f"回测状态: {self.system_status.backtest_status['status']}")
        st.sidebar.write(f"模型训练状态: {self.system_status.model_training_status['status']}")

        # 系统控制
        st.sidebar.subheader("系统控制")
        if st.sidebar.button("🔄 重启服务"):
            st.sidebar.info("服务重启功能开发中...")

    def render_main_content(self):
        """渲染主内容区"""
        # 1. 系统概览
        st.header("系统概览")

        # 系统状态卡片
        col1, col2 = st.columns(2)

        with col1:
            st.subheader("核心状态")
            st.write(f"当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            st.write(f"激活策略: {self.system_status.active_strategy}")
            st.write(f"交易状态: {self.system_status.trading_status['status']}")
            st.write(f"持仓数量: {self.system_status.trading_status['active_positions']}")

        with col2:
            st.subheader("任务进度")
            st.write(
                f"数据加载进度: {self.system_status.data_loading_status['progress']}% - {self.system_status.data_loading_status['message']}"
            )
            st.write(
                f"回测进度: {self.system_status.backtest_status['progress']}% - {self.system_status.backtest_status['message']}"
            )
            st.write(
                f"模型训练进度: {self.system_status.model_training_status['progress']}% - {self.system_status.model_training_status['message']}"
            )

        # 2. 最近任务记录
        st.header("最近任务记录")
        # 在实际应用中，这里应该从日志或数据库加载最近任务记录
        st.info("任务记录功能将在未来版本中提供")

        # 3. 快捷操作
        st.header("快捷操作")
        cols = st.columns(4)

        with cols[0]:
            # 检查数据状态并显示智能按钮
            from ui.utils.data_status_checker import DataStatusChecker

            status_checker = DataStatusChecker()
            data_status = status_checker.check_data_status()
            button_text, tooltip_text = status_checker.get_recommended_action_text(data_status)

            if data_status["recommend_action"] == "none":
                st.button(button_text, disabled=True, help=tooltip_text)
            else:
                if st.button(button_text, help=tooltip_text):
                    try:
                        # 获取股票池管理器来获取所有A股股票
                        stock_pool_manager = StockPoolManager(self.config_manager)
                        stock_pool_manager.set_data_loader(self.data_loader)

                        # 获取所有A股股票列表
                        all_stocks = stock_pool_manager.get_all_stocks()

                        if all_stocks is not None and not all_stocks.empty:
                            symbols = all_stocks["ts_code"].tolist()

                            if data_status["recommend_action"] == "full_load":
                                # 全量加载 - 3年数据
                                today = datetime.now().date()
                                start_date = today - timedelta(days=365 * 3)
                                self.task_manager.add_task(
                                    "batch_data_loading",
                                    symbols=symbols,
                                    start_date=start_date.strftime("%Y-%m-%d"),
                                    end_date=today.strftime("%Y-%m-%d"),
                                )
                                st.success(f"已启动全量数据加载任务: {len(symbols)}只A股股票")
                            else:
                                # 增量更新
                                if data_status["latest_date"]:
                                    start_date = datetime.strptime(
                                        data_status["latest_date"], "%Y-%m-%d"
                                    ).date() + timedelta(days=1)
                                else:
                                    start_date = datetime.now().date() - timedelta(days=7)

                                today = datetime.now().date()
                                if start_date <= today:
                                    self.task_manager.add_task(
                                        "batch_data_loading",
                                        symbols=symbols,
                                        start_date=start_date.strftime("%Y-%m-%d"),
                                        end_date=today.strftime("%Y-%m-%d"),
                                    )
                                    st.success(f"已启动增量更新任务: {len(symbols)}只股票")
                                else:
                                    st.info("数据已是最新")
                        else:
                            st.warning("无法获取A股股票列表")

                    except Exception as e:
                        st.error(f"启动任务失败: {e!s}")

        with cols[1]:
            if st.button("📈 快速回测"):
                # 默认回测上证指数近3年数据
                today = datetime.now().date()
                start_date = today - timedelta(days=365 * 3)
                self.task_manager.add_task(
                    "backtest",
                    strategy_name=self.config["strategies"]["default"],
                    symbol="000001.SH",
                    start_date=start_date.strftime("%Y-%m-%d"),
                    end_date=today.strftime("%Y-%m-%d"),
                    initial_capital=1000000,
                    risk_level=3,
                )
                st.success(
                    f"已提交回测任务: {self.config['strategies']['default']} 策略，上证指数 从 {start_date} 到 {today}"
                )

        with cols[2]:
            if st.button("🚀 启动交易"):
                self.system_status.set_trading_status("running", 0, "交易已启动")
                st.success("交易已启动")

        with cols[3]:
            if st.button("📊 数据管理中心"):
                st.session_state.current_page = "data_management"
                st.rerun()

        # 4. 交易信号展示区
        st.header("交易信号展示")

        # 交易信号过滤器
        col_filter1, col_filter2 = st.columns(2)
        with col_filter1:
            signal_type_filter = st.multiselect(
                "信号类型过滤", ["买入", "卖出", "持有"], default=["买入", "卖出", "持有"]
            )
        with col_filter2:
            confidence_threshold = st.slider("置信度阈值", 0.0, 1.0, 0.5, 0.05)

        # 交易信号结果
        with st.expander("📶 交易信号结果", expanded=True):
            if hasattr(self, "latest_trading_signals") and self.latest_trading_signals:
                st.success(f"成功获取最新交易信号 ({len(self.latest_trading_signals)}) 个")

                # 处理信号数据
                signal_data = []
                for stock_code, signal_info in self.latest_trading_signals.items():
                    # 过滤信号
                    if (
                        signal_info["signal_type"] in signal_type_filter
                        and signal_info["confidence"] >= confidence_threshold
                    ):
                        # 获取更多市场数据（实际应用中应从数据服务获取）
                        market_data = {
                            "current_price": np.random.uniform(5, 50),  # 示例价格
                            "change_percent": np.random.uniform(-5, 5),  # 示例涨跌幅
                            "volume": np.random.randint(1000000, 10000000),  # 示例成交量
                        }

                        # 计算建议操作和预计收益
                        suggested_action = "买入" if signal_info["target_position"] > 0 else "卖出"
                        if signal_info["signal_type"] == "持有":
                            suggested_action = "持有"

                        signal_data.append(
                            {
                                "股票代码": stock_code,
                                "信号类型": signal_info["signal_type"],
                                "置信度": round(signal_info["confidence"], 2),
                                "目标仓位": round(signal_info["target_position"], 2),
                                "生成时间": signal_info["timestamp"],
                                "当前价格": round(market_data["current_price"], 2),
                                "涨跌幅": round(market_data["change_percent"], 2),
                                "成交量": market_data["volume"],
                                "建议操作": suggested_action,
                            }
                        )

                # 创建信号DataFrame
                signal_df = pd.DataFrame(signal_data)

                if not signal_df.empty:
                    # 添加信号强度颜色标识
                    signal_df["信号强度"] = signal_df["置信度"].apply(
                        lambda x: "高" if x >= 0.7 else "中" if x >= 0.4 else "低"
                    )

                    # 增强型表格展示
                    st.dataframe(
                        signal_df.style.applymap(
                            lambda x: "background-color: lightgreen" if x == "买入" else "", subset=["建议操作"]
                        )
                        .applymap(lambda x: "background-color: lightcoral" if x == "卖出" else "", subset=["建议操作"])
                        .applymap(lambda x: "background-color: #FFFF99" if x == "持有" else "", subset=["建议操作"])
                        .applymap(
                            lambda x: (
                                "background-color: #CCFFCC"
                                if x == "高"
                                else "background-color: #FFFFCC"
                                if x == "中"
                                else "background-color: #FFCCCC"
                            ),
                            subset=["信号强度"],
                        )
                    )

                    # 可视化区域
                    st.subheader("信号分析可视化")

                    # 1. 信号类型分布
                    col1, col2 = st.columns(2)
                    with col1:
                        st.write("### 信号类型分布")
                        fig, ax = plt.subplots(figsize=(10, 6))
                        signal_counts = signal_df["信号类型"].value_counts()
                        signal_counts.plot(kind="bar", ax=ax, color=["green", "red", "yellow"])
                        ax.set_xlabel("信号类型")
                        ax.set_ylabel("数量")
                        ax.set_title("交易信号分布")
                        for i, v in enumerate(signal_counts):
                            ax.text(i, v + 0.5, str(v), ha="center")
                        st.pyplot(fig)

                    # 2. 置信度分布
                    with col2:
                        st.write("### 置信度分布")
                        fig, ax = plt.subplots(figsize=(10, 6))
                        signal_df["置信度"].hist(ax=ax, bins=10, color="blue", alpha=0.7)
                        ax.axvline(
                            confidence_threshold,
                            color="red",
                            linestyle="dashed",
                            linewidth=2,
                            label=f"阈值: {confidence_threshold}",
                        )
                        ax.set_xlabel("置信度")
                        ax.set_ylabel("频率")
                        ax.set_title("信号置信度分布")
                        ax.legend()
                        st.pyplot(fig)

                    # 3. 信号强度与目标仓位关系
                    st.write("### 信号置信度与目标仓位关系")
                    fig, ax = plt.subplots(figsize=(10, 6))
                    colors = {"买入": "green", "卖出": "red", "持有": "yellow"}
                    for signal_type in signal_df["信号类型"].unique():
                        type_data = signal_df[signal_df["信号类型"] == signal_type]
                        ax.scatter(
                            type_data["置信度"],
                            type_data["目标仓位"],
                            c=colors[signal_type],
                            label=signal_type,
                            alpha=0.7,
                            s=100,
                        )
                    ax.set_xlabel("置信度")
                    ax.set_ylabel("目标仓位")
                    ax.set_title("信号置信度与目标仓位关系")
                    ax.legend()
                    st.pyplot(fig)

                    # 4. 信号热力图（按股票和信号类型）
                    st.write("### 股票-信号类型热力图")
                    pivot_table = signal_df.pivot_table(
                        index="股票代码", columns="信号类型", values="置信度", aggfunc="mean"
                    )
                    fig, ax = plt.subplots(figsize=(12, 8))
                    im = ax.imshow(pivot_table, cmap="RdYlGn")
                    fig.colorbar(im, ax=ax, label="平均置信度")
                    ax.set_xticks(np.arange(len(pivot_table.columns)))
                    ax.set_yticks(np.arange(len(pivot_table.index)))
                    ax.set_xticklabels(pivot_table.columns)
                    ax.set_yticklabels(pivot_table.index)
                    ax.set_xlabel("信号类型")
                    ax.set_ylabel("股票代码")
                    ax.set_title("股票-信号类型热力图")
                    st.pyplot(fig)

                    # 5. 信号详情查看
                    st.subheader("信号详情查看")
                    selected_stock = st.selectbox("选择股票查看详情", signal_df["股票代码"].unique())
                    stock_details = signal_df[signal_df["股票代码"] == selected_stock].iloc[0]

                    # 显示详细信息卡片
                    st.info(f"### {selected_stock} 信号详情")
                    col_detail1, col_detail2 = st.columns(2)
                    with col_detail1:
                        st.write(f"信号类型: {stock_details['信号类型']}")
                        st.write(f"置信度: {stock_details['置信度']}")
                        st.write(f"目标仓位: {stock_details['目标仓位']}%")
                        st.write(f"生成时间: {stock_details['生成时间']}")
                    with col_detail2:
                        st.write(f"当前价格: {stock_details['当前价格']} 元")
                        st.write(f"涨跌幅: {stock_details['涨跌幅']}%")
                        st.write(f"成交量: {stock_details['成交量']} 股")
                        st.write(f"建议操作: {stock_details['建议操作']}")

                    # 模拟股票K线图
                    st.subheader(f"{selected_stock} 近期走势")
                    # 生成模拟K线数据
                    dates = pd.date_range(end=datetime.now(), periods=30)
                    prices = [stock_details["当前价格"] * (1 + np.random.uniform(-0.05, 0.05)) for _ in range(30)]
                    fig, ax = plt.subplots(figsize=(12, 6))
                    ax.plot(dates, prices, "b-", linewidth=2)
                    ax.axhline(stock_details["当前价格"], color="r", linestyle="--", label="当前价格")
                    ax.set_xlabel("日期")
                    ax.set_ylabel("价格")
                    ax.set_title(f"{selected_stock} 30天价格走势")
                    ax.legend()
                    st.pyplot(fig)
                else:
                    st.info("没有符合筛选条件的交易信号")
            else:
                st.info("等待交易信号生成...")

        # 数据加载结果
        if self.system_status.data_loading_status["status"] == "completed":
            with st.expander("📊 数据加载结果", expanded=True):
                st.success(f"成功加载数据: {self.system_status.data_loading_status['message']}")
                # 在实际应用中，这里应该展示加载的数据预览
                st.info("数据预览功能将在数据加载完成后显示")

        # 回测结果
        if self.system_status.backtest_status["status"] == "completed":
            with st.expander("📈 回测结果", expanded=True):
                st.success(f"回测完成: {self.system_status.backtest_status['message']}")
                # 在实际应用中，这里应该展示回测结果图表和指标
                st.info("回测结果图表将在回测完成后显示")

        # 模型训练结果
        if self.system_status.model_training_status["status"] == "completed":
            with st.expander("🧠 模型训练结果", expanded=True):
                st.success(f"模型训练完成: {self.system_status.model_training_status['message']}")
                # 在实际应用中，这里应该展示模型训练结果和指标
                st.info("模型训练结果将在训练完成后显示")

        # 数据加载结果
        if self.system_status.data_loading_status["status"] == "completed":
            with st.expander("📊 数据加载结果", expanded=True):
                st.success(f"成功加载数据: {self.system_status.data_loading_status['message']}")
                # 在实际应用中，这里应该展示加载的数据预览
                st.info("数据预览功能将在数据加载完成后显示")

        # 回测结果
        if self.system_status.backtest_status["status"] == "completed":
            with st.expander("📈 回测结果", expanded=True):
                st.success(f"回测完成: {self.system_status.backtest_status['message']}")
                # 在实际应用中，这里应该展示回测结果图表和指标
                st.info("回测结果图表将在回测完成后显示")

        # 模型训练结果
        if self.system_status.model_training_status["status"] == "completed":
            with st.expander("🧠 模型训练结果", expanded=True):
                st.success(f"模型训练完成: {self.system_status.model_training_status['message']}")
                # 在实际应用中，这里应该展示模型训练结果和指标
                st.info("模型训练结果将在训练完成后显示")

    def render_footer(self):
        """渲染页脚"""
        st.markdown("---")
        st.markdown(
            "📊 AI智能炒股系统 | 最后更新时间: " + datetime.now().strftime("%Y-%m-%d %H:%M:%S"), unsafe_allow_html=True
        )

    def render_service_status_monitor(self, redis_status, mongo_status):
        """渲染服务状态监控区域"""
        st.header("服务状态监控")
        col_redis, col_mongo, col_streamlit = st.columns(3)

        with col_redis:
            st.subheader("Redis服务")
            if redis_status:
                st.success("🟢 正常运行")
            else:
                st.error("🔴 连接失败")
                st.info("请确保Redis服务正在运行，或使用Docker Compose启动应用")

        with col_mongo:
            st.subheader("MongoDB服务")
            if mongo_status:
                st.success("🟢 正常运行")
            else:
                st.error("🔴 连接失败")
                st.info("请确保MongoDB服务正在运行，或使用Docker Compose启动应用")

        with col_streamlit:
            st.subheader("Streamlit服务")
            st.success("🟢 正常运行")

    def render(self, redis_status, mongo_status):
        """渲染整个UI"""
        self.setup_page_config()
        self.render_header()
        self.render_system_status_monitor()
        self.render_service_status_monitor(redis_status, mongo_status)
        st.header("系统功能")
        self.render_data_management()
        self.render_strategy_management()
        self.render_backtest_management()
        self.render_strategy_execution()
        self.render_model_training()
        self.render_sidebar()
        self.render_main_content()
        self.render_footer()

        # 定期更新数据
        self.periodic_update()

    def render_without_page_config(self, redis_status=None, mongo_status=None):
        """使用新路由系统渲染UI"""
        try:
            # 初始化系统服务到session state
            from ui.page_factory import initialize_ui_system

            # 确保系统服务可用
            services = {"system_status": self.system_status, "task_manager": self.task_manager, "config": self.config}

            # 初始化UI系统
            initialize_ui_system(**services)

            # 使用新的路由系统渲染
            from ui.page_factory import render_main_ui

            render_main_ui()

        except Exception as e:
            logger.error(f"渲染UI时发生错误: {e}")
            st.error(f"渲染UI时发生错误: {e}")

            # 回退到旧版渲染
            self._render_legacy_ui()

    def _render_legacy_ui(self):
        """旧版UI渲染（兼容模式）"""
        st.sidebar.title("导航")

        pages = {
            "系统概览": "dashboard",
            "数据管理": "data_management",
            "股票池统计": "stock_pool",
            "数据质量": "data_quality",
            "新闻政策训练": "news_policy",
        }

        selected_page = st.sidebar.selectbox("选择页面", list(pages.keys()), key="legacy_page_selector")

        page_key = pages[selected_page]

        # 根据选择的页面渲染内容
        if page_key == "dashboard":
            self.render_header()
            self.render_system_status_monitor()
            self.render_data_management()

        elif page_key == "data_management":
            try:
                from ui.data_management_page import DataManagementPage

                data_page = DataManagementPage(self.system_status, self.task_manager, self.config)
                data_page.render()
            except ImportError:
                st.error("数据管理页面暂不可用")

        elif page_key == "stock_pool":
            try:
                from ui.stock_pool_stats_ui import show_stock_pool_stats

                show_stock_pool_stats()
            except ImportError as e:
                st.error(f"股票池统计页面暂不可用: {e}")
            except Exception as e:
                st.error(f"股票池统计页面加载失败: {e}")

        elif page_key == "data_quality":
            try:
                from pages.data_quality_dashboard import show_data_quality_dashboard

                show_data_quality_dashboard()
            except ImportError:
                st.error("数据质量页面暂不可用")

        elif page_key == "news_policy":
            try:
                from ui.news_policy_training_dashboard import NewsPolicyTrainingDashboard

                news_page = NewsPolicyTrainingDashboard()
                news_page.render()
            except ImportError:
                st.error("新闻政策训练页面暂不可用")
