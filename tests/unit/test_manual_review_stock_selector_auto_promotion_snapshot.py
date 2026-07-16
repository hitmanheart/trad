"""
文件路径：tests/unit/test_manual_review_stock_selector_auto_promotion_snapshot.py
文件名：test_manual_review_stock_selector_auto_promotion_snapshot.py
文件职责：验证人工审核中心能列出 LGBM 自动晋级通知，避免正式版本已生效却没有 UI 告知入口。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_manual_review_pending_items_include_stock_selector_auto_promotion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zui.services.manual_review_data_service import list_pending_manual_reviews

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "stock_selector_auto_promotion_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-03-27T12:00:00Z",
                "status": "success",
                "decision": {
                    "auto_adopted": True,
                    "notice_ack_required": True,
                    "version_id_after": "lgbm_ranker__2026-03-27__job_new",
                },
                "notice": {
                    "summary": "LGBM 已自动晋级到 lgbm_ranker__2026-03-27__job_new；本通知仅要求人工已知悉，不阻塞已生效版本。"
                },
                "current_after": {"version_id": "lgbm_ranker__2026-03-27__job_new"},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    items = list_pending_manual_reviews()
    matched = [it for it in items if getattr(it, "title", "") == "LGBM 自动晋级通知"]
    assert matched
    item = matched[0]
    assert item.page_key == "stock_selection_info"
    assert "已自动晋级到 lgbm_ranker__2026-03-27__job_new" in item.summary
