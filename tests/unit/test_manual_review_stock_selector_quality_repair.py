"""
文件路径：tests/unit/test_manual_review_stock_selector_quality_repair.py
文件名：test_manual_review_stock_selector_quality_repair.py
文件职责：验证人工审核中心能列出“选股质量修复建议”，避免需要人工介入时 UI 没有入口。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_manual_review_pending_items_include_stock_selector_quality_repair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zui.services.manual_review_data_service import list_pending_manual_reviews

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "stock_selector_quality_repair_last.json").write_text(
        json.dumps(
            {
                "run_id": "selector_quality_repair__demo",
                "generated_at": "2026-04-13T10:00:00Z",
                "decision": {"manual_review_required": True},
                "intervention_summary": {
                    "severity": "warning",
                    "summary": "当前建议人工介入修 selector，先定位弱组，再决定是否重训与 adopt。",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    items = list_pending_manual_reviews()
    matched = [it for it in items if getattr(it, "title", "") == "选股质量修复建议"]
    assert matched
    item = matched[0]
    assert item.page_key == "stock_selection_quality"
    assert "人工介入修 selector" in item.summary
