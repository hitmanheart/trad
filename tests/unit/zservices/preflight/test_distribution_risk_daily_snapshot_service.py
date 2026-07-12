"""
文件路径：tests/unit/zservices/preflight/test_distribution_risk_daily_snapshot_service.py
文件名：test_distribution_risk_daily_snapshot_service.py
文件职责：验证 `distribution_risk_daily_snapshot` 的 research-only 抽取、source 优先级与历史回放语义。
"""

from __future__ import annotations

import json
from pathlib import Path

from share.utils.structure_intent_runtime_resolver import FULLSCOPE_RELATIVE_PATH
from zservices.preflight.distribution_risk_daily_snapshot_service import (
    FULLSCOPE_SOURCE_MODE,
    OUT_HISTORY_DIR_NAME,
    OUT_LAST_NAME,
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    SOURCE_SELECTION_POLICY,
    generate_distribution_risk_daily_snapshot,
    generate_distribution_risk_daily_snapshot_batch,
)


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(item) for item in value]


def _report_window(*, trade_date: str, score: float) -> dict[str, object]:
    report = _report_payload(trade_date=trade_date, score=score)
    results = _require_object(report["results"])
    return _require_object_rows(results["windows"])[0]


def _fullscope_last_under(runtime_root: Path) -> Path:
    return runtime_root / FULLSCOPE_RELATIVE_PATH


def _fullscope_root_under(runtime_root: Path) -> Path:
    return _fullscope_last_under(runtime_root).parent


def _report_payload(
    *, trade_date: str, score: float, symbol: str = "000001.SZ", generated_at: str = "2026-05-30T08:00:00Z"
) -> dict[str, object]:
    return {
        "generated_at": generated_at,
        "run_id": f"demo_{trade_date}",
        "research_only": True,
        "formal_use_allowed": False,
        "results": {
            "windows": [
                {
                    "trade_date": trade_date,
                    "symbol_readout_map": {
                        symbol: {
                            "trade_date": trade_date,
                            "structure_label": "distribution_risk_warning",
                            "risk_flags": ["distribution_risk_warning"],
                            "context_tags": ["watch_list"],
                            "label_confidence": 0.81,
                            "score_confidence": 0.73,
                            "rule_support_count": 3,
                            "rule_conflict_count": 0,
                            "row_status": "ready",
                            "coverage_ratio": 1.0,
                            "missing_required_features": [],
                            "freshness_days": 0,
                            "structure_scores": {
                                "distribution_risk_score": score,
                                "pullback_quality": 0.32,
                            },
                        }
                    },
                }
            ]
        },
    }


