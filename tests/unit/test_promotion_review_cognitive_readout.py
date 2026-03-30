"""
文件路径：tests/unit/test_promotion_review_cognitive_readout.py
文件名：test_promotion_review_cognitive_readout.py
文件职责：验证晋升审核页会按 window_end 读取复盘案卷、长期记忆与质量摘要。
"""

from __future__ import annotations

import json
from pathlib import Path

from zui.pages.promotion_review_page import (
    _build_review_cognitive_display_blocks,
    _build_review_cognitive_summary,
    _load_cloud_review_snapshot,
    _load_review_case_pack_snapshot,
    _load_review_memory_snapshot,
    _load_strategy_quality_snapshot,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_promotion_review_loaders_prefer_matching_history_by_window_end(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-07"
    review_root = tmp_path / "runtime_data" / "review"
    _write_json(
        review_root / "review_case_pack_history" / f"{as_of}__real__demo.json",
        {
            "case_meta": {"case_id": f"{as_of}__real", "as_of_date": as_of, "source_lane": "real"},
            "local_hypothesis_candidates": [{"code": "low_conviction_or_no_valid_order"}],
        },
    )
    _write_json(
        review_root / "review_memory_history" / f"{as_of}__demo.json",
        {
            "summary": {
                "source_lane_priority_order": ["real", "paper", "backfill", "replay"],
            },
            "active_experience_warnings": [
                {
                    "code": "low_conviction_or_no_valid_order",
                    "summary": "计划层信号偏弱，说明当前更像观望而不是强行出手。",
                    "scope": "market_environment=bear",
                    "source_lane": "real",
                    "research_candidate": False,
                    "hit_count": 2,
                    "last_hit_date": as_of,
                }
            ]
        },
    )
    _write_json(
        review_root / "strategy_quality_history" / f"{as_of}__demo.json",
        {
            "summary": {
                "case_count": 6,
                "issue_type_count": 2,
                "primary_focus_code": "low_conviction_or_no_valid_order",
                "primary_focus_summary": "近期高频问题是有效订单不足，应优先看信号强度和候选质量。",
            }
        },
    )
    _write_json(
        review_root / "cloud_review_history" / f"{as_of}__demo.json",
        {
            "status": "ok",
            "guard_grade": "B",
            "primary_cause": {
                "code": "edge_not_proven_by_offline_eval",
                "summary": "云端判断当前优势还没被正式证据证明。",
            },
            "recommendations": ["先补 paper 验证"],
        },
    )

    case_pack = _load_review_case_pack_snapshot(as_of_date=as_of)
    memory = _load_review_memory_snapshot(as_of_date=as_of)
    quality = _load_strategy_quality_snapshot(as_of_date=as_of)
    cloud = _load_cloud_review_snapshot(as_of_date=as_of)
    out = _build_review_cognitive_summary(
        review_case_pack=case_pack,
        review_memory=memory,
        strategy_quality=quality,
        cloud_review=cloud,
    )

    assert out["case_id"] == f"{as_of}__real"
    assert out["warning_count"] == 1
    assert out["primary_focus_code"] == "low_conviction_or_no_valid_order"
    assert out["source_lane_priority_order"] == ["real", "paper", "backfill", "replay"]
    assert out["cloud_guard_grade"] == "B"
    assert out["cloud_primary_cause_code"] == "edge_not_proven_by_offline_eval"
    assert out["local_hypothesis_codes"] == ["low_conviction_or_no_valid_order"]
    assert "review_case_pack_history" in str(out["review_case_pack_path"])
    assert "review_memory_history" in str(out["review_memory_path"])
    assert "strategy_quality_history" in str(out["strategy_quality_path"])
    assert "cloud_review_history" in str(out["cloud_review_path"])


def test_build_review_cognitive_display_blocks_locks_user_facing_copy() -> None:
    display = _build_review_cognitive_display_blocks(
        {
            "as_of_date": "2026-03-07",
            "source_lane": "real",
            "source_lane_priority_order": ["real", "paper", "backfill", "replay"],
            "local_hypothesis_count": 1,
            "local_hypothesis_codes": ["low_conviction_or_no_valid_order"],
            "primary_focus_summary": "近期高频问题是有效订单不足，应优先看信号强度和候选质量。",
            "cloud_primary_cause_summary": "云端判断当前优势还没被正式证据证明。",
            "cloud_recommendations": ["先补 paper 验证"],
            "warnings": [
                {
                    "summary": "计划层信号偏弱，说明当前更像观望而不是强行出手。",
                    "scope": "market_environment=bear",
                    "source_lane": "real",
                    "research_candidate": False,
                    "hit_count": 2,
                    "last_hit_date": "2026-03-07",
                }
            ],
            "review_case_pack_path": "runtime_data/review/review_case_pack_last.json",
            "review_memory_path": "runtime_data/review/review_memory_last.json",
            "strategy_quality_path": "runtime_data/review/strategy_quality_last.json",
            "cloud_review_path": "runtime_data/review/cloud_review_last.json",
        }
    )

    assert display["lane_priority_line"] == "- 经验优先级：正式真实(real) > 纸面验证(paper) > 历史回放(backfill/replay，研究候选)"
    assert display["case_summary_line"] == "- 案卷摘要：as_of=2026-03-07；lane=正式真实(real)；性质=正式优先；候选原因=1"
    assert display["hypothesis_line"] == "- 本地候选原因：low_conviction_or_no_valid_order"
    assert display["primary_focus_line"] == "- 当前最该优先修： 近期高频问题是有效订单不足，应优先看信号强度和候选质量。"
    assert display["cloud_primary_cause_line"] == "- 云端主因判断： 云端判断当前优势还没被正式证据证明。"
    assert display["cloud_recommendation_header"] == "- 云端建议（只读）："
    assert display["cloud_recommendation_lines"] == ["  - 先补 paper 验证"]
    assert display["warning_header"] == "- 活跃经验提醒："
    assert display["warning_lines"] == [
        "  - 计划层信号偏弱，说明当前更像观望而不是强行出手。｜范围=market_environment=bear｜来源=正式真实(real)｜性质=正式优先｜命中=2｜最近=2026-03-07"
    ]
    assert (
        display["source_caption"]
        == "来源：case=`runtime_data/review/review_case_pack_last.json`；memory=`runtime_data/review/review_memory_last.json`；quality=`runtime_data/review/strategy_quality_last.json`；cloud=`runtime_data/review/cloud_review_last.json`"
    )


def test_build_review_cognitive_summary_and_display_keep_empty_state_clean() -> None:
    out = _build_review_cognitive_summary(
        review_case_pack=None,
        review_memory=None,
        strategy_quality=None,
        cloud_review=None,
    )
    display = _build_review_cognitive_display_blocks(out)

    assert out["case_id"] == ""
    assert out["as_of_date"] == ""
    assert out["source_lane"] == ""
    assert out["local_hypothesis_count"] == 0
    assert out["local_hypothesis_codes"] == []
    assert out["warning_count"] == 0
    assert out["warnings"] == []
    assert out["case_count"] == 0
    assert out["issue_type_count"] == 0
    assert out["primary_focus_code"] == ""
    assert out["cloud_guard_grade"] == ""
    assert out["cloud_recommendations"] == []
    assert out["review_case_pack_path"] == ""
    assert out["review_memory_path"] == ""
    assert out["strategy_quality_path"] == ""
    assert out["cloud_review_path"] == ""
    assert display["case_summary_line"] == ""
    assert display["lane_priority_line"] == ""
    assert display["hypothesis_line"] == ""
    assert display["primary_focus_line"] == ""
    assert display["cloud_primary_cause_line"] == ""
    assert display["cloud_recommendation_header"] == ""
    assert display["cloud_recommendation_lines"] == []
    assert display["warning_header"] == ""
    assert display["warning_lines"] == []
    assert display["source_caption"] == ""


def test_promotion_review_loaders_fall_back_to_latest_when_history_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    review_root = tmp_path / "runtime_data" / "review"
    _write_json(
        review_root / "review_case_pack_last.json",
        {
            "case_meta": {"case_id": "2026-03-08__real", "as_of_date": "2026-03-08", "source_lane": "real"},
            "local_hypothesis_candidates": [{"code": "latest_only"}],
        },
    )
    _write_json(
        review_root / "review_memory_last.json",
        {
            "summary": {"source_lane_priority_order": ["real", "paper", "backfill", "replay"]},
            "active_experience_warnings": [
                {
                    "code": "latest_only",
                    "summary": "没有 history 时应回退到 latest。",
                    "scope": "market_environment=bull",
                    "source_lane": "real",
                    "research_candidate": False,
                    "hit_count": 1,
                    "last_hit_date": "2026-03-08",
                }
            ],
        },
    )
    _write_json(
        review_root / "strategy_quality_last.json",
        {
            "summary": {
                "case_count": 1,
                "issue_type_count": 1,
                "primary_focus_code": "latest_only",
                "primary_focus_summary": "没有 history 时应回退到 latest。",
            }
        },
    )
    _write_json(
        review_root / "cloud_review_last.json",
        {
            "status": "ok",
            "guard_grade": "B",
            "primary_cause": {"code": "latest_only", "summary": "没有 history 时应回退到 latest。"},
            "recommendations": ["继续看 latest"],
        },
    )

    case_pack = _load_review_case_pack_snapshot(as_of_date="2026-03-07")
    memory = _load_review_memory_snapshot(as_of_date="2026-03-07")
    quality = _load_strategy_quality_snapshot(as_of_date="2026-03-07")
    cloud = _load_cloud_review_snapshot(as_of_date="2026-03-07")

    assert str(case_pack.get("_snapshot_path") or "").endswith("review_case_pack_last.json")
    assert str(memory.get("_snapshot_path") or "").endswith("review_memory_last.json")
    assert str(quality.get("_snapshot_path") or "").endswith("strategy_quality_last.json")
    assert str(cloud.get("_snapshot_path") or "").endswith("cloud_review_last.json")
