"""
文件路径：tests/unit/test_build_held_action_score_report_cli.py
文件名：test_build_held_action_score_report_cli.py
文件职责：保护 held_action_score 影子读板 CLI 的最小契约，避免后续命令入口失效。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/build_held_action_score_report.py")
    spec = importlib.util.spec_from_file_location("build_held_action_score_report", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_held_action_score_report_cli_defaults_and_output(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())

    def _fake_generate(**kwargs: Any) -> dict[str, Any]:
        assert kwargs["write"] is True
        return {
            "status": "ok",
            "summary": {"headline": "held ok"},
            "artifacts": {"last_path": "runtime_data/tmp/held_action_score_report_last.json"},
        }

    monkeypatch.setattr(module, "generate_held_action_score_report", _fake_generate)
    exit_code = module.main([])
    captured = capsys.readouterr().out

    assert exit_code == 0
    assert "build_held_action_score_report ok" in captured
    assert "headline held ok" in captured
    assert "runtime_data/tmp/held_action_score_report_last.json" in captured
