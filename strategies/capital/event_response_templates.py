"""
资金行为事件响应模板
定义标准化的资金异常事件响应策略
"""

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional


class ResponseAction(Enum):
    """响应动作类型"""

    INCREASE_POSITION = "加仓"
    DECREASE_POSITION = "减仓"
    HOLD_POSITION = "观望"
    ADJUST_SECTOR_WEIGHTS = "调整板块权重"
    ACTIVATE_DEFENSIVE = "启动防御模式"
    FOLLOW_TREND = "跟随趋势"
    MONITOR_CLOSELY = "密切监控"


@dataclass
class EventResponseTemplate:
    """事件响应模板"""

    event_type: str
    severity: str
    action: ResponseAction
    parameters: Dict
    rationale: str


class EventResponseManager:
    """
    资金行为事件响应管理器
    管理标准化的响应模板和策略
    """

    def __init__(self):
        self.templates = self._initialize_templates()

    def _initialize_templates(self) -> Dict[str, EventResponseTemplate]:
        """初始化响应模板"""
        templates = {
            # 大单异常响应
            "large_order_anomaly": EventResponseTemplate(
                event_type="large_order_anomaly",
                severity="high",
                action=ResponseAction.FOLLOW_TREND,
                parameters={"position_adjustment": 0.1, "stop_loss_factor": 1.2, "time_horizon": 3},
                rationale="机构资金异动，跟随主力资金动向",
            ),
            # 融资融券异常响应
            "margin_expansion_anomaly": EventResponseTemplate(
                event_type="margin_expansion_anomaly",
                severity="high",
                action=ResponseAction.ACTIVATE_DEFENSIVE,
                parameters={"leverage_reduction": 0.3, "cash_ratio_increase": 0.2, "volatility_buffer": 1.5},
                rationale="杠杆资金大幅变化，降低风险敞口",
            ),
            # 大宗交易异常响应
            "block_trade_discount_anomaly": EventResponseTemplate(
                event_type="block_trade_discount_anomaly",
                severity="medium",
                action=ResponseAction.DECREASE_POSITION,
                parameters={"position_reduction": 0.15, "sector_rotation": "defensive_sectors", "monitoring_period": 5},
                rationale="大宗折价交易，机构出货信号",
            ),
            # 外资流向异常响应
            "foreign_flow_anomaly": EventResponseTemplate(
                event_type="foreign_flow_anomaly",
                severity="medium",
                action=ResponseAction.ADJUST_SECTOR_WEIGHTS,
                parameters={
                    "sector_adjustments": {"technology": 0.8, "consumption": 1.2, "financial": 0.9},
                    "foreign_flow_weight": 0.3,
                },
                rationale="外资大幅流向，调整板块配置",
            ),
        }
        return templates

    def get_response_template(self, event_type: str, severity: str = "medium") -> Optional[EventResponseTemplate]:
        """获取响应模板"""
        key = f"{event_type}_{severity}" if severity != "medium" else event_type
        return self.templates.get(key) or self.templates.get(event_type)

    def generate_response_plan(self, events: List[Dict]) -> Dict[str, any]:
        """生成综合响应计划"""
        if not events:
            return {"action": ResponseAction.HOLD_POSITION.value, "parameters": {}}

        # 按严重程度和事件类型聚合
        high_priority_events = [e for e in events if e["severity"] == "high"]
        medium_priority_events = [e for e in events if e["severity"] == "medium"]

        # 优先级处理
        if high_priority_events:
            primary_event = high_priority_events[0]
            template = self.get_response_template(primary_event["event_type"], "high")
        elif medium_priority_events:
            primary_event = medium_priority_events[0]
            template = self.get_response_template(primary_event["event_type"], "medium")
        else:
            return {"action": ResponseAction.MONITOR_CLOSELY.value, "parameters": {}}

        if not template:
            return {"action": ResponseAction.HOLD_POSITION.value, "parameters": {}}

        # 生成综合响应
        response_plan = {
            "primary_action": template.action,
            "parameters": template.parameters.copy(),
            "rationale": template.rationale,
            "affected_events": len(events),
            "severity_distribution": {"high": len(high_priority_events), "medium": len(medium_priority_events)},
        }

        return response_plan

    def adjust_parameters_by_market_context(
        self, response_plan: Dict, market_volatility: float, market_trend: str
    ) -> Dict:
        """根据市场环境调整参数"""
        adjusted_plan = response_plan.copy()

        # 根据波动率调整
        if market_volatility > 0.3:  # 高波动
            for key in adjusted_plan["parameters"]:
                if key.endswith(("_reduction", "_buffer")):
                    adjusted_plan["parameters"][key] *= 1.5
                elif key == "position_adjustment":
                    adjusted_plan["parameters"][key] *= 1.2  # 高波动时增加调整幅度
        elif market_volatility < 0.1:  # 低波动
            for key in adjusted_plan["parameters"]:
                if key.endswith(("_reduction", "_buffer")):
                    adjusted_plan["parameters"][key] *= 0.8
                elif key == "position_adjustment":
                    adjusted_plan["parameters"][key] *= 0.8  # 低波动时减少调整幅度

        # 根据趋势调整
        if market_trend == "bull":
            if adjusted_plan["primary_action"] == ResponseAction.INCREASE_POSITION:
                adjusted_plan["parameters"]["position_adjustment"] *= 1.2
        elif market_trend == "bear" and adjusted_plan["primary_action"] == ResponseAction.DECREASE_POSITION:
            adjusted_plan["parameters"]["position_reduction"] *= 1.3

        return adjusted_plan

    def create_custom_template(
        self, event_type: str, severity: str, action: ResponseAction, parameters: Dict, rationale: str
    ) -> EventResponseTemplate:
        """创建自定义响应模板"""
        template = EventResponseTemplate(
            event_type=event_type, severity=severity, action=action, parameters=parameters, rationale=rationale
        )

        self.templates[f"{event_type}_{severity}"] = template
        return template
