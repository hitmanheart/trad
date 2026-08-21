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


def test_replay_weekly_stock_selection_history_candidate_v2_injects_frozen_four_seat_identity(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.stock_selection_snapshot_replay_service as replay_service
    import zservices.trading.stock_selector_config_registry as registry_module
    from zservices.trading.candidate_generation_config import index_service

    monkeypatch.chdir(tmp_path)
    captured: dict[str, object] = {}
    traders = ["stable", "trend", "opportunistic", "explorer"]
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
                "design_version": "style_fit_shadow_supervised_v2",
                "style_fit_source_mode": "supervised",
                "style_fit_shadow_version_id": "supervised_shadow::candidate_v2",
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
    snapshot_root = tmp_path / "research" / "snapshots" / "candidate_v2"

    class _Registry:
        def get_current(self, env_tag: str) -> dict[str, object]:
            assert env_tag == "global"
            return {
                "version_id": "selector_current",
                "config": {
                    "lgbm_ranker_enabled": True,
                    "lgbm_ranker_model_paths": lgbm_paths,
                    "lgbm_ranker_market_env_model_version_ids": market_env_bindings,
                },
                "metadata": {},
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
        "_replay_stock_selection_history_for_days",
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
            "candidate_v2",
            "--style-fit-manifest-path",
            style_manifest_path.as_posix(),
        ],
    )

    assert m.main() == 0
    identity = captured["replay_request_identity"]
    assert isinstance(identity, dict)
    assert identity["experiment_arm"] == "candidate_v2"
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
    assert captured["style_fit_formal_blend_weight_override"] == 0.10
    assert captured["progress_path"] == snapshot_root / "progress.json"


def test_replay_weekly_stock_selection_history_current_v1_explicit_manifest_uses_selector_metadata(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.stock_selection_snapshot_replay_service as replay_service
    import zservices.trading.stock_selector_config_registry as registry_module
    from zservices.trading.candidate_generation_config import index_service

    monkeypatch.chdir(tmp_path)
    captured: dict[str, object] = {}
    traders = ["stable", "trend", "opportunistic", "explorer"]
    selector_version = "selector_legacy_v1"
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

    selector_manifest_path = tmp_path / "research" / "selector.json"
    style_manifest_path = tmp_path / "research" / "style_v1.json"
    selector_manifest_path.parent.mkdir(parents=True)
    selector_manifest_path.write_text(
        json.dumps(
            {
                "version_id": selector_version,
                "style_fit_source_mode": "supervised",
                "style_fit_shadow_version_id": f"supervised_shadow::{selector_version}",
                "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                "style_fit_shadow_artifact_path": style_manifest_path.as_posix(),
                "style_fit_shadow_trained_at": "2026-07-04T04:15:22+08:00",
                "style_fit_shadow_status": "supervised_shadow_trained",
                "models": [
                    {
                        "trader_type": trader,
                        "model_path": lgbm_paths[trader],
                        "effective_feature_cols": [
                            "return_20d",
                            "market_env_prob_trend_up",
                        ],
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
    snapshot_root = tmp_path / "research" / "snapshots" / "current_v1"
    snapshot_root.mkdir(parents=True)
    (snapshot_root / "2026-07-06_stock_selection_by_trader.json").write_text(
        json.dumps({"stock_selector_version_id": selector_version}),
        encoding="utf-8",
    )

    class _Registry:
        def get_current(self, env_tag: str) -> dict[str, object]:
            assert env_tag == "global"
            return {"version_id": "selector_current", "config": {}, "metadata": {}}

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
        "_replay_stock_selection_history_for_days",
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
            "--selector-manifest-path",
            selector_manifest_path.as_posix(),
            "--selector-market-env-model-version-ids-json",
            json.dumps(market_env_bindings),
            "--style-fit-experiment-arm",
            "current_v1",
            "--style-fit-manifest-path",
            style_manifest_path.as_posix(),
        ],
    )

    assert m.main() == 0
    identity = captured["replay_request_identity"]
    assert isinstance(identity, dict)
    assert identity["experiment_arm"] == "current_v1"
    assert identity["selector_version_id"] == selector_version
    assert identity["selector_market_env_model_version_ids"] == market_env_bindings
    assert set(identity["lgbm_models"]) == set(traders)
    assert set(identity["style_fit_models"]) == set(traders)
    metadata = captured["style_fit_shadow_metadata_override"]
    assert isinstance(metadata, dict)
    assert metadata["style_fit_shadow_artifact_path"] == style_manifest_path.as_posix()
    assert metadata["style_fit_shadow_version_id"] == f"supervised_shadow::{selector_version}"
    assert captured["style_fit_formal_blend_weight_override"] == 0.10
    selector_config = captured["selector_config_override"]
    assert isinstance(selector_config, dict)
    assert selector_config["lgbm_ranker_market_env_model_version_ids"] == market_env_bindings


def test_replay_weekly_stock_selection_history_current_v1_rejects_artifact_mismatch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zinfra.utils.offline_mode as offline_mode
    import zservices.preflight.coverage_readiness.index_service as coverage_readiness_service
    import zservices.trading.stock_selector_config_registry as registry_module
    from zservices.trading.candidate_generation_config import index_service

    monkeypatch.chdir(tmp_path)
    traders = ["stable", "trend", "opportunistic", "explorer"]
    selector_version = "selector_legacy_v1"
    model_paths: dict[str, str] = {}
    for trader in traders:
        model_path = tmp_path / "models" / f"{trader}.pkl"
        model_path.parent.mkdir(parents=True, exist_ok=True)
        model_path.write_bytes(trader.encode())
        model_paths[trader] = model_path.as_posix()
    selector_manifest_path = tmp_path / "research" / "selector.json"
    style_manifest_path = tmp_path / "research" / "style_v1.json"
    selector_manifest_path.parent.mkdir(parents=True)
    selector_manifest_path.write_text(
        json.dumps(
            {
                "version_id": selector_version,
                "style_fit_source_mode": "supervised",
                "style_fit_shadow_version_id": f"supervised_shadow::{selector_version}",
                "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                "style_fit_shadow_artifact_path": (tmp_path / "research" / "wrong.json").as_posix(),
                "style_fit_shadow_trained_at": "2026-07-04T04:15:22+08:00",
                "style_fit_shadow_status": "supervised_shadow_trained",
                "models": [
                    {"trader_type": trader, "model_path": model_paths[trader]}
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
            return {"version_id": "selector_current", "config": {}, "metadata": {}}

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
            "--style-fit-experiment-arm",
            "current_v1",
            "--style-fit-manifest-path",
            style_manifest_path.as_posix(),
        ],
    )

    with pytest.raises(SystemExit, match="current_v1_style_fit_artifact_path_mismatch"):
        m.main()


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

    with pytest.raises(SystemExit, match="style_fit_experiment_requires_research_compare"):
        m.main()
