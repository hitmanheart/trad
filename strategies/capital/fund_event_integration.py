"""
资金行为事件与训练协调器集成模块
实现资金事件到训练任务的自动触发和联动
"""

import logging

from datetime import datetime
from typing import Dict

from ..fund_behavior_analyzer import FundBehaviorAnalyzer
from .event_response_templates import EventResponseManager
from .fund_event_listener import FundEventListener


class FundEventIntegration:
    """
    资金行为事件与训练协调器集成器
    实现资金事件到训练任务的自动触发
    """

    def __init__(self, training_coordinator):
        self.training_coordinator = training_coordinator
        self.event_listener = FundEventListener()
        self.response_manager = EventResponseManager()
        self.behavior_analyzer = FundBehaviorAnalyzer()
        self.logger = logging.getLogger(__name__)

        # 事件到训练任务的映射
        self.event_task_mapping = {
            "large_order_anomaly": "fund_behavior_training",
            "margin_expansion_anomaly": "margin_analysis_training",
            "block_trade_discount_anomaly": "block_trade_training",
            "foreign_flow_anomaly": "foreign_capital_training",
        }

    async def start_event_monitoring(self):
        """启动资金事件监控"""
        self.logger.info("启动资金行为事件监控...")

        # 设置事件回调
        self.event_listener.on_event_detected = self._handle_fund_event

        # 启动监听
        await self.event_listener.start_monitoring()

    async def _handle_fund_event(self, event_data: Dict):
        """处理资金事件"""
        try:
            event_type = event_data.get("event_type")
            severity = event_data.get("severity", "medium")

            self.logger.info(f"检测到资金事件: {event_type}, 严重程度: {severity}")

            # 获取响应策略
            response_plan = self.response_manager.generate_response_plan([event_data])

            # 触发相应的训练任务
            await self._trigger_training_task(event_data, response_plan)

            # 记录审计日志
            await self._log_event_audit(event_data, response_plan)

        except Exception as e:
            self.logger.error(f"处理资金事件失败: {e}")

    async def _trigger_training_task(self, event_data: Dict, response_plan: Dict):
        """触发训练任务"""
        event_type = event_data.get("event_type")

        # 获取对应的训练任务类型
        task_type = self.event_task_mapping.get(event_type)
        if not task_type:
            self.logger.warning(f"未找到事件类型 {event_type} 对应的训练任务")
            return

        # 准备训练参数
        training_params = {
            "event_triggered": True,
            "event_type": event_type,
            "response_plan": response_plan,
            "event_data": event_data,
            "priority": "high" if event_data.get("severity") == "high" else "medium",
            "analysis_period": self._get_analysis_period(event_type),
        }

        # 添加事件特定的参数
        if event_type == "large_order_anomaly":
            training_params.update(
                {
                    "order_threshold": event_data.get("threshold", 1000000),
                    "sector_focus": event_data.get("sector", "all"),
                }
            )
        elif event_type == "margin_expansion_anomaly":
            training_params.update(
                {
                    "margin_change_threshold": event_data.get("change_ratio", 0.2),
                    "market_cap_filter": event_data.get("market_cap", "large"),
                }
            )
        elif event_type == "block_trade_discount_anomaly":
            training_params.update(
                {
                    "discount_threshold": event_data.get("discount_rate", 0.05),
                    "volume_threshold": event_data.get("volume", 1000000),
                }
            )
        elif event_type == "foreign_flow_anomaly":
            training_params.update(
                {
                    "flow_direction": event_data.get("flow_direction", "inflow"),
                    "sector_weights": response_plan.get("parameters", {}).get("sector_adjustments", {}),
                }
            )

        # 创建训练任务
        task = {
            "task_type": task_type,
            "parameters": training_params,
            "priority": training_params["priority"],
            "created_at": datetime.now(),
            "event_id": event_data.get("event_id"),
        }

        # 添加到训练队列
        if hasattr(self.training_coordinator, "schedule_immediate_training"):
            await self.training_coordinator.schedule_immediate_training(task)
        else:
            # 兼容旧版本
            await self._fallback_schedule_training(task)

        self.logger.info(f"已调度资金行为训练任务: {task_type}")

    def _get_analysis_period(self, event_type: str) -> int:
        """获取分析周期"""
        period_mapping = {
            "large_order_anomaly": 3,
            "margin_expansion_anomaly": 5,
            "block_trade_discount_anomaly": 7,
            "foreign_flow_anomaly": 10,
        }
        return period_mapping.get(event_type, 5)

    async def _fallback_schedule_training(self, task: Dict):
        """回退调度方法"""
        # 如果没有schedule_immediate_training方法，使用标准调度
        if hasattr(self.training_coordinator, "schedule_training"):
            self.training_coordinator.schedule_training(
                task_type=task["task_type"], parameters=task["parameters"], priority=task["priority"]
            )

    async def _log_event_audit(self, event_data: Dict, response_plan: Dict):
        """记录事件审计日志"""
        audit_entry = {
            "stage": "fund_event_integration",
            "timestamp": datetime.now().isoformat(),
            "event_type": event_data.get("event_type"),
            "severity": event_data.get("severity"),
            "response_action": response_plan.get("primary_action"),
            "parameters": response_plan.get("parameters", {}),
            "trace_id": event_data.get("event_id"),
        }

        # 使用训练协调器的审计系统
        if hasattr(self.training_coordinator, "log_audit"):
            await self.training_coordinator.log_audit(audit_entry)
        else:
            # 独立记录
            self.logger.info(f"资金事件审计: {audit_entry}")

    def get_event_summary(self) -> Dict:
        """获取事件摘要"""
        return {
            "total_events": getattr(self.event_listener, "event_count", 0),
            "last_event": getattr(self.event_listener, "last_event_time", None),
            "event_types": list(self.event_task_mapping.keys()),
        }

    async def validate_integration(self) -> bool:
        """验证集成状态"""
        try:
            # 检查训练协调器
            if not self.training_coordinator:
                return False

            # 检查事件监听器
            if not self.event_listener:
                return False

            # 检查响应管理器
            if not self.response_manager:
                return False

            # 检查事件映射
            return bool(self.event_task_mapping)

        except Exception as e:
            self.logger.error(f"集成验证失败: {e}")
            return False
