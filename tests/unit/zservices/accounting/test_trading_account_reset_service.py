"""
文件路径：tests/unit/zservices/accounting/test_trading_account_reset_service.py
文件名：test_trading_account_reset_service.py
文件职责：回归保护纸面账户完整重置服务，确保归档旧资产、清理当前账本并由统一 reducer 生成空仓账户。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from zservices.accounting.account_snapshot_service import (
    AccountSnapshotService,
    clear_configured_account_snapshot_service_for_tests,
    configure_account_snapshot_service,
)


@pytest.fixture(autouse=True)
def _configure_account_snapshot_provider() -> object:
    configure_account_snapshot_service(AccountSnapshotService)
    yield
    clear_configured_account_snapshot_service_for_tests()


def _required_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def _archived_sources(result: Mapping[str, object]) -> set[str]:
    archived = result.get("archived")
    assert isinstance(archived, list)
    sources: set[str] = set()
    for item in archived:
        assert isinstance(item, dict)
        source = item.get("source")
        assert isinstance(source, str)
        sources.add(source)
    return sources


def test_execute_trading_account_reset_archives_and_seeds_clean_account(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    old_account_dir = Path("runtime_data") / "accounting"
    old_account_dir.mkdir(parents=True, exist_ok=True)
    (old_account_dir / "account_events.jsonl").write_text('{"old": true}\n', encoding="utf-8")
    old_plan_dir = Path("reports") / "trader_plans" / "2026-04-16"
    old_plan_dir.mkdir(parents=True, exist_ok=True)
    (old_plan_dir / "trading_plan_final.json").write_text('{"old": true}\n', encoding="utf-8")

    from zservices.accounting.trading_account_reset_service import execute_trading_account_reset

    result = execute_trading_account_reset(
        reset_at="2026-04-17",
        initial_capital=100000.0,
        reason="unit_test",
        request_id="req_unit",
    )

    assert result["status"] == "ok"
    assert result["reset_at"] == "2026-04-17"
    assert result["initial_capital"] == 100000.0
    assert _required_int(result["archived_count"]) >= 2
    assert not old_plan_dir.exists()
    assert not (Path("runtime_data") / "accounting" / "account_events.jsonl").exists()

    epoch = json.loads((Path("runtime_data") / "accounting" / "account_epoch.json").read_text(encoding="utf-8"))
    assert epoch["reset_at"] == "2026-04-17"
    assert epoch["initial_capital"] == 100000.0

    snapshot = json.loads(
        (Path("runtime_data") / "accounting" / "account_snapshot_last.json").read_text(encoding="utf-8")
    )
    assert snapshot["status"] == "ok"
    assert snapshot["as_of_date"] == "2026-04-17"
    assert snapshot["cash"] == 100000.0
    assert snapshot["positions"] == {}
    assert not (Path("runtime_data") / "paper_trading_last.json").exists()
    assert not (Path("runtime_data") / "accounting" / "reset_seed_account_config.json").exists()

    seats = snapshot.get("seats") or {}
    assert float((seats.get("stable") or {}).get("cash") or 0.0) == 25000.0
    assert float((seats.get("trend") or {}).get("cash") or 0.0) == 25000.0
    assert float((seats.get("opportunistic") or {}).get("cash") or 0.0) == 25000.0
    assert float((seats.get("explorer") or {}).get("cash") or 0.0) == 25000.0
    assert "legacy_unassigned" not in seats

    archive_root = Path(str(result["archive_root"]))
    manifest = json.loads((archive_root / "reset_archive_manifest.json").read_text(encoding="utf-8"))
    assert manifest["postcheck"]["seat_summary"]["seat_count"] == 4
    assert sum(manifest["postcheck"]["seat_summary"]["cash_by_id"].values()) == 100000.0
    assert (archive_root / "reports" / "trader_plans" / "2026-04-16" / "trading_plan_final.json").exists()
    accounting_archive = next(
        item for item in manifest["archived"] if item["source"] == "runtime_data/accounting"
    )
    core_verifications = accounting_archive["core_verifications"]
    assert [item["source"] for item in core_verifications] == [
        "runtime_data/accounting/account_events.jsonl"
    ]
    assert core_verifications[0]["verified"] is True
    assert len(core_verifications[0]["sha256"]) == 64


def test_execute_trading_account_reset_keeps_replay_history_dirs_untouched(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    replay_root = Path("runtime_data") / "production_aligned_replay_generated_plans" / "demo_fp" / "2026-04-16"
    replay_root.mkdir(parents=True, exist_ok=True)
    (replay_root / "trading_plan_default.json").write_text('{"replay": true}\n', encoding="utf-8")

    replay_hist_dir = Path("runtime_data") / "production_aligned_replay_history__research_demo"
    replay_hist_dir.mkdir(parents=True, exist_ok=True)
    (replay_hist_dir / "demo.json").write_text('{"history": true}\n', encoding="utf-8")

    old_account_dir = Path("runtime_data") / "accounting"
    old_account_dir.mkdir(parents=True, exist_ok=True)
    (old_account_dir / "account_events.jsonl").write_text('{"old": true}\n', encoding="utf-8")

    from zservices.accounting.trading_account_reset_service import execute_trading_account_reset

    result = execute_trading_account_reset(
        reset_at="2026-04-17",
        initial_capital=100000.0,
        reason="unit_test_keep_replay",
        request_id="req_unit_keep_replay",
    )

    archive_root = Path(str(result["archive_root"]))
    archived_sources = _archived_sources(result)

    assert replay_root.exists()
    assert replay_hist_dir.exists()
    assert "runtime_data/production_aligned_replay_generated_plans" not in archived_sources
    assert "runtime_data/production_aligned_replay_history__research_demo" not in archived_sources
    assert not (archive_root / "runtime_data" / "production_aligned_replay_generated_plans").exists()


def test_execute_trading_account_reset_retires_current_readouts_but_keeps_history_and_research(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    review_file = Path("runtime_data") / "review" / "daily" / "summary.json"
    review_file.parent.mkdir(parents=True, exist_ok=True)
    review_file.write_text('{"review": true}\n', encoding="utf-8")

    context_file = Path("runtime_data") / "context_hub" / "manifest" / "context_hub_last.json"
    context_file.parent.mkdir(parents=True, exist_ok=True)
    context_file.write_text('{"context_hub": true}\n', encoding="utf-8")

    offline_eval_file = Path("runtime_data") / "trading_plan_offline_eval_history" / "2026-04-16.json"
    offline_eval_file.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_file.write_text('{"offline_eval": true}\n', encoding="utf-8")

    offline_eval_last = Path("runtime_data") / "trading_plan_offline_eval_last.json"
    offline_eval_last.write_text('{"offline_eval_last": true}\n', encoding="utf-8")

    brief_history = Path("runtime_data") / "trading_plan_brief_history" / "2026-04-16.json"
    brief_history.parent.mkdir(parents=True, exist_ok=True)
    brief_history.write_text('{"brief_history": true}\n', encoding="utf-8")

    brief_last = Path("runtime_data") / "trading_plan_brief_last.json"
    brief_last.write_text('{"brief_last": true}\n', encoding="utf-8")

    weekly_history = Path("runtime_data") / "weekly_governance_review_history" / "2026-W16.json"
    weekly_history.parent.mkdir(parents=True, exist_ok=True)
    weekly_history.write_text('{"weekly_history": true}\n', encoding="utf-8")

    weekly_last = Path("runtime_data") / "weekly_governance_review_last.json"
    weekly_last.write_text('{"weekly_last": true}\n', encoding="utf-8")

    replay_last = Path("runtime_data") / "production_aligned_replay_last.json"
    replay_last.write_text('{"research_replay": true}\n', encoding="utf-8")

    old_account_dir = Path("runtime_data") / "accounting"
    old_account_dir.mkdir(parents=True, exist_ok=True)
    (old_account_dir / "account_events.jsonl").write_text('{"old": true}\n', encoding="utf-8")

    from zservices.accounting.trading_account_reset_service import execute_trading_account_reset

    result = execute_trading_account_reset(
        reset_at="2026-04-17",
        initial_capital=100000.0,
        reason="unit_test_current_readout_boundary",
        request_id="req_unit_current_readout_boundary",
    )

    archive_root = Path(str(result["archive_root"]))
    archived_sources = _archived_sources(result)

    assert review_file.exists()
    assert context_file.exists()
    assert offline_eval_file.exists()
    assert brief_history.exists()
    assert weekly_history.exists()
    assert replay_last.exists()
    assert offline_eval_last.exists()
    assert not brief_last.exists()
    assert not weekly_last.exists()
    assert "runtime_data/review" not in archived_sources
    assert "runtime_data/context_hub" not in archived_sources
    assert "runtime_data/trading_plan_offline_eval_history" not in archived_sources
    assert "runtime_data/trading_plan_offline_eval_last.json" not in archived_sources
    assert "runtime_data/trading_plan_brief_last.json" in archived_sources
    assert "runtime_data/weekly_governance_review_last.json" in archived_sources
    assert "runtime_data/production_aligned_replay_last.json" not in archived_sources
    assert not (archive_root / "runtime_data" / "review").exists()
    assert not (archive_root / "runtime_data" / "context_hub").exists()
    assert not (archive_root / "runtime_data" / "trading_plan_offline_eval_history").exists()
    assert not (archive_root / "runtime_data" / "trading_plan_offline_eval_last.json").exists()
    assert (archive_root / "runtime_data" / "trading_plan_brief_last.json").exists()
    assert (archive_root / "runtime_data" / "weekly_governance_review_last.json").exists()


def test_execute_trading_account_reset_keeps_formal_model_registry_untouched(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    registry_path = Path("runtime_data") / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    original_registry = {
        "schema_version": 1,
        "updated_at_utc": "2026-06-08T11:46:40Z",
        "incumbents": {
            "stable": {
                "artifact_id": "rl_stable_demo",
                "manifest_path": "/app/runtime_data/training_runs/rl_stable_demo/manifest.json",
            }
        },
    }
    registry_path.write_text(json.dumps(original_registry, ensure_ascii=False, indent=2), encoding="utf-8")

    old_account_dir = Path("runtime_data") / "accounting"
    old_account_dir.mkdir(parents=True, exist_ok=True)
    (old_account_dir / "account_events.jsonl").write_text('{"old": true}\n', encoding="utf-8")

    from zservices.accounting.trading_account_reset_service import execute_trading_account_reset

    execute_trading_account_reset(
        reset_at="2026-04-17",
        initial_capital=100000.0,
        reason="unit_test_keep_formal_model_registry",
        request_id="req_unit_keep_formal_model_registry",
    )

    current_registry = json.loads(registry_path.read_text(encoding="utf-8"))
    assert current_registry == original_registry


def test_execute_trading_account_reset_restores_old_state_when_seed_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    account_events = Path("runtime_data") / "accounting" / "account_events.jsonl"
    account_events.parent.mkdir(parents=True, exist_ok=True)
    account_events.write_text('{"old_account": true}\n', encoding="utf-8")
    old_plan = Path("reports") / "trader_plans" / "2026-04-16" / "trading_plan_final.json"
    old_plan.parent.mkdir(parents=True, exist_ok=True)
    old_plan.write_text('{"old_plan": true}\n', encoding="utf-8")
    old_brief = Path("runtime_data") / "trading_plan_brief_last.json"
    old_brief.write_text('{"old_brief": true}\n', encoding="utf-8")

    class _MissingSeedService:
        def try_build_account_config(self, *, as_of_date: str) -> None:
            _ = as_of_date
            return None

    monkeypatch.setattr(
        "zservices.accounting.trading_account_reset_service.get_account_snapshot_service",
        lambda: _MissingSeedService(),
    )
    from zservices.accounting.trading_account_reset_service import execute_trading_account_reset

    with pytest.raises(RuntimeError, match="account_snapshot_build_failed"):
        execute_trading_account_reset(
            reset_at="2026-04-17",
            initial_capital=100000.0,
            reason="unit_test_seed_failure",
            request_id="req_unit_seed_failure",
        )

    assert account_events.read_text(encoding="utf-8") == '{"old_account": true}\n'
    assert old_plan.read_text(encoding="utf-8") == '{"old_plan": true}\n'
    assert old_brief.read_text(encoding="utf-8") == '{"old_brief": true}\n'
    archives = list((Path("runtime_data") / "reset_archives").glob("trading_reset_*"))
    assert len(archives) == 1
    manifest = json.loads((archives[0] / "reset_archive_manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "error"
    assert manifest["rollback"]["status"] == "ok"
    assert "runtime_data/accounting" in manifest["rollback"]["restored_paths"]
