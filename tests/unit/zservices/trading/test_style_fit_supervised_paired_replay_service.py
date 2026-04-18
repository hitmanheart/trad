"""
文件路径：tests/unit/zservices/trading/test_style_fit_supervised_paired_replay_service.py
文件名：test_style_fit_supervised_paired_replay_service.py
文件职责：
- 验证监督式 style_fit 最小配对回放只生成隔离实验快照；
- 验证首版 rerank_scope=selected_symbols_only，不改正式 registry / 正式历史快照。
"""

from __future__ import annotations

import json
from pathlib import Path


class _FakeScorer:
    def __init__(self, scores: dict[str, float]) -> None:
        self.scores = dict(scores)

    def score(self, *, trader_type: str, symbol: str, as_of_date: str) -> float | None:
        return self.scores.get(str(symbol))


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def test_rerank_snapshot_payload_reorders_selected_symbols_only() -> None:
    from zservices.trading import style_fit_supervised_paired_replay_service as svc

    payload = {
        "as_of_date": "2026-04-16",
        "stock_selection_by_trader": {
            "stable": {
                "selected_symbols": ["600001.SH", "600002.SH", "600003.SH"],
                "scores": [0.9, 0.8, 0.7],
                "diagnostics": {},
            }
        },
    }

    out, diag = svc._rerank_snapshot_payload(  # noqa: SLF001
        payload=payload,
        scorer=_FakeScorer({"600001.SH": 0.0, "600002.SH": 0.5, "600003.SH": 1.0}),
        blend_alpha=1.0,
    )

    stable = out["stock_selection_by_trader"]["stable"]
    assert stable["selected_symbols"] == ["600003.SH", "600002.SH", "600001.SH"]
    assert stable["diagnostics"]["style_fit_supervised_paired_replay"]["rerank_scope"] == "selected_symbols_only"
    assert stable["diagnostics"]["style_fit_supervised_paired_replay"]["formal_use_allowed"] is False
    assert out["experiment"]["formal_use_allowed"] is False
    assert diag["per_trader"]["stable"]["changed_order"] is True


def test_rerank_snapshot_payload_only_changes_requested_traders() -> None:
    from zservices.trading import style_fit_supervised_paired_replay_service as svc

    payload = {
        "as_of_date": "2026-04-16",
        "stock_selection_by_trader": {
            "stable": {
                "selected_symbols": ["600001.SH", "600002.SH"],
                "scores": [0.9, 0.8],
                "diagnostics": {},
            },
            "trend": {
                "selected_symbols": ["300001.SZ", "300002.SZ"],
                "scores": [0.9, 0.8],
                "diagnostics": {},
            },
        },
    }

    out, diag = svc._rerank_snapshot_payload(  # noqa: SLF001
        payload=payload,
        scorer=_FakeScorer(
            {
                "600001.SH": 0.0,
                "600002.SH": 1.0,
                "300001.SZ": 0.0,
                "300002.SZ": 1.0,
            }
        ),
        blend_alpha=1.0,
        trader_types=["stable"],
    )

    assert out["stock_selection_by_trader"]["stable"]["selected_symbols"] == ["600002.SH", "600001.SH"]
    assert out["stock_selection_by_trader"]["trend"]["selected_symbols"] == ["300001.SZ", "300002.SZ"]
    assert "stable" in diag["per_trader"]
    assert "trend" not in diag["per_trader"]


