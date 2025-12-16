"""OpponentAnalyzer 输出格式标准契约

定义对手盘分析的标准输出格式和业务建议规范

对手盘分析官职责：
- 从主力视角推演操作意图和下一步动作
- 识别吸筹、洗盘、拉升、出货等操作阶段
- 检测诱多、诱空等欺骗性行为
- 为选股、仓位管理、风险控制提供决策依据
"""

from datetime import datetime
from typing import Any, TypedDict

# ========== 对手盘意图定义 ==========


class OpponentIntentDict(TypedDict, total=False):
    """对手盘意图分析结果"""

    pattern: (
        str  # 操作模式：accumulation/washout/markup/distribution/false_breakout/false_breakdown
    )
    stage: str  # 操作阶段：early/mid/mid_to_late/late
    confidence: float  # 置信度（0-1）
    duration_days: int  # 已持续天数
    intensity: str  # 强度：strong/medium/weak
    risk_level: str  # 风险等级：low/medium/high/critical
    next_move_prob: dict[str, float]  # 下一步动作概率分布


class EvidenceDict(TypedDict, total=False):
    """证据链"""

    fund_behavior: str  # 资金行为证据
    technical_pattern: str  # 技术形态证据
    lhb_signals: str  # 龙虎榜信号
    price_volume: str  # 价量关系
    market_environment: str  # 市场环境


# ========== 业务建议定义 ==========


class TraderRecommendationDict(TypedDict, total=False):
    """交易员推荐"""

    trader: str  # 交易员类型：ConservativeTrader/AggressiveTrader/OpportunisticTrader/SwingTrader
    suitability: float  # 适配度（0-1）
    reason: str  # 推荐理由


class StockSelectionDict(TypedDict, total=False):
    """选股建议"""

    action: str  # 动作：increase_weight/decrease_weight/maintain/exclude
    recommended_weight: float  # 推荐权重（0-1）
    reason: str  # 理由
    target_traders: list[TraderRecommendationDict]  # 推荐给哪些交易员
    priority: str  # 优先级：high/medium/low


class PositionManagementDict(TypedDict, total=False):
    """仓位管理建议"""

    current_stage: str  # 当前阶段
    suggested_position: str  # 建议仓位范围（如"30%-50%"）
    action: str  # 动作：gradual_build/hold/reduce_gradually/reduce_immediately/clear
    timing: str  # 时机说明
    urgency: str  # 紧急程度：low/medium/high/critical


class RiskAlertDict(TypedDict, total=False):
    """风险预警"""

    level: str  # 风险等级：info/warning/critical
    message: str  # 预警消息
    has_position: bool  # 是否有持仓
    current_position: float  # 当前持仓（如果有）
    recommended_action: str  # 建议动作
    stop_loss_price: float | None  # 建议止损价（如果适用）


class TradingStrategyDict(TypedDict, total=False):
    """交易策略建议"""

    entry_point: str  # 入场点描述
    stop_loss: str  # 止损策略
    target_profit: str  # 目标盈利
    holding_period: str  # 持有周期预期
    notes: list[str]  # 其他注意事项


class BusinessSuggestionsDict(TypedDict, total=False):
    """业务建议（核心输出）"""

    stock_selection: StockSelectionDict  # 选股建议
    position_management: PositionManagementDict  # 仓位建议
    risk_alert: RiskAlertDict | None  # 风险预警（如果有）
    trading_strategy: TradingStrategyDict  # 交易策略


# ========== 完整输出格式 ==========


