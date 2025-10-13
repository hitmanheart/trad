"""DataOperationService 统一入口契约（方案B）
约束与设计要点：
- 不传日期窗口（start/end），由服务在运行态自动进行缺口分析
- 支持 dry_run 演练，仅输出分析报告，不触发实际下载
- 在 dry_run 模式下，仅补全缺口数据，不做全量强制覆盖
- 输入采用最小必填字段；输出包含统一 trace_id、分析下载汇总与错误列表
本文档为 Contract-First 的 I/O 矩阵与类型定义，供调用方与实现方统一参考
"""

from dataclasses import dataclass
from typing import Any, TypedDict


# 输入契约：统一触发缺口分析与下载
class UnifiedDownloadInput(TypedDict, total=False):
    """统一入口输入参数（最小集合）

    字段说明：
    - dry_run: 是否演练模式（默认False）
    - include: 可选，指定数据范围（stock/fund/index），缺省表示按系统配置与数据状态自动决定
    - options: 可选，其他运行时选项（如并发、重试策略、限流控制等）
    """

    dry_run: bool
    include: list[str]
    options: dict[str, Any]


class AnalysisSummary(TypedDict):
    """缺口分析汇总"""

    stock_missing_days: int
    fund_missing_days: int
    index_missing_days: int


class DownloadSummary(TypedDict):
    """下载执行汇总"""

    stock_downloaded: int
    fund_downloaded: int
    index_downloaded: int


class UnifiedDownloadOutput(TypedDict, total=False):
    """统一入口输出结构"""

    success: bool
    trace_id: str
    analysis: AnalysisSummary
    download: DownloadSummary
    errors: list[str]


@dataclass
class IOAlignmentMatrix:
    """I/O 矩阵（契约定义）

    该矩阵用于在评审与实现前确认字段对齐与类型的一致性
    """

    input_fields: dict[str, str]
    output_fields: dict[str, str]


IO_MATRIX = IOAlignmentMatrix(
    input_fields={
        "dry_run": "bool",
        "include": "list[str] (optional)",
        "options": "dict[str, Any] (optional)",
    },
    output_fields={
        "success": "bool",
        "trace_id": "str",
        "analysis": "AnalysisSummary",
        "download": "DownloadSummary",
        "errors": "list[str] (optional)",
    },
)


def build_default_input(dry_run: bool = False) -> UnifiedDownloadInput:
    """提供统一入口默认输入（不传日期窗口）"""
    return {"dry_run": dry_run}
