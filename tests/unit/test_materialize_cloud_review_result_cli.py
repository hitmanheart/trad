"""
文件路径：tests/unit/test_materialize_cloud_review_result_cli.py
文件名：test_materialize_cloud_review_result_cli.py
文件职责：保护云端结果本地验收 CLI 的默认口径与返回码。
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from types import ModuleType

import pytest


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/materialize_cloud_review_result.py")
    spec = importlib.util.spec_from_file_location("materialize_cloud_review_result", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_materialize_cloud_review_result_cli_success(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    calls: list[tuple[str, str, str, bool]] = []

    def _fake_materialize(
        *,
        response_json_path: object = None,
        payload_json_path: object = None,
        output_root: object = None,
        write: bool = False,
        **_kwargs: object,
    ) -> dict[str, object]:
        assert isinstance(response_json_path, str | os.PathLike)
        assert isinstance(payload_json_path, str | os.PathLike)
        assert isinstance(output_root, str | os.PathLike)
        calls.append(
            (
                Path(response_json_path).as_posix(),
                Path(payload_json_path).as_posix(),
                Path(output_root).as_posix(),
                bool(write),
            )
        )
        return {"status": "ok", "as_of_date": "2026-03-28", "validation": {"issues": []}}

    monkeypatch.setattr(module, "materialize_cloud_review_reasoning", _fake_materialize)

    code = module.main(["--response-json", "/tmp/cloud_review_response.json"])
    captured = capsys.readouterr().out

    assert code == 0
    assert "materialize_cloud_review_result ok" in captured
    assert "payload_json runtime_data/test/review/cloud_review_payload_last.json" in captured
    assert "read_only=true formal_publish=false" in captured
    assert "不能直接冒充正式云端结论" in captured
    assert calls == [
        ("/tmp/cloud_review_response.json", "runtime_data/test/review/cloud_review_payload_last.json", "runtime_data/test", True)
    ]


def test_materialize_cloud_review_result_cli_returns_nonzero_when_invalid(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()

    def _fake_materialize(**_kwargs: object) -> dict[str, object]:
        return {"status": "invalid_cloud_review_response", "as_of_date": "", "validation": {"issues": ["read_only_must_be_true"]}}

    monkeypatch.setattr(module, "materialize_cloud_review_reasoning", _fake_materialize)

    code = module.main(["--response-json", "/tmp/cloud_review_response.json"])
    captured = capsys.readouterr().out

    assert code == 1
    assert "materialize_cloud_review_result invalid" in captured
    assert "validation_issues=['read_only_must_be_true']" in captured
    assert "不能直接冒充正式云端结论" in captured
