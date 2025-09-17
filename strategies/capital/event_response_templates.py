"""
资金行为事件响应模板
定义标准化的资金异常事件响应策略
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ResponseAction(Enum):
    """响应动作类型"""

    HOLD_POSITION = "hold_position"
    REDUCE_POSITION = "reduce_position"
    INCREASE_POSITION = "increase_position"
    TRIGGER_ANALYSIS = "trigger_analysis"
    ALERT_MANUAL_INTERVENTION = "alert_manual_intervention"
    ADJUST_PORTFOLIO = "adjust_portfolio"


@dataclass
class EventResponseTemplate:
    """事件响应模板"""

    severity: str
    action: ResponseAction
    parameters: dict[str, Any] = field(default_factory=dict)
    rationale: str = ""
    weight: float = 1.0


class EventResponseManager:
    """
    资金行为事件响应管理器
    管理标准化的响应模板和策略
    """

    def __init__(self):
        """初始化并加载所有响应模板"""
        self.templates: dict[str, EventResponseTemplate] = self._initialize_templates()

    def _initialize_templates(self) -> dict[str, EventResponseTemplate]:
        """
        初始化所有预定义的响应模板
        模板的 key 格式为: f"{event_type}_{severity}"
        """
        templates = {
            # 大单净流入异常
            "large_order_inflow_anomaly_high": EventResponseTemplate(
                severity="high",
                action=ResponseAction.INCREASE_POSITION,
                parameters={"position_adjustment": 0.1, "confidence_score": 0.8},
                rationale="检测到显著的大单资金净流入，可能预示短期上涨动力。",
                weight=1.5,
            ),
            "large_order_inflow_anomaly_medium": EventResponseTemplate(
                severity="medium",
                action=ResponseAction.TRIGGER_ANALYSIS,
                parameters={"analysis_type": "volume_spike"},
                rationale="大单资金流入值得关注，触发深度分析以确认信号。",
                weight=1.0,
            ),
            # 融资融券异常
            "margin_expansion_anomaly_high": EventResponseTemplate(
                severity="high",
                action=ResponseAction.REDUCE_POSITION,
                parameters={"position_reduction": 0.15, "risk_level": "high"},
                rationale="融资盘快速扩张，杠杆风险急剧增加，建议降低仓位。",
                weight=1.8,
            ),
            # 大宗交易异常
            "block_trade_discount_anomaly_high": EventResponseTemplate(
                severity="high",
                action=ResponseAction.ALERT_MANUAL_INTERVENTION,
                parameters={"alert_message": "检测到高折价大宗交易，可能存在未公开信息。"},
                rationale="高折价大宗交易可能预示着内部人看空，风险极高。",
                weight=2.0,
            ),
            # 外资流向异常
            "foreign_flow_anomaly_medium": EventResponseTemplate(
                severity="medium",
                action=ResponseAction.ADJUST_PORTFOLIO,
                parameters={"foreign_flow_weight": 0.3, "target_sector": "defensive"},
                rationale="外资流向出现异常波动，建议调整投资组合以适应市场情绪变化。",
                weight=1.2,
            ),
        }
        return templates

    def get_response_template(
        self, event_type: str, severity: str = "medium"
    ) -> EventResponseTemplate | None:
        """
        根据事件类型和严重性获取响应模板
        """
        template_key = f"{event_type}_{severity}"
        return self.templates.get(template_key)

    def generate_response_plan(self, events: list[dict]) -> dict[str, Any]:
        """
        根据一系列事件生成一个综合的、可执行的响应计划
        """
        if not events:
            return {
                "action": ResponseAction.HOLD_POSITION.value,
                "parameters": {},
                "rationale": "无事件，保持现有策略。",
            }

    def get_response_plan(self, events: list[dict]) -> dict[str, Any]:
        """
        获取响应计划的别名方法，调用generate_response_plan
        """
        return self.generate_response_plan(events)

        # 按严重程度和事件类型聚合
        high_priority_events = [e for e in events if e.get("severity") == "high"]
        medium_priority_events = [e for e in events if e.get("severity") == "medium"]

        # 优先处理高优先级事件
        primary_event = (
            high_priority_events[0] if high_priority_events else medium_priority_events[0]
        )

        template = self.get_response_template(
            primary_event.get("event_type", ""), primary_event.get("severity", "medium")
        )

        if not template:
            return {
                "action": ResponseAction.HOLD_POSITION.value,
                "parameters": {},
                "rationale": f"未找到针对事件 {primary_event.get('event_type')} 的响应模板。",
            }

        # 生成综合响应
        response_plan = {
            "action": template.action.value,
            "parameters": template.parameters.copy(),
            "rationale": template.rationale,
            "source_event_type": primary_event.get("event_type"),
            "affected_events": len(events),
            "severity_distribution": {
                "high": len(high_priority_events),
                "medium": len(medium_priority_events),
            },
        }

        return response_plan

    def adjust_parameters_by_market_context(
        self, response_plan: dict, market_volatility: float, market_trend: str
    ) -> dict:
        """
        根据当前市场环境（如波动性、趋势）动态调整响应计划的参数
        """
        adjusted_plan = response_plan.copy()

        # 根据波动性调整
        if market_volatility > 0.3:  # 高波动
            for key in adjusted_plan["parameters"]:
                if key.endswith(("_reduction", "_buffer", "_adjustment")):
                    adjusted_plan["parameters"][key] *= 1.5
        elif market_volatility < 0.1:  # 低波动
            for key in adjusted_plan["parameters"]:
                if key.endswith(("_reduction", "_buffer", "_adjustment")):
                    adjusted_plan["parameters"][key] *= 0.8

        # 根据趋势调整
        if market_trend == "bullish" and "position_adjustment" in adjusted_plan["parameters"]:
            adjusted_plan["parameters"]["position_adjustment"] *= 1.2
        elif market_trend == "bearish" and "position_reduction" in adjusted_plan["parameters"]:
            adjusted_plan["parameters"]["position_reduction"] *= 1.2

        return adjusted_plan

    def create_custom_template(
        self,
        event_type: str,
        severity: str,
        action: ResponseAction,
        parameters: dict,
        rationale: str,
        weight: float = 1.0,
    ) -> EventResponseTemplate:
        """
        动态创建或更新一个自定义响应模板
        """
        template = EventResponseTemplate(
            severity=severity,
            action=action,
            parameters=parameters,
            rationale=rationale,
            weight=weight,
        )
        self.templates[f"{event_type}_{severity}"] = template
        return template


# 为了独立语法检查和基本测试，添加一个Mock执行入口
if __name__ == "__main__":
    manager = EventResponseManager()

    # 1. 获取模板
    template = manager.get_response_template("large_order_inflow_anomaly", "high")
    print(f"获取到模板: {template}")

    # 2. 模拟事件并生成计划
    mock_events = [
        {"event_type": "large_order_inflow_anomaly", "severity": "high", "details": "..."},
        {"event_type": "margin_expansion_anomaly", "severity": "medium", "details": "..."},
    ]
    plan = manager.generate_response_plan(mock_events)
    print(f"\n生成的响应计划: {plan}")

    # 3. 根据市场环境调整计划
    adjusted_plan = manager.adjust_parameters_by_market_context(
        plan, market_volatility=0.35, market_trend="bullish"
    )
    print(f"\n调整后的响应计划: {adjusted_plan}")

    # 4. 创建自定义模板
    custom_template = manager.create_custom_template(
        event_type="insider_trading_suspicion",
        severity="critical",
        action=ResponseAction.ALERT_MANUAL_INTERVENTION,
        parameters={"freeze_trading": True},
        rationale="疑似内幕交易，立即冻结相关标的交易并上报合规部门。",
        weight=10.0,
    )
    print(f"\n创建的自定义模板: {custom_template}")
    retrieved_template = manager.get_response_template("insider_trading_suspicion", "critical")
    print(f"获取自定义模板: {retrieved_template}")
