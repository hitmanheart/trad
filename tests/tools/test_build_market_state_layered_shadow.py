"""
文件路径：tests/tools/test_build_market_state_layered_shadow.py
文件名：test_build_market_state_layered_shadow.py
文件职责：验证 MarketStateLayeredShadow v0 诊断入口保持 no-write / facts-only / 禁止正式消费者边界。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


def _write_market_facts(root: Path, symbol: str) -> Path:
    rows = []
    dates = pd.date_range("2026-01-01", periods=130, freq="D")
    for idx, trade_date in enumerate(dates):
        rows.append(
            {
                "trade_date": trade_date.strftime("%Y-%m-%d"),
                "market_environment": "trend_up" if idx >= 100 else "low_volatility",
                "market_env_confidence": 0.42 if idx >= 120 else 0.3,
                "market_env_probability_distribution_json": json.dumps(
                    {
                        "trend_up": 0.36 if idx >= 120 else 0.2,
                        "low_volatility": 0.24,
                        "neutral": 0.22,
                        "trend_down": 0.1,
                        "high_volatility": 0.08,
                    }
                ),
                "market_trend_direction": "upward",
                "market_trend_strength": 0.5,
                "market_volatility_state": "medium",
                "rsi": 45 + idx * 0.1,
                "macd": 0.03 if idx >= 100 else -0.02,
                "bollinger_position": 0.08 if idx >= 100 else -0.04,
                "volume_trend": 0.06 if idx >= 100 else -0.02,
                "drawdown_from_60d_high": -0.02,
                "rally_from_60d_low": 0.01 + idx * 0.001,
            }
        )
    path = root / f"{symbol}.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def test_build_market_state_layered_shadow_writes_only_tmp_and_keeps_forbidden_consumers(
    tmp_path: Path,
) -> None:
    from tools.diagnostics.build_market_state_layered_shadow import build_market_state_layered_shadow

    facts_dir = tmp_path / "facts"
    facts_dir.mkdir()
    symbols = ["000300.SH", "000905.SH", "000001.SH", "000852.SH"]
    files = {}
    for symbol in symbols:
        files[symbol] = {"status": "ready", "path": str(_write_market_facts(facts_dir, symbol))}
    pointer_path = tmp_path / "market_env_daily_facts_last.json"
    pointer_path.write_text(
        json.dumps(
            {
                "status": "ready",
                "model_version_id": "demo",
                "model_feature_profile": "index_core_v5",
                "model_feature_count": 16,
                "files_by_index_symbol": files,
            }
        ),
        encoding="utf-8",
    )
    breadth_path = tmp_path / "market_breadth_daily_last.json"
    breadth_path.write_text(
        json.dumps(
            {
                "status": "ready",
                "as_of_date": "2026-05-10",
                "breadth": 0.56,
                "breadth_3d_avg": 0.55,
                "breadth_7d_avg": 0.52,
                "market_state_crosscheck": {
                    "signal": "YELLOW",
                    "index_direction": "up",
                    "sector_direction": "up",
                    "stock_direction": "flat",
                },
            }
        ),
        encoding="utf-8",
    )
    sector_path = tmp_path / "sector_env_validation_last.json"
    sector_path.write_text(
        json.dumps(
            {
                "status": "research_only",
                "summary": {
                    "claim_boundary": "research_only_member_snapshot_proxy",
                    "ready_for_governed_reference": False,
                    "member_snapshot_proxy_window_used": True,
                },
            }
        ),
        encoding="utf-8",
    )
    output_root = tmp_path / "runtime_data" / "tmp" / "market_state_layered_shadow"

    payload = build_market_state_layered_shadow(
        pointer_path=pointer_path,
        breadth_path=breadth_path,
        sector_validation_path=sector_path,
        index_symbols=symbols,
        sample_days=3,
        output_root=output_root,
        write=True,
    )

    assert payload["schema_version"] == "market_state_layered_shadow_v0"
    assert payload["facts_only"] is True
    assert payload["formal_consumers"] == []
    assert payload["formal_latest_written"] is False
    assert payload["formal_history_written"] is False
    assert payload["active_pointer_updated"] is False
    assert "rl_observation" in payload["must_not_read_as"]
    assert len(payload["samples"]) == 3
    assert payload["latest_sample"]["multi_index_consensus"]["probability_top1_label"][
        "is_3_of_4_or_better"
    ] is True
    trend_review = payload["latest_sample"]["trend_resonance_shadow_review"]
    assert trend_review["status"] == "shadow_only"
    assert trend_review["formal_consumers"] == []
    assert trend_review["resonance_trend_direction_consensus"]["top_value"] in {
        "upward",
        "sideways",
        "downward",
    }
    assert trend_review["breadth_alignment"]["read"] in {
        "confirmed_by_breadth",
        "not_confirmed_by_breadth",
    }
    score_review = payload["latest_sample"]["score_resonance_shadow_review"]
    assert score_review["status"] == "shadow_only"
    assert score_review["formal_consumers"] == []
    assert "rl_observation" in score_review["must_not_read_as"]
    assert score_review["score_smoothed_trend_direction_consensus"]["top_value"] in {
        "upward",
        "sideways",
        "downward",
    }
    assert score_review["score_smoothed_candidate_trend_direction_consensus"]["top_value"] in {
        "upward",
        "sideways",
        "downward",
    }
    assert score_review["score_rows"][0]["decision_ema_span"] == 10
    assert score_review["score_rows"][0]["score_smoothed_candidate_weights"] == {
        "raw": 0.4,
        "ema_3d": 0.3,
        "ema_5d": 0.3,
    }
    assert set(score_review["score_rows"][0]["ema_scores"]) == {"3", "5", "7", "10", "20"}
    assert payload["trend_resonance_shadow_review"]["status"] == "shadow_only"
    assert payload["trend_resonance_shadow_review"]["formal_consumers"] == []
    assert payload["score_resonance_shadow_review"]["status"] == "shadow_only"
    assert payload["score_resonance_shadow_review"]["formal_consumers"] == []
    assert payload["score_resonance_shadow_review"]["score_smoothed_candidate_success_flip_threshold"] == 2
    assert payload["score_resonance_shadow_review"]["score_smoothed_candidate_read"] in {
        "score_smoothed_candidate_flip_le_2_observed",
        "score_smoothed_candidate_flip_gt_2_stop",
    }
    assert payload["score_resonance_shadow_review"]["read"] in {
        "score_smoothed_less_flip_candidate_observed",
        "score_smoothed_equal_flip_observe_only",
        "score_smoothed_not_better_stop",
    }
    p1_review = payload["p1_metric_draft_review"]
    assert p1_review["status"] == "shadow_only"
    assert p1_review["formal_consumers"] == []
    assert p1_review["required_win_count_for_p1"] == 2
    assert {row["metric"] for row in p1_review["metric_rows"]} == {
        "jump_rate",
        "turn_explanation",
        "multi_index_consensus",
    }
    assert "rl_observation" in p1_review["must_not_read_as"]
    assert payload["latest_sample"]["breadth_confirmation"]["crosscheck_signal"] == "YELLOW"
    assert Path(payload["artifacts"]["last"]).exists()


def test_build_market_state_layered_shadow_cli_passes_no_write(monkeypatch) -> None:
    import tools.diagnostics.build_market_state_layered_shadow as module

    captured: dict[str, object] = {}

    def _fake_build_market_state_layered_shadow(**kwargs):
        captured.update(kwargs)
        return {
            "schema_version": "market_state_layered_shadow_v0",
            "status": "ready",
            "facts_only": True,
            "formal_consumers": [],
            "must_not_read_as": ["rl_observation"],
            "samples": [],
            "artifacts": {},
        }

    monkeypatch.setattr(module, "build_market_state_layered_shadow", _fake_build_market_state_layered_shadow)

    rc = module.main(
        [
            "--pointer-path",
            "tmp/pointer.json",
            "--breadth-path",
            "tmp/breadth.json",
            "--sector-validation-path",
            "tmp/sector.json",
            "--index-symbols",
            "000300.SH",
            "000001.SH",
            "--sample-days",
            "2",
            "--output-root",
            "tmp/out",
            "--no-write",
        ]
    )

    assert rc == 0
    assert captured["pointer_path"] == "tmp/pointer.json"
    assert captured["breadth_path"] == "tmp/breadth.json"
    assert captured["sector_validation_path"] == "tmp/sector.json"
    assert captured["index_symbols"] == ["000300.SH", "000001.SH"]
    assert captured["sample_days"] == 2
    assert captured["output_root"] == "tmp/out"
    assert captured["write"] is False
