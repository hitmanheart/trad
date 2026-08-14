"""
文件路径：tests/tools/test_replay_weekly_stock_selection_history.py
文件名：test_replay_weekly_stock_selection_history.py
文件职责：
- 验证 replay_weekly_stock_selection_history 工具已脱离退役 MOE 周对比服务；
- 验证工具会复用独立的选股快照 replay helper；
- 验证工具入口不再暴露任何退役 MOE 参数，避免继续生成误导性残留。
"""

from __future__ import annotations

import json
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path

import pytest

from tools import replay_weekly_stock_selection_history as m


def test_replay_weekly_stock_selection_history_no_longer_imports_moe_weekly_compare_service() -> None:
    src = Path("tools/replay_weekly_stock_selection_history.py").read_text(encoding="utf-8")
    assert "stock_selection_moe_weekly_compare_service" not in src


def test_replay_weekly_stock_selection_history_main_uses_stock_selection_snapshot_replay_helper(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.stock_selection_snapshot_replay_service as snapshot_replay_service

    captured: dict[str, object] = {}
    monkeypatch.chdir(tmp_path)

    def _fake_enforce_offline_env(**_: object) -> AbstractContextManager[None]:
        return nullcontext()

    def _fake_ensure_trading_calendar_ready(**_: object) -> list[str]:
        return ["2026-03-03", "2026-03-04", "2026-03-06", "2026-03-10"]

    monkeypatch.setattr(offline_mode, "enforce_offline_env", _fake_enforce_offline_env)
    monkeypatch.setattr(
        coverage_readiness_service,
        "ensure_coverage_readiness",
        _fake_ensure_trading_calendar_ready,
    )

    def _fake_replay(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "success": True,
            "failed_days": 0,
            "written": {"sl": 2},
        }

    monkeypatch.setattr(snapshot_replay_service, "_replay_stock_selection_history_for_days", _fake_replay)
    monkeypatch.setattr(
        "sys.argv",
        [
            "replay_weekly_stock_selection_history.py",
            "--start-day",
            "2026-03-03",
            "--end-day",
            "2026-03-10",
            "--trader-types",
            "stable,trend",
        ],
    )

    rc = m.main()

    assert rc == 0
    assert captured.get("trading_days") == ["2026-03-06", "2026-03-10"]
    assert captured.get("trader_types") == ["stable", "trend"]
    assert captured.get("overwrite") is False
    assert captured.get("progress_path") is None
    assert captured.get("snapshot_out_dir") == Path("runtime_data") / "stock_selection_history"
    assert captured.get("selector_config_override") is None
    assert captured.get("selector_version_id_override") is None
    assert captured.get("candidate_generation_config_override") is None
    assert captured.get("max_candidates_by_trader") is None
    out = capsys.readouterr().out
    assert "picked_days=2" in out
    assert '"alignment_mode": "formal-current"' in out
    assert '"success": true' in out


def test_replay_weekly_stock_selection_history_rejects_non_string_calendar_rows() -> None:
    with pytest.raises(TypeError, match="trading calendar must return list\[str\]"):
        m._require_trading_days(["2026-03-06", 7])


def test_replay_weekly_stock_selection_history_manifest_override_isolated_and_versioned(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.stock_selection_snapshot_replay_service as tg_service

    captured: dict[str, object] = {}
    monkeypatch.chdir(tmp_path)
    model_path = tmp_path / "models" / "explorer.pkl"
    model_path.parent.mkdir(parents=True)
    model_path.write_bytes(b"model")
    manifest_path = tmp_path / "candidate_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version_id": "selector_candidate_v1",
                "models": [{"trader_type": "explorer", "model_path": str(model_path)}],
            }
        ),
        encoding="utf-8",
    )
    snapshot_root = tmp_path / "research_snapshots"

    monkeypatch.setattr(offline_mode, "enforce_offline_env", lambda **_: nullcontext())
    monkeypatch.setattr(coverage_readiness_service, "ensure_coverage_readiness", lambda **_: ["2026-03-06"])

    def _fake_replay(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        out_dir = Path(str(kwargs["snapshot_out_dir"]))
        out_dir.mkdir(parents=True)
        (out_dir / "2026-03-06_stock_selection_by_trader.json").write_text(json.dumps({"stock_selector_version_id": "selector_candidate_v1"}), encoding="utf-8")
        return {"success": True, "failed_days": 0, "written": {"sl": 1}}

    monkeypatch.setattr(tg_service, "_replay_stock_selection_history_for_days", _fake_replay)
    monkeypatch.setattr(
        "sys.argv",
        [
            "replay_weekly_stock_selection_history.py",
            "--start-day",
            "2026-03-06",
            "--end-day",
            "2026-03-06",
            "--trader-types",
            "explorer",
            "--selector-manifest-path",
            str(manifest_path),
            "--snapshot-out-dir",
            str(snapshot_root),
        ],
    )

    assert m.main() == 0
    assert captured["selector_config_override"] == {
        "lgbm_ranker_enabled": True,
        "lgbm_ranker_model_paths": {"explorer": str(model_path)},
    }
    assert captured["selector_version_id_override"] == "selector_candidate_v1"
    assert captured["snapshot_out_dir"] == snapshot_root


def test_replay_weekly_stock_selection_history_candidate_config_override_is_research_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.stock_selection_snapshot_replay_service as tg_service

    captured: dict[str, object] = {}
    monkeypatch.chdir(tmp_path)
    config_path = tmp_path / "candidate_config.json"
    config_path.write_text(json.dumps({"config_version_id": "research_cg_v1", "per_trader": {}}), encoding="utf-8")
    snapshot_root = tmp_path / "research_snapshots"
    monkeypatch.setattr(offline_mode, "enforce_offline_env", lambda **_: nullcontext())
    monkeypatch.setattr(coverage_readiness_service, "ensure_coverage_readiness", lambda **_: ["2026-03-06"])
    monkeypatch.setattr(tg_service, "_replay_stock_selection_history_for_days", lambda **kwargs: captured.update(kwargs) or {"success": True, "failed_days": 0, "written": {"sl": 1}})
    monkeypatch.setattr(
        "sys.argv",
        [
            "replay_weekly_stock_selection_history.py",
            "--start-day",
            "2026-03-06",
            "--end-day",
            "2026-03-06",
            "--snapshot-out-dir",
            str(snapshot_root),
            "--candidate-generation-config-path",
            str(config_path),
        ],
    )

    assert m.main() == 0
    assert captured["candidate_generation_config_override"] == {"config_version_id": "research_cg_v1", "per_trader": {}}


def test_replay_weekly_stock_selection_history_candidate_limits_are_research_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.stock_selection_snapshot_replay_service as tg_service

    captured: dict[str, object] = {}
    monkeypatch.chdir(tmp_path)
    snapshot_root = tmp_path / "research_snapshots"
    monkeypatch.setattr(offline_mode, "enforce_offline_env", lambda **_: nullcontext())
    monkeypatch.setattr(
        coverage_readiness_service,
        "ensure_coverage_readiness",
        lambda **_: ["2026-07-01"],
    )
    monkeypatch.setattr(
        tg_service,
        "_replay_stock_selection_history_for_days",
        lambda **kwargs: captured.update(kwargs) or {"success": True, "failed_days": 0, "written": {"sl": 1}},
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "replay_weekly_stock_selection_history.py",
            "--start-day",
            "2026-07-01",
            "--end-day",
            "2026-07-01",
            "--trader-types",
            "trend",
            "--snapshot-out-dir",
            str(snapshot_root),
            "--alignment-mode",
            "research-compare",
            "--max-candidates-by-trader-json",
            '{"trend":400}',
        ],
    )

    assert m.main() == 0
    assert captured["max_candidates_by_trader"] == {"trend": 400}


