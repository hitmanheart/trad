"""
文件路径：tests/tools/test_check_repo_governance.py
文件名：test_check_repo_governance.py
文件职责：验证仓库治理索引能识别失效入口及 formal/research 父子目录污染。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

from tools.check_repo_governance import check_index


def _write_index(root: Path, *, formal: list[str], research: list[str]) -> None:
    (root / "tools").mkdir(parents=True)
    (root / "entry.py").write_text("", encoding="utf-8")
    (root / "README.md").write_text("", encoding="utf-8")
    payload = {
        "canonical_entrypoints": {"entry": "entry.py"},
        "canonical_reading_order": ["README.md"],
        "formal_roots": formal,
        "research_roots": research,
        "historical_policy": "test",
    }
    (root / "tools" / "repo_governance_index.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )


def test_check_index_accepts_separate_roots(tmp_path: Path) -> None:
    _write_index(
        tmp_path,
        formal=["runtime_data/accounting"],
        research=["runtime_data/research"],
    )

    result = check_index(tmp_path)

    assert result["ok"] is True
    assert result["overlap"] == []


def test_check_index_rejects_nested_formal_research_roots(tmp_path: Path) -> None:
    _write_index(
        tmp_path,
        formal=["runtime_data/accounting"],
        research=["runtime_data/accounting/replay"],
    )

    result = check_index(tmp_path)

    assert result["ok"] is False
    assert result["overlap"] == [
        "formal:runtime_data/accounting<->research:runtime_data/accounting/replay"
    ]


def test_check_index_rejects_directory_as_canonical_file(tmp_path: Path) -> None:
    _write_index(tmp_path, formal=[], research=[])
    (tmp_path / "entry.py").unlink()
    (tmp_path / "entry.py").mkdir()

    result = check_index(tmp_path)

    assert result["ok"] is False
    assert result["missing"] == ["entry.py"]


def test_check_index_rejects_absolute_and_traversal_paths(tmp_path: Path) -> None:
    _write_index(tmp_path, formal=["runtime_data/accounting"], research=[])
    payload_path = tmp_path / "tools" / "repo_governance_index.json"
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["canonical_entrypoints"] = {
        "absolute": str(tmp_path / "entry.py"),
        "traversal": "../entry.py",
    }
    payload["formal_roots"] = ["runtime_data/accounting"]
    payload_path.write_text(json.dumps(payload), encoding="utf-8")

    result = check_index(tmp_path)

    assert result["ok"] is False
    invalid_paths = cast(list[str], result["invalid_paths"])
    assert set(invalid_paths) == {str(tmp_path / "entry.py"), "../entry.py"}


def test_check_index_rejects_windows_absolute_and_case_insensitive_overlap(tmp_path: Path) -> None:
    _write_index(tmp_path, formal=["Runtime_Data/Accounting"], research=["runtime_data/accounting/replay"])
    payload_path = tmp_path / "tools" / "repo_governance_index.json"
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["canonical_entrypoints"] = {
        "drive": "C:/outside/entry.py",
        "unc": "\\\\server\\share\\entry.py",
    }
    payload_path.write_text(json.dumps(payload), encoding="utf-8")

    result = check_index(tmp_path)

    assert result["ok"] is False
    invalid_paths = cast(list[str], result["invalid_paths"])
    assert set(invalid_paths) == {"C:/outside/entry.py", "//server/share/entry.py"}
    assert result["overlap"] == [
        "formal:Runtime_Data/Accounting<->research:runtime_data/accounting/replay"
    ]


def test_check_index_rejects_symlink_to_outside(tmp_path: Path) -> None:
    _write_index(tmp_path, formal=[], research=[])
    outside = tmp_path.parent / "governance-outside-entry.py"
    outside.write_text("", encoding="utf-8")
    link = tmp_path / "outside-entry.py"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        outside.unlink()
        return
    payload_path = tmp_path / "tools" / "repo_governance_index.json"
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["canonical_entrypoints"] = {"outside": "outside-entry.py"}
    payload_path.write_text(json.dumps(payload), encoding="utf-8")

    result = check_index(tmp_path)

    outside.unlink()
    assert result["ok"] is False
    assert result["invalid_paths"] == ["outside-entry.py"]


def test_check_index_rejects_formal_root_symlink_to_outside(tmp_path: Path) -> None:
    _write_index(tmp_path, formal=[], research=[])
    outside = tmp_path.parent / "governance-outside-root"
    outside.mkdir()
    link = tmp_path / "formal-root"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        outside.rmdir()
        return
    payload_path = tmp_path / "tools" / "repo_governance_index.json"
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["formal_roots"] = ["formal-root"]
    payload_path.write_text(json.dumps(payload), encoding="utf-8")

    result = check_index(tmp_path)

    outside.rmdir()
    assert result["ok"] is False
    assert result["invalid_paths"] == ["formal-root"]


def test_check_index_rejects_symlink_loop_without_crashing(tmp_path: Path) -> None:
    _write_index(tmp_path, formal=[], research=[])
    link = tmp_path / "loop-entry.py"
    try:
        link.symlink_to(link)
    except (OSError, NotImplementedError):
        return
    payload_path = tmp_path / "tools" / "repo_governance_index.json"
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["canonical_entrypoints"] = {"loop": "loop-entry.py"}
    payload_path.write_text(json.dumps(payload), encoding="utf-8")

    result = check_index(tmp_path)

    assert result["ok"] is False
    assert result["invalid_paths"] == ["loop-entry.py"]
