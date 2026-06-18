from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from zservices.trading.candidate_generation_config.index_service import CandidateGenerationConfigRegistry
from zservices.trading.candidate_generation_governance_service import (
    evaluate_and_maybe_promote_candidate_generation,
)


def _write_registry(
    base_dir: Path,
    *,
    env_tag: str,
    current_version_id: str,
    challenger_version_id: str,
) -> Path:
    safe = (env_tag or "global").replace("/", "_")
    path = base_dir / f"candidate_generation_registry__{safe}.json"
    payload = {
        "current": {"version_id": str(current_version_id), "config": {}},
        "challenger": {"version_id": str(challenger_version_id), "config": {}},
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _write_history_snapshot(
    base_dir: Path,
    *,
    d: date,
    suffix: str,
    symbols_by_trader: dict[str, list[str]],
) -> Path:
    history_dir = base_dir / "candidate_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    path = history_dir / f"{d.isoformat()}_candidate_symbols_by_trader__{suffix}.json"
    payload = {"candidate_symbols_by_trader": symbols_by_trader}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def test_governance_decision_is_explicit_and_non_promoting_by_default(tmp_path: Path) -> None:
    reg = CandidateGenerationConfigRegistry(base_dir=str(tmp_path))
    reg.ensure_bootstrap_defaults(env_tag="global")
    _write_registry(
        tmp_path, env_tag="global", current_version_id="v_cur", challenger_version_id="v_ch"
    )

    d2 = date(2025, 1, 2)
    d1 = d2 - timedelta(days=1)
    _write_history_snapshot(
        tmp_path, d=d1, suffix="v_cur", symbols_by_trader={"stable": ["A", "B", "C"]}
    )
    _write_history_snapshot(
        tmp_path, d=d1, suffix="shadow_v_ch", symbols_by_trader={"stable": ["B", "C", "D"]}
    )
    _write_history_snapshot(
        tmp_path, d=d2, suffix="v_cur", symbols_by_trader={"stable": ["A", "B"]}
    )
    _write_history_snapshot(
        tmp_path, d=d2, suffix="shadow_v_ch", symbols_by_trader={"stable": ["A", "B"]}
    )

    decision = evaluate_and_maybe_promote_candidate_generation(
        as_of_date=d2.isoformat(),
        env_tag="global",
        lookback_calendar_days=10,
        min_samples=2,
        dry_run=False,
        registry=reg,
        registry_base_dir=str(tmp_path),
    )

    assert decision.promoted is False
    assert decision.action in {"HOLD", "DRY_RUN_HOLD", "NOOP"}
    assert decision.current_version_id == "v_cur"
    assert decision.challenger_version_id == "v_ch"
    metrics: Any = decision.metrics
    evidence: Any = decision.evidence
    assert isinstance(metrics, dict)
    assert "sample_count" in metrics
    assert isinstance(evidence, dict)
    assert "note" in evidence


def test_governance_can_force_promote(tmp_path: Path) -> None:
    reg = CandidateGenerationConfigRegistry(base_dir=str(tmp_path))
    reg.ensure_bootstrap_defaults(env_tag="global")
    _write_registry(
        tmp_path, env_tag="global", current_version_id="v_cur", challenger_version_id="v_ch"
    )

    d = date(2025, 1, 2)
    _write_history_snapshot(tmp_path, d=d, suffix="v_cur", symbols_by_trader={"stable": ["A"]})
    _write_history_snapshot(
        tmp_path, d=d, suffix="shadow_v_ch", symbols_by_trader={"stable": ["A"]}
    )

    decision = evaluate_and_maybe_promote_candidate_generation(
        as_of_date=d.isoformat(),
        env_tag="global",
        lookback_calendar_days=5,
        min_samples=1,
        dry_run=False,
        force_promote=True,
        registry=reg,
        registry_base_dir=str(tmp_path),
    )

    assert decision.promoted is True
    assert decision.action == "PROMOTE"
    assert (reg.get_current("global") or {}).get("version_id") == "v_ch"
    assert (reg.get_challenger("global") or {}).get("version_id") == "v_cur"


def test_governance_rejects_invalid_as_of_date(tmp_path: Path) -> None:
    reg = CandidateGenerationConfigRegistry(base_dir=str(tmp_path))
    reg.ensure_bootstrap_defaults(env_tag="global")
    _write_registry(
        tmp_path, env_tag="global", current_version_id="v_cur", challenger_version_id="v_ch"
    )

    with pytest.raises(ValueError):
        evaluate_and_maybe_promote_candidate_generation(
            as_of_date="not-a-date",
            env_tag="global",
            registry=reg,
            registry_base_dir=str(tmp_path),
        )


def test_governance_returns_explicit_hold_when_history_is_empty(tmp_path: Path) -> None:
    reg = CandidateGenerationConfigRegistry(base_dir=str(tmp_path))
    reg.ensure_bootstrap_defaults(env_tag="global")
    _write_registry(
        tmp_path, env_tag="global", current_version_id="v_cur", challenger_version_id="v_ch"
    )

    decision = evaluate_and_maybe_promote_candidate_generation(
        as_of_date="2025-01-02",
        env_tag="global",
        lookback_calendar_days=5,
        min_samples=1,
        dry_run=False,
        registry=reg,
        registry_base_dir=str(tmp_path),
    )

    assert decision.action == "HOLD"
    assert decision.reason == "insufficient_samples"
    assert decision.promoted is False
    assert decision.metrics["sample_count"] == 0
    assert decision.metrics["per_day"] == []