class OpponentAnalysisOutput(TypedDict):
    """OpponentAnalyzer 标准输出格式"""

    # 基本信息
    symbol: str  # 股票代码
    analysis_date: str  # 分析日期（YYYY-MM-DD）
    analysis_status: str  # 分析状态：success/insufficient_data/error

    # 对手盘意图分析
    opponent_intent: OpponentIntentDict | None  # 对手盘意图

    # 证据链
    evidence: EvidenceDict | None  # 证据链

    # 业务建议（核心）
    business_suggestions: BusinessSuggestionsDict | None  # 业务建议

    # 元数据
    data_sources: dict[str, Any] | None  # 数据来源（FundBehavior/Technical等）
    error: str | None  # 错误信息（如果有）

    # 时间戳
    created_at: str  # 创建时间（ISO格式）


# ========== 操作模式和阶段定义 ==========

PATTERN_TYPES = {
    "accumulation": "吸筹",
    "washout": "洗盘",
    "markup": "拉升",
    "distribution": "出货",
    "false_breakout": "诱多",
    "false_breakdown": "诱空",
    "unknown": "未知",
}

STAGE_TYPES = {
    "early": "初期",
    "mid": "中期",
    "mid_to_late": "中后期",
    "late": "后期",
}

RISK_LEVELS = {
    "low": "低风险",
    "medium": "中等风险",
    "high": "高风险",
    "critical": "严重风险",
}


# ========== MongoDB存储规范 ==========

MONGODB_COLLECTION_NAME = "opponent_analysis"

MONGODB_INDEXES = [
    # 单字段索引
    ("symbol", 1),
    ("analysis_date", -1),
    ("opponent_intent.pattern", 1),
    ("opponent_intent.stage", 1),
    ("opponent_intent.risk_level", 1),
    ("business_suggestions.stock_selection.action", 1),
    ("created_at", -1),
    # 复合索引
    [("symbol", 1), ("analysis_date", -1)],
    [("opponent_intent.pattern", 1), ("opponent_intent.confidence", -1)],
    [("opponent_intent.risk_level", 1), ("analysis_date", -1)],
]


# ========== 验证函数 ==========


def validate_output(output: dict) -> tuple[bool, str]:
    """验证输出格式是否符合契约

    Args:
        output: OpponentAnalyzer的输出

    Returns:
        (is_valid, error_message)
    """
    required_fields = ["symbol", "analysis_date", "analysis_status", "created_at"]

    # 检查必填字段
    for field in required_fields:
        if field not in output:
            return False, f"缺少必填字段: {field}"

    # 检查analysis_status值
    valid_statuses = ["success", "insufficient_data", "error"]
    if output["analysis_status"] not in valid_statuses:
        return False, f"analysis_status必须是{valid_statuses}之一"

    # 检查symbol格式
    symbol = output["symbol"]
    if not isinstance(symbol, str) or len(symbol) < 6:
        return False, f"symbol格式错误: {symbol}"

    # 检查analysis_date格式
    try:
        datetime.strptime(output["analysis_date"], "%Y-%m-%d")
    except ValueError:
        return False, f"analysis_date格式错误: {output['analysis_date']}"

    # 检查created_at格式
    try:
        datetime.fromisoformat(output["created_at"])
    except ValueError:
        return False, f"created_at格式错误: {output['created_at']}"

    # 如果分析成功，检查核心字段
    if output["analysis_status"] == "success":
        if "opponent_intent" not in output or output["opponent_intent"] is None:
            return False, "成功分析必须包含opponent_intent"

        intent = output["opponent_intent"]

        # 检查pattern
        if "pattern" not in intent:
            return False, "opponent_intent必须包含pattern"
        if intent["pattern"] not in PATTERN_TYPES:
            return False, f"pattern必须是{list(PATTERN_TYPES.keys())}之一"

        # 检查confidence
        if "confidence" not in intent:
            return False, "opponent_intent必须包含confidence"
        if not (0 <= intent["confidence"] <= 1):
            return False, f"confidence必须在0-1之间: {intent['confidence']}"

        # 检查stage
        if "stage" in intent and intent["stage"] not in STAGE_TYPES:
            return False, f"stage必须是{list(STAGE_TYPES.keys())}之一"

        # 检查risk_level
        if "risk_level" in intent and intent["risk_level"] not in RISK_LEVELS:
            return False, f"risk_level必须是{list(RISK_LEVELS.keys())}之一"

    return True, ""


