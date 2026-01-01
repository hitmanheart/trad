"""
文件路径: tests/tools/test_track_legacy_code.py
文件名: test_track_legacy_code.py
主要功能/职责: 对 legacy 扫描治理工具做最小契约测试（不扫描全仓，避免耗时与脆弱性）。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_track_legacy_module(repo_root: Path):
    tool_path = repo_root / "tools" / "checks" / "track_legacy_code.py"
    spec = importlib.util.spec_from_file_location("track_legacy_code", tool_path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_iter_findings_classifies_expected_kinds(tmp_path: Path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    mod = _load_track_legacy_module(Path(".").resolve())

    sample = repo_root / "sample.py"
    sample.write_text(
        "\n".join(
            [
                "def do_legacy_thing():",
                "    pass",
                "# deprecated: old path",
                "legacy_mode = True",
                "# 向后兼容: thin shim",
                "class CompatibilityAdapter: ...",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    findings = list(mod._iter_findings_for_file(repo_root, sample))
    assert findings, "should find at least one legacy marker"
    kinds = {f["kind"] for f in findings}
    assert {"method", "deprecated", "flag", "other"} & kinds


def test_write_legacy_progress_json_writes_expected_schema(tmp_path: Path, monkeypatch):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    mod = _load_track_legacy_module(Path(".").resolve())

    sample = repo_root / "sample.py"
    sample.write_text("def legacy_fn():\n    return 1\n", encoding="utf-8")

    monkeypatch.setattr(mod, "_git_ls_files", lambda _root: [sample])

    out = tmp_path / "legacy_code_progress.json"
    mod.write_legacy_progress_json(repo_root, out)

    data = out.read_text(encoding="utf-8")
    assert "\"summary\"" in data
    assert "\"progress\"" in data
