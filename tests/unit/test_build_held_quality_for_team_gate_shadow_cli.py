"""
文件路径：tests/unit/test_build_held_quality_for_team_gate_shadow_cli.py
文件名：test_build_held_quality_for_team_gate_shadow_cli.py
文件职责：保护 Team Gate held 聚合 shadow CLI 外壳参数与输出契约。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/build_held_quality_for_team_gate_shadow.py")
    spec = importlib.util.spec_from_file_location("build_held_quality_for_team_gate_shadow", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_held_quality_shadow_cli_defaults_and_output(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())
    calls: list[dict[str, Any]] = []

    def _fake_generate(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        return {
            "status": "shadow_ready",
            "team_gate_formal_weight_allowed": False,
            "summary": {"headline": "shadow only"},
            "artifacts": {"last_path": "runtime_data/tmp/held_quality_for_team_gate_shadow_last.json"},
        }

    monkeypatch.setattr(module, "generate_held_quality_for_team_gate_shadow", _fake_generate)

    code = module.main([])
    captured = capsys.readouterr().out

    assert code == 0
    assert calls and str(calls[0]["input_root"]).endswith("runtime_data")
    assert "build_held_quality_for_team_gate_shadow ok" in captured
    assert "status shadow_ready" in captured
    assert "team_gate_formal_weight_allowed False" in captured
    assert "runtime_data/tmp/held_quality_for_team_gate_shadow_last.json" in captured
