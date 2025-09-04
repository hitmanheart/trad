"""
资金行为事件与训练协调器集成模块
实现资金事件到训练任务的自动触发和联动
"""

import logging

from datetime import datetime
from typing import Any, Dict

# 假设这些模块存在于正确的路径下
# from strategies.capital.fund_event_listener import FundEventListener
# from strategies.capital.event_response_templates import EventResponseManager
# from strategies.fund_behavior_analyzer import FundBehaviorAnalyzer
# from core.training_coordinator import TrainingCoordinator # 假设的路径


# --- Mocks for standalone execution ---
# 在实际环境中，应删除这些Mock类并使用真实导入
class MockFundEventListener:
    def __init__(self):
        self.on_event_detected = None
        self.event_count = 0
        self.last_event_time = None

    async def start_monitoring(self):
        self.logger.info("Mock Event Listener started monitoring.")
        pass


class MockEventResponseManager:
    def get_response_plan(self, event_type: str, severity: str) -> Dict[str, Any]:
        return {"primary_action": "default_action", "parameters": {}}


class MockFundBehaviorAnalyzer:
    pass


class MockTrainingCoordinator:
    def __init__(self):
        self.logger = logging.getLogger(__name__)

    def log_audit(self, entry: Dict[str, Any]):
        self.logger.info(f"AUDIT: {entry}")

    async def schedule_immediate_training(self, task: Dict[str, Any]):
        self.logger.info(f"SCHEDULED (immediate): {task}")
        pass

    def schedule_training(self, task_type: str, parameters: Dict[str, Any]):
        self.logger.info(f"SCHEDULED (fallback): {task_type} with params {parameters}")
        pass


# --- End Mocks ---


class FundEventIntegration:
    """
    资金行为事件与训练协调器集成器
    实现资金事件到训练任务的自动触发
    """

    def __init__(self, training_coordinator: Any):
        """
        初始化集成器。

        Args:
            training_coordinator: 训练协调器实例。
        """
        if not training_coordinator:
            raise ValueError("TrainingCoordinator instance is required.")

        self.training_coordinator = training_coordinator
        # 在实际应用中，请替换为真实的类
        self.event_listener = MockFundEventListener()
        self.response_manager = MockEventResponseManager()
        self.behavior_analyzer = MockFundBehaviorAnalyzer()
        self.logger = logging.getLogger(__name__)

        # 事件到训练任务的映射
        self.event_task_mapping = {
            "large_order_anomaly": "fund_behavior_training",
            "margin_expansion_anomaly": "margin_analysis_training",
            "block_trade_discount_anomaly": "block_trade_training",
            "foreign_flow_anomaly": "foreign_capital_training",
        }

        # 设置事件回调
        self.event_listener.on_event_detected = self._handle_fund_event

    async def start_event_monitoring(self):
        """启动资金事件监控"""
        self.logger.info("启动资金行为事件监控...")
        await self.event_listener.start_monitoring()

    async def _handle_fund_event(self, event_data: Dict[str, Any]):
        """
        处理检测到的资金事件。
        1. 获取响应策略。
        2. 触发相应的训练任务。
        3. 记录审计日志。
        """
        self.logger.info(f"接收到资金事件: {event_data.get('event_type')}")
        try:
            event_type = event_data.get("event_type")
            severity = event_data.get("severity", "low")

            if not event_type:
                self.logger.error("事件数据中缺少 'event_type'")
                return

            response_plan = self.response_manager.get_response_plan(event_type, severity)
            self.logger.debug(f"为事件 '{event_type}' 获取响应计划: {response_plan}")

            await self._trigger_training_task(event_data, response_plan)
            await self._log_event_audit(event_data, response_plan)

        except Exception as e:
            self.logger.error(f"处理资金事件失败: {e}", exc_info=True)

    def _get_analysis_period(self, event_type: str) -> int:
        """根据事件类型获取分析周期"""
        periods = {
            "large_order_anomaly": 3,
            "margin_expansion_anomaly": 5,
            "block_trade_discount_anomaly": 7,
            "foreign_flow_anomaly": 10,
        }
        return periods.get(event_type, 3)

    async def _trigger_training_task(self, event_data: Dict[str, Any], response_plan: Dict[str, Any]):
        """根据事件和响应计划触发训练任务"""
        event_type = event_data.get("event_type")
        task_type = self.event_task_mapping.get(event_type)

        if not task_type:
            self.logger.warning(f"未找到事件类型 '{event_type}' 对应的训练任务")
            return

        training_params = {
            "event_triggered": True,
            "event_type": event_type,
            "response_plan": response_plan,
            "event_data": event_data,
            "priority": "high" if event_data.get("severity") == "high" else "medium",
            "analysis_period": self._get_analysis_period(event_type),
        }

        # 添加特定于事件的参数
        param_updaters = {
            "large_order_anomaly": {"order_threshold": 1000000, "sector_focus": "all"},
            "margin_expansion_anomaly": {"margin_change_threshold": 0.2, "market_cap_filter": "large"},
            "block_trade_discount_anomaly": {"discount_threshold": 0.05, "volume_threshold": 1000000},
            "foreign_flow_anomaly": {"flow_direction": "inflow", "sector_weights": {}},
        }

        if event_type in param_updaters:
            update_data = param_updaters[event_type]
            if event_type == "foreign_flow_anomaly":
                update_data["sector_weights"] = response_plan.get("parameters", {}).get("sector_adjustments", {})

            # 使用事件数据覆盖默认值
            for key in update_data:
                if key in event_data:
                    update_data[key] = event_data[key]
            training_params.update(update_data)

        task = {
            "task_type": task_type,
            "parameters": training_params,
            "priority": training_params["priority"],
            "created_at": datetime.now(),
            "event_id": event_data.get("event_id"),
        }

        if hasattr(self.training_coordinator, "schedule_immediate_training"):
            await self.training_coordinator.schedule_immediate_training(task)
        else:
            await self._fallback_schedule_training(task)

        self.logger.info(f"已调度资金行为训练任务: {task_type} (Event ID: {task.get('event_id')})")

    async def _fallback_schedule_training(self, task: Dict[str, Any]):
        """为旧版协调器提供回退调度方法"""
        self.logger.warning("使用回退训练调度方法。")
        if hasattr(self.training_coordinator, "schedule_training"):
            self.training_coordinator.schedule_training(task_type=task["task_type"], parameters=task["parameters"])
        else:
            self.logger.error("训练协调器缺少有效的调度方法。")

    async def _log_event_audit(self, event_data: Dict[str, Any], response_plan: Dict[str, Any]):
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

        if hasattr(self.training_coordinator, "log_audit"):
            self.training_coordinator.log_audit(audit_entry)
        else:
            self.logger.info(f"资金事件审计: {audit_entry}")

    def get_event_summary(self) -> Dict[str, Any]:
        """获取事件摘要"""
        return {
            "total_events": getattr(self.event_listener, "event_count", 0),
            "last_event_time": getattr(self.event_listener, "last_event_time", None),
            "event_types": list(self.event_task_mapping.keys()),
        }

    async def validate_integration(self) -> bool:
        """验证集成状态，确保所有关键组件都已正确设置"""
        try:
            if not all(
                [self.training_coordinator, self.event_listener, self.response_manager, self.event_task_mapping]
            ):
                self.logger.error("集成验证失败: 一个或多个关键组件未初始化。")
                return False

            self.logger.info("集成验证成功。")
            return True

        except Exception as e:
            self.logger.error(f"集成验证时发生意外错误: {e}", exc_info=True)
            return False
