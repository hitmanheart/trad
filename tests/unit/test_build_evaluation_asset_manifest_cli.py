"""
文件路径：tests/unit/test_build_evaluation_asset_manifest_cli.py
文件名：test_build_evaluation_asset_manifest_cli.py
文件职责：保护统一评价入口地图 CLI 的默认读写口径与返回码。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast

import pytest


class _EvaluationAssetManifestModule(Protocol):
    def main(self, argv: list[str] | None = None) -> int: ...


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/build_evaluation_asset_manifest.py")
    spec = importlib.util.spec_from_file_location("build_evaluation_asset_manifest", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_evaluation_asset_manifest_cli_defaults_and_output(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(_EvaluationAssetManifestModule, _load_module())
    calls: list[tuple[str, str, bool]] = []

    def _fake_generate(
        *,
        input_root: str | Path = "runtime_data",
        output_root: str | Path = "runtime_data/test",
        write: bool = False,
        **_kwargs: object,
    ) -> dict[str, object]:
        calls.append((Path(input_root).as_posix(), Path(output_root).as_posix(), bool(write)))
        return {
            "status": "ok",
            "as_of_date": "2026-03-29",
            "assets": [
                {
                    "key": "trading_plan_offline_eval",
                    "category": "formal_evaluation",
                    "required": True,
                    "exists": True,
                    "snapshot_path": "runtime_data/trading_plan_offline_eval_last.json",
                }
            ],
        }

    monkeypatch.setattr(module, "generate_evaluation_asset_manifest", _fake_generate)

    code = module.main([])
    captured = capsys.readouterr().out

    assert code == 0
    assert "build_evaluation_asset_manifest ok" in captured
    assert "input_root runtime_data" in captured
    assert "output_root runtime_data/test" in captured
    assert "入口索引，不重算任何指标，不新增第二套评估事实" in captured
    assert calls == [("runtime_data", "runtime_data/test", True)]


def test_build_evaluation_asset_manifest_cli_returns_nonzero_when_required_missing(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(_EvaluationAssetManifestModule, _load_module())

    def _fake_generate(**_kwargs: object) -> dict[str, object]:
        return {
            "status": "missing_required_assets",
            "as_of_date": "",
            "assets": [],
            "missing_required_assets": ["promotion_evidence"],
        }

    monkeypatch.setattr(module, "generate_evaluation_asset_manifest", _fake_generate)

    code = module.main([])
    captured = capsys.readouterr().out

    assert code == 1
    assert "build_evaluation_asset_manifest missing_required_assets" in captured
    assert "missing_required=['promotion_evidence']" in captured
