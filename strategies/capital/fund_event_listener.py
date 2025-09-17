import asyncio
import logging
from collections import deque
from collections.abc import Callable
from datetime import datetime
from typing import Any


class FundEventListener:
    """资金行为事件监听器，负责监控和检测市场中的异常资金行为。"""

    def __init__(self, fund_behavior_analyzer=None):
        """
        初始化资金行为事件监听器。

        Args:
            fund_behavior_analyzer: 资金行为分析器实例（可选）
        """
        self.logger = logging.getLogger(__name__)
        self.fund_behavior_analyzer = fund_behavior_analyzer
        self.event_handlers: list[Callable[[dict[str, Any]], None]] = []
        self.event_queue: deque = deque(maxlen=1000)  # 限制队列大小，防止内存溢出
        self.events = self.event_queue  # 向后兼容性：events属性作为event_queue的别名
        self.last_event_time: datetime | None = None
        self.event_count: int = 0

        # 配置事件检测阈值
        self.thresholds = {
            "large_order": 1_000_000,  # 大单金额阈值 (元)
            "margin_change": 0.2,  # 融资融券变化率阈值
            "block_trade_discount": 0.05,  # 大宗交易折价率阈值
            "foreign_flow": 100_000_000,  # 外资单日净流入阈值 (元)
        }

    def monitor_capital_events(self, market_data: dict[str, Any]) -> list[dict[str, Any]]:
        """
        监控资金事件。

        Args:
            market_data (Dict[str, Any]): 市场数据，包含交易、融资融券、大宗交易等信息。

        Returns:
            List[Dict[str, Any]]: 检测到的事件列表。
        """
        detected_events = []

        # 1. 检测大单异常
        large_order_events = self._detect_large_order_anomalies(market_data.get("transactions", []))
        detected_events.extend(large_order_events)

        # 2. 检测融资融券异常
        margin_events = self._detect_margin_anomalies(market_data.get("margin_data", {}))
        detected_events.extend(margin_events)

        # 3. 检测大宗交易异常
        block_trade_events = self._detect_block_trade_anomalies(market_data.get("block_trades", []))
        detected_events.extend(block_trade_events)

        # 4. 检测外资流向异常
        foreign_flow_events = self._detect_foreign_flow_anomalies(
            market_data.get("north_south_flow", {})
        )
        detected_events.extend(foreign_flow_events)

        # 5. 处理所有检测到的事件（同步处理）
        for event in detected_events:
            self._process_event_sync(event)

        return detected_events

    def _detect_large_order_anomalies(
        self, transactions: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """检测大单交易异常。"""
        events = []
        for tx in transactions:
            if abs(tx.get("amount", 0)) > self.thresholds["large_order"]:
                events.append(
                    {
                        "event_type": "large_order_anomaly",
                        "severity": "high"
                        if abs(tx["amount"]) > self.thresholds["large_order"] * 2
                        else "medium",
                        "details": tx,
                        "timestamp": datetime.now(),
                        "event_id": f"LO_{int(datetime.now().timestamp())}_{len(events)}",
                    }
                )
        return events

    def _detect_margin_anomalies(self, margin_data: dict[str, Any]) -> list[dict[str, Any]]:
        """检测融资融券余额异常变化。"""
        events = []
        prev_balance = margin_data.get("previous_balance", 0)
        current_balance = margin_data.get("current_balance", 0)
        if prev_balance > 0:
            change_rate = (current_balance - prev_balance) / prev_balance
            if abs(change_rate) > self.thresholds["margin_change"]:
                events.append(
                    {
                        "event_type": "margin_alert",
                        "severity": "high"
                        if abs(change_rate) > self.thresholds["margin_change"] * 1.5
                        else "medium",
                        "details": margin_data,
                        "timestamp": datetime.now(),
                        "event_id": f"MG_{int(datetime.now().timestamp())}_{len(events)}",
                    }
                )
        return events

    def _detect_block_trade_anomalies(
        self, block_trades: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """检测大宗交易折价/溢价异常。"""
        events = []
        for trade in block_trades:
            discount_rate = trade.get("discount_rate", 0)
            if abs(discount_rate) > self.thresholds["block_trade_discount"]:
                events.append(
                    {
                        "event_type": "block_trade_impact",
                        "severity": "high"
                        if abs(discount_rate) > self.thresholds["block_trade_discount"] * 2
                        else "medium",
                        "details": trade,
                        "timestamp": datetime.now(),
                        "event_id": f"BT_{int(datetime.now().timestamp())}_{len(events)}",
                    }
                )
        return events

    def _detect_foreign_flow_anomalies(self, flow_data: dict[str, Any]) -> list[dict[str, Any]]:
        """检测沪深港通资金流向异常。"""
        events = []
        net_flow = flow_data.get("northbound_net", 0) + flow_data.get("southbound_net", 0)
        if abs(net_flow) > self.thresholds["foreign_flow"]:
            events.append(
                {
                    "event_type": "foreign_flow_alert",
                    "severity": "high"
                    if abs(net_flow) > self.thresholds["foreign_flow"] * 1.5
                    else "medium",
                    "details": flow_data,
                    "timestamp": datetime.now(),
                    "event_id": f"FF_{int(datetime.now().timestamp())}_{len(events)}",
                }
            )
        return events

    def _process_event_sync(self, event: dict[str, Any]):
        """
        同步处理单个事件：记录、入队、通知处理器。

        Args:
            event (Dict[str, Any]): 事件数据。
        """
        try:
            # 更新统计信息
            self.event_count += 1
            self.last_event_time = event["timestamp"]
            self.event_queue.append(event)

            # 通知所有注册的处理器（仅同步处理器）
            for handler in self.event_handlers:
                try:
                    if not asyncio.iscoroutinefunction(handler):
                        handler(event)
                    else:
                        self.logger.warning(f"跳过异步处理器在同步处理中: {event['event_type']}")
                except Exception as e:
                    self.logger.error(f"事件处理器执行失败: {e}", exc_info=True)

            self.logger.info(f"资金事件已处理: {event['event_type']} (ID: {event['event_id']})")

        except Exception as e:
            self.logger.error(f"处理事件时发生错误: {e}", exc_info=True)

    async def _process_event(self, event: dict[str, Any]):
        """
        异步处理单个事件：记录、入队、通知处理器。

        Args:
            event (Dict[str, Any]): 事件数据。
        """
        try:
            # 更新统计信息
            self.event_count += 1
            self.last_event_time = event["timestamp"]
            self.event_queue.append(event)

            # 通知所有注册的处理器
            for handler in self.event_handlers:
                try:
                    if asyncio.iscoroutinefunction(handler):
                        await handler(event)
                    else:
                        handler(event)
                except Exception as e:
                    self.logger.error(f"事件处理器执行失败: {e}", exc_info=True)

            self.logger.info(f"资金事件已处理: {event['event_type']} (ID: {event['event_id']})")

        except Exception as e:
            self.logger.error(f"处理事件时发生错误: {e}", exc_info=True)

    def register_event_handler(self, handler: Callable[[dict[str, Any]], None]):
        """
        注册一个事件处理器。

        Args:
            handler (Callable): 处理函数，接收一个事件字典作为参数。
        """
        self.event_handlers.append(handler)

    def get_recent_events(self, limit: int = 10) -> list[dict[str, Any]]:
        """
        获取最近的事件列表。

        Args:
            limit (int): 返回事件的最大数量。

        Returns:
            List[Dict[str, Any]]: 最近的事件列表。
        """
        return list(self.event_queue)[-limit:]

    def get_event_summary(self) -> dict[str, Any]:
        """
        获取事件统计摘要。

        Returns:
            Dict[str, Any]: 包含事件总数、最后事件时间、事件类型分布和严重程度分布的摘要。
        """
        if not self.event_queue:
            return {
                "total_events": 0,
                "last_event_time": None,
                "event_type_distribution": {},
                "severity_distribution": {},
            }

        event_types = {}
        severities = {}
        for event in self.event_queue:
            et = event["event_type"]
            sev = event["severity"]
            event_types[et] = event_types.get(et, 0) + 1
            severities[sev] = severities.get(sev, 0) + 1

        return {
            "total_events": len(self.event_queue),
            "last_event_time": self.last_event_time.isoformat() if self.last_event_time else None,
            "event_type_distribution": event_types,
            "severity_distribution": severities,
        }

    # 为兼容异步框架提供的启动/停止接口
    async def start_monitoring(self):
        """启动监控（占位方法，实际监控由外部调用 `monitor_capital_events` 触发）。"""
        self.logger.info("资金事件监听器已启动。")

    async def stop_monitoring(self):
        """停止监控（占位方法）。"""
        self.logger.info("资金事件监听器已停止。")
