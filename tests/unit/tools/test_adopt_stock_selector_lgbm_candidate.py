"""
文件路径：tests/unit/tools/test_adopt_stock_selector_lgbm_candidate.py
文件名：test_adopt_stock_selector_lgbm_candidate.py
文件职责：验证 selector 人工 adopt 必须使用显式正式 manifest，禁止 mtime 猜测和研究目录越界。
"""

from pathlib import Path

import pytest

from tools.adopt_stock_selector_lgbm_candidate import _resolve_manifest_path


def test_resolve_manifest_requires_explicit_path_even_when_candidates_exist(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    formal_root = tmp_path / "runtime_data" / "stock_selection_lgbm_ranker"
    formal_root.mkdir(parents=True)
    (formal_root / "candidate.json").write_text("{}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="manifest_path_required"):
        _resolve_manifest_path(None)


def test_resolve_manifest_accepts_explicit_file_inside_formal_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    path = Path("runtime_data") / "stock_selection_lgbm_ranker" / "candidate.json"
    path.parent.mkdir(parents=True)
    path.write_text("{}\n", encoding="utf-8")

    assert _resolve_manifest_path(path.as_posix()) == path


def test_resolve_manifest_rejects_explicit_research_directory_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    path = Path("runtime_data") / "research" / "selector" / "candidate.json"
    path.parent.mkdir(parents=True)
    path.write_text("{}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="manifest_outside_formal_selector_directory"):
        _resolve_manifest_path(path.as_posix())
