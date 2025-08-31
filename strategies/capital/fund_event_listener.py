"""
资金行为事件监听器
负责监听资金异常行为并触发相应策略调整
"""

import logging

from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional

import pandas as pd

from core.audit import AuditLogger
from strategies.fund_behavior_analyzer import FundBehaviorAnalyzer

logger = logging.getLogger("FundEventListener")


class FundEventListener:
    """
    资金行为事件监听器

    职责：
    1. 实时监控资金异常行为
    2. 触发事件驱动的策略调整
    3. 维护资金行为事件队列
    """

    def __init__(
        self, fund_analyzer: Optional[FundBehaviorAnalyzer] = None, event_handlers: Optional[Dict[str, Callable]] = None
    ):
        """
        初始化资金事件监听器

        Args:
            fund_analyzer: 资金行为分析器实例
            event_handlers: 事件处理函数字典
        """
        self.fund_analyzer = fund_analyzer or FundBehaviorAnalyzer()
        self.event_handlers = event_handlers or {}
        self.audit_logger = AuditLogger("fund_events")

        # 事件阈值配置
        self.thresholds = {
            "large_order_ratio": 0.05,  # 大单占比阈值
            "margin_expansion": 2.0,  # 融资扩张倍数
            "block_trade_discount": 0.1,  # 大宗折价阈值
            "foreign_flow_threshold": 1e8,  # 外资流入阈值(亿元)
        }

        # 事件队列
        self.event_queue: List[Dict] = []
        self.event_count = 0
        self.last_event_time = None

    def monitor_capital_events(
        self,
        transaction_data: pd.DataFrame,
        margin_data: Optional[pd.DataFrame] = None,
        block_trade_data: Optional[pd.DataFrame] = None,
        hsgt_data: Optional[pd.DataFrame] = None,
    ) -> List[Dict]:
        """
        监控资金行为事件

        Args:
            transaction_data: 交易数据
            margin_data: 融资融券数据
            block_trade_data: 大宗交易数据
            hsgt_data: 沪深港通数据

        Returns:
            触发的事件列表
        """
        events = []

        try:
            # 分析资金流向
            fund_analysis = self.fund_analyzer.identify_capital_flow(
                transaction_data, margin_data, block_trade_data, hsgt_data
            )

            # 检测异常事件
            events.extend(self._detect_large_order_events(fund_analysis))
            events.extend(self._detect_margin_events(fund_analysis))
            events.extend(self._detect_block_trade_events(fund_analysis))
            events.extend(self._detect_foreign_flow_events(fund_analysis))

            # 记录审计日志
            for event in events:
                self.audit_logger.log_event(
                    event_type="fund_behavior_event", event_data=event, timestamp=datetime.now()
                )

            # 触发事件处理
            self._process_events(events)

        except Exception as e:
            logger.error(f"监控资金事件时发生错误: {e}")

        return events

    def _detect_large_order_events(self, fund_analysis: Dict) -> List[Dict]:
        """检测大单异常事件"""
        events = []

        large_orders = fund_analysis.get("large_order_flow", [])
        for order in large_orders:
            if order.get("amount_ratio", 0) > self.thresholds["large_order_ratio"]:
                event = {
                    "event_type": "large_order_anomaly",
                    "severity": "high" if order["amount_ratio"] > 0.1 else "medium",
                    "details": {
                        "capital_type": self.fund_analyzer.capital_types.get(order.get("capital_type", 0), "未知"),
                        "amount_ratio": order["amount_ratio"],
                        "net_flow": order["net_flow"],
                        "timestamp": order.get("timestamp", ""),
                    },
                    "trigger_action": self._determine_action_for_large_order(order),
                }
                events.append(event)

        return events

    def _detect_margin_events(self, fund_analysis: Dict) -> List[Dict]:
        """检测融资融券异常事件"""
        events = []

        margin_analysis = fund_analysis.get("margin_analysis", {})
        if margin_analysis:
            balance_change = margin_analysis.get("balance_change", 0)
            if abs(balance_change) > self.thresholds["margin_expansion"]:
                event = {
                    "event_type": "margin_expansion_anomaly",
                    "severity": "high" if abs(balance_change) > 5 else "medium",
                    "details": {"balance_change": balance_change, "trend": margin_analysis.get("trend", "未知")},
                    "trigger_action": "reduce_leverage" if balance_change > 0 else "increase_caution",
                }
                events.append(event)

        return events

    def _detect_block_trade_events(self, fund_analysis: Dict) -> List[Dict]:
        """检测大宗交易异常事件"""
        events = []

        block_analysis = fund_analysis.get("block_trade_analysis", {})
        if block_analysis:
            avg_discount = block_analysis.get("avg_discount_rate", 0)
            if avg_discount < -self.thresholds["block_trade_discount"]:
                event = {
                    "event_type": "block_trade_discount_anomaly",
                    "severity": "high" if avg_discount < -0.15 else "medium",
                    "details": {
                        "avg_discount_rate": avg_discount,
                        "discount_trades": block_analysis.get("discount_trade_count", 0),
                        "total_trades": block_analysis.get("total_trades", 0),
                    },
                    "trigger_action": "reduce_position",
                }
                events.append(event)

        return events

    def _detect_foreign_flow_events(self, fund_analysis: Dict) -> List[Dict]:
        """检测外资流向异常事件"""
        events = []

        hsgt_analysis = fund_analysis.get("hsgt_analysis", {})
        if hsgt_analysis:
            total_flow = hsgt_analysis.get("total_net_flow", 0)
            if abs(total_flow) > self.thresholds["foreign_flow_threshold"]:
                event = {
                    "event_type": "foreign_flow_anomaly",
                    "severity": "high" if abs(total_flow) > 5e8 else "medium",
                    "details": {
                        "total_net_flow": total_flow,
                        "flow_trend": "大幅流入" if total_flow > 0 else "大幅流出",
                    },
                    "trigger_action": "adjust_sector_weights",
                }
                events.append(event)

        return events

    def _determine_action_for_large_order(self, order: Dict) -> str:
        """根据大单特征确定触发动作"""
        capital_type = order.get("capital_type", 0)
        net_flow = order.get("net_flow", 0)

        # 机构资金大单
        if capital_type == 2:
            return "follow_institutional" if net_flow > 0 else "reduce_exposure"

        # 游资资金大单
        elif capital_type == 1:
            return "monitor_speculation" if net_flow > 0 else "avoid_chasing"

    def _determine_action_for_large_order(self, order: Dict) -> str:
        """根据大单特征确定触发动作"""
        capital_type = order.get("capital_type", 0)
        net_flow = order.get("net_flow", 0)

        # 机构资金大单
        if capital_type == 2:
            return "follow_institutional" if net_flow > 0 else "reduce_exposure"

        # 游资资金大单
        elif capital_type == 1:
            return "monitor_speculation" if net_flow > 0 else "avoid_chasing"

        # 外资大单
        elif capital_type == 3:
            return "follow_foreign_trend" if net_flow > 0 else "defensive_mode"

        else:
            return "monitor_closely"

    async def start_monitoring(self):
        """启动资金事件监控（兼容接口）"""
        logger.info("资金事件监控已启动（兼容模式）")

    async def stop_monitoring(self):
        """停止资金事件监控"""
        logger.info("资金事件监控已停止")

    def _process_events(self, events: List[Dict]):
        """处理触发的事件"""
        self.event_count += len(events)
        self.last_event_time = datetime.now()

        for event in events:
            event_type = event["event_type"]

            # 调用注册的事件处理器
            if event_type in self.event_handlers:
                try:
                    self.event_handlers[event_type](event)
                except Exception as e:
                    logger.error(f"处理事件 {event_type} 时发生错误: {e}")

            # 加入事件队列
            self.event_queue.append({"timestamp": datetime.now(), "event": event})

            # 保持队列大小限制
            if len(self.event_queue) > 1000:
                self.event_queue = self.event_queue[-500:]

    def register_event_handler(self, event_type: str, handler: Callable):
        """注册事件处理器"""
        self.event_handlers[event_type] = handler
        logger.info(f"已注册事件处理器: {event_type}")

    def get_recent_events(self, hours: int = 24) -> List[Dict]:
        """获取最近的事件"""
        cutoff_time = datetime.now() - timedelta(hours=hours)
        return [item for item in self.event_queue if item["timestamp"] > cutoff_time]

    def get_event_summary(self) -> Dict:
        """获取事件统计摘要"""
        recent_events = self.get_recent_events(24)

        summary = {
            "total_events": len(recent_events),
            "event_types": {},
            "severity_distribution": {"high": 0, "medium": 0, "low": 0},
            "latest_timestamp": None,
        }

        for item in recent_events:
            event = item["event"]
            event_type = event["event_type"]
            severity = event["severity"]

            summary["event_types"][event_type] = summary["event_types"].get(event_type, 0) + 1
            summary["severity_distribution"][severity] += 1

            if not summary["latest_timestamp"] or item["timestamp"] > summary["latest_timestamp"]:
                summary["latest_timestamp"] = item["timestamp"]

        return summary
