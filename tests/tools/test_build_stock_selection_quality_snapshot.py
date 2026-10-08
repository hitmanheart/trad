"""
文件路径：tests/tools/test_build_stock_selection_quality_snapshot.py
文件名：test_build_stock_selection_quality_snapshot.py
文件职责：验证选股质量 CLI 的 history-only 不会刷新任何 latest 派生读板。
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest


def test_cli_defaults_to_formal_selector_history_and_rejects_candidate_policy_scores() -> None:
    module = importlib.import_module("tools.build_stock_selection_quality_snapshot")

    assert module._build_parser().parse_args([]).source == "stock_selection_history_live"
    with pytest.raises(SystemExit):
        module._build_parser().parse_args(["--source", "candidate_history_live"])


def test_live_selector_cli_rejects_trader_subset(monkeypatch: pytest.MonkeyPatch) -> None:
    module = importlib.import_module("tools.build_stock_selection_quality_snapshot")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_stock_selection_quality_snapshot.py",
            "--source",
            "stock_selection_history_live",
            "--trader-types",
            "stable",
        ],
    )

    with pytest.raises(
        RuntimeError,
        match="stock_selection_history_live_requires_all_four_traders",
    ):
        module.main()


def test_history_only_cli_skips_all_latest_derived_readouts(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    module = importlib.import_module("tools.build_stock_selection_quality_snapshot")
    calls: list[str] = []

    class _FakePathManager:
        def get_runtime_dir(self) -> str:
            return str(tmp_path / "runtime_data")

    class _FakeSnapshot:
        metadata: dict[str, object] = {}

        def to_dict(self) -> dict[str, object]:
            return {"by_trader": {"stable": {}}}

    def _fake_build(**_: object) -> _FakeSnapshot:
        calls.append("build")
        return _FakeSnapshot()

    def _fake_persist(**kwargs: object) -> dict[str, str]:
        calls.append("persist")
        assert kwargs["derived_readout_eligible"] is False
        return {"last_path": "", "history_path": "runtime_data/stock_selection_quality_history/demo.json"}

    def _fake_summary(*_: object, **__: object) -> dict[str, object]:
        return {"status": "ready"}

    def _unexpected_latest_write(*_: object, **__: object) -> dict[str, object]:
        raise AssertionError("history_only_must_not_refresh_derived_latest")

    monkeypatch.setattr("config.path_manager.get_path_manager", lambda: _FakePathManager())
    monkeypatch.setattr(
        "zservices.training.stock_selection_quality_service.build_stock_selection_quality_snapshot_from_training_manifest",
        _fake_build,
    )
    monkeypatch.setattr("zservices.training.stock_selection_quality_service.persist_stock_selection_quality_snapshot", _fake_persist)
    monkeypatch.setattr("zservices.training.stock_selection_quality_service.build_trader_quality_manifest_summary", _fake_summary)
    monkeypatch.setattr(
        "zservices.training.stock_selection_quality_weekly_rollup_service.generate_stock_selection_quality_weekly_rollup",
        _unexpected_latest_write,
    )
    monkeypatch.setattr(
        "zservices.training.stock_selection_quality_regime_slice_service.generate_stock_selection_quality_regime_slice",
        _unexpected_latest_write,
    )
    monkeypatch.setattr(
        "zservices.training.stock_selection_factor_governance_service.generate_stock_selection_factor_governance",
        _unexpected_latest_write,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["build_stock_selection_quality_snapshot.py", "--source", "training_manifest", "--history-only"],
    )

    assert module.main() == 0
    assert calls == ["build", "persist"]


def test_current_selector_lineage_uses_longest_multi_horizon_label_maturity(tmp_path: Path) -> None:
    module = importlib.import_module("tools.build_stock_selection_quality_snapshot")
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        '{"models":[{"trader_type":"explorer","label_family":"explorer_repair_horizon_confirmation_v1","label_version":"label_demo_explorer_h5","horizon_days":5}]}',
        encoding="utf-8",
    )
    (tmp_path / "stock_selector_registry__global.json").write_text(
        '{"current":{"version_id":"selector_demo","metadata":{"manifest_path":"' + str(manifest_path).replace("\\", "\\\\") + '"}}}',
        encoding="utf-8",
    )

    version_id, maturity_horizons, label_versions = module._resolve_current_selector_lineage(tmp_path)

    assert version_id == "selector_demo"
    assert maturity_horizons == {"explorer": 60}
    assert label_versions == {"explorer": "label_demo_explorer_h5"}


def test_current_selector_lineage_resolves_each_trader_manifest_in_mixed_registry(tmp_path: Path) -> None:
    module = importlib.import_module("tools.build_stock_selection_quality_snapshot")
    trend_manifest = tmp_path / "trend_manifest.json"
    trend_manifest.write_text(
        '{"models":[{"trader_type":"trend","label_family":"trend_retention_v2","label_version":"label_demo_trend_h10","horizon_days":10}]}',
        encoding="utf-8",
    )
    opportunistic_manifest = tmp_path / "opportunistic_manifest.json"
    opportunistic_manifest.write_text(
        '{"models":[{"trader_type":"opportunistic","label_family":"asymmetric_offense_v2","label_version":"label_demo_opportunistic_h5","horizon_days":5}]}',
        encoding="utf-8",
    )
    registry = {
        "current": {
            "version_id": "selector_mixed_demo",
            "metadata": {
                "manifest_path": str(trend_manifest),
                "manifest_path_by_trader": {
                    "trend": str(trend_manifest),
                    "opportunistic": str(opportunistic_manifest),
                },
            },
        }
    }
    (tmp_path / "stock_selector_registry__global.json").write_text(
        __import__("json").dumps(registry),
        encoding="utf-8",
    )

    version_id, maturity_horizons, label_versions = module._resolve_current_selector_lineage(tmp_path)

    assert version_id == "selector_mixed_demo"
    assert maturity_horizons == {"trend": 10, "opportunistic": 5}
    assert label_versions == {
        "trend": "label_demo_trend_h10",
        "opportunistic": "label_demo_opportunistic_h5",
    }


def test_frozen_selector_cli_rejects_historical_selector_with_current_maturity_lineage(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    module = importlib.import_module("tools.build_stock_selection_quality_snapshot")
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir()
    manifest_path = runtime_dir / "manifest.json"
    manifest_path.write_text(
        '{"models":[{"trader_type":"stable","label_family":"stable_retention_v2",'
        '"label_version":"label_current_stable_h12","horizon_days":12}]}',
        encoding="utf-8",
    )
    (runtime_dir / "stock_selector_registry__global.json").write_text(
        '{"current":{"version_id":"selector_current","metadata":{"manifest_path":"'
        + str(manifest_path).replace("\\", "\\\\")
        + '"}}}',
        encoding="utf-8",
    )

    class _FakePathManager:
        def get_runtime_dir(self) -> str:
            return str(runtime_dir)

    monkeypatch.setattr("config.path_manager.get_path_manager", lambda: _FakePathManager())
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build_stock_selection_quality_snapshot.py",
            "--source",
            "frozen_selector_snapshot",
            "--selector-version-id",
            "selector_historical",
            "--frozen-selector-snapshot-root",
            str(tmp_path / "historical_snapshots"),
            "--history-only",
        ],
    )

    with pytest.raises(RuntimeError, match="frozen_selector_snapshot_maturity_lineage_requires_current_selector_version"):
        module.main()
