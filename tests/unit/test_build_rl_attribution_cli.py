"""
文件路径：tests/unit/test_build_rl_attribution_cli.py
文件名：test_build_rl_attribution_cli.py
文件职责：保护 RL 归因摘要 CLI 的默认读写口径与返回码。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from _pytest.capture import CaptureFixture


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/build_rl_attribution.py")
    spec = importlib.util.spec_from_file_location("build_rl_attribution", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_rl_attribution_cli_defaults_and_output(
    capsys: CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    calls: list[tuple[str, str, str, bool]] = []

    def _fake_generate(
        *,
        artifact_kind: str,
        input_root: str | Path,
        output_root: str | Path,
        write: bool = False,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        calls.append((artifact_kind, Path(input_root).as_posix(), Path(output_root).as_posix(), bool(write)))
        return {"status": "ok", "as_of_date": "2026-04-03"}

    monkeypatch.setattr(module, "generate_review_readout_artifact", _fake_generate)

    code = module.main([])
    captured = capsys.readouterr().out

    assert code == 0
    assert "build_rl_attribution ok" in captured
    assert "input_root runtime_data" in captured
    assert "output_root runtime_data" in captured
    assert "RL 根因导航" in captured
    assert calls == [("rl_attribution", "runtime_data", "runtime_data", True)]


def test_build_rl_attribution_cli_returns_nonzero_when_missing_inputs(
    capsys: CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()

    def _fake_generate(**_kwargs: Any) -> dict[str, Any]:
        return {"status": "partial_missing_inputs", "as_of_date": "", "missing_inputs": ["offline_eval"]}

    monkeypatch.setattr(module, "generate_review_readout_artifact", _fake_generate)

    code = module.main([])
    captured = capsys.readouterr().out

    assert code == 1
    assert "build_rl_attribution partial_missing_inputs" in captured
    assert "missing_inputs=['offline_eval']" in captured
