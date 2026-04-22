"""
文件路径：tests/unit/test_build_held_action_formal_candidate_evidence_cli.py
文件名：test_build_held_action_formal_candidate_evidence_cli.py
文件职责：保护 held_action_score formal_candidate 历史证据 CLI 的最小契约。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_module():
    path = Path("tools/diagnostics/build_held_action_formal_candidate_evidence.py")
    spec = importlib.util.spec_from_file_location("build_held_action_formal_candidate_evidence", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_held_action_formal_candidate_evidence_cli_defaults_and_output(capsys, monkeypatch, tmp_path) -> None:
    module = _load_module()
    monkeypatch.chdir(tmp_path)
    captured_discover: dict[str, object] = {}
    monkeypatch.setattr(
        module,
        "discover_formal_candidate_reports_roots",
        lambda **kwargs: captured_discover.update(kwargs) or [Path("reports/trader_plans")],
    )

    def _fake_generate(**kwargs):
        assert kwargs["write"] is True
        assert kwargs["reports_roots"] == [Path("reports/trader_plans")]
        return {
            "status": "ok",
            "summary": {"headline": "formal candidate ok"},
            "artifacts": {"last_path": "runtime_data/tmp/held_action_formal_candidate_evidence_last.json"},
        }

    monkeypatch.setattr(module, "generate_held_action_formal_candidate_evidence", _fake_generate)
    exit_code = module.main([])
    captured = capsys.readouterr().out

    assert exit_code == 0
    assert captured_discover["include_replay"] is False
    assert "build_held_action_formal_candidate_evidence ok" in captured
    assert "headline formal candidate ok" in captured
    assert "runtime_data/tmp/held_action_formal_candidate_evidence_last.json" in captured
