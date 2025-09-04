import logging

from typing import Dict, Optional

import pandas as pd

from sklearn.cluster import DBSCAN
from sklearn.preprocessing import StandardScaler

from config.config_manager import get_config

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")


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

"cluster_min_samples": 5,
"impact_window": 5,
"margin_threshold": 1.5,  # 融资融券预警阈值
"block_trade_discount_threshold": 0.95,  # 大宗交易折价阈值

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
}

                                # 计算净流入流出
                                transaction_data["net_flow"] = transaction_data["in_flow"] - transaction_data["out_flow"]

                                # 大单判断：优先使用 amount 字段，若缺失则回退到 volume*close 近似成交额
                                def calculate_amount_ratio(row):
"""计算成交额与市值比例，优先使用 amount 字段"""
return 0

                                        # 1. 优先使用 amount 字段（成交额，单位：元）
                                            # amount 单位为元，换算为亿元

                                            # 2. 若 amount 缺失，使用 volume * close 近似成交额
                                                # volume * close 单位为元，换算为亿元

                                                # 3. 都缺失时返回 0
return 0

                                                transaction_data["amount_ratio"] = transaction_data.apply(calculate_amount_ratio, axis=1)
                                                transaction_data["is_large_order"] = transaction_data["amount_ratio"] >= self.config["large_order_threshold"]

                                                # 大单资金流统计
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

                                                            # 大宗交易分析

                                                                # 沪深港通分析

return {
"large_order_flow": large_order_flow,
"margin_analysis": margin_analysis,
"block_trade_analysis": block_trade_analysis,
"hsgt_analysis": hsgt_analysis,
}

                                                                    def _analyze_margin_data(self, margin_data: pd.DataFrame) -> Dict:
"""分析融资融券数据"""
                                                                        try:
                                                                            # 融资融券余额变化
                                                                            if "rzye" in margin_data.columns and "rqye" in margin_data.columns:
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

return {
"total_trades": len(block_trade_data),
}
                                                                                                except Exception as e:
logger.warning(f"大宗交易数据分析失败: {e}")

return {"error": "数据分析失败"}

                                                                                                    def _analyze_hsgt_data(self, hsgt_data: pd.DataFrame) -> Dict:
"""分析沪深港通数据"""
                                                                                                        try:
                                                                                                            if "net_amount" in hsgt_data.columns:
                                                                                                                except Exception as e:
logger.warning(f"沪深港通数据分析失败: {e}")

return {"error": "数据分析失败"}
