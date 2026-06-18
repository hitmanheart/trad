"""
文件路径：tests/ui/pages/trading_plan_page_test_helpers.py
文件名：trading_plan_page_test_helpers.py
文件职责：沉淀 trading_plan_page 测试中的稳定场景构造与 mock 初始化，降低主测试文件长度与重复样板。
"""

from __future__ import annotations

import json
from contextlib import nullcontext
from pathlib import Path
from typing import Any


class FakeSessionState(dict):
    """Streamlit SessionState-lite: supports both dict-style and attribute-style access."""

    def __getattr__(self, key: str):  # noqa: ANN204
        try:
            return self[key]
        except KeyError as e:  # pragma: no cover - parity with streamlit behavior isn't critical
            raise AttributeError(key) from e

    def __setattr__(self, key: str, value: object) -> None:
        self[key] = value


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def prepare_generation_case(tmp_path: Path) -> tuple[Path, Path]:
    plan_root = tmp_path / "reports" / "trader_plans"
    snapshot_path = tmp_path / "runtime_data" / "stock_selection_history" / "2026-01-07_stock_selection_by_trader.json"
    write_text(snapshot_path, "{}")
    write_json(
        plan_root / "2026-01-07" / "trading_plan_default.json",
        {
            "plan_metadata": {"as_of_date": "2026-01-07", "trader_type": "default"},
            "trading_plan": {"orders": [], "status": "no_signals", "reason": "test"},
            "signals": [],
            "diagnostics": {"test": True},
        },
    )
    return plan_root, snapshot_path


def configure_generate_page_streamlit(mock_st: Any, *, session_state: FakeSessionState | None = None) -> None:
    mock_st.session_state = session_state or FakeSessionState()
    mock_st.spinner.return_value = nullcontext()
    mock_st.error.return_value = None
    mock_st.success.return_value = None
    mock_st.caption.return_value = None
    mock_st.markdown.return_value = None
    mock_st.subheader.return_value = None
    mock_st.info.return_value = None
    mock_st.write.return_value = None


def write_workflow_plan(path: Path, *, generated_at: str, signals: list[dict[str, Any]], orders: list[dict[str, Any]], total_value: float) -> None:
    write_json(
        path,
        {
            "plan_metadata": {"generated_at": generated_at},
            "signals": signals,
            "trading_plan": {"orders": orders, "total_value": total_value},
        },
    )
