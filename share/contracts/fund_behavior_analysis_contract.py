"""FundBehaviorAnalyzer 输出格式标准契约

定义资金流行为分析的标准输出格式和MongoDB存储规范
"""

from collections.abc import Mapping
from datetime import datetime
from typing import TypedDict

JsonDict = dict[str, object]

# ========== 输出格式定义 ==========


class CapitalFlowDict(TypedDict, total=False):
    """资金流数据"""

    net_major_amount: float  # 主力净流入（元）
    net_large_amount: float  # 大单净流入（元）
    net_medium_amount: float  # 中单净流入（元）
    net_small_amount: float  # 小单净流入（元）


class BehaviorPatternDict(TypedDict, total=False):
    """行为模式"""

    pattern: str  # 模式类型：accumulation/washout/distribution/markup/unknown
    confidence: float  # 置信度（0-1）
    duration_days: int  # 持续天数
    intensity: str  # 强度：strong/medium/weak
    evidence: JsonDict  # 证据链


class LHBSignalsDict(TypedDict, total=False):
    """龙虎榜信号"""

    hot_money_net: str  # 游资净买入
    institution_net: str  # 机构净买入
    hot_money_seats: int  # 游资席位数
    institution_seats: int  # 机构席位数
    主力类型: str  # 主力类型：机构主导/游资主导/混合资金
    知名游资: str | None  # 知名游资（如果有）
    total_net: str | None  # 龙虎榜总净买入
    上榜原因: str | None  # 上榜原因
    性质: str | None  # 上榜性质
    买入强度: str | None  # 买入强度


class NorthboundFlowDict(TypedDict, total=False):
    """北向资金流"""

    net_amount: float  # 净流入金额
    持股变化: str  # 持股变化


class FundBehaviorAnalysisOutput(TypedDict):
    """FundBehaviorAnalyzer 标准输出格式"""

    # 必填字段
    symbol: str  # 股票代码
    analysis_date: str  # 分析日期（YYYY-MM-DD）
    data_status: str  # 数据状态：success/no_data/error

    # 可选字段（根据data_status决定）
    capital_flow: CapitalFlowDict | None  # 资金流数据
    behavior_pattern: BehaviorPatternDict | None  # 行为模式
    lhb_signals: LHBSignalsDict | None  # 龙虎榜信号
    northbound_flow: NorthboundFlowDict | None  # 北向资金流

    # 元数据
    data_range: JsonDict | None  # 数据范围（start_date, end_date, records_count）
    error: str | None  # 错误信息（如果有）
    message: str | None  # 提示信息

    # 时间戳
    created_at: str  # 创建时间（ISO格式）


# ========== MongoDB存储规范 ==========

MONGODB_COLLECTION_NAME = "fund_behavior_analysis"

MONGODB_INDEXES = [
    # 单字段索引
    ("symbol", 1),  # 股票代码索引
    ("analysis_date", -1),  # 分析日期索引（降序，查询最新）
    ("data_status", 1),  # 数据状态索引
    ("behavior_pattern.pattern", 1),  # 行为模式索引
    ("created_at", -1),  # 创建时间索引
    # 复合索引
    [("symbol", 1), ("analysis_date", -1)],  # 查询特定股票的最新分析
    [("analysis_date", -1), ("data_status", 1)],  # 查询特定日期的成功分析
    [
        ("behavior_pattern.pattern", 1),
        ("behavior_pattern.confidence", -1),
    ],  # 查询特定模式的高置信度结果
]

# MongoDB TTL索引（可选）：自动删除超过180天的数据
MONGODB_TTL_INDEX = ("created_at", 180 * 24 * 3600)  # 180天


# ========== 查询接口规范 ==========


def validate_output(output: Mapping[str, object]) -> tuple[bool, str]:
    """验证输出格式是否符合契约

    Args:
        output: FundBehaviorAnalyzer的输出

    Returns:
        (is_valid, error_message)
    """
    required_fields = ["symbol", "analysis_date", "data_status", "created_at"]

    # 检查必填字段
    for field in required_fields:
        if field not in output:
            return False, f"缺少必填字段: {field}"

    # 检查data_status值
    valid_statuses = ["success", "no_data", "error"]
    if output["data_status"] not in valid_statuses:
        return False, f"data_status必须是{valid_statuses}之一，当前值: {output['data_status']}"

    # 检查symbol格式
    symbol = output["symbol"]
    if not isinstance(symbol, str) or len(symbol) < 6:
        return False, f"symbol格式错误: {symbol}"

    # 检查analysis_date格式（YYYY-MM-DD）
    analysis_date = output["analysis_date"]
    if not isinstance(analysis_date, str):
        return False, f"analysis_date格式错误，应为YYYY-MM-DD: {analysis_date}"
    try:
        datetime.strptime(analysis_date, "%Y-%m-%d")
    except ValueError:
        return False, f"analysis_date格式错误，应为YYYY-MM-DD: {analysis_date}"

    # 检查created_at格式（ISO）
    created_at = output["created_at"]
    if not isinstance(created_at, str):
        return False, f"created_at格式错误，应为ISO格式: {created_at}"
    try:
        datetime.fromisoformat(created_at)
    except ValueError:
        return False, f"created_at格式错误，应为ISO格式: {created_at}"

    # 检查behavior_pattern字段（如果存在）
    if "behavior_pattern" in output and output["behavior_pattern"] is not None:
        bp = output["behavior_pattern"]
        if not isinstance(bp, Mapping):
            return False, "behavior_pattern必须是dict"
        if "pattern" not in bp or "confidence" not in bp:
            return False, "behavior_pattern必须包含pattern和confidence字段"

        valid_patterns = ["accumulation", "washout", "distribution", "markup", "unknown"]
        if bp["pattern"] not in valid_patterns:
            return (
                False,
                f"behavior_pattern.pattern必须是{valid_patterns}之一，当前值: {bp['pattern']}",
            )

        confidence = bp["confidence"]
        if not isinstance(confidence, (int, float)) or not (0 <= confidence <= 1):
            return False, f"behavior_pattern.confidence必须在0-1之间，当前值: {bp['confidence']}"

    return True, ""


def get_query_interface_example() -> dict[str, str]:
    """查询接口示例

    Returns:
        查询示例字典
    """
    return {
        "查询最新分析": """
            db.fund_behavior_analysis.find({
                "symbol": "000001.SZ"
            }).sort({"analysis_date": -1}).limit(1)
        """,
        "查询特定日期": """
            db.fund_behavior_analysis.find({
                "symbol": "000001.SZ",
                "analysis_date": "2025-01-15"
            })
        """,
        "查询特定模式": """
            db.fund_behavior_analysis.find({
                "behavior_pattern.pattern": "accumulation",
                "behavior_pattern.confidence": {"$gte": 0.7}
            }).sort({"created_at": -1})
        """,
        "查询成功分析": """
            db.fund_behavior_analysis.find({
                "data_status": "success",
                "analysis_date": {"$gte": "2025-01-01"}
            })
        """,
    }
