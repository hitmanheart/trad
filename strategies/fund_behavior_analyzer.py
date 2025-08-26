import logging

from typing import Dict, Optional

import pandas as pd

from sklearn.cluster import DBSCAN
from sklearn.preprocessing import StandardScaler

from config.config_manager import get_config

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("FundBehaviorAnalyzer")


class FundBehaviorAnalyzer:
    """
    资金行为分析官增强版，负责识别机构、游资和外资的资金动向、行为模式及影响力度，
    整合融资融券、沪深港通、港股通和大宗交易数据，提供估值、成长和盈利能力分析
    """

    def __init__(self, config: Optional[Dict] = None, data_processor=None):
        """
        初始化资金行为分析官增强版
        :param config: 配置字典
        :param data_processor: 数据处理器实例
        """
        # 优先从统一配置读取 large_order_threshold（若缺失则回退到 0.005）
        try:
            unified_cfg = get_config()
            unified_threshold = unified_cfg.get("fund_behavior", {}).get("large_order_threshold", 0.005)
        except Exception:
            unified_threshold = 0.005

        base_cfg = {
            "cluster_eps": 0.5,
            "cluster_min_samples": 5,
            "impact_window": 5,
            "large_order_threshold": unified_threshold,  # 大单阈值(成交额/市值比例)
            "margin_threshold": 1.5,  # 融资融券预警阈值
            "block_trade_discount_threshold": 0.95,  # 大宗交易折价阈值
        }
        if config:
            base_cfg.update(config)
        self.config = base_cfg
        # 初始化模型
        self.scaler = StandardScaler()
        self.cluster_model = DBSCAN(eps=self.config["cluster_eps"], min_samples=self.config["cluster_min_samples"])
        # 行为模式库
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
        # 资金类型映射
        self.capital_types = {0: "散户资金", 1: "游资资金", 2: "机构资金", 3: "外资"}
        # 数据处理器
        self.data_processor = data_processor

    def identify_capital_flow(
        self,
        transaction_data: pd.DataFrame,
        margin_data: Optional[pd.DataFrame] = None,
        block_trade_data: Optional[pd.DataFrame] = None,
        hsgt_data: Optional[pd.DataFrame] = None,
    ) -> Dict:
        """
        识别资金流向，整合融资融券和沪深港通等数据，返回多维度汇总
        """
        if transaction_data.empty:
            logger.warning("交易数据为空，返回默认结果")
            return {
                "large_order_flow": [],
                "total_flow": {"net_flow": 0.0, "flow_ratio": 0.0},
                "margin_analysis": {},
                "block_trade_analysis": {},
                "hsgt_analysis": {},
            }

        # 计算净流入流出
        transaction_data = transaction_data.copy()
        transaction_data["net_flow"] = transaction_data["in_flow"] - transaction_data["out_flow"]

        # 大单判断：优先使用 amount 字段，若缺失则回退到 volume*close 近似成交额
        def calculate_amount_ratio(row):
            """计算成交额与市值比例，优先使用 amount 字段"""
            market_cap = row.get("market_cap", 0)
            if market_cap <= 0:
                return 0

            # 1. 优先使用 amount 字段（成交额，单位：元）
            amount = row.get("amount")
            if pd.notna(amount) and amount > 0:
                # amount 单位为元，换算为亿元
                amount_billion = amount / 1e8
                return amount_billion / market_cap

            # 2. 若 amount 缺失，使用 volume * close 近似成交额
            volume = row.get("volume")
            close = row.get("close")
            if pd.notna(volume) and pd.notna(close) and volume > 0 and close > 0:
                # volume * close 单位为元，换算为亿元
                amount_billion = (volume * close) / 1e8
                return amount_billion / market_cap

            # 3. 都缺失时返回 0
            return 0

        transaction_data["amount_ratio"] = transaction_data.apply(calculate_amount_ratio, axis=1)
        transaction_data["is_large_order"] = transaction_data["amount_ratio"] >= self.config["large_order_threshold"]

        # 大单资金流统计
        large_orders = transaction_data[transaction_data["is_large_order"]]
        large_order_flow = []
        if not large_orders.empty:
            for _, row in large_orders.iterrows():
                large_order_flow.append(
                    {
                        "capital_type": row.get("capital_type", 0),
                        "net_flow": row["net_flow"],
                        "amount_ratio": row["amount_ratio"],
                        "timestamp": row.get("timestamp", ""),
                    }
                )

        # 总资金流汇总
        total_net_flow = transaction_data["net_flow"].sum()
        total_flow_ratio = transaction_data["net_flow"].mean() if len(transaction_data) > 0 else 0.0

        # 融资融券分析
        margin_analysis = {}
        if margin_data is not None and not margin_data.empty:
            margin_analysis = self._analyze_margin_data(margin_data)

        # 大宗交易分析
        block_trade_analysis = {}
        if block_trade_data is not None and not block_trade_data.empty:
            block_trade_analysis = self._analyze_block_trade_data(block_trade_data)

        # 沪深港通分析
        hsgt_analysis = {}
        if hsgt_data is not None and not hsgt_data.empty:
            hsgt_analysis = self._analyze_hsgt_data(hsgt_data)

        return {
            "large_order_flow": large_order_flow,
            "total_flow": {"net_flow": total_net_flow, "flow_ratio": total_flow_ratio},
            "margin_analysis": margin_analysis,
            "block_trade_analysis": block_trade_analysis,
            "hsgt_analysis": hsgt_analysis,
        }

    def _analyze_margin_data(self, margin_data: pd.DataFrame) -> Dict:
        """分析融资融券数据"""
        try:
            # 融资融券余额变化
            if "rzye" in margin_data.columns and "rqye" in margin_data.columns:
                latest_margin_balance = margin_data.iloc[-1]["rzye"] + margin_data.iloc[-1]["rqye"]
                margin_change = latest_margin_balance - (margin_data.iloc[0]["rzye"] + margin_data.iloc[0]["rqye"])

                return {
                    "latest_balance": latest_margin_balance,
                    "balance_change": margin_change,
                    "trend": "增长" if margin_change > 0 else "下降",
                }
        except Exception as e:
            logger.warning(f"融资融券数据分析失败: {e}")

        return {"error": "数据分析失败"}

    def _analyze_block_trade_data(self, block_trade_data: pd.DataFrame) -> Dict:
        """分析大宗交易数据"""
        try:
            if "discount_rate" in block_trade_data.columns:
                avg_discount = block_trade_data["discount_rate"].mean()
                discount_trades = len(block_trade_data[block_trade_data["discount_rate"] < 0])

                return {
                    "avg_discount_rate": avg_discount,
                    "discount_trade_count": discount_trades,
                    "total_trades": len(block_trade_data),
                }
        except Exception as e:
            logger.warning(f"大宗交易数据分析失败: {e}")

        return {"error": "数据分析失败"}

    def _analyze_hsgt_data(self, hsgt_data: pd.DataFrame) -> Dict:
        """分析沪深港通数据"""
        try:
            if "net_amount" in hsgt_data.columns:
                total_net_flow = hsgt_data["net_amount"].sum()
                flow_trend = "净流入" if total_net_flow > 0 else "净流出"

                return {"total_net_flow": total_net_flow, "flow_trend": flow_trend, "trading_days": len(hsgt_data)}
        except Exception as e:
            logger.warning(f"沪深港通数据分析失败: {e}")

        return {"error": "数据分析失败"}