def test_build_style_fit_experiment_snapshots_writes_isolated_copy(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading import style_fit_supervised_paired_replay_service as svc

    source_root = tmp_path / "runtime_data" / "stock_selection_history"
    output_root = tmp_path / "runtime_data" / "style_fit_experiment"
    source_payload = {
        "as_of_date": "2026-04-16",
        "stock_selection_by_trader": {
            "trend": {
                "selected_symbols": ["A", "B"],
                "scores": [10.0, 9.0],
                "diagnostics": {},
            }
        },
    }
    source_path = source_root / "2026-04-16_stock_selection_by_trader.json"
    _write_json(source_path, source_payload)
    monkeypatch.setattr(svc, "_load_trading_days", lambda start_date, end_date: ["2026-04-16"])

    summary = svc.build_style_fit_experiment_snapshots(
        source_snapshot_root=source_root,
        output_snapshot_root=output_root,
        start_date="2026-04-16",
        end_date="2026-04-16",
        blend_alpha=1.0,
        scorer=_FakeScorer({"A": 0.0, "B": 1.0}),
        trader_types=["trend"],
    )

    assert summary["status"] == "ok"
    assert summary["snapshots_written"] == 1
    assert summary["requested_trader_types"] == ["trend"]
    out_payload = json.loads((output_root / "2026-04-16_stock_selection_by_trader.json").read_text(encoding="utf-8"))
    assert out_payload["stock_selection_by_trader"]["trend"]["selected_symbols"] == ["B", "A"]
    original_payload = json.loads(source_path.read_text(encoding="utf-8"))
    assert original_payload["stock_selection_by_trader"]["trend"]["selected_symbols"] == ["A", "B"]
    assert out_payload["experiment"]["baseline_snapshot_path"].endswith("2026-04-16_stock_selection_by_trader.json")


def test_resolve_shadow_manifest_path_uses_summary_resolved_path(tmp_path: Path) -> None:
    from zservices.trading import style_fit_supervised_paired_replay_service as svc

    manifest = tmp_path / "runtime_data" / "style_fit_shadow_supervised" / "manifest.json"
    _write_json(manifest, {"models": []})
    summary = tmp_path / "runtime_data" / "tmp" / "summary.json"
    _write_json(summary, {"shadow_manifest_resolved_path": manifest.as_posix()})

    resolved, facts = svc._resolve_shadow_manifest_path(  # noqa: SLF001
        runtime_dir=tmp_path / "runtime_data",
        shadow_manifest_path="",
        shadow_summary_path=summary.as_posix(),
    )

    assert resolved == manifest
    assert facts["source"] == "explicit_shadow_summary_path"
    assert facts["candidates"][0]["exists"] is True


def test_resolve_shadow_manifest_path_falls_back_to_smoke_root_artifact(tmp_path: Path) -> None:
    from zservices.trading import style_fit_supervised_paired_replay_service as svc

    smoke_root = tmp_path / "smoke"
    manifest = smoke_root / "runtime_data" / "style_fit_shadow_supervised" / "manifest.json"
    _write_json(manifest, {"models": []})
    summary = tmp_path / "runtime_data" / "tmp" / "summary.json"
    _write_json(
        summary,
        {
            "smoke_root": smoke_root.as_posix(),
            "manifest_shadow_fields": {
                "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/manifest.json",
            },
        },
    )

    resolved, facts = svc._resolve_shadow_manifest_path(  # noqa: SLF001
        runtime_dir=tmp_path / "runtime_data",
        shadow_manifest_path="",
        shadow_summary_path=summary.as_posix(),
    )

    assert resolved == manifest
    assert any(
        row["source"] == "summary.manifest_shadow_fields.style_fit_shadow_artifact_path@smoke_root" and row["exists"]
        for row in facts["candidates"]
    )


def test_build_plan_comparability_row_reports_signal_and_zero_reason(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading import style_fit_supervised_paired_replay_service as svc
    from zservices.trading import trading_plan_offline_evaluation_service as offline_eval_svc

    plan_root = tmp_path / "plans"
    day1 = plan_root / "2026-04-07"
    day1.mkdir(parents=True, exist_ok=True)
    (day1 / "trading_plan_trend.json").write_text(
        json.dumps({"signals": [{"symbol": "300001.SZ", "target_position": 0.2}], "diagnostics": {}}),
        encoding="utf-8",
    )
    day2 = plan_root / "2026-04-08"
    day2.mkdir(parents=True, exist_ok=True)
    (day2 / "trading_plan_trend.json").write_text(
        json.dumps(
            {
                "signals": [],
                "diagnostics": {
                    "trader": {"reason": "rl_serving_no_actionable_signals"},
                    "trade_gate": {"evidence": {"plan_summary": {"status": "no_signals"}}},
                    "executable_orders": {"reason": "no_signals"},
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(svc, "_load_trading_days", lambda start_date, end_date: ["2026-04-07", "2026-04-08"])
    monkeypatch.setattr(offline_eval_svc, "_extract_signals_list", lambda payload: list(payload.get("signals") or []))
    monkeypatch.setattr(offline_eval_svc, "_signals_to_engine_format", lambda sigs: list(sigs))
    monkeypatch.setattr(offline_eval_svc, "_dedup_keep_order", lambda items: list(dict.fromkeys(items)))
    monkeypatch.setattr(
        offline_eval_svc,
        "_filter_universe_for_calendar_alignment",
        lambda *, universe, window_start, window_end, context: (list(universe), []),
    )

    row = svc._build_plan_comparability_row(  # noqa: SLF001
        plan_root=plan_root,
        trader_type="trend",
        horizon=2,
        window_end="2026-04-08",
    )

    assert row["status"] == "comparable_candidate"
    assert row["nonempty_signal_days"] == 1
    assert row["filtered_universe_size"] == 1
    assert any("rl_serving_no_actionable_signals" in key for key in row["zero_signal_reason_counts"].keys())


def test_build_paired_precheck_summary_requires_both_sides_comparable() -> None:
    from zservices.trading import style_fit_supervised_paired_replay_service as svc

    summary = svc._build_paired_precheck_summary(  # noqa: SLF001
        baseline={
            "rows_by_window_end": {
                "2026-04-08": {
                    "trend__5": {"status": "comparable_candidate", "filtered_universe_size": 7, "comparable": True}
                }
            }
        },
        experiment={
            "rows_by_window_end": {
                "2026-04-08": {
                    "trend__5": {"status": "empty_universe_candidate", "filtered_universe_size": 0, "comparable": False}
                }
            }
        },
    )

    assert summary["paired_comparable_items"] == 0
    assert summary["recommended_window_ends"] == []
