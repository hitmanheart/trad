"""
Path: tests/zinfra/persistence/test_model_artifact_utils.py
Role: Test find_latest_rl_model utility function.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from zinfra.persistence.model_artifact_store import ModelArtifactStore
from zinfra.persistence.model_artifact_utils import find_best_incumbent_model, find_latest_rl_model

ModelMetadata = dict[str, object]


def test_model_artifact_store_honors_isolated_filesystem_base_dir(tmp_path: Path) -> None:
    base_dir = tmp_path / "research" / "trial_000" / "model_artifacts"
    store = ModelArtifactStore(
        persistence_type="filesystem",
        persistence_config={"base_dir": str(base_dir)},
        instance_name="test_research_artifact_store",
    )

    artifact_id = store.save_model(
        model_key="trader_rl_explorer_test",
        model_obj={"test": True},
        metadata={"scope": "research_only"},
    )

    assert artifact_id == "trader_rl_explorer_test"
    assert (base_dir / "models" / "trader_rl_explorer_test.zip").exists()
    assert (base_dir / "metadata" / "trader_rl_explorer_test.json").exists()

    store.update_metadata(
        artifact_id=artifact_id,
        metadata={"promotion_decision": {"promoted": False}},
    )
    persisted = json.loads(
        (base_dir / "metadata" / "trader_rl_explorer_test.json").read_text(encoding="utf-8")
    )
    assert persisted["scope"] == "research_only"
    assert persisted["promotion_decision"] == {"promoted": False}


def _make_model_entry(
    artifact_id: str,
    trader_type: str,
    as_of_date: str,
    passed: bool | None = True,
    *,
    evidence_passed: bool | None = True,
    profitability_mean: float | None = None,
    risk_adjusted_return_mean: float | None = None,
    max_drawdown_mean: float | None = None,
    win_rate_mean: float | None = None,
    turnover_cost_ratio: float | None = None,
    signature: dict[str, object] | None = None,
    manifest_path: str | None = None,
    metadata_state: str = "final",
) -> dict[str, object]:
    meta: ModelMetadata = {
        "trader_type": trader_type,
        "as_of_date": as_of_date,
        "metadata_state": metadata_state,
    }
    if passed is not None:
        meta["quality_gate"] = {
            "passed": passed,
            "profitability_mean": profitability_mean if profitability_mean is not None else 0.0,
            "win_rate_mean": win_rate_mean if win_rate_mean is not None else 0.0,
        }
    if evidence_passed is not None:
        meta["evidence_gate"] = {"passed": evidence_passed}
    if signature is not None:
        meta["model_compatibility_signature"] = dict(signature)
    if manifest_path is not None:
        meta["manifest_path"] = str(manifest_path)
    return {
        "artifact_id": artifact_id,
        "metadata": meta,
    }


def test_returns_latest_by_date() -> None:
    store = MagicMock()
    store.list_models.return_value = [
        _make_model_entry("m1", "stable", "2026-01-01"),
        _make_model_entry("m2", "stable", "2026-02-01"),
        _make_model_entry("m3", "stable", "2026-01-15"),
    ]
    result = find_latest_rl_model(store, "stable")
    assert result == "m2"
    store.list_models.assert_called_once_with(prefix="trader_rl_stable")


def test_filters_failed_quality_gate() -> None:
    store = MagicMock()
    store.list_models.return_value = [
        _make_model_entry("m1", "stable", "2026-02-01", passed=False),
        _make_model_entry("m2", "stable", "2026-01-01", passed=True),
    ]
    result = find_latest_rl_model(store, "stable", require_quality_gate=True)
    assert result == "m2"


def test_all_failed_returns_none() -> None:
    store = MagicMock()
    store.list_models.return_value = [
        _make_model_entry("m1", "stable", "2026-02-01", passed=False),
    ]
    result = find_latest_rl_model(store, "stable", require_quality_gate=True)
    assert result is None


def test_skip_quality_gate_returns_latest() -> None:
    store = MagicMock()
    store.list_models.return_value = [
        _make_model_entry("m1", "stable", "2026-02-01", passed=False),
        _make_model_entry("m2", "stable", "2026-01-01", passed=True),
    ]
    result = find_latest_rl_model(store, "stable", require_quality_gate=False)
    assert result == "m1"


def test_empty_store_returns_none() -> None:
    store = MagicMock()
    store.list_models.return_value = []
    result = find_latest_rl_model(store, "stable")
    assert result is None


def test_legacy_missing_quality_gate_is_allowed() -> None:
    """Legacy artifacts without quality_gate should still be eligible when require_quality_gate=True."""
    store = MagicMock()
    store.list_models.return_value = [
        _make_model_entry("m_old", "stable", "2026-01-01", passed=None),  # legacy metadata
        _make_model_entry("m_new", "stable", "2026-02-01", passed=False),  # explicitly failed
    ]
    result = find_latest_rl_model(store, "stable", require_quality_gate=True)
    assert result == "m_old"


def test_find_best_incumbent_model_prefers_higher_compare_score(tmp_path: Path) -> None:
    store = MagicMock()
    sig = {
        "trader_type": "stable",
        "observation_schema_version": "d1_observation_v1",
        "feature_set_id": "fs1",
        "env_family": "seat_portfolio_v1",
        "seat_symbol_count": 8,
        "action_space_family": "continuous_target_position",
        "action_space_version": "v1",
        "policy_arch": "MlpPolicy",
    }

    manifest_a = tmp_path / "m_a.json"
    manifest_a.write_text(
        json.dumps(
            {
                "status": "completed",
                "stages": {"artifact": {"artifact_id": "m_old_better"}},
                "metrics": {
                    "eval": {
                        "profitability_mean": 0.04,
                        "risk_adjusted_return_mean": 0.12,
                        "max_drawdown_mean": -0.10,
                        "win_rate_mean": 0.52,
                        "cost_diagnostics": {
                            "estimated_fees_ratio_of_notional": {
                                "realistic_with_min_commission": 0.002
                            }
                        },
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest_b = tmp_path / "m_b.json"
    manifest_b.write_text(
        json.dumps(
            {
                "status": "completed",
                "stages": {"artifact": {"artifact_id": "m_newer_worse"}},
                "metrics": {
                    "eval": {
                        "profitability_mean": 0.01,
                        "risk_adjusted_return_mean": 0.03,
                        "max_drawdown_mean": -0.25,
                        "win_rate_mean": 0.49,
                        "cost_diagnostics": {
                            "estimated_fees_ratio_of_notional": {
                                "realistic_with_min_commission": 0.004
                            }
                        },
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    store.list_models.return_value = [
        _make_model_entry(
            "m_old_better",
            "stable",
            "2026-01-01",
            passed=True,
            evidence_passed=True,
            signature=sig,
            manifest_path=str(manifest_a),
        ),
        _make_model_entry(
            "m_newer_worse",
            "stable",
            "2026-02-01",
            passed=True,
            evidence_passed=True,
            signature=sig,
            manifest_path=str(manifest_b),
        ),
    ]
    result = find_best_incumbent_model(store, "stable", required_signature=sig)
    assert isinstance(result, dict)
    assert result.get("artifact_id") == "m_old_better"


def test_find_best_incumbent_model_filters_signature_and_evidence(tmp_path: Path) -> None:
    store = MagicMock()
    good_sig = {
        "trader_type": "stable",
        "observation_schema_version": "d1_observation_v1",
        "feature_set_id": "fs1",
        "env_family": "seat_portfolio_v1",
        "seat_symbol_count": 8,
        "action_space_family": "continuous_target_position",
        "action_space_version": "v1",
        "policy_arch": "MlpPolicy",
    }
    bad_sig = {**good_sig, "action_space_family": "bucketed_target_position"}

    manifests: dict[str, str] = {}
    for artifact_id in ("bad_evidence", "bad_signature", "good_one"):
        manifest_path = tmp_path / f"{artifact_id}.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "status": "completed",
                    "stages": {"artifact": {"artifact_id": artifact_id}},
                }
            ),
            encoding="utf-8",
        )
        manifests[artifact_id] = str(manifest_path)

    store.list_models.return_value = [
        _make_model_entry("bad_evidence", "stable", "2026-02-01", passed=True, evidence_passed=False, signature=good_sig, manifest_path=manifests["bad_evidence"]),
        _make_model_entry("bad_signature", "stable", "2026-02-02", passed=True, evidence_passed=True, signature=bad_sig, manifest_path=manifests["bad_signature"]),
        _make_model_entry("good_one", "stable", "2026-01-15", passed=True, evidence_passed=True, signature=good_sig, manifest_path=manifests["good_one"]),
    ]
    result = find_best_incumbent_model(store, "stable", required_signature=good_sig)
    assert isinstance(result, dict)
    assert result.get("artifact_id") == "good_one"


def test_find_best_incumbent_model_requires_final_completed_identity(tmp_path: Path) -> None:
    store = MagicMock()
    signature = {"trader_type": "trend", "observation_schema_version": "v1"}

    def _manifest(artifact_id: str, *, status: str = "completed", manifest_artifact_id: str | None = None) -> str:
        path = tmp_path / f"{artifact_id}.json"
        path.write_text(
            json.dumps(
                {
                    "status": status,
                    "stages": {
                        "artifact": {
                            "artifact_id": manifest_artifact_id or artifact_id,
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        return str(path)

    good = _make_model_entry(
        "good_final",
        "trend",
        "2026-01-01",
        signature=signature,
        manifest_path=_manifest("good_final"),
    )
    rejected = [
        _make_model_entry(
            "provisional",
            "trend",
            "2026-04-01",
            signature=signature,
            manifest_path=_manifest("provisional"),
            metadata_state="provisional_fail_closed",
        ),
        _make_model_entry(
            "failed",
            "trend",
            "2026-03-01",
            signature=signature,
            manifest_path=_manifest("failed", status="failed"),
            metadata_state="failed_run_ineligible",
        ),
        _make_model_entry(
            "manifest_running",
            "trend",
            "2026-02-01",
            signature=signature,
            manifest_path=_manifest("manifest_running", status="running"),
        ),
        _make_model_entry(
            "identity_mismatch",
            "trend",
            "2026-05-01",
            signature=signature,
            manifest_path=_manifest("identity_mismatch", manifest_artifact_id="other"),
        ),
    ]
    store.list_models.return_value = [*rejected, good]

    result = find_best_incumbent_model(store, "trend", required_signature=signature)

    assert isinstance(result, dict)
    assert result["artifact_id"] == "good_final"

    store.list_models.return_value = rejected
    assert find_best_incumbent_model(store, "trend", required_signature=signature) is None


def test_find_best_incumbent_model_prefers_profitability_after_fee_when_available(
    tmp_path: Path,
) -> None:
    store = MagicMock()
    sig = {
        "trader_type": "stable",
        "observation_schema_version": "d1_observation_v1",
        "feature_set_id": "fs1",
        "env_family": "seat_portfolio_v1",
        "seat_symbol_count": 8,
        "action_space_family": "continuous_target_position",
        "action_space_version": "v1",
        "policy_arch": "MlpPolicy",
    }

    manifest_fee_better = tmp_path / "m_fee_better.json"
    manifest_fee_better.write_text(
        json.dumps(
            {
                "status": "completed",
                "stages": {"artifact": {"artifact_id": "fee_net_better"}},
                "metrics": {
                    "eval": {
                        "profitability_mean": 0.04,
                        "profitability_after_fee_estimate": {
                            "realistic_with_min_commission": 0.03,
                        },
                        "risk_adjusted_return_mean": 0.0,
                        "max_drawdown_mean": -0.1,
                        "win_rate_mean": 0.5,
                        "cost_diagnostics": {
                            "estimated_fees_ratio_of_notional": {
                                "realistic_with_min_commission": 0.002
                            }
                        },
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manifest_fee_worse = tmp_path / "m_fee_worse.json"
    manifest_fee_worse.write_text(
        json.dumps(
            {
                "status": "completed",
                "stages": {"artifact": {"artifact_id": "fee_mean_better_but_net_worse"}},
                "metrics": {
                    "eval": {
                        "profitability_mean": 0.08,
                        "profitability_after_fee_estimate": {
                            "realistic_with_min_commission": 0.01,
                        },
                        "risk_adjusted_return_mean": 0.0,
                        "max_drawdown_mean": -0.1,
                        "win_rate_mean": 0.5,
                        "cost_diagnostics": {
                            "estimated_fees_ratio_of_notional": {
                                "realistic_with_min_commission": 0.002
                            }
                        },
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    store.list_models.return_value = [
        _make_model_entry(
            "fee_mean_better_but_net_worse",
            "stable",
            "2026-04-01",
            passed=True,
            evidence_passed=True,
            signature=sig,
            manifest_path=str(manifest_fee_worse),
        ),
        _make_model_entry(
            "fee_net_better",
            "stable",
            "2026-03-31",
            passed=True,
            evidence_passed=True,
            signature=sig,
            manifest_path=str(manifest_fee_better),
        ),
    ]

    result = find_best_incumbent_model(store, "stable", required_signature=sig)

    assert isinstance(result, dict)
    assert result.get("artifact_id") == "fee_net_better"
