"""
文件路径：tests/unit/test_train_held_action_shadow_supervised_cli.py
文件名：test_train_held_action_shadow_supervised_cli.py
文件职责：保护 held_action_score 监督学习 shadow 训练 CLI 的最小契约。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/train_held_action_shadow_supervised.py")
    spec = importlib.util.spec_from_file_location("train_held_action_shadow_supervised", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_train_held_action_shadow_supervised_cli_defaults_and_output(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    module = cast(Any, _load_module())
    monkeypatch.chdir(tmp_path)

    monkeypatch.setattr(module, "discover_default_reports_roots", lambda **kwargs: [Path("reports/trader_plans")])
    monkeypatch.setattr(module, "load_previous_training_summary", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        module,
        "train_held_action_shadow_supervised",
        lambda **kwargs: {
            "success": True,
            "status": "supervised_shadow_trained",
            "artifact_manifest_path": "runtime_data/held_action_shadow_supervised/demo.json",
        },
    )

    exit_code = module.main([])
    captured = capsys.readouterr().out

    assert exit_code == 0
    assert "train_held_action_shadow_supervised ok" in captured
    assert "status supervised_shadow_trained" in captured
    assert "runtime_data/held_action_shadow_supervised/demo.json" in captured


def test_train_held_action_shadow_supervised_cli_defaults_to_four_traders() -> None:
    module = cast(Any, _load_module())
    args = module._parse_args([])
    assert args.traders == "stable,trend,opportunistic,explorer"
