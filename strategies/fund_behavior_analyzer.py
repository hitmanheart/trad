import logging

from typing import Dict, Optional

import pandas as pd

from sklearn.cluster import DBSCAN
from sklearn.preprocessing import StandardScaler

from config.config_manager import ConfigManager

# 配置日志
logger = logging.getLogger(__name__)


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
        # 获取配置管理器实例
        config_manager = ConfigManager()
        full_config = config_manager.get_config()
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
        self.cluster_model = DBSCAN(eps=self.config["cluster_eps"], min_samples=self.config["cluster_min_samples"])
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
        margin_data: Optional[pd.DataFrame] = None,
        block_trade_data: Optional[pd.DataFrame] = None,
        hsgt_data: Optional[pd.DataFrame] = None,
    ) -> Dict:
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
            transaction_data["net_flow"] = transaction_data["in_flow"] - transaction_data["out_flow"]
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
        transaction_data["is_large_order"] = transaction_data["amount_ratio"] >= self.config["large_order_threshold"]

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
        block_trade_analysis = self._analyze_block_trade_data(block_trade_data) if block_trade_data is not None else {}
        hsgt_analysis = self._analyze_hsgt_data(hsgt_data) if hsgt_data is not None else {}

        return {
            "large_order_flow": large_order_flow,
            "margin_analysis": margin_analysis,
            "block_trade_analysis": block_trade_analysis,
            "hsgt_analysis": hsgt_analysis,
        }

    def _analyze_margin_data(self, margin_data: pd.DataFrame) -> Dict:
        """分析融资融券数据"""
        try:
            if "rzye" in margin_data.columns and "rqye" in margin_data.columns:
                latest_margin_balance = margin_data["rzye"].iloc[-1] + margin_data["rqye"].iloc[-1]
                margin_change = latest_margin_balance - (margin_data["rzye"].iloc[-2] + margin_data["rqye"].iloc[-2])
                return {
                    "latest_balance": latest_margin_balance,
                    "balance_change": margin_change,
                    "trend": "增长" if margin_change > 0 else "下降",
                }
            return {}
        except Exception as e:
            logger.warning(f"融资融券数据分析失败: {e}")
            return {"error": "数据分析失败"}

    def _analyze_block_trade_data(self, block_trade_data: pd.DataFrame) -> Dict:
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

    def _analyze_hsgt_data(self, hsgt_data: pd.DataFrame) -> Dict:
        """分析沪深港通数据"""
        try:
            if "net_amount" in hsgt_data.columns:
                net_inflow = hsgt_data["net_amount"].sum()
                return {"net_inflow": net_inflow}
            return {}
        except Exception as e:
            logger.warning(f"沪深港通数据分析失败: {e}")
            return {"error": "数据分析失败"}