def test_replay_weekly_stock_selection_history_manifest_rejects_formal_snapshot_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service

    monkeypatch.chdir(tmp_path)
    model_path = tmp_path / "explorer.pkl"
    model_path.write_bytes(b"model")
    manifest_path = tmp_path / "candidate_manifest.json"
    manifest_path.write_text(
        json.dumps({"version_id": "selector_candidate_v1", "models": [{"trader_type": "explorer", "model_path": str(model_path)}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(offline_mode, "enforce_offline_env", lambda **_: nullcontext())
    monkeypatch.setattr(coverage_readiness_service, "ensure_coverage_readiness", lambda **_: ["2026-03-06"])
    monkeypatch.setattr(
        "sys.argv",
        [
            "replay_weekly_stock_selection_history.py",
            "--start-day",
            "2026-03-06",
            "--end-day",
            "2026-03-06",
            "--trader-types",
            "explorer",
            "--selector-manifest-path",
            str(manifest_path),
        ],
    )

    with pytest.raises(SystemExit, match="research_selector_manifest_requires_existing_manifest_and_isolated_snapshot_out_dir"):
        m.main()


def test_replay_weekly_stock_selection_history_rejects_null_manifest_models(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service

    monkeypatch.chdir(tmp_path)
    manifest_path = tmp_path / "candidate_manifest.json"
    manifest_path.write_text(
        json.dumps({"version_id": "selector_candidate_v1", "models": None}),
        encoding="utf-8",
    )
    snapshot_root = tmp_path / "research_snapshots"
    monkeypatch.setattr(offline_mode, "enforce_offline_env", lambda **_: nullcontext())
    monkeypatch.setattr(
        coverage_readiness_service,
        "ensure_coverage_readiness",
        lambda **_: ["2026-03-06"],
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "replay_weekly_stock_selection_history.py",
            "--start-day",
            "2026-03-06",
            "--end-day",
            "2026-03-06",
            "--selector-manifest-path",
            str(manifest_path),
            "--snapshot-out-dir",
            str(snapshot_root),
        ],
    )

    with pytest.raises(SystemExit, match="research_selector_manifest_model_paths_missing"):
        m.main()
