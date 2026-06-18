"""
文件路径：zservices/trading/team_gate_long_window_compare_summary/__init__.py
文件名：__init__.py
文件职责：
- 暴露 Team Gate 长窗 compare summary helper 子域的 canonical 入口；
- 仅做轻量 re-export，不引入新业务逻辑。
"""

from zservices.trading.team_gate_long_window_compare_summary.index_service import (
    UpdateSchedule,
    build_full_research_summary,
    compare_usage_contract,
    extract_paper_replay_summary,
    make_update_indices,
    utc_now_iso,
)

__all__ = [
    "UpdateSchedule",
    "build_full_research_summary",
    "compare_usage_contract",
    "extract_paper_replay_summary",
    "make_update_indices",
    "utc_now_iso",
]
