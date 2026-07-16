"""
文件路径：tests/tools/test_check_path_conventions.py
文件名：test_check_path_conventions.py
文件职责：回归保护已退役根目录不会重新被路径约定检查静默放过。
"""

from __future__ import annotations

from pathlib import Path

from tools.checks.check_path_conventions import _retired_root_dir_violations


def test_retired_evaluation_results_root_is_reported(tmp_path: Path) -> None:
    assert _retired_root_dir_violations(tmp_path) == []

    (tmp_path / "evaluation_results").mkdir()

    violations = _retired_root_dir_violations(tmp_path)

    assert len(violations) == 1
    assert violations[0].path == tmp_path / "evaluation_results"
    assert "已退役根目录" in violations[0].message
