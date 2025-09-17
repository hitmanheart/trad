import logging
from datetime import datetime, timedelta

import pandas as pd
from sklearn.cluster import DBSCAN
from sklearn.preprocessing import StandardScaler

from config import get_config
from core.unified_data_manager import get_unified_data_manager

# 配置日志
logger = logging.getLogger(__name__)


class FundBehaviorAnalyzer:
    """
    资金行为分析官增强版，负责识别机构、游资和外资的资金动向、行为模式及影响力度，
    整合融资融券、沪深港通、港股通和大宗交易数据，提供估值、成长和盈利能力分析
    """

    def __init__(self, config: dict | None = None, data_processor=None, data_manager=None):
        """
        初始化资金行为分析官增强版
        :param config: 配置字典
        :param data_processor: 数据处理器实例
        :param data_manager: 数据管理器实例，用于获取资金数据
        """
        # 获取配置管理器实例
        config = get_config()
        full_config = config
        trading_config = full_config.get("trading", {})

        base_cfg = {
            "large_order_threshold": trading_config.get("large_order_threshold", 0.005),
            "cluster_eps": 0.5,
            "cluster_min_samples": 5,
            "impact_window": 5,
            "margin_threshold": 1.5,  # 融资融券预警阈值
            "block_trade_discount_threshold": 0.95,  # 大宗交易折价阈值
        }
        if config:
            base_cfg.update(config)
        self.config = base_cfg
        self.scaler = StandardScaler()
        self.cluster_model = DBSCAN(
            eps=self.config["cluster_eps"], min_samples=self.config["cluster_min_samples"]
        )

        # 初始化数据管理器，用于获取资金数据
        self.data_manager = data_manager or get_unified_data_manager()

        self.behavior_patterns = {
            "accumulation": "机构持续吸筹模式",
            "distribution": "机构持续派发模式",
            "short_term_speculation": "游资短线炒作模式",
            "arb_taking": "套利模式",
            "foreign_investment": "外资流入模式",
            "margin_expansion": "融资扩张模式",
            "block_trade_accumulation": "大宗交易吸筹模式",
            "unknown": "未知模式",
        }
        self.capital_types = {0: "散户资金", 1: "游资资金", 2: "机构资金", 3: "外资"}
        self.data_processor = data_processor
        logger.info("资金行为分析模块初始化完成")

    def identify_capital_flow(
        self,
        transaction_data: pd.DataFrame,
        margin_data: pd.DataFrame | None = None,
        block_trade_data: pd.DataFrame | None = None,
        hsgt_data: pd.DataFrame | None = None,
    ) -> dict:
        """
        识别资金流向，整合融资融券和沪深港通等数据，返回多维度汇总
        """
        if transaction_data.empty:
            return {
                "total_flow": {"net_flow": 0.0, "flow_ratio": 0.0},
                "large_order_flow": [],
                "margin_analysis": {},
                "block_trade_analysis": {},
                "hsgt_analysis": {},
            }

        # 计算净流入流出
        if "in_flow" in transaction_data.columns and "out_flow" in transaction_data.columns:
            transaction_data["net_flow"] = (
                transaction_data["in_flow"] - transaction_data["out_flow"]
            )
        else:
            transaction_data["net_flow"] = 0

        def calculate_amount_ratio(row):
            """计算成交额与市值比例，优先使用 amount 字段"""
            market_cap = row.get("market_cap", 0)
            if market_cap == 0:
                return 0
            if pd.notna(row.get("amount")):
                return row["amount"] / (market_cap * 1e8)  # amount单位为元，市值单位为亿元
            if pd.notna(row.get("volume")) and pd.notna(row.get("close")):
                return (row["volume"] * row["close"]) / (market_cap * 1e8)
            return 0

        transaction_data["amount_ratio"] = transaction_data.apply(calculate_amount_ratio, axis=1)
        transaction_data["is_large_order"] = (
            transaction_data["amount_ratio"] >= self.config["large_order_threshold"]
        )

        large_orders = transaction_data[transaction_data["is_large_order"]]
        large_order_flow = []
        for _, row in large_orders.iterrows():
            large_order_flow.append(
                {
                    "capital_type": row.get("capital_type", 0),
                    "net_flow": row["net_flow"],
                    "amount_ratio": row["amount_ratio"],
                    "timestamp": row.get("timestamp", ""),
                }
            )

        margin_analysis = self._analyze_margin_data(margin_data) if margin_data is not None else {}
        block_trade_analysis = (
            self._analyze_block_trade_data(block_trade_data) if block_trade_data is not None else {}
        )
        hsgt_analysis = self._analyze_hsgt_data(hsgt_data) if hsgt_data is not None else {}

        return {
            "large_order_flow": large_order_flow,
            "margin_analysis": margin_analysis,
            "block_trade_analysis": block_trade_analysis,
            "hsgt_analysis": hsgt_analysis,
        }

    def _analyze_margin_data(self, margin_data: pd.DataFrame) -> dict:
        """分析融资融券数据"""
        try:
            if "rzye" in margin_data.columns and "rqye" in margin_data.columns:
                latest_margin_balance = margin_data["rzye"].iloc[-1] + margin_data["rqye"].iloc[-1]
                margin_change = latest_margin_balance - (
                    margin_data["rzye"].iloc[-2] + margin_data["rqye"].iloc[-2]
                )
                return {
                    "latest_balance": latest_margin_balance,
                    "balance_change": margin_change,
                    "trend": "增长" if margin_change > 0 else "下降",
                }
            return {}
        except Exception as e:
            logger.warning(f"融资融券数据分析失败: {e}")
            return {"error": "数据分析失败"}

    def _analyze_block_trade_data(self, block_trade_data: pd.DataFrame) -> dict:
        """分析大宗交易数据"""
        try:
            if "discount_rate" in block_trade_data.columns:
                avg_discount = block_trade_data["discount_rate"].mean()
                return {
                    "total_trades": len(block_trade_data),
                    "average_discount": avg_discount,
                }
            return {"total_trades": len(block_trade_data)}
        except Exception as e:
            logger.warning(f"大宗交易数据分析失败: {e}")
            return {"error": "数据分析失败"}

    def _analyze_hsgt_data(self, hsgt_data: pd.DataFrame) -> dict:
        """分析沪深港通数据"""
        try:
            if "net_amount" in hsgt_data.columns:
                net_inflow = hsgt_data["net_amount"].sum()
                return {"net_inflow": net_inflow}
            return {}
        except Exception as e:
            logger.warning(f"沪深港通数据分析失败: {e}")
            return {"error": "数据分析失败"}

    def get_fund_data_and_analyze(self, symbol: str, trigger_date: str | None = None) -> dict:
        """
        获取资金数据并进行分析的统一入口

        :param symbol: 股票代码
        :param trigger_date: 触发日期，默认为当前日期
        :return: 资金行为分析结果
        """
        try:
            # 确定触发日期
            if trigger_date is None:
                trigger_date = datetime.now().strftime("%Y-%m-%d")

            # 使用配置化时间窗口计算开始日期
            try:
                from config.time_window_config import calculate_date_range

                start_date_dt, _ = calculate_date_range("fund_behavior_analysis", trigger_date)
                start_date = start_date_dt.strftime("%Y-%m-%d")
                logger.debug(f"使用配置化时间窗口: {start_date} - {trigger_date}")
            except Exception as e:
                # 向后兼容：配置加载失败时使用默认值
                logger.warning(f"时间窗口配置加载失败，使用默认值: {e}")
                trigger_dt = datetime.strptime(trigger_date, "%Y-%m-%d")
                start_date = (trigger_dt - timedelta(days=3 * 365)).strftime("%Y-%m-%d")

            logger.info(f"开始获取{symbol}的资金数据，时间范围：{start_date} 到 {trigger_date}")

            # 获取资金数据
            fund_data = self.data_manager.get_fund_data(
                symbol=symbol, start_date=start_date, end_date=trigger_date
            )

            # 检查数据是否为空
            is_empty = False
            if fund_data is None:
                is_empty = True
            elif isinstance(fund_data, pd.DataFrame) and fund_data.empty:
                is_empty = True
            elif isinstance(fund_data, dict) and not any(
                df is not None and isinstance(df, pd.DataFrame) and not df.empty
                for df in fund_data.values()
            ):
                is_empty = True

            if is_empty:
                logger.warning(f"未获取到{symbol}的资金数据")
                return {
                    "symbol": symbol,
                    "analysis_date": trigger_date,
                    "data_status": "no_data",
                    "message": "未获取到资金数据",
                }

            logger.info(f"成功获取{symbol}的资金数据，共{len(fund_data)}条记录")

            # 从资金数据中分离不同类型的数据
            # 注意：这里假设fund_data包含了所有类型的资金数据
            # 实际实现中可能需要根据数据结构进行调整
            transaction_data = fund_data.get("transaction", pd.DataFrame())
            margin_data = fund_data.get("margin", None)
            block_trade_data = fund_data.get("block_trade", None)
            hsgt_data = fund_data.get("hsgt", None)

            # 如果fund_data是单一DataFrame，则作为transaction_data处理
            if isinstance(fund_data, pd.DataFrame):
                transaction_data = fund_data
                margin_data = None
                block_trade_data = None
                hsgt_data = None

            # 进行资金行为分析
            analysis_result = self.identify_capital_flow(
                transaction_data=transaction_data,
                margin_data=margin_data,
                block_trade_data=block_trade_data,
                hsgt_data=hsgt_data,
            )

            # 添加数据获取信息
            analysis_result.update(
                {
                    "symbol": symbol,
                    "data_range": {
                        "start_date": start_date,
                        "end_date": trigger_date,
                        "records_count": len(fund_data)
                        if isinstance(fund_data, pd.DataFrame)
                        else sum(
                            len(df)
                            for df in [transaction_data, margin_data, block_trade_data, hsgt_data]
                            if df is not None and isinstance(df, pd.DataFrame)
                        ),
                    },
                    "analysis_date": trigger_date,
                    "data_status": "success",
                }
            )

            return analysis_result

        except Exception as e:
            logger.error(f"获取资金数据并分析失败: {e}")
            return {
                "symbol": symbol,
                "analysis_date": trigger_date or datetime.now().strftime("%Y-%m-%d"),
                "data_status": "error",
                "error": str(e),
            }

    def analyze(
        self,
        transaction_data: pd.DataFrame,
        margin_data: pd.DataFrame | None = None,
        block_trade_data: pd.DataFrame | None = None,
        hsgt_data: pd.DataFrame | None = None,
    ) -> dict:
        """
        统一分析入口，供 FundEventListener 调用。
        此方法封装了 identify_capital_flow，未来可在此处整合更多分析维度。

        注意：此方法保持向后兼容，用于直接传入数据的场景
        如需获取资金数据并分析，请使用get_fund_data_and_analyze方法
        """
        return self.identify_capital_flow(
            transaction_data, margin_data, block_trade_data, hsgt_data
        )