# ========== 查询接口示例 ==========


def get_query_examples() -> dict[str, str]:
    """查询接口示例"""
    return {
        "查询最新分析": """
            db.opponent_analysis.find({
                "symbol": "000001.SZ"
            }).sort({"analysis_date": -1}).limit(1)
        """,
        "查询高风险股票": """
            db.opponent_analysis.find({
                "opponent_intent.risk_level": {"$in": ["high", "critical"]},
                "analysis_date": {"$gte": "2025-01-01"}
            }).sort({"created_at": -1})
        """,
        "查询吸筹机会": """
            db.opponent_analysis.find({
                "opponent_intent.pattern": "accumulation",
                "opponent_intent.stage": {"$in": ["mid_to_late", "late"]},
                "opponent_intent.confidence": {"$gte": 0.7}
            })
        """,
        "查询出货预警": """
            db.opponent_analysis.find({
                "opponent_intent.pattern": "distribution",
                "business_suggestions.risk_alert.level": "critical"
            })
        """,
    }


# ========== 业务规则配置 ==========

# 选股权重建议（基于pattern和stage）
STOCK_WEIGHT_RULES = {
    ("accumulation", "early"): 0.2,
    ("accumulation", "mid"): 0.5,
    ("accumulation", "mid_to_late"): 0.75,
    ("accumulation", "late"): 0.8,
    ("washout", "mid"): 0.6,
    ("washout", "late"): 0.7,
    ("markup", "early"): 0.7,
    ("markup", "mid"): 0.6,
    ("markup", "late"): 0.3,
    ("distribution", "early"): 0.2,
    ("distribution", "mid"): 0.1,
    ("distribution", "late"): 0.0,
    ("false_breakout", "any"): 0.1,
}

# 交易员适配性（基于pattern和stage）
TRADER_SUITABILITY_RULES = {
    ("accumulation", "mid_to_late"): {
        "ConservativeTrader": 0.9,
        "OpportunisticTrader": 0.7,
        "SwingTrader": 0.5,
        "AggressiveTrader": 0.3,
    },
    ("washout", "late"): {
        "OpportunisticTrader": 0.9,
        "AggressiveTrader": 0.8,
        "SwingTrader": 0.6,
        "ConservativeTrader": 0.4,
    },
    ("markup", "early"): {
        "AggressiveTrader": 0.9,
        "SwingTrader": 0.8,
        "OpportunisticTrader": 0.7,
        "ConservativeTrader": 0.3,
    },
    ("distribution", "early"): {
        # 出货阶段不推荐任何交易员买入
    },
}

# 仓位建议（基于pattern和stage）
POSITION_RULES = {
    ("accumulation", "early"): ("0%-20%", "观察为主，少量试仓"),
    ("accumulation", "mid"): ("20%-40%", "逐步建仓"),
    ("accumulation", "mid_to_late"): ("30%-50%", "积极建仓"),
    ("accumulation", "late"): ("40%-60%", "吸筹末期，准备拉升"),
    ("washout", "mid"): ("10%-30%", "洗盘中，等待企稳"),
    ("washout", "late"): ("20%-40%", "洗盘结束，可以介入"),
    ("markup", "early"): ("40%-70%", "拉升初期，可追涨"),
    ("markup", "mid"): ("30%-50%", "拉升中期，控制仓位"),
    ("markup", "late"): ("10%-30%", "拉升后期，准备离场"),
    ("distribution", "early"): ("0%-20%", "开始减仓"),
    ("distribution", "mid"): ("0%-10%", "快速减仓"),
    ("distribution", "late"): ("0%", "清仓离场"),
    ("false_breakout", "any"): ("0%-10%", "诱多陷阱，避免参与"),
}
