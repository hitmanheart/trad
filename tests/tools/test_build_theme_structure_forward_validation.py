"""
文件路径：tests/tools/test_build_theme_structure_forward_validation.py
文件名：test_build_theme_structure_forward_validation.py
文件职责：验证主线结构批次4诊断 CLI 的多指数入口参数能正确传给服务层，避免对照口径失真。
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path


def test_cli_multi_index_symbols_forward_to_service(monkeypatch) -> None:
    module = importlib.import_module("tools.diagnostics.build_theme_structure_forward_validation")
    calls: list[str] = []

    def _fake_generate_theme_structure_forward_validation(**kwargs):
        calls.append(str(kwargs.get("index_daily_path")))
        return {
            "status": "ready",
            "member_window_segment": "safe",
            "status_counts": {"emotional_repair": 1},
            "acceptance_5d": {
                "passed": False,
                "direction_not_against_pairs": 0,
                "required_pair_passes": 2,
                "insufficient_sample_pairs": 1,
                "direction_against_pairs": 0,
                "blocking_pairs": [],
            },
            "degradation_summary": {"status": "degraded", "next_action": "collect_more_safe_samples_then_rerun"},
            "artifacts": {},
        }

    monkeypatch.setattr(module, "generate_theme_structure_forward_validation", _fake_generate_theme_structure_forward_validation)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_theme_structure_forward_validation.py",
            "--index-daily-path",
            "trad_data/unified/raw/index/daily/000300.SH_daily.csv",
            "--index-symbols",
            "000300.SH,000905.SH",
            "--no-write",
        ],
    )

    rc = module.main()
    assert rc == 0
    assert len(calls) == 2
    assert calls[0].endswith("000300.SH_daily.csv")
    assert calls[1].endswith("000905.SH_daily.csv")


def test_cli_can_export_blocking_samples_json(monkeypatch, tmp_path: Path) -> None:
    module = importlib.import_module("tools.diagnostics.build_theme_structure_forward_validation")
    export_path = tmp_path / "out" / "blocking_samples.json"

    def _fake_generate_theme_structure_forward_validation(**_kwargs):
        return {
            "status": "ready",
            "member_window_segment": "safe",
            "status_counts": {"emotional_repair": 1},
            "acceptance_5d": {
                "passed": False,
                "direction_not_against_pairs": 0,
                "required_pair_passes": 2,
                "insufficient_sample_pairs": 1,
                "direction_against_pairs": 0,
                "blocking_pairs": [{"pair": "emotional_repair_vs_risk_off_broad_decline", "reason": "direction_against"}],
                "blocking_pair_samples_preview": {
                    "emotional_repair_vs_risk_off_broad_decline": {
                        "horizon": "5",
                        "row_limit": 20,
                        "rows": [
                            {"as_of_date": "2026-05-28", "status": "risk_off_broad_decline"},
                            {"as_of_date": "2026-05-27", "status": "emotional_repair"},
                        ],
                    }
                },
            },
            "degradation_summary": {"status": "degraded", "next_action": "collect_more_safe_samples_then_rerun"},
            "artifacts": {},
        }

    monkeypatch.setattr(module, "generate_theme_structure_forward_validation", _fake_generate_theme_structure_forward_validation)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_theme_structure_forward_validation.py",
            "--index-symbols",
            "000300.SH",
            "--representative-status-filter",
            "lhs",
            "--blocking-samples-export-json",
            str(export_path),
            "--no-write",
        ],
    )

    rc = module.main()
    assert rc == 0
    assert export_path.exists()
    payload = json.loads(export_path.read_text(encoding="utf-8"))
    assert isinstance(payload.get("generated_at"), str)
    assert payload["generated_at"].endswith("Z")
    assert payload["research_only"] is True
    assert payload["representative_status_filter"] == "lhs"
    assert payload["horizons"] == [5, 10, 20]
    assert payload["required_5d_pair_passes"] == 2
    assert payload["min_samples_5d"] == 5
    assert payload["min_samples_10d"] == 8
    assert payload["min_samples_20d"] == 12
    assert "000300.SH" in payload["by_index"]
    ranked = payload.get("blocking_pairs_ranked")
    assert isinstance(ranked, list)
    assert len(ranked) >= 1
    assert payload["multi_index_summary"] == {"passed": 0, "total": 1}
    assert payload["top_blocking_pair"] == {"pair": "emotional_repair_vs_risk_off_broad_decline", "blocking_count": 1}
    phase5b = payload.get("phase5b_readiness")
    assert isinstance(phase5b, dict)
    assert phase5b["status"] == "blocked"
    assert phase5b["ready"] is False
    assert phase5b["reason"] == "insufficient_index_passes"
    assert phase5b["next_action"] == "collect_more_safe_samples_then_rerun"
    assert phase5b["multi_index_passed"] == 0
    assert phase5b["multi_index_total"] == 1
    assert phase5b["required_5d_pair_passes"] == 2
    assert phase5b["blocking_pair_count"] == 1
    assert phase5b["top_blocking_pair"] == {"pair": "emotional_repair_vs_risk_off_broad_decline", "blocking_count": 1}
    digest = payload.get("cli_args_digest")
    assert isinstance(digest, dict)
    assert digest["representative_status_filter"] == "lhs"
    assert digest["horizons"] == [5, 10, 20]
    assert digest["index_symbols"] == ["000300.SH"]
    assert digest["no_write"] is True
    rep = ranked[0].get("representative_dates")
    assert isinstance(rep, list)
    assert rep[0]["dates"] == ["2026-05-27"]


def test_cli_phase5b_readiness_only_prints_compact_line(monkeypatch, capsys) -> None:
    module = importlib.import_module("tools.diagnostics.build_theme_structure_forward_validation")

    def _fake_generate_theme_structure_forward_validation(**_kwargs):
        return {
            "status": "ready",
            "member_window_segment": "safe",
            "status_counts": {"emotional_repair": 1},
            "acceptance_5d": {
                "passed": False,
                "direction_not_against_pairs": 0,
                "required_pair_passes": 2,
                "insufficient_sample_pairs": 1,
                "direction_against_pairs": 0,
                "blocking_pairs": [{"pair": "emotional_repair_vs_risk_off_broad_decline", "reason": "direction_against"}],
                "blocking_pair_samples_preview": {},
            },
            "degradation_summary": {"status": "degraded", "next_action": "collect_more_safe_samples_then_rerun"},
            "artifacts": {},
        }

    monkeypatch.setattr(module, "generate_theme_structure_forward_validation", _fake_generate_theme_structure_forward_validation)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_theme_structure_forward_validation.py",
            "--index-symbols",
            "000300.SH",
            "--print-phase5b-readiness-only",
            "--no-write",
        ],
    )

    rc = module.main()
    assert rc == 0
    out = capsys.readouterr().out
    assert "phase5b_readiness " in out
    assert "ready=False" in out
    assert "reason=insufficient_index_passes" in out
    assert "[000300.SH] status " not in out