def test_generate_distribution_risk_daily_snapshot_prefers_fullscope_source(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    fullscope_last = _fullscope_last_under(runtime_root)
    legacy_last = runtime_root / "tmp" / "structure_intent_report_last.json"
    _write_json(fullscope_last, _report_payload(trade_date="2026-05-29", score=0.69, generated_at="2026-05-30T08:00:00Z"))
    _write_json(legacy_last, _report_payload(trade_date="2026-05-29", score=0.12, generated_at="2026-05-30T08:30:00Z"))

    out = generate_distribution_risk_daily_snapshot(input_root=runtime_root, output_root=runtime_root, write=True)

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    assert out["as_of_date"] == "2026-05-29"
    source_report = _require_object(out["source_report"])
    assert source_report["source_mode"] == FULLSCOPE_SOURCE_MODE
    symbol_snapshot_map = _require_object(out["symbol_snapshot_map"])
    row = _require_object(symbol_snapshot_map["000001.SZ"])
    assert row["structure_distribution_risk_score"] == 69.0
    assert row["structure_distribution_risk_level"] == "high"
    assert row["producer_version"] == PRODUCER_VERSION
    assert (runtime_root / OUT_LAST_NAME).exists()
    assert any((runtime_root / OUT_HISTORY_DIR_NAME).glob("*.json"))


def test_generate_distribution_risk_daily_snapshot_blocks_legacy_tmp_even_before_cutover(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    legacy_last = runtime_root / "tmp" / "structure_intent_report_last.json"
    _write_json(legacy_last, _report_payload(trade_date="2026-05-14", score=0.18))

    out = generate_distribution_risk_daily_snapshot(input_root=runtime_root, output_root=runtime_root, write=False)

    assert out["status"] == "missing_structure_intent_source_window"
    assert out["as_of_date"] in {"", "2026-05-14"}
    assert out["source_selection_policy"] == SOURCE_SELECTION_POLICY
    assert out["symbol_snapshot_map"] == {}


def test_generate_distribution_risk_daily_snapshot_blocks_sample_rows_preview_fallback(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    fullscope_last = _fullscope_last_under(runtime_root)
    _write_json(
        fullscope_last,
        {
            "generated_at": "2026-05-30T08:00:00Z",
            "run_id": "demo_preview_only",
            "research_only": True,
            "formal_use_allowed": False,
            "results": {
                "windows": [
                    {
                        "trade_date": "2026-05-29",
                        "sample_rows_preview": [
                            {
                                "symbol": "000001.SZ",
                                "structure_scores": {"distribution_risk_score": 0.91},
                            }
                        ],
                    }
                ]
            },
        },
    )

    out = generate_distribution_risk_daily_snapshot(input_root=runtime_root, output_root=runtime_root, write=False)

    assert out["status"] == "missing_structure_intent_source_window"
    assert out["source_selection_policy"] == SOURCE_SELECTION_POLICY
    assert out["symbol_snapshot_map"] == {}


def test_generate_distribution_risk_daily_snapshot_uses_history_for_requested_as_of_date(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    fullscope_root = _fullscope_root_under(runtime_root)
    _write_json(
        fullscope_root / "structure_intent_report_last.json",
        _report_payload(trade_date="2026-05-30", score=0.21, generated_at="2026-05-30T09:00:00Z"),
    )
    _write_json(
        fullscope_root / "structure_intent_report_history" / "2026-05-29__demo.json",
        _report_payload(trade_date="2026-05-29", score=0.77, generated_at="2026-05-29T09:00:00Z"),
    )

    out = generate_distribution_risk_daily_snapshot(
        input_root=runtime_root,
        output_root=runtime_root,
        as_of_date="2026-05-29",
        write=False,
    )

    assert out["as_of_date"] == "2026-05-29"
    symbol_snapshot_map = _require_object(out["symbol_snapshot_map"])
    row = _require_object(symbol_snapshot_map["000001.SZ"])
    assert row["structure_distribution_risk_score"] == 77.0
    diagnostics = _require_object(row["diagnostics"])
    assert diagnostics["raw_structure_distribution_risk_score"] == 0.77


def test_generate_distribution_risk_daily_snapshot_batch_builds_multiple_dates_from_one_scan(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    fullscope_root = _fullscope_root_under(runtime_root)
    _write_json(
        fullscope_root / "structure_intent_report_history" / "2026-05-30__demo.json",
        {
            "generated_at": "2026-05-30T09:00:00Z",
            "run_id": "demo_batch",
            "research_only": True,
            "formal_use_allowed": False,
            "results": {
                "windows": [
                    _report_window(trade_date="2026-05-28", score=0.77),
                    _report_window(trade_date="2026-05-29", score=0.21),
                ]
            },
        },
    )

    out = generate_distribution_risk_daily_snapshot_batch(
        input_root=runtime_root,
        output_root=runtime_root,
        as_of_dates=["2026-05-28", "2026-05-29"],
        write=True,
    )

    assert out["status"] == "ready"
    assert out["generated_dates"] == ["2026-05-28", "2026-05-29"]
    payloads_by_date = _require_object(out["payloads_by_date"])
    first_payload = _require_object(payloads_by_date["2026-05-28"])
    first_snapshot_map = _require_object(first_payload["symbol_snapshot_map"])
    first_row = _require_object(first_snapshot_map["000001.SZ"])
    assert first_row["structure_distribution_risk_score"] == 77.0
    second_payload = _require_object(payloads_by_date["2026-05-29"])
    second_snapshot_map = _require_object(second_payload["symbol_snapshot_map"])
    second_row = _require_object(second_snapshot_map["000001.SZ"])
    assert second_row["structure_distribution_risk_score"] == 21.0
    assert (runtime_root / OUT_LAST_NAME).exists()


def test_generate_distribution_risk_daily_snapshot_batch_reuses_existing_ready_history(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_json(
        runtime_root / "distribution_risk_daily_snapshot_history" / "2026-05-28__demo.json",
        {
            "schema_version": SCHEMA_VERSION,
            "producer_version": PRODUCER_VERSION,
            "generated_at": "2026-05-29T08:00:00Z",
            "status": "ready",
            "as_of_date": "2026-05-28",
            "symbol_snapshot_map": {
                "000001.SZ": {
                    "structure_distribution_risk_score": 88.0,
                }
            },
        },
    )

    out = generate_distribution_risk_daily_snapshot_batch(
        input_root=runtime_root,
        output_root=runtime_root,
        as_of_dates=["2026-05-28"],
        write=False,
    )

    assert out["status"] == "ready"
    assert out["generated_dates"] == ["2026-05-28"]
    assert out["missing_dates"] == []
    payloads_by_date = _require_object(out["payloads_by_date"])
    payload = _require_object(payloads_by_date["2026-05-28"])
    symbol_snapshot_map = _require_object(payload["symbol_snapshot_map"])
    row = _require_object(symbol_snapshot_map["000001.SZ"])
    assert row["structure_distribution_risk_score"] == 88.0
