"""
文件路径：tests/unit/test_build_cloud_review_payload_cli.py
文件名：test_build_cloud_review_payload_cli.py
文件职责：保护云端 AI 输入打包 CLI 的默认读写口径与返回码。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from _pytest.capture import CaptureFixture


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/build_cloud_review_payload.py")
    spec = importlib.util.spec_from_file_location("build_cloud_review_payload", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_cloud_review_payload_cli_defaults_and_output(
    capsys: CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    calls: list[tuple[str, str, str, bool]] = []

    def _fake_generate(
        *,
        input_root: str | Path,
        output_root: str | Path,
        prompt_path: str | Path,
        write: bool = False,
        **_kwargs: object,
    ) -> dict[str, object]:
        calls.append((Path(input_root).as_posix(), Path(output_root).as_posix(), Path(prompt_path).as_posix(), bool(write)))
        return {"status": "ok", "as_of_date": "2026-03-28"}

    monkeypatch.setattr(module, "generate_cloud_review_payload", _fake_generate)

    code = module.main([])
    captured = capsys.readouterr().out

    assert code == 0
    assert "build_cloud_review_payload ok" in captured
    assert "input_root runtime_data" in captured
    assert "output_root runtime_data/test" in captured
    assert "prompt_path config/prompts/cloud_review_reasoning_v1.json" in captured
    assert "no_api_key_required=true" in captured
    assert "当前读取正式事实 SSOT" in captured
    assert "不得冒充正式财富" in captured
    assert calls == [("runtime_data", "runtime_data/test", "config/prompts/cloud_review_reasoning_v1.json", True)]


def test_build_cloud_review_payload_cli_returns_nonzero_when_required_inputs_missing(
    capsys: CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()

    def _fake_generate(**_kwargs: object) -> dict[str, object]:
        return {
            "status": "missing_required_inputs",
            "as_of_date": "",
            "missing_required_inputs": ["review_case_pack"],
        }

    monkeypatch.setattr(module, "generate_cloud_review_payload", _fake_generate)

    code = module.main([])
    captured = capsys.readouterr().out

    assert code == 1
    assert "build_cloud_review_payload missing_required_inputs" in captured
    assert "missing_required=['review_case_pack']" in captured


def test_build_cloud_review_payload_cli_marks_non_formal_input_root_as_temp(
    capsys: CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()

    def _fake_generate(**_kwargs: object) -> dict[str, object]:
        return {"status": "ok", "as_of_date": "2026-03-28"}

    monkeypatch.setattr(module, "generate_cloud_review_payload", _fake_generate)

    code = module.main(["--input-root", "runtime_data/test"])
    captured = capsys.readouterr().out

    assert code == 0
    assert "当前输入不是正式 runtime_data" in captured
    assert "不得冒充正式财富" in captured


def test_build_cloud_review_payload_cli_accepts_scene_arguments(
    capsys: CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    calls: list[dict[str, str | bool | None]] = []

    def _fake_generate(
        *,
        input_root: str | Path,
        output_root: str | Path,
        prompt_path: str | Path,
        write: bool = False,
        review_scene: str | None = None,
        producer_task_type: str | None = None,
        **_kwargs: object,
    ) -> dict[str, object]:
        calls.append(
            {
                "input_root": Path(input_root).as_posix(),
                "output_root": Path(output_root).as_posix(),
                "prompt_path": Path(prompt_path).as_posix(),
                "write": bool(write),
                "review_scene": review_scene,
                "producer_task_type": producer_task_type,
            }
        )
        return {
            "status": "ok",
            "as_of_date": "2026-03-28",
            "review_scene": "paper_trading_window",
            "producer_task_type": "paper_trading_window",
        }

    monkeypatch.setattr(module, "generate_cloud_review_payload", _fake_generate)

    code = module.main(["--review-scene", "paper_trading_window", "--producer-task-type", "paper_trading_window"])
    captured = capsys.readouterr().out

    assert code == 0
    assert "review_scene paper_trading_window" in captured
    assert "producer_task_type paper_trading_window" in captured
    assert calls == [
        {
            "input_root": "runtime_data",
            "output_root": "runtime_data/test",
            "prompt_path": "config/prompts/cloud_review_reasoning_v1.json",
            "write": True,
            "review_scene": "paper_trading_window",
            "producer_task_type": "paper_trading_window",
        }
    ]
