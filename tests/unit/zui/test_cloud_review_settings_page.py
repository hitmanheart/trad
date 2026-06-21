"""
文件路径：tests/unit/zui/test_cloud_review_settings_page.py
文件名：test_cloud_review_settings_page.py
文件职责：保护云端归因设置页的人话状态表与自动发送说明，避免未来 UI 再回退成技术化难读口径。
"""

from __future__ import annotations

import json
from pathlib import Path

from zui.pages.cloud_review_settings_page import (
    _build_auto_send_help_text,
    _build_delivery_notice,
    _build_delivery_status_rows,
    _build_scene_workbench_rows,
)


def test_build_delivery_status_rows_humanizes_status_payload() -> None:
    rows = _build_delivery_status_rows(
        {
            "status": "duplicate_source_skipped",
            "review_scene": "training_post_eval",
            "scene_label": "训练后复盘",
            "auto_send_enabled": True,
            "provider_status_code": 200,
            "message": "same_source_signature_already_processed",
        }
    )

    by_field = {str(row["字段名"]): row for row in rows}

    assert "状态" in str(by_field["status"]["中文名"])
    assert "自动跳过" in str(by_field["status"]["值"])
    assert "training_post_eval（训练后复盘）" == str(by_field["review_scene"]["值"])
    assert "true（是）" == str(by_field["auto_send_enabled"]["值"])
    assert "这次最近一次云端归因投递的结果" in str(by_field["status"]["说明"])


def test_build_delivery_notice_surfaces_provider_failure() -> None:
    notice = _build_delivery_notice(
        {
            "status": "provider_request_failed",
            "generated_at": "2026-05-17T00:36:09+00:00",
            "as_of_date": "2026-05-15",
            "review_scene": "governance_case",
            "scene_label": "治理案卷复盘",
            "provider_status_code": 408,
            "message": "stream disconnected before completion",
            "active_profile": "pengui_openai_response",
            "model": "gpt-5.5",
        }
    )

    assert notice is not None
    assert notice["level"] == "warning"
    assert "云端请求失败" in notice["text"]
    assert "云端返回码：408" in notice["text"]
    assert "失败信息：stream disconnected before completion" in notice["text"]
    assert "归因日期：2026-05-15" in notice["text"]


def test_build_auto_send_help_text_mentions_real_auto_conditions() -> None:
    text = _build_auto_send_help_text()

    assert "governance_case（治理案卷复盘）" in text
    assert "training_post_eval（训练后复盘）" in text
    assert "paper_trading_window（纸面交易窗口复盘）" in text
    assert "active_profile 已启用" in text
    assert "source_signature" in text


def test_build_scene_workbench_rows_marks_recommended_when_upstream_newer(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    review_root = runtime_root / "review"
    review_root.mkdir(parents=True, exist_ok=True)

    (review_root / "review_case_pack_last.json").write_text(
        json.dumps({"generated_at": "2026-04-09T10:00:00+00:00", "status": "ok"}, ensure_ascii=False),
        encoding="utf-8",
    )
    scene_last_dir = review_root / "cloud_review_scene_last"
    scene_last_dir.mkdir(parents=True, exist_ok=True)
    (scene_last_dir / "governance_case.json").write_text(
        json.dumps({"generated_at": "2026-04-08T10:00:00+00:00", "status": "ok"}, ensure_ascii=False),
        encoding="utf-8",
    )

    rows = _build_scene_workbench_rows(runtime_root=runtime_root, review_root=review_root)
    governance = next(row for row in rows if row["scene"] == "governance_case")
    live_trading = next(row for row in rows if row["scene"] == "live_trading_window")

    assert governance["recommend"] is True
    assert "上游数据比最近场景归因更新" in str(governance["recommend_text"])
    assert "治理案卷" in str(governance["upstream_label"])
    assert live_trading["recommend"] is False
    assert "真实交易窗口独立上游 SSOT 尚未接好" in str(live_trading["recommend_text"])


def test_build_scene_workbench_rows_training_post_eval_prefers_formal_batch_last(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    review_root = runtime_root / "review"
    review_root.mkdir(parents=True, exist_ok=True)
    tmp_dir = runtime_root / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    (tmp_dir / "rl_training_batch_last.json").write_text(
        json.dumps(
            {
                "status": "success",
                "finished_at_utc": "2026-05-27T12:00:00+00:00",
                "batch_id": "formal_batch_demo",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (tmp_dir / "rl_high_budget_training_last.json").write_text(
        json.dumps(
            {
                "status": "success",
                "finished_at_utc": "2026-05-26T12:00:00+00:00",
                "batch_id": "legacy_manual_demo",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows = _build_scene_workbench_rows(runtime_root=runtime_root, review_root=review_root)
    training_post_eval = next(row for row in rows if row["scene"] == "training_post_eval")

    assert training_post_eval["upstream_label"] == "最近正式训练批次结果"
    assert "2026-05-27 12:00" in str(training_post_eval["upstream_display"])
    assert training_post_eval["recommend"] is True


def test_build_scene_workbench_rows_training_post_eval_prefers_mainline_batch_over_evidence_latest(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    review_root = runtime_root / "review"
    review_root.mkdir(parents=True, exist_ok=True)
    tmp_dir = runtime_root / "tmp"
    batch_dir = tmp_dir / "rl_training_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)

    (tmp_dir / "rl_training_batch_last.json").write_text(
        json.dumps(
            {
                "status": "finished",
                "finished_at_utc": "2026-05-28T12:00:00+00:00",
                "batch_id": "evidence_batch_demo",
                "mode": "formal",
                "results_by_trader_type": {
                    "explorer": {
                        "planned": {"meta": {"request_purpose": "explorer_same_day_current_formal_baseline_evidence"}}
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (batch_dir / "mainline_batch.json").write_text(
        json.dumps(
            {
                "status": "finished",
                "finished_at_utc": "2026-05-27T12:00:00+00:00",
                "batch_id": "formal_batch_demo",
                "mode": "formal",
                "results_by_trader_type": {
                    "stable": {
                        "planned": {"meta": {"request_purpose": "periodic_scratch_challenger"}}
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows = _build_scene_workbench_rows(runtime_root=runtime_root, review_root=review_root)
    training_post_eval = next(row for row in rows if row["scene"] == "training_post_eval")

    assert training_post_eval["upstream_label"] == "最近正式训练批次结果"
    assert "2026-05-27 12:00" in str(training_post_eval["upstream_display"])
    assert training_post_eval["recommend"] is True
