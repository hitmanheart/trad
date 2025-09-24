from typing import Any

from news.training_coordinator import TrainingCoordinator
from strategies.capital.fund_event_listener import FundEventListener


class EventResponseManager:
    """事件响应管理器，提供事件响应计划"""
    
    def __init__(self):
        self.response_plans = {
            "large_order_anomaly": {
                "primary_action": "trigger_training",
                "parameters": {"priority": "high", "model_type": "fund_behavior"}
            },
            "margin_alert": {
                "primary_action": "trigger_training", 
                "parameters": {"priority": "medium", "model_type": "margin_risk"}
            },
            "block_trade_impact": {
                "primary_action": "trigger_training",
                "parameters": {"priority": "high", "model_type": "block_trade_analysis"}
            }
        }
    
    def get_response_plan(self, event_type: str, severity: str = "info") -> dict[str, Any] | None:
        """获取事件响应计划"""
        plan = self.response_plans.get(event_type)
        if plan and severity in ["high", "critical"]:
            # 高严重级别事件提升优先级
            plan = plan.copy()
            plan["parameters"]["priority"] = "critical"
        return plan


class FundEventIntegration:
    """资金行为事件集成器，负责监听、处理和响应资金行为事件"""

    def __init__(self, training_coordinator: TrainingCoordinator):
        """
        初始化资金行为事件集成器。
        
        Args:
            training_coordinator (TrainingCoordinator): 训练协调器实例，用于触发模型训练任务
        """
        self.training_coordinator = training_coordinator
        self.event_listener = FundEventListener()
        self.response_manager = EventResponseManager()
        
        # 事件类型到训练任务的映射
        self.event_task_mapping = {
            "large_order_anomaly": "fund_behavior_training",
            "margin_alert": "margin_risk_training",
            "block_trade_impact": "block_trade_analysis_training",
        }

    async def start_event_monitoring(self):
        """启动事件监听"""
        await self.event_listener.start_monitoring()

    async def _handle_fund_event(self, event: dict[str, Any]):
        """
        处理单个资金行为事件的核心逻辑
        
        Args:
            event (Dict[str, Any]): 事件数据
        """
        event_type = event.get("event_type")
        severity = event.get("severity", "info")
        
        # 1. 获取响应计划
        response_plan = self.response_manager.get_response_plan(event_type, severity)
        if not response_plan:
            return
        
        # 2. 触发训练任务
        await self._trigger_training_task(event, response_plan)
        
        # 3. 记录审计日志
        await self._log_event_audit(event, response_plan)

    async def _trigger_training_task(self, event: dict[str, Any], response_plan: dict[str, Any]):
        """
        根据响应计划触发相应的训练任务
        
        Args:
            event (Dict[str, Any]): 原始事件数据
            response_plan (Dict[str, Any]): 响应计划
        """
        task_name = self.event_task_mapping.get(event.get("event_type"))
        if not task_name:
            return
        
        parameters = response_plan.get("parameters", {})
        # 将事件ID作为trace_id传递，用于关联审计日志
        parameters["trace_id"] = event.get("event_id", "unknown")
        
        # 触发即时训练
        await self.training_coordinator.schedule_immediate_training(
            task_name=task_name, parameters=parameters
        )

    async def _log_event_audit(self, event: dict[str, Any], response_plan: dict[str, Any]):
        """
        记录事件处理的审计日志
        
        Args:
            event (Dict[str, Any]): 原始事件数据
            response_plan (Dict[str, Any]): 响应计划
        """
        audit_data = {
            "stage": "rebalance_signals",
            "event_id": event.get("event_id", "unknown"),
            "event_type": event.get("event_type"),
            "severity": event.get("severity"),
            "action_taken": response_plan.get("primary_action"),
            "parameters_used": response_plan.get("parameters", {}),
            "timestamp": event.get("timestamp"),
        }
        
        self.training_coordinator.log_audit(audit_data)

    async def validate_integration(self) -> bool:
        """
        验证集成器及其依赖项是否配置正确
        
        Returns:
            bool: 如果所有依赖项都有效，则返回True，否则返回False
        """
        return (
            self.training_coordinator is not None
            and self.event_listener is not None
            and self.response_manager is not None
        )
