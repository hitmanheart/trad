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

from share.contracts.model_version_contracts import (
    STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
)
from tools import replay_weekly_stock_selection_history as m


@pytest.fixture(autouse=True)
def _stub_formal_current_replay_identity_builder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CLI tests isolate argument wiring from filesystem-heavy identity construction."""
    import zservices.trading.replay.index_service as replay_service

    def _build_identity(**kwargs: object) -> dict[str, object]:
        return {
            "schema_version": "formal_current_selector_replay_identity_v1",
            "alignment_mode": "formal-current",
            "trading_days": list(kwargs.get("trading_days") or []),
            "trader_types": list(kwargs.get("trader_types") or []),
            "selector_version_id": "selector_fixture",
            "selector_config_digest": "selector-config-fixture",
            "candidate_generation_config_digest": "candidate-config-fixture",
            "trad_data_input_receipt": {
                "status": "ready",
                "content_digest": "trad-data-fixture",
            },
        }

    monkeypatch.setattr(
        replay_service,
        "build_formal_current_replay_request_identity",
        _build_identity,
    )
    monkeypatch.setattr(
        replay_service,
        "build_stock_selection_replay_runtime_inputs_identity",
        lambda **_kwargs: {
            "market_env_daily_facts": {"status": "ready"},
            "structure_intent_fullscope": {"status": "not_available"},
        },
    )


def test_replay_weekly_stock_selection_history_no_longer_imports_moe_weekly_compare_service() -> None:
    src = Path("tools/replay_weekly_stock_selection_history.py").read_text(encoding="utf-8")
    assert "stock_selection_moe_weekly_compare_service" not in src


@pytest.mark.parametrize("alignment_mode", ["research-compare", "historical-baseline"])
def test_non_formal_selector_replay_requires_an_isolated_output_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    alignment_mode: str,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_service

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        offline_mode,
        "enforce_offline_env",
        lambda **_kwargs: nullcontext(),
    )
    monkeypatch.setattr(
        coverage_service,
        "ensure_coverage_readiness",
        lambda **_kwargs: ["2026-08-25"],
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "replay_weekly_stock_selection_history.py",
            "--start-day",
            "2026-08-25",
            "--end-day",
            "2026-08-25",
            "--alignment-mode",
            alignment_mode,
        ],
    )

    with pytest.raises(
        SystemExit,
        match="non_formal_selector_replay_requires_isolated_snapshot_out_dir",
    ):
        m.main()


def test_replay_weekly_stock_selection_history_main_uses_stock_selection_snapshot_replay_helper(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.replay.index_service as snapshot_replay_service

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

    monkeypatch.setattr(snapshot_replay_service, "replay_stock_selection_history_for_days", _fake_replay)
    model_paths: dict[str, str] = {}
    for trader in ("stable", "trend"):
        model_path = tmp_path / "models" / f"{trader}.pkl"
        model_path.parent.mkdir(parents=True, exist_ok=True)
        model_path.write_bytes(b"model")
        model_paths[trader] = str(model_path)

    class _Registry:
        def get_current(self, _scope: str) -> dict[str, object]:
            return {
                "version_id": "selector_fixture",
                "config": {"lgbm_ranker_model_paths": model_paths},
            }

    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **_kwargs: _Registry(),
    )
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
    assert captured.get("progress_path") == (
        Path("runtime_data") / "stock_selection_history" / "progress.json"
    )
    assert captured.get("snapshot_out_dir") == Path("runtime_data") / "stock_selection_history"
    assert captured.get("selector_config_override") == {
        "lgbm_ranker_model_paths": model_paths
    }
    assert captured.get("selector_version_id_override") == "selector_fixture"
    assert captured.get("candidate_generation_config_override") is None
    assert captured.get("max_candidates_by_trader") is None
    assert isinstance(captured.get("replay_unified_root"), Path)
    out = capsys.readouterr().out
    assert "picked_days=2" in out
    assert '"alignment_mode": "formal-current"' in out
    assert '"success": true' in out


def test_replay_weekly_stock_selection_history_rejects_non_string_calendar_rows() -> None:
    with pytest.raises(TypeError, match="trading calendar must return list\[str\]"):
        m._require_trading_days(["2026-03-06", 7])


def test_resolve_selector_market_env_bindings_requires_consumed_feature_binding() -> None:
    manifest = {
        "models": [
            {
                "trader_type": "stable",
                "effective_feature_cols": ["return_20d", "market_env_prob_trend_up"],
            }
        ]
    }

    with pytest.raises(
        SystemExit,
        match="research_selector_market_env_binding_missing:stable",
    ):
        m._resolve_selector_market_env_bindings(
            manifest,
            required_traders=["stable"],
            explicit_json="",
        )


def test_resolve_selector_market_env_bindings_rejects_manifest_explicit_conflict() -> None:
    manifest = {
        "models": [
            {
                "trader_type": "stable",
                "effective_feature_cols": ["market_env_prob_trend_up"],
                "market_env_model_version_id": "market_env_manifest_v1",
            }
        ]
    }

    with pytest.raises(
        SystemExit,
        match="research_selector_market_env_binding_conflict:stable",
    ):
        m._resolve_selector_market_env_bindings(
            manifest,
            required_traders=["stable"],
            explicit_json=json.dumps({"stable": "market_env_explicit_v2"}),
        )


def test_resolve_selector_market_env_bindings_accepts_matching_explicit_value() -> None:
    manifest = {
        "models": [
            {
                "trader_type": "stable",
                "effective_feature_cols": ["market_env_prob_trend_up"],
                "market_env_model_version_id": "market_env_v1",
            }
        ]
    }

    assert m._resolve_selector_market_env_bindings(
        manifest,
        required_traders=["stable"],
        explicit_json=json.dumps({"stable": "market_env_v1"}),
    ) == {"stable": "market_env_v1"}


def test_replay_weekly_stock_selection_history_manifest_override_isolated_and_versioned(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.replay.index_service as tg_service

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

    monkeypatch.setattr(tg_service, "replay_stock_selection_history_for_days", _fake_replay)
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
            "--alignment-mode",
            "research-compare",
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
    import zservices.trading.replay.index_service as tg_service

    captured: dict[str, object] = {}
    monkeypatch.chdir(tmp_path)
    config_path = tmp_path / "candidate_config.json"
    config_path.write_text(json.dumps({"config_version_id": "research_cg_v1", "per_trader": {}}), encoding="utf-8")
    snapshot_root = tmp_path / "research_snapshots"
    monkeypatch.setattr(offline_mode, "enforce_offline_env", lambda **_: nullcontext())
    monkeypatch.setattr(coverage_readiness_service, "ensure_coverage_readiness", lambda **_: ["2026-03-06"])
    monkeypatch.setattr(tg_service, "replay_stock_selection_history_for_days", lambda **kwargs: captured.update(kwargs) or {"success": True, "failed_days": 0, "written": {"sl": 1}})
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
            "--alignment-mode",
            "research-compare",
            "--candidate-generation-config-path",
            str(config_path),
        ],
    )

    assert m.main() == 0
    assert captured["candidate_generation_config_override"] == {"config_version_id": "research_cg_v1", "per_trader": {}}


def test_replay_weekly_stock_selection_history_candidate_limits_are_research_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.replay.index_service as tg_service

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
        "replay_stock_selection_history_for_days",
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
            "--alignment-mode",
            "research-compare",
            "--selector-manifest-path",
            str(manifest_path),
        ],
    )

    with pytest.raises(
        SystemExit,
        match="non_formal_selector_replay_requires_isolated_snapshot_out_dir",
    ):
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
            "--alignment-mode",
            "research-compare",
            "--selector-manifest-path",
            str(manifest_path),
            "--snapshot-out-dir",
            str(snapshot_root),
        ],
    )

    with pytest.raises(SystemExit, match="research_selector_manifest_model_paths_missing"):
        m.main()


def test_replay_weekly_stock_selection_history_research_challenger_injects_frozen_four_seat_identity(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.replay.index_service as replay_service
    import zservices.trading.stock_selector_config_registry as registry_module
    from zservices.trading.candidate_generation_config import index_service

    monkeypatch.chdir(tmp_path)
    captured: dict[str, object] = {}
    traders = ["stable", "trend", "opportunistic", "explorer"]
    selector_version = "selector_current"
    challenger_job_id = "style_fit_challenger_job"
    challenger_version_id = (
        f"supervised_shadow::{STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION}::"
        f"{selector_version}::{challenger_job_id}"
    )
    lgbm_paths: dict[str, str] = {}
    style_paths: dict[str, str] = {}
    market_env_bindings = {
        trader: f"market_env_current_{trader}" for trader in traders
    }
    for trader in traders:
        lgbm_path = tmp_path / "models" / f"lgbm_{trader}.pkl"
        style_path = tmp_path / "models" / f"style_{trader}.pkl"
        lgbm_path.parent.mkdir(parents=True, exist_ok=True)
        lgbm_path.write_bytes(f"lgbm:{trader}".encode())
        style_path.write_bytes(f"style:{trader}".encode())
        lgbm_paths[trader] = lgbm_path.as_posix()
        style_paths[trader] = style_path.as_posix()
    style_manifest_path = tmp_path / "research" / "candidate_style_fit.json"
    style_manifest_path.parent.mkdir(parents=True)
    style_manifest_path.write_text(
        json.dumps(
            {
                "design_version": STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
                "selector_version_id": selector_version,
                "job_id": challenger_job_id,
                "timestamp": "2026-08-20T22:00:00+08:00",
                "source_mode": "supervised",
                "label_version": "style_fit_shadow_label_trader_aligned_v1",
                "style_fit_source_mode": "supervised",
                "style_fit_shadow_version_id": challenger_version_id,
                "style_fit_shadow_design_version": (
                    STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION
                ),
                "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                "style_fit_shadow_artifact_path": style_manifest_path.as_posix(),
                "style_fit_shadow_trained_at": "2026-08-20T22:00:00+08:00",
                "style_fit_shadow_status": "supervised_shadow_trained",
                "models": [
                    {
                        "trader_type": trader,
                        "success": True,
                        "model_path": style_paths[trader],
                    }
                    for trader in traders
                ],
            }
        ),
        encoding="utf-8",
    )
    snapshot_root = tmp_path / "research" / "snapshots" / "research_challenger"

    class _Registry:
        def get_current(self, env_tag: str) -> dict[str, object]:
            assert env_tag == "global"
            return {
                "version_id": selector_version,
                "config": {
                    "lgbm_ranker_enabled": True,
                    "lgbm_ranker_model_paths": lgbm_paths,
                    "lgbm_ranker_market_env_model_version_ids": market_env_bindings,
                },
                "metadata": {
                    "style_fit_shadow_artifact_path": (
                        tmp_path / "production" / "style_fit_manifest.json"
                    ).as_posix()
                },
            }

    monkeypatch.setattr(
        registry_module,
        "get_stock_selector_config_registry",
        lambda **_kwargs: _Registry(),
    )
    monkeypatch.setattr(
        index_service,
        "load_effective_candidate_generation_config",
        lambda *_args, **_kwargs: ({"per_trader": {}}, "candidate_generation_current"),
    )
    monkeypatch.setattr(offline_mode, "enforce_offline_env", lambda **_: nullcontext())
    monkeypatch.setattr(
        coverage_readiness_service,
        "ensure_coverage_readiness",
        lambda **_: ["2026-08-19"],
    )
    monkeypatch.setattr(
        replay_service,
        "replay_stock_selection_history_for_days",
        lambda **kwargs: captured.update(kwargs)
        or {
            "success": True,
            "failed_days": 0,
            "written": {"sl": 1},
            "replay_request_fingerprint": kwargs.get("stage_input_fingerprint"),
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "replay_weekly_stock_selection_history.py",
            "--start-day",
            "2026-08-19",
            "--end-day",
            "2026-08-19",
            "--granularity",
            "daily",
            "--alignment-mode",
            "research-compare",
            "--snapshot-out-dir",
            snapshot_root.as_posix(),
            "--style-fit-experiment-arm",
            "research_challenger",
            "--style-fit-manifest-path",
            style_manifest_path.as_posix(),
        ],
    )

    assert m.main() == 0
    identity = captured["replay_request_identity"]
    assert isinstance(identity, dict)
    assert identity["schema_version"] == "style_fit_selector_replay_identity_v3"
    assert identity["experiment_arm"] == "research_challenger"
    assert identity["style_fit_formal_blend_weight"] == 0.10
    assert identity["selector_market_env_model_version_ids"] == market_env_bindings
    assert set(identity["lgbm_models"]) == set(traders)
    assert set(identity["style_fit_models"]) == set(traders)
    assert all(identity["lgbm_models"][trader]["sha256"] for trader in traders)
    assert all(identity["style_fit_models"][trader]["sha256"] for trader in traders)
    assert captured["candidate_generation_config_override"] == {
        "per_trader": {},
        "config_version_id": "candidate_generation_current",
    }
    metadata = captured["style_fit_shadow_metadata_override"]
    assert isinstance(metadata, dict)
    assert metadata["style_fit_shadow_artifact_path"] == style_manifest_path.as_posix()
    assert metadata["style_fit_shadow_version_id"] == challenger_version_id
    assert captured["style_fit_formal_blend_weight_override"] == 0.10
    assert captured["progress_path"] == snapshot_root / "progress.json"


def test_replay_weekly_stock_selection_history_production_current_uses_mixed_registry_without_selector_manifest(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.replay.index_service as replay_service
    import zservices.trading.stock_selector_config_registry as registry_module
    from zservices.trading.candidate_generation_config import index_service

    monkeypatch.chdir(tmp_path)
    captured: dict[str, object] = {}
    traders = ["stable", "trend", "opportunistic", "explorer"]
    selector_version = "selector_mixed_production_current"
    legacy_style_selector_version = "selector_legacy_style_fit"
    lgbm_paths: dict[str, str] = {}
    style_paths: dict[str, str] = {}
    market_env_bindings = {
        trader: "kmeans_transformer_20260719_034022_e8fac2d9_f295c79f"
        for trader in traders
    }
    for trader in traders:
        lgbm_path = tmp_path / "models" / f"lgbm_{trader}.pkl"
        style_path = tmp_path / "models" / f"style_{trader}.pkl"
        lgbm_path.parent.mkdir(parents=True, exist_ok=True)
        lgbm_path.write_bytes(f"lgbm:{trader}".encode())
        style_path.write_bytes(f"style:{trader}".encode())
        lgbm_paths[trader] = lgbm_path.as_posix()
        style_paths[trader] = style_path.as_posix()

    style_manifest_path = tmp_path / "research" / "style_production.json"
    style_manifest_path.parent.mkdir(parents=True)
    style_metadata = {
        "style_fit_source_mode": "supervised",
        "style_fit_shadow_version_id": (
            f"supervised_shadow::{legacy_style_selector_version}"
        ),
        "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
        "style_fit_shadow_artifact_path": style_manifest_path.as_posix(),
        "style_fit_shadow_trained_at": "2026-07-04T04:15:22+08:00",
        "style_fit_shadow_status": "supervised_shadow_trained",
    }
    style_manifest_path.write_text(
        json.dumps(
            {
                "design_version": "style_fit_shadow_supervised_v1",
                "selector_version_id": legacy_style_selector_version,
                "timestamp": "2026-07-04T04:15:22+08:00",
                "source_mode": "supervised",
                "label_version": "style_fit_shadow_label_trader_aligned_v1",
                "models": [
                    {
                        "trader_type": trader,
                        "success": True,
                        "model_path": style_paths[trader],
                    }
                    for trader in traders
                ],
            }
        ),
        encoding="utf-8",
    )
    snapshot_root = tmp_path / "research" / "snapshots" / "production_current"
    snapshot_root.mkdir(parents=True)
    (snapshot_root / "2026-07-06_stock_selection_by_trader.json").write_text(
        json.dumps({"stock_selector_version_id": selector_version}),
        encoding="utf-8",
    )

    class _Registry:
        def get_current(self, env_tag: str) -> dict[str, object]:
            assert env_tag == "global"
            return {
                "version_id": selector_version,
                "config": {
                    "lgbm_ranker_enabled": True,
                    "lgbm_ranker_model_paths": lgbm_paths,
                    "lgbm_ranker_market_env_model_version_ids": market_env_bindings,
                },
                "metadata": style_metadata,
            }

    monkeypatch.setattr(
        registry_module,
        "get_stock_selector_config_registry",
        lambda **_kwargs: _Registry(),
    )
    monkeypatch.setattr(
        index_service,
        "load_effective_candidate_generation_config",
        lambda *_args, **_kwargs: ({"per_trader": {}}, "candidate_generation_frozen"),
    )
    monkeypatch.setattr(offline_mode, "enforce_offline_env", lambda **_: nullcontext())
    monkeypatch.setattr(
        coverage_readiness_service,
        "ensure_coverage_readiness",
        lambda **_: ["2026-07-06"],
    )
    monkeypatch.setattr(
        replay_service,
        "replay_stock_selection_history_for_days",
        lambda **kwargs: captured.update(kwargs)
        or {
            "success": True,
            "failed_days": 0,
            "written": {"sl": 1},
            "replay_request_fingerprint": kwargs.get("stage_input_fingerprint"),
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "replay_weekly_stock_selection_history.py",
            "--start-day",
            "2026-07-06",
            "--end-day",
            "2026-07-06",
            "--granularity",
            "daily",
            "--alignment-mode",
            "research-compare",
            "--snapshot-out-dir",
            snapshot_root.as_posix(),
            "--style-fit-experiment-arm",
            "production_current",
            "--style-fit-manifest-path",
            style_manifest_path.as_posix(),
        ],
    )

    assert m.main() == 0
    identity = captured["replay_request_identity"]
    assert isinstance(identity, dict)
    assert identity["schema_version"] == "style_fit_selector_replay_identity_v3"
    assert identity["experiment_arm"] == "production_current"
    assert identity["selector_manifest"] is None
    assert identity["selector_version_id"] == selector_version
    assert identity["selector_market_env_model_version_ids"] == market_env_bindings
    assert set(identity["lgbm_models"]) == set(traders)
    assert set(identity["style_fit_models"]) == set(traders)
    metadata = captured["style_fit_shadow_metadata_override"]
    assert isinstance(metadata, dict)
    assert metadata["style_fit_shadow_artifact_path"] == style_manifest_path.as_posix()
    assert metadata["style_fit_shadow_version_id"] == (
        f"supervised_shadow::{legacy_style_selector_version}"
    )
    assert captured["style_fit_formal_blend_weight_override"] == 0.10
    selector_config = captured["selector_config_override"]
    assert isinstance(selector_config, dict)
    assert selector_config["lgbm_ranker_market_env_model_version_ids"] == market_env_bindings

    off_snapshot_root = tmp_path / "research" / "snapshots" / "off"
    captured.clear()
    monkeypatch.setattr(
        "sys.argv",
        [
            "replay_weekly_stock_selection_history.py",
            "--start-day",
            "2026-07-06",
            "--end-day",
            "2026-07-06",
            "--granularity",
            "daily",
            "--alignment-mode",
            "research-compare",
            "--snapshot-out-dir",
            off_snapshot_root.as_posix(),
            "--style-fit-experiment-arm",
            "off",
        ],
    )

    assert m.main() == 0
    off_identity = captured["replay_request_identity"]
    assert isinstance(off_identity, dict)
    assert off_identity["experiment_arm"] == "off"
    assert off_identity["selector_config_digest"] == identity["selector_config_digest"]
    assert captured["selector_config_override"] == selector_config
    assert captured["style_fit_formal_blend_weight_override"] == 0.0


def test_replay_weekly_stock_selection_history_production_current_rejects_artifact_mismatch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.stock_selector_config_registry as registry_module
    from zservices.trading.candidate_generation_config import index_service

    monkeypatch.chdir(tmp_path)
    traders = ["stable", "trend", "opportunistic", "explorer"]
    selector_version = "selector_production_current"
    market_env_bindings = {
        trader: f"market_env_current_{trader}" for trader in traders
    }
    model_paths: dict[str, str] = {}
    for trader in traders:
        model_path = tmp_path / "models" / f"{trader}.pkl"
        model_path.parent.mkdir(parents=True, exist_ok=True)
        model_path.write_bytes(trader.encode())
        model_paths[trader] = model_path.as_posix()
    selector_manifest_path = tmp_path / "research" / "selector.json"
    style_manifest_path = tmp_path / "research" / "style_production.json"
    selector_manifest_path.parent.mkdir(parents=True)
    style_metadata = {
        "style_fit_source_mode": "supervised",
        "style_fit_shadow_version_id": f"supervised_shadow::{selector_version}",
        "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
        "style_fit_shadow_artifact_path": (tmp_path / "research" / "wrong.json").as_posix(),
        "style_fit_shadow_trained_at": "2026-07-04T04:15:22+08:00",
        "style_fit_shadow_status": "supervised_shadow_trained",
    }
    selector_manifest_path.write_text(
        json.dumps(
            {
                "version_id": selector_version,
                **style_metadata,
                "models": [
                    {
                        "trader_type": trader,
                        "model_path": model_paths[trader],
                        "effective_feature_cols": ["market_env_prob_trend_up"],
                    }
                    for trader in traders
                ],
            }
        ),
        encoding="utf-8",
    )
    style_manifest_path.write_text(
        json.dumps(
            {
                "design_version": "style_fit_shadow_supervised_v1",
                "selector_version_id": selector_version,
                "selector_manifest_path": selector_manifest_path.as_posix(),
                "timestamp": "2026-07-04T04:15:22+08:00",
                "source_mode": "supervised",
                "label_version": "style_fit_shadow_label_trader_aligned_v1",
                "models": [
                    {"trader_type": trader, "success": True, "model_path": model_paths[trader]}
                    for trader in traders
                ],
            }
        ),
        encoding="utf-8",
    )

    class _Registry:
        def get_current(self, env_tag: str) -> dict[str, object]:
            assert env_tag == "global"
            return {
                "version_id": selector_version,
                "config": {
                    "lgbm_ranker_enabled": True,
                    "lgbm_ranker_model_paths": model_paths,
                    "lgbm_ranker_market_env_model_version_ids": market_env_bindings,
                },
                "metadata": style_metadata,
            }

    monkeypatch.setattr(
        registry_module,
        "get_stock_selector_config_registry",
        lambda **_kwargs: _Registry(),
    )
    monkeypatch.setattr(
        index_service,
        "load_effective_candidate_generation_config",
        lambda *_args, **_kwargs: ({}, "candidate_generation_frozen"),
    )
    monkeypatch.setattr(offline_mode, "enforce_offline_env", lambda **_: nullcontext())
    monkeypatch.setattr(
        coverage_readiness_service,
        "ensure_coverage_readiness",
        lambda **_: ["2026-07-06"],
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "replay_weekly_stock_selection_history.py",
            "--start-day",
            "2026-07-06",
            "--end-day",
            "2026-07-06",
            "--granularity",
            "daily",
            "--alignment-mode",
            "research-compare",
            "--snapshot-out-dir",
            (tmp_path / "research" / "snapshots").as_posix(),
            "--selector-manifest-path",
            selector_manifest_path.as_posix(),
            "--selector-market-env-model-version-ids-json",
            json.dumps(market_env_bindings),
            "--style-fit-experiment-arm",
            "production_current",
            "--style-fit-manifest-path",
            style_manifest_path.as_posix(),
        ],
    )

    with pytest.raises(
        SystemExit,
        match="production_current_style_fit_artifact_path_mismatch",
    ):
        m.main()


def test_style_fit_manifest_identity_rejects_forged_v3_version_id(
    tmp_path: Path,
) -> None:
    manifest_path = tmp_path / "research" / "style_fit_manifest.json"
    forged_version_id = "supervised_shadow::forged"
    manifest = {
        "design_version": STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
        "selector_version_id": "selector_current",
        "job_id": "challenger_job",
        "style_fit_shadow_version_id": forged_version_id,
        "style_fit_shadow_design_version": (
            STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION
        ),
        "source_mode": "supervised",
        "label_version": "style_fit_shadow_label_trader_aligned_v1",
        "timestamp": "2026-08-20T22:00:00+08:00",
    }
    metadata = {
        "style_fit_source_mode": "supervised",
        "style_fit_shadow_version_id": forged_version_id,
        "style_fit_shadow_design_version": (
            STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION
        ),
        "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
        "style_fit_shadow_artifact_path": manifest_path.as_posix(),
        "style_fit_shadow_trained_at": "2026-08-20T22:00:00+08:00",
        "style_fit_shadow_status": "supervised_shadow_trained",
    }

    with pytest.raises(SystemExit, match="forged_style_fit_version_mismatch"):
        m._require_style_manifest_matches_metadata(
            manifest=manifest,
            manifest_path=manifest_path,
            metadata=metadata,
            error_prefix="forged_style_fit",
        )


def test_replay_weekly_stock_selection_history_style_fit_arm_requires_research_compare(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(offline_mode, "enforce_offline_env", lambda **_: nullcontext())
    monkeypatch.setattr(
        coverage_readiness_service,
        "ensure_coverage_readiness",
        lambda **_: ["2026-08-19"],
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "replay_weekly_stock_selection_history.py",
            "--start-day",
            "2026-08-19",
            "--end-day",
            "2026-08-19",
            "--snapshot-out-dir",
            (tmp_path / "research").as_posix(),
            "--style-fit-experiment-arm",
            "off",
        ],
    )

    with pytest.raises(
        SystemExit,
        match="formal_current_replay_forbids_research_overrides_use_research_compare",
    ):
        m.main()
