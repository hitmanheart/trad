"""
文件路径：tests/tools/test_run_fair25d_local_intent_shadow_attribution.py
文件名：test_run_fair25d_local_intent_shadow_attribution.py
文件职责：验证 fair25d 本地学习意图影子归因只接受同源冻结输入。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools import run_fair25d_local_intent_shadow_attribution as module


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _build_reference(tmp_path: Path, *, selector_id: str = "selector-current") -> Path:
    plan_root = tmp_path / "plans"
    days = [f"2026-01-{day:02d}" for day in range(1, 26)]
    for day in days:
        for trader in module.FORMAL_TRADERS:
            _write_json(
                plan_root / day / f"trading_plan_{trader}.json",
                {
                    "plan_metadata": {
                        "stock_selection": {"stock_selector_version_id": selector_id},
                        "rl_runtime": {"incumbents_by_trader": {trader: {"artifact_id": f"rl-{trader}"}}},
                    },
                    "signals": [],
                },
            )
    seed_path = tmp_path / "accounting" / "account_snapshot_history" / f"{days[0]}_account_snapshot.json"
    _write_json(seed_path, {"cash": 200000.0, "current_portfolio_value": 200000.0})
    offline_path = tmp_path / "offline.json"
    _write_json(
        offline_path,
        {
            "window_end": days[-1],
            "inputs": {"artifact_identity": "research_formal_current_protected"},
            "results": {
                f"{trader}__25": {
                    "window_start": days[0],
                    "window_end": days[-1],
                    "plan_coverage_ratio": 1.0,
                    "effective_25d_evidence": {
                        "status": "ok",
                        "days_with_valid_decision": 25,
                        "valid_decision_ratio": 1.0,
                    },
                    "candidate": {"metrics": {"total_return": 0.01, "max_drawdown": -0.02, "final_value": 202000.0}},
                }
                for trader in module.FORMAL_TRADERS
            },
        },
    )
    replay_path = tmp_path / "replay.json"
    _write_json(
        replay_path,
        {
            "status": "ok",
            "alignment_mode": "formal-current",
            "request_fingerprint": "fair-fp",
            "results": {
                "effective_plan_root": plan_root.as_posix(),
                "replay_window_coverage_facts": {
                    "status": "ok",
                    "can_be_used_for_replace_decision": True,
                    "required_for_replace_decision": True,
                    "expected_trading_days": 25,
                    "complete_trading_days": 25,
                    "missing_days_union_count": 0,
                    "facts_only": True,
                },
                "effective_plan_days": {"count": 25, "sample": days},
                "current_incumbents_snapshot": {
                    "stock_selector": {"version_id": selector_id},
                    "rl_incumbents": {"by_trader": {trader: {"artifact_id": f"rl-{trader}"} for trader in module.FORMAL_TRADERS}},
                },
                "backfill": {
                    "rolling_research_account": {
                        "account_snapshot_root": seed_path.parent.parent.as_posix(),
                        "seed_snapshot_path": seed_path.as_posix(),
                    }
                },
                "offline_eval_replay": {"items": [{"artifacts": {"research_snapshot": offline_path.as_posix()}}]},
            },
        },
    )
    return replay_path


def test_fair25d_reference_allows_only_the_account_seed_plan_day(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    replay_path = _build_reference(tmp_path)
    plan_root = tmp_path / "plans"
    seed_day = "2025-12-31"
    for trader in module.FORMAL_TRADERS:
        _write_json(
            plan_root / seed_day / f"trading_plan_{trader}.json",
            {
                "plan_metadata": {
                    "stock_selection": {"stock_selector_version_id": "selector-current"},
                    "rl_runtime": {"incumbents_by_trader": {trader: {"artifact_id": f"rl-{trader}"}}},
                },
                "signals": [],
            },
        )
    replay = json.loads(replay_path.read_text(encoding="utf-8"))
    seed_path = tmp_path / "accounting" / "account_snapshot_history" / f"{seed_day}_account_snapshot.json"
    _write_json(seed_path, {"cash": 200000.0, "current_portfolio_value": 200000.0})
    replay["results"]["backfill"]["rolling_research_account"]["seed_snapshot_path"] = seed_path.as_posix()
    replay_path.write_text(json.dumps(replay), encoding="utf-8")

    reference = module._load_fair25d_reference(replay_path, ["stable"])

    assert len(reference["plan_days"]) == 25
    assert reference["seed_plan_day"] == seed_day


def test_fair25d_reference_accepts_seed_plan_inside_the_25_execution_day_window(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    replay_path = _build_reference(tmp_path)
    replay = json.loads(replay_path.read_text(encoding="utf-8"))
    plan_root = tmp_path / "plans"
    extra_day = "2026-01-26"
    for trader in module.FORMAL_TRADERS:
        _write_json(
            plan_root / extra_day / f"trading_plan_{trader}.json",
            {
                "plan_metadata": {
                    "stock_selection": {"stock_selector_version_id": "selector-current"},
                    "rl_runtime": {"incumbents_by_trader": {trader: {"artifact_id": f"rl-{trader}"}}},
                },
                "signals": [],
            },
        )
    offline_path = tmp_path / "offline.json"
    offline = json.loads(offline_path.read_text(encoding="utf-8"))
    offline["window_end"] = extra_day
    for trader in module.FORMAL_TRADERS:
        offline["results"][f"{trader}__25"]["window_end"] = extra_day
    offline_path.write_text(json.dumps(offline), encoding="utf-8")
    seed_path = tmp_path / "accounting" / "account_snapshot_history" / "2026-01-01_account_snapshot.json"
    replay["results"]["backfill"]["rolling_research_account"].update(
        {
            "seed_snapshot_path": seed_path.as_posix(),
            "execution_day_count": 25,
            "execution_days": [{"execution_date": f"2026-01-{day:02d}"} for day in range(2, 27)],
        }
    )
    replay_path.write_text(json.dumps(replay), encoding="utf-8")

    reference = module._load_fair25d_reference(replay_path, ["trend"])

    assert len(reference["plan_days"]) == 26
    assert reference["execution_day_count"] == 25
    assert reference["seed_plan_day"] == ""

    calls: dict[str, object] = {}
    monkeypatch.setattr(
        module,
        "build_local_intent_shadow_plan_sandbox",
        lambda **kwargs: calls.update(kwargs) or {"counts": {"written": 26}},
    )
    monkeypatch.setattr(
        module,
        "generate_paper_trading_last_report",
        lambda **_: {"status": "ok", "result": {"metrics_basic": {}}},
    )
    output = module.generate_fair25d_local_intent_shadow_attribution(
        fair25d_replay_report=replay_path,
        sandbox_root=tmp_path / "temp" / "fair",
        traders=["trend"],
        write=False,
    )

    assert output["reference"]["execution_day_count"] == 25
    assert calls["start_date"] == "2026-01-01"
    assert calls["end_date"] == "2026-01-26"


def test_fair25d_reference_reuses_exact_formal_metrics_and_200k_seed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    replay_path = _build_reference(tmp_path)
    monkeypatch.setattr(
        module,
        "build_local_intent_shadow_plan_sandbox",
        lambda **_: {"counts": {"written": 25}},
    )
    monkeypatch.setattr(
        module,
        "generate_paper_trading_last_report",
        lambda **_: {
            "status": "ok",
            "result": {"metrics_basic": {"total_return": 0.02, "max_drawdown": -0.01, "final_value": 204000.0}},
        },
    )

    out = module.generate_fair25d_local_intent_shadow_attribution(
        fair25d_replay_report=replay_path,
        sandbox_root=tmp_path / "temp" / "fair",
        traders=["stable"],
        write=False,
    )

    assert out["mode"] == "fair25d_local_intent_shadow_reference"
    assert out["schema_version"] == "fair25d_local_intent_shadow_attribution_v1"
    assert out["reference"]["request_fingerprint"] == "fair-fp"
    assert out["by_trader"]["stable"]["formal"]["total_return"] == 0.01
    assert (
        out["by_trader"]["stable"]["delta"][
            "total_return_delta_local_intent_shadow_minus_formal"
        ]
        == 0.01
    )
    assert out["promotion_eligible"] is False


def test_fair25d_reference_accepts_research_snapshot_offline_artifact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    replay_path = _build_reference(tmp_path)
    replay = json.loads(replay_path.read_text(encoding="utf-8"))
    artifacts = replay["results"]["offline_eval_replay"]["items"][0]["artifacts"]
    invalid_history = tmp_path / "invalid-history.json"
    invalid_history.write_text("not JSON", encoding="utf-8")
    artifacts["history"] = invalid_history.as_posix()
    replay_path.write_text(json.dumps(replay), encoding="utf-8")

    monkeypatch.setattr(
        module,
        "build_local_intent_shadow_plan_sandbox",
        lambda **_: {"counts": {"written": 25}},
    )
    monkeypatch.setattr(
        module,
        "generate_paper_trading_last_report",
        lambda **_: {
            "status": "ok",
            "result": {"metrics_basic": {"total_return": 0.02, "max_drawdown": -0.01, "final_value": 204000.0}},
        },
    )

    out = module.generate_fair25d_local_intent_shadow_attribution(
        fair25d_replay_report=replay_path,
        sandbox_root=tmp_path / "temp" / "fair",
        traders=["stable"],
        write=False,
    )

    assert out["reference"]["request_fingerprint"] == "fair-fp"


def test_fair25d_reference_rejects_plan_identity_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    replay_path = _build_reference(tmp_path)
    bad_plan = tmp_path / "plans" / "2026-01-03" / "trading_plan_stable.json"
    payload = json.loads(bad_plan.read_text(encoding="utf-8"))
    payload["plan_metadata"]["stock_selection"]["stock_selector_version_id"] = "selector-old"
    bad_plan.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(RuntimeError, match="fair25d_plan_identity_mismatch:stable:2026-01-03"):
        module.generate_fair25d_local_intent_shadow_attribution(
            fair25d_replay_report=replay_path,
            sandbox_root=tmp_path / "temp" / "fair",
            traders=["stable"],
            write=False,
        )


@pytest.mark.parametrize(
    "case",
    [
        "history_only", "missing_snapshot", "missing_identity", "invalid_identity",
        "historical_identity", "empty_snapshot", "malformed_snapshot",
    ],
)
def test_fair25d_reference_rejects_unavailable_active_artifact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    replay_path = _build_reference(tmp_path)
    replay = json.loads(replay_path.read_text(encoding="utf-8"))
    artifacts = replay["results"]["offline_eval_replay"]["items"][0]["artifacts"]
    offline_path = tmp_path / "offline.json"
    if case == "history_only":
        artifacts["history"] = artifacts.pop("research_snapshot")
    elif case == "missing_snapshot":
        artifacts["history"] = artifacts["research_snapshot"]
        artifacts["research_snapshot"] = (tmp_path / "missing.json").as_posix()
    elif case == "empty_snapshot":
        _write_json(offline_path, {})
    elif case == "malformed_snapshot":
        offline_path.write_text("not JSON", encoding="utf-8")
    else:
        offline = json.loads(offline_path.read_text(encoding="utf-8"))
        if case == "missing_identity":
            offline.pop("inputs")
        else:
            offline["inputs"]["artifact_identity"] = (
                "formal_official_historical" if case == "historical_identity" else "invalid"
            )
        _write_json(offline_path, offline)
    _write_json(replay_path, replay)

    with pytest.raises(RuntimeError, match="fair25d_offline_eval_artifact_missing"):
        module._load_fair25d_reference(replay_path, ["stable"])


def test_fair25d_reference_rejects_legacy_signal_activity_only_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    replay_path = _build_reference(tmp_path)
    offline_path = tmp_path / "offline.json"
    offline = json.loads(offline_path.read_text(encoding="utf-8"))
    evidence = offline["results"]["stable__25"]["effective_25d_evidence"]
    evidence.pop("days_with_valid_decision")
    evidence.pop("valid_decision_ratio")
    evidence["days_with_any_signal"] = 25
    offline_path.write_text(json.dumps(offline), encoding="utf-8")

    with pytest.raises(RuntimeError, match="fair25d_valid_decision_evidence_missing:stable"):
        module.generate_fair25d_local_intent_shadow_attribution(
            fair25d_replay_report=replay_path,
            sandbox_root=tmp_path / "temp" / "fair",
            traders=["stable"],
            write=False,
        )
