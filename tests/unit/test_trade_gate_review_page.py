"""
文件路径：tests/unit/test_trade_gate_review_page.py
文件名：test_trade_gate_review_page.py
文件职责：验证 TradeGate 审核页读取团队正式入口时不会把 baseline-only 误判为 current formal。
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from zui.pages.trade_gate_review_page import TradeGateReviewPage


def test_trade_gate_review_page_treats_baseline_only_day_as_missing_current_formal(
    tmp_path: Path,
    monkeypatch,
) -> None:
    day_dir = tmp_path / "reports" / "trader_plans" / "2026-01-19"
    day_dir.mkdir(parents=True, exist_ok=True)
    (day_dir / "trading_plan_baseline.json").write_text("{}", encoding="utf-8")
    (day_dir / "trading_plan_stable.json").write_text(
        '{"plan_metadata":{"governed":false,"generator_id":"g1"}}',
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)

    with (
        patch("zui.pages.trade_gate_review_page.st") as mock_st,
        patch("zui.pages.trade_gate_review_page._read_json", return_value=None),
    ):
        mock_st.button.return_value = False
        mock_st.selectbox.return_value = "stable"
        mock_st.columns.side_effect = lambda n: [mock_st for _ in range(n)]
        mock_st.metric.return_value = None
        mock_st.caption.return_value = None
        mock_st.subheader.return_value = None
        mock_st.info.return_value = None
        mock_st.write.return_value = None
        mock_st.json.return_value = None
        mock_st.text_input.return_value = ""
        page = TradeGateReviewPage()
        page.render_content()

        metric_calls = [call.args for call in mock_st.metric.call_args_list]
        assert ("正式入口存在", "否") in metric_calls
