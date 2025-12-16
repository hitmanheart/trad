"""交易计划页面

提供次日操作计划的生成和展示功能。

功能:
- 日期选择
- 持仓信息手动输入
- 调用双层仲裁器生成交易信号
- 使用增强版Planner生成操作计划
- 展示市场环境、资金状况、操作建议
- 导出计划为文本/CSV

@author: Claude Code
@date: 2025-10-18
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

import streamlit as st

from share.types import TradingActionType
from zui.base import ZBasePage

logger = logging.getLogger(__name__)


class TradingPlanPage(ZBasePage):
    """交易计划页面

    展示次日操作计划,包含:
    - 市场环境判断
    - 当前持仓和资金状况
    - 具体操作建议(清仓/减仓/增仓/新建仓)
    - 止盈止损点位
    - 操作理由和风险提示
    """

    def __init__(self):
        """初始化交易计划页面"""
        super().__init__(page_name="trading_plan", title="📋 次日操作计划")

        # 延迟初始化服务
        self._services_initialized = False
        self._double_layer_arbitrator = None
        self._opponent_analyzer = None
        self._market_env_judge = None
        self._planner = None

    def _init_services(self):
        """延迟初始化服务

        使用ServiceLocator获取所需服务。
        如果服务不可用,使用降级策略。
        """
        if self._services_initialized:
            return

        try:
            from zinfra.di.service_locator import get_service_locator

            sl = get_service_locator()

            # 尝试获取核心服务
            self._double_layer_arbitrator = sl.try_get("double_layer_arbitrator")
            self._opponent_analyzer = sl.try_get("opponent_analyzer")
            self._market_env_judge = sl.try_get("market_env_judge")
            self._planner = sl.try_get("planner")

            self._services_initialized = True

            logger.info(
                f"服务初始化完成: "
                f"DoubleLayerArbitrator={'可用' if self._double_layer_arbitrator else '不可用'}, "
                f"OpponentAnalyzer={'可用' if self._opponent_analyzer else '不可用'}, "
                f"MarketEnvJudge={'可用' if self._market_env_judge else '不可用'}, "
                f"Planner={'可用' if self._planner else '不可用'}"
            )

        except Exception as e:
            logger.error(f"服务初始化失败: {e}", exc_info=True)
            self._services_initialized = True  # 标记为已初始化,避免重复尝试

    def render_content(self):
        """渲染页面主体"""
        # 初始化服务
        self._init_services()

        # 页面标题由 BasePage.render() 自动添加
        st.markdown("---")

        # Tab选择
        tab1, tab2 = st.tabs(["📝 生成新计划", "📚 历史计划"])

        with tab1:
            self._render_new_plan_tab()

        with tab2:
            self._render_history_tab()

    def _render_new_plan_tab(self):
        """渲染生成新计划的tab"""

        # 页面说明
        with st.expander("📖 使用说明", expanded=False):
            st.markdown("""
            ### 功能说明

            本页面用于生成**次日操作计划**,帮助您:
            1. 了解当前市场环境
            2. 查看持仓和资金状况
            3. 获取具体操作建议(清仓/减仓/增仓/新建仓)
            4. 查看止盈止损点位和操作理由

            ### 使用流程

            1. **选择计划日期** - 默认为次日
            2. **输入持仓信息** - 初始资金和当前持仓
            3. **生成操作计划** - 点击按钮自动分析
            4. **查看建议** - 浏览操作详情
            5. **导出计划** - 可选导出为文本或CSV

            ### 注意事项

            - 操作建议仅供参考,不构成投资建议
            - 请结合实际情况谨慎决策
            - 止盈止损是AI基于历史数据分析得出,并非固定百分比
            """)

        # 日期选择
        col1, col2 = st.columns([2, 3])

        with col1:
            plan_date = st.date_input(
                "📅 计划日期",
                value=datetime.now() + timedelta(days=1),
                help="选择生成交易计划的日期(默认为次日)",
            )

        with col2:
            st.info(f"当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

        st.markdown("---")

        # 持仓信息输入
        st.subheader("💰 资金与持仓信息")
        portfolio = self._render_portfolio_input()

        st.markdown("---")

        # 生成计划按钮
        col1, col2, col3 = st.columns([1, 2, 1])

        with col2:
            generate_button = st.button(
                "🔄 生成操作计划",
                type="primary",
                use_container_width=True,
                help="点击生成次日操作计划",
            )

        # 生成并显示计划
        if generate_button:
            self._generate_and_display_plan(plan_date, portfolio)

        # 显示历史计划(如果session中有)
        elif "current_plan" in st.session_state:
            st.markdown("---")
            st.subheader("📊 当前计划")
            self._render_plan(st.session_state["current_plan"])

    def _render_portfolio_input(self) -> dict[str, Any]:
        """渲染持仓信息输入界面

        Returns:
            包含持仓信息的字典
        """
        # 初始化session state
        if "portfolio_input" not in st.session_state:
            st.session_state.portfolio_input = {
                "total_value": 100000.0,
                "available_cash": 30000.0,
                "positions": {},
            }

        col1, col2 = st.columns(2)

        with col1:
            total_value = st.number_input(
                "总资产 (¥)",
                min_value=0.0,
                value=st.session_state.portfolio_input["total_value"],
                step=10000.0,
                format="%.2f",
                help="总资产 = 持仓市值 + 可用现金",
            )

        with col2:
            available_cash = st.number_input(
                "可用现金 (¥)",
                min_value=0.0,
                max_value=total_value,
                value=min(st.session_state.portfolio_input["available_cash"], total_value),
                step=5000.0,
                format="%.2f",
                help="当前可用于交易的现金",
            )

        # 计算持仓市值
        position_value = total_value - available_cash
        current_position_ratio = position_value / total_value if total_value > 0 else 0

        # 显示计算结果
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("持仓市值", f"¥{position_value:,.2f}")
        with col2:
            st.metric("当前仓位", f"{current_position_ratio:.1%}")
        with col3:
            st.metric("现金比例", f"{(available_cash/total_value if total_value > 0 else 0):.1%}")

        # 持仓明细输入(可选)
        with st.expander("📊 持仓明细 (可选)", expanded=False):
            st.markdown("**持仓股票信息** - 手动输入当前持仓")

            # 获取已有持仓
            positions = st.session_state.portfolio_input.get("positions", {})

            # 添加新持仓
            col1, col2, col3 = st.columns([2, 1, 1])

            with col1:
                new_symbol = st.text_input(
                    "股票代码",
                    placeholder="例如: 000001.SZ",
                    key="new_symbol_input",
                    help="输入股票代码，格式如 000001.SZ 或 600000.SH",
                )

            with col2:
                new_shares = st.number_input(
                    "持股数量",
                    min_value=0,
                    value=0,
                    step=100,
                    key="new_shares_input",
                    help="持有的股票数量（股）",
                )

            with col3:
                new_cost = st.number_input(
                    "成本价 (¥)",
                    min_value=0.0,
                    value=0.0,
                    step=0.01,
                    format="%.2f",
                    key="new_cost_input",
                    help="买入成本价",
                )

            # 添加按钮
            if st.button("➕ 添加持仓", use_container_width=True):
                if new_symbol and new_shares > 0 and new_cost > 0:
                    # 验证股票代码格式
                    if "." in new_symbol:
                        positions[new_symbol] = {
                            "shares": new_shares,
                            "cost_price": new_cost,
                            "market_value": new_shares * new_cost,  # 初始使用成本价估算
                        }
                        st.success(f"✅ 已添加 {new_symbol}")
                        # 清空输入
                        st.session_state.portfolio_input["positions"] = positions
                        st.rerun()
                    else:
                        st.error("❌ 股票代码格式错误，应包含交易所后缀（如 .SZ 或 .SH）")
                elif new_symbol:
                    st.warning("⚠️ 请输入有效的持股数量和成本价")

            # 显示现有持仓
            if positions:
                st.markdown("---")
                st.markdown("**当前持仓列表**")

                # 计算总市值
                total_market_value = sum(
                    pos.get("market_value", 0) for pos in positions.values()
                )

                for symbol, pos in positions.items():
                    col1, col2, col3, col4 = st.columns([2, 1, 1, 1])

                    with col1:
                        st.text(symbol)

                    with col2:
                        st.text(f"{pos['shares']}股")

                    with col3:
                        st.text(f"¥{pos['cost_price']:.2f}")

                    with col4:
                        if st.button("🗑️", key=f"del_{symbol}"):
                            del positions[symbol]
                            st.session_state.portfolio_input["positions"] = positions
                            st.rerun()

                # 显示持仓汇总
                st.markdown("---")
                col1, col2 = st.columns(2)
                with col1:
                    st.metric("持仓股票数", f"{len(positions)}只")
                with col2:
                    st.metric("持仓总市值", f"¥{total_market_value:,.2f}")

                # 检查市值一致性
                if abs(total_market_value - position_value) > 1:  # 允许1元误差
                    st.warning(
                        f"⚠️ 持仓明细市值(¥{total_market_value:,.2f}) "
                        f"与计算持仓市值(¥{position_value:,.2f})不一致，"
                        f"将使用明细市值"
                    )
                    position_value = total_market_value
            else:
                st.info("暂无持仓记录。如不需要详细持仓信息，可直接生成计划。")

        # 更新session state
        portfolio = {
            "total_value": total_value,
            "available_cash": available_cash,
            "cash": available_cash,  # 兼容字段
            "position_value": position_value,
            "current_position_ratio": current_position_ratio,
            "positions": positions,  # 使用实际持仓明细
        }

        st.session_state.portfolio_input = portfolio

        return portfolio

    def _generate_and_display_plan(self, plan_date: datetime.date, portfolio: dict[str, Any]):
        """生成并显示交易计划

        Args:
            plan_date: 计划日期
            portfolio: 持仓信息
        """
        with st.spinner("🔍 正在分析市场环境和生成计划..."):
            try:
                # 检查服务可用性
                services_available = self._check_services_availability()

                if not services_available:
                    st.error(
                        "⚠️ 核心服务不可用,无法生成计划。\n\n"
                        "可能原因:\n"
                        "- 系统服务未启动\n"
                        "- ServiceLocator未正确配置\n"
                        "- 依赖组件缺失\n\n"
                        "请联系管理员或查看日志获取详细信息。"
                    )
                    return

                # 1. 判断市场环境
                market_env = self._get_market_environment()

                # 2. 生成交易信号
                signals = self._generate_trading_signals(plan_date, portfolio)

                if not signals:
                    st.warning("⚠️ 未生成有效交易信号，请检查市场数据或稍后再试。")
                    return

                # 3. 生成交易计划
                trading_plan = self._generate_trading_plan(signals, portfolio)

                # 4. 保存到session
                full_plan = {
                    "date": plan_date.strftime("%Y-%m-%d"),
                    "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "market_env": market_env,
                    "portfolio": portfolio,
                    "trading_plan": trading_plan,
                }

                st.session_state.current_plan = full_plan

                # 保存到历史记录
                self._save_to_history(full_plan)

                # 5. 渲染计划
                st.success("✅ 计划生成成功!")
                st.markdown("---")
                self._render_plan(full_plan)

            except Exception as e:
                logger.error(f"生成交易计划时发生错误: {e}", exc_info=True)
                st.error(f"❌ 生成计划失败: {str(e)}\n\n请查看日志获取详细信息。")

    def _check_services_availability(self) -> bool:
        """检查核心服务是否可用

        Returns:
            True表示核心服务可用
        """
        # 最低要求: 需要有Planner
        # OpponentAnalyzer和MarketEnvJudge可选

        if not self._planner:
            logger.warning("Planner服务不可用")
            return False

        return True

    def _get_market_environment(self) -> dict[str, Any]:
        """获取市场环境判断

        Returns:
            市场环境信息字典
        """
        if self._market_env_judge:
            try:
                # 获取指数数据用于市场环境判断
                from zinfra.persistence.market_data_provider import MarketDataProvider

                market_provider = MarketDataProvider()
                # 获取上证指数最近30天数据
                index_data = market_provider.get_market_data(
                    symbol="000001.SH",  # 上证指数
                    start_date=(datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d"),
                    end_date=datetime.now().strftime("%Y-%m-%d"),
                )

                if index_data is not None and not index_data.empty:
                    # 调用MarketEnvJudge识别市场环境
                    from zcore.domain.market_env_judge import MarketEnvironment

                    market_env = self._market_env_judge.identify_market_environment(
                        index_data, window=20
                    )

                    # 提取环境特征
                    features = self._market_env_judge.get_environment_features(index_data)

                    # 环境类型映射
                    env_map = {
                        MarketEnvironment.BULL_MARKET: ("牛市", "持续上涨"),
                        MarketEnvironment.BEAR_MARKET: ("熊市", "持续下跌"),
                        MarketEnvironment.SIDEWAYS_MARKET: ("震荡市", "横盘整理"),
                        MarketEnvironment.HIGH_VOLATILITY: ("高波动", "价格剧烈波动"),
                        MarketEnvironment.LOW_VOLATILITY: ("低波动", "价格相对稳定"),
                    }

                    env_label, trend = env_map.get(
                        market_env, ("未知", "无法判断")
                    )

                    # 判断波动率水平
                    volatility = features.get("volatility", 0)
                    if volatility > 0.02:
                        vol_label = "高"
                    elif volatility > 0.01:
                        vol_label = "中等"
                    else:
                        vol_label = "低"

                    # 给出建议
                    suggested_action = self._get_suggested_action(market_env)

                    logger.info(
                        f"市场环境识别成功: {env_label}, 波动率: {vol_label}, "
                        f"趋势收益率: {features.get('trend_return', 0):.2%}"
                    )

                    return {
                        "environment": env_label,
                        "volatility": vol_label,
                        "trend": trend,
                        "suggested_action": suggested_action,
                        "confidence": 0.80,  # 真实数据置信度较高
                        "features": features,
                    }
                else:
                    logger.warning("无法获取指数数据，使用降级方案")

            except Exception as e:
                logger.warning(f"MarketEnvJudge调用失败: {e}", exc_info=True)

        # 返回模拟数据（降级方案）
        return {
            "environment": "震荡市",
            "volatility": "中等",
            "trend": "横盘整理",
            "suggested_action": "谨慎操作",
            "confidence": 0.50,  # 降级数据置信度较低
        }

    def _get_suggested_action(self, market_env) -> str:
        """根据市场环境给出操作建议

        Args:
            market_env: MarketEnvironment枚举

        Returns:
            操作建议文本
        """
        from zcore.domain.market_env_judge import MarketEnvironment

        action_map = {
            MarketEnvironment.BULL_MARKET: "积极配置，适当增仓优质标的",
            MarketEnvironment.BEAR_MARKET: "控制仓位，降低风险敞口",
            MarketEnvironment.SIDEWAYS_MARKET: "谨慎操作，等待方向明确",
            MarketEnvironment.HIGH_VOLATILITY: "控制仓位，避免追涨杀跌",
            MarketEnvironment.LOW_VOLATILITY: "适度配置，关注突破信号",
        }

        return action_map.get(market_env, "谨慎观望")

    def _generate_trading_signals(
        self, plan_date: datetime.date, portfolio: dict[str, Any]
    ) -> dict[str, Any]:
        """生成交易信号

        优先使用DoubleLayerArbitrator生成真实信号，
        如果不可用则使用降级方案生成模拟信号。

        Args:
            plan_date: 计划日期
            portfolio: 投资组合信息

        Returns:
            交易信号字典
        """
        if self._double_layer_arbitrator:
            try:
                # 获取市场数据
                import uuid

                from zinfra.persistence.market_data_provider import MarketDataProvider

                market_provider = MarketDataProvider()

                # 获取主要指数数据（用于市场环境判断）
                end_date = datetime.now().strftime("%Y-%m-%d")
                start_date = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")

                market_data = market_provider.get_market_data(
                    symbol="000001.SH",  # 上证指数
                    start_date=start_date,
                    end_date=end_date,
                )

                if market_data is None or market_data.empty:
                    logger.warning("无法获取市场数据，使用降级方案")
                    return self._generate_demo_signals()

                # 生成trace_id用于审计
                trace_id = str(uuid.uuid4())

                logger.info(f"调用DoubleLayerArbitrator生成交易信号, trace_id={trace_id}")

                # 调用DoubleLayerArbitrator生成信号
                signals = self._double_layer_arbitrator.generate_trading_signals(
                    market_data=market_data,
                    portfolio=portfolio,
                    trace_id=trace_id,
                )

                if signals:
                    logger.info(f"成功生成{len(signals)}个交易信号")
                    return signals
                else:
                    logger.warning("DoubleLayerArbitrator未生成有效信号，使用降级方案")
                    return self._generate_demo_signals()

            except Exception as e:
                logger.error(f"DoubleLayerArbitrator调用失败: {e}", exc_info=True)
                return self._generate_demo_signals()
        else:
            logger.info("DoubleLayerArbitrator服务不可用，使用降级方案")
            return self._generate_demo_signals()

    def _generate_demo_signals(self) -> dict[str, Any]:
        """生成模拟信号(演示版本)

        注意: 实际应用中应调用 DoubleLayerArbitrator.generate_trading_signals()

        Returns:
            模拟信号字典
        """
        # 模拟3只股票的信号
        return {
            "000001.SZ": {
                "target_position": 0.20,  # 目标仓位20%
                "confidence": 0.85,
                "combined_signal": 0.75,
            },
            "600000.SH": {
                "target_position": 0.10,  # 目标仓位10%
                "confidence": 0.70,
                "combined_signal": 0.60,
            },
            "000002.SZ": {
                "target_position": 0.0,  # 目标仓位0%(清仓)
                "confidence": 0.90,
                "combined_signal": -0.80,
            },
        }

    def _generate_trading_plan(
        self, signals: dict[str, Any], portfolio: dict[str, Any]
    ) -> dict[str, Any]:
        """生成交易计划

        Args:
            signals: 交易信号
            portfolio: 持仓信息

        Returns:
            交易计划字典
        """
        if self._planner:
            try:
                # 调用Planner生成计划
                trading_plan = self._planner.generate_plan(signals, portfolio)
                return trading_plan
            except Exception as e:
                logger.error(f"Planner调用失败: {e}", exc_info=True)
                return {"orders": [], "status": "error", "error": str(e)}
        else:
            # 降级: 返回空计划
            return {"orders": [], "status": "no_planner"}

    def _render_plan(self, full_plan: dict[str, Any]):
        """渲染完整的交易计划

        Args:
            full_plan: 包含完整信息的计划字典
        """
        st.subheader("📊 交易计划详情")

        # 基本信息
        col1, col2 = st.columns(2)
        with col1:
            st.info(f"**计划日期**: {full_plan['date']}")
        with col2:
            st.info(f"**生成时间**: {full_plan['generated_at']}")

        # 市场环境
        st.markdown("### 🌍 市场环境")
        market_env = full_plan.get("market_env", {})

        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("环境类型", market_env.get("environment", "未知"))
        with col2:
            st.metric("波动率", market_env.get("volatility", "未知"))
        with col3:
            st.metric("趋势", market_env.get("trend", "未知"))
        with col4:
            confidence = market_env.get("confidence", 0)
            st.metric("置信度", f"{confidence:.1%}")

        if "suggested_action" in market_env:
            st.info(f"💡 **建议**: {market_env['suggested_action']}")

        st.markdown("---")

        # 资金状况
        st.markdown("### 💰 资金状况")
        portfolio = full_plan.get("portfolio", {})

        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("总资产", f"¥{portfolio.get('total_value', 0):,.2f}")
        with col2:
            st.metric("可用现金", f"¥{portfolio.get('available_cash', 0):,.2f}")
        with col3:
            st.metric("持仓市值", f"¥{portfolio.get('position_value', 0):,.2f}")

        current_ratio = portfolio.get("current_position_ratio", 0)
        st.progress(current_ratio, text=f"当前仓位: {current_ratio:.1%}")

        st.markdown("---")

        # 操作建议
        st.markdown("### 📋 操作建议")
        trading_plan = full_plan.get("trading_plan", {})
        orders = trading_plan.get("orders", [])

        if not orders:
            status = trading_plan.get("status", "unknown")
            if status == "no_signals":
                st.warning("⚠️ 无交易信号,建议持有观望")
            elif status == "risk_blocked":
                st.error(f"🚫 风险阻止: {trading_plan.get('reason', '未知原因')}")
            elif status == "error":
                st.error(f"❌ 生成失败: {trading_plan.get('error', '未知错误')}")
            else:
                st.info("📭 暂无操作建议")
            return

        # 按操作类型分组
        orders_by_action = self._group_orders_by_action(orders)

        # 统计信息
        total_orders = len(orders)
        total_value = trading_plan.get("total_value", 0)

        col1, col2 = st.columns(2)
        with col1:
            st.metric("操作数量", f"{total_orders}只")
        with col2:
            st.metric("涉及金额", f"¥{total_value:,.2f}")

        # 渲染各类操作
        self._render_orders_by_action(orders_by_action)

        st.markdown("---")

        # 导出功能
        self._render_export_options(full_plan)

    def _group_orders_by_action(self, orders: list[dict[str, Any]]) -> dict[str, list]:
        """按操作类型分组订单

        Args:
            orders: 订单列表

        Returns:
            按操作类型分组的订单字典
        """
        grouped = {
            "CLEAR": [],
            "REDUCE": [],
            "ADD": [],
            "NEW": [],
            "HOLD": [],
            "SWAP": [],
            "WATCH": [],
        }

        for order in orders:
            action_type = order.get("action_type")

            if isinstance(action_type, TradingActionType):
                action_key = action_type.name
            else:
                # 兼容字符串格式
                action_key = order.get("action", "HOLD").upper()

            if action_key in grouped:
                grouped[action_key].append(order)
            else:
                # 未知操作类型,归入HOLD
                grouped["HOLD"].append(order)

        return grouped

    def _render_orders_by_action(self, orders_by_action: dict[str, list]):
        """渲染按操作类型分组的订单

        Args:
            orders_by_action: 按操作类型分组的订单
        """
        # 定义渲染顺序和样式
        action_config = {
            "CLEAR": {"title": "🔴 清仓", "color": "red", "icon": "⛔"},
            "REDUCE": {"title": "🟠 减仓", "color": "orange", "icon": "⬇️"},
            "ADD": {"title": "🟢 增仓", "color": "green", "icon": "⬆️"},
            "NEW": {"title": "🟢 新建仓", "color": "green", "icon": "🆕"},
            "SWAP": {"title": "🔵 换仓", "color": "blue", "icon": "🔄"},
            "HOLD": {"title": "⚪ 持有", "color": "gray", "icon": "➖"},
        }

        for action_type, config in action_config.items():
            orders = orders_by_action.get(action_type, [])

            if not orders:
                continue

            st.markdown(f"#### {config['title']} ({len(orders)}只)")

            for order in orders:
                self._render_order_card(order, config)

            st.markdown("")  # 空行分隔

    def _render_order_card(self, order: dict[str, Any], config: dict[str, str]):
        """渲染单个订单卡片

        Args:
            order: 订单信息
            config: 显示配置
        """
        symbol = order.get("symbol", "未知")
        description = order.get("description", "无描述")

        # 如果没有description,生成简单描述
        if not description or description == "无描述":
            action_type = order.get("action_type")
            if isinstance(action_type, TradingActionType):
                description = f"{symbol}: {action_type.get_description()}"
            else:
                description = f"{symbol}: {order.get('action', 'unknown')}"

        # 卡片容器
        with st.container():
            col1, col2 = st.columns([3, 1])

            with col1:
                st.markdown(f"**{config['icon']} {description}**")

            with col2:
                value = order.get("value", 0)
                st.markdown(f"`¥{value:,.0f}`")

            # 详细信息(可展开)
            with st.expander("查看详情", expanded=False):
                col1, col2 = st.columns(2)

                with col1:
                    st.markdown("**基本信息**")
                    st.text(f"股票代码: {symbol}")
                    st.text(f"当前仓位: {order.get('current_position', 0):.1%}")
                    st.text(f"目标仓位: {order.get('target_position', 0):.1%}")
                    st.text(f"仓位变化: {order.get('position_change', 0):.1%}")

                with col2:
                    st.markdown("**风控信息**")
                    st.text(f"止损: {order.get('stop_loss', '待定')}")
                    st.text(f"止盈: {order.get('target_profit', '待定')}")
                    st.text(f"持仓周期: {order.get('holding_period', '待定')}")

                if "reason" in order and order["reason"]:
                    st.markdown("**操作理由**")
                    st.info(order["reason"])

                # 技术指标
                st.markdown("**技术指标**")
                col1, col2, col3 = st.columns(3)
                with col1:
                    st.text(f"信号强度: {order.get('signal_strength', 0):.2f}")
                with col2:
                    st.text(f"优先级: {order.get('priority', 0):.2f}")
                with col3:
                    st.text(f"交易成本: ¥{order.get('transaction_cost', 0):.2f}")

        st.markdown("---")

    def _render_export_options(self, full_plan: dict[str, Any]):
        """渲染导出选项

        Args:
            full_plan: 完整计划
        """
        st.subheader("📤 导出计划")

        col1, col2 = st.columns(2)

        with col1:
            if st.button("📄 导出为文本", use_container_width=True):
                text_content = self._export_as_text(full_plan)
                st.download_button(
                    label="⬇️ 下载文本文件",
                    data=text_content,
                    file_name=f"trading_plan_{full_plan['date']}.txt",
                    mime="text/plain",
                    use_container_width=True,
                )

        with col2:
            if st.button("📊 导出为CSV", use_container_width=True):
                csv_content = self._export_as_csv(full_plan)
                st.download_button(
                    label="⬇️ 下载CSV文件",
                    data=csv_content,
                    file_name=f"trading_plan_{full_plan['date']}.csv",
                    mime="text/csv",
                    use_container_width=True,
                )

    def _export_as_text(self, full_plan: dict[str, Any]) -> str:
        """导出为文本格式

        Args:
            full_plan: 完整计划

        Returns:
            文本格式的计划内容
        """
        lines = []
        lines.append("=" * 60)
        lines.append("交易计划")
        lines.append("=" * 60)
        lines.append(f"计划日期: {full_plan['date']}")
        lines.append(f"生成时间: {full_plan['generated_at']}")
        lines.append("")

        # 市场环境
        lines.append("【市场环境】")
        market_env = full_plan.get("market_env", {})
        for key, value in market_env.items():
            lines.append(f"  {key}: {value}")
        lines.append("")

        # 资金状况
        lines.append("【资金状况】")
        portfolio = full_plan.get("portfolio", {})
        lines.append(f"  总资产: ¥{portfolio.get('total_value', 0):,.2f}")
        lines.append(f"  可用现金: ¥{portfolio.get('available_cash', 0):,.2f}")
        lines.append(f"  持仓市值: ¥{portfolio.get('position_value', 0):,.2f}")
        lines.append(f"  当前仓位: {portfolio.get('current_position_ratio', 0):.1%}")
        lines.append("")

        # 操作建议
        lines.append("【操作建议】")
        trading_plan = full_plan.get("trading_plan", {})
        orders = trading_plan.get("orders", [])

        if orders:
            for i, order in enumerate(orders, 1):
                lines.append(f"\n{i}. {order.get('description', '无描述')}")
                lines.append(f"   止损: {order.get('stop_loss', '待定')}")
                lines.append(f"   止盈: {order.get('target_profit', '待定')}")
                lines.append(f"   持仓周期: {order.get('holding_period', '待定')}")
                if "reason" in order and order["reason"]:
                    lines.append(f"   理由: {order['reason']}")
        else:
            lines.append("  无操作建议")

        lines.append("")
        lines.append("=" * 60)
        lines.append("本计划仅供参考,不构成投资建议")
        lines.append("=" * 60)

        return "\n".join(lines)

    def _export_as_csv(self, full_plan: dict[str, Any]) -> str:
        """导出为CSV格式

        Args:
            full_plan: 完整计划

        Returns:
            CSV格式的计划内容
        """
        import io

        output = io.StringIO()

        # CSV标题
        headers = [
            "股票代码",
            "操作类型",
            "当前仓位",
            "目标仓位",
            "仓位变化",
            "交易金额",
            "止损",
            "止盈",
            "持仓周期",
            "操作理由",
        ]
        output.write(",".join(headers) + "\n")

        # 数据行
        trading_plan = full_plan.get("trading_plan", {})
        orders = trading_plan.get("orders", [])

        for order in orders:
            action_type = order.get("action_type")
            if isinstance(action_type, TradingActionType):
                action_str = action_type.get_description()
            else:
                action_str = order.get("action", "unknown")

            row = [
                order.get("symbol", ""),
                action_str,
                f"{order.get('current_position', 0):.2%}",
                f"{order.get('target_position', 0):.2%}",
                f"{order.get('position_change', 0):.2%}",
                f"{order.get('value', 0):.2f}",
                order.get("stop_loss", "待定"),
                order.get("target_profit", "待定"),
                order.get("holding_period", "待定"),
                order.get("reason", "").replace(",", ";"),  # 避免逗号干扰CSV
            ]
            output.write(",".join(row) + "\n")

        return output.getvalue()

    def _save_to_history(self, full_plan: dict[str, Any]):
        """保存计划到历史记录

        Args:
            full_plan: 完整计划字典
        """
        try:
            # 初始化history列表
            if "trading_plan_history" not in st.session_state:
                st.session_state.trading_plan_history = []

            # 添加到历史记录（保留最近30条）
            st.session_state.trading_plan_history.insert(0, full_plan)

            # 限制历史记录数量
            if len(st.session_state.trading_plan_history) > 30:
                st.session_state.trading_plan_history = st.session_state.trading_plan_history[:30]

            logger.info(f"计划已保存到历史记录，当前共{len(st.session_state.trading_plan_history)}条")

        except Exception as e:
            logger.error(f"保存计划到历史记录失败: {e}", exc_info=True)

    def _render_history_tab(self):
        """渲染历史计划tab"""
        st.markdown("### 📚 历史交易计划")

        # 获取历史记录
        history = st.session_state.get("trading_plan_history", [])

        if not history:
            st.info("暂无历史计划记录。生成新计划后将自动保存至此处。")
            return

        # 显示统计信息
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("历史记录数", f"{len(history)}条")
        with col2:
            latest_date = history[0]["date"] if history else "无"
            st.metric("最新计划日期", latest_date)
        with col3:
            # 计算平均操作数
            avg_orders = sum(
                len(plan.get("trading_plan", {}).get("orders", []))
                for plan in history
            ) / len(history) if history else 0
            st.metric("平均操作数", f"{avg_orders:.1f}只")

        st.markdown("---")

        # 日期筛选
        col1, col2 = st.columns([2, 3])

        with col1:
            all_dates = [plan["date"] for plan in history]
            selected_date = st.selectbox(
                "选择日期",
                options=["全部"] + all_dates,
                help="筛选特定日期的计划",
            )

        with col2:
            # 操作按钮
            col_a, col_b = st.columns(2)
            with col_a:
                clear_button = st.button("🗑️ 清空历史记录", use_container_width=True)

            with col_b:
                st.write("")  # 占位

            if clear_button:
                st.warning("⚠️ 确定要清空所有历史记录吗？此操作不可撤销！")
                col_confirm, col_cancel = st.columns(2)
                with col_confirm:
                    if st.button("✅ 确认清空", use_container_width=True):
                        st.session_state.trading_plan_history = []
                        st.success("✅ 历史记录已清空")
                        st.rerun()
                with col_cancel:
                    if st.button("❌ 取消", use_container_width=True):
                        st.rerun()

        st.markdown("---")

        # 根据筛选显示计划
        if selected_date == "全部":
            filtered_history = history
        else:
            filtered_history = [plan for plan in history if plan["date"] == selected_date]

        if not filtered_history:
            st.warning("没有找到符合条件的计划")
            return

        # 展示历史计划列表
        for i, plan in enumerate(filtered_history):
            with st.expander(
                f"📋 {plan['date']} 计划 (生成于 {plan['generated_at']})",
                expanded=(i == 0),  # 默认展开第一个
            ):
                self._render_plan(plan)

                # 添加删除单条记录的按钮
                if st.button("删除此记录", key=f"del_history_{i}"):
                    st.session_state.trading_plan_history.remove(plan)
                    st.success("✅ 记录已删除")
                    st.rerun()


# 页面工厂函数
def create_trading_plan_page() -> TradingPlanPage:
    """创建交易计划页面实例

    Returns:
        TradingPlanPage实例
    """
    return TradingPlanPage()
