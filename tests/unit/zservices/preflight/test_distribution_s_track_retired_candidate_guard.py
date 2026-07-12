"""
文件路径：tests/unit/zservices/preflight/test_distribution_s_track_retired_candidate_guard.py
文件名：test_distribution_s_track_retired_candidate_guard.py
文件职责：防回流护栏；约束 S轨 已退役，只能保留 optional retired-candidate 历史标记，不得回流正式链路。
"""

from __future__ import annotations

import ast
from pathlib import Path

from zservices.preflight.distribution_phase5_gate_review_service import generate_distribution_phase5_gate_review

_FORMAL_SURFACE_ROOTS = (
    Path("config"),
    Path("zservices/jobs"),
    Path("zservices/trading"),
    Path("zservices/training"),
)
_FORBIDDEN_S_TRACK_MODULES = {
    "zservices.preflight.distribution_s_track_backfill_service",
    "zservices.preflight.distribution_s_track_selector_compare_service",
}
_RETIRED_S_TRACK_FILES = (
    Path("zservices/preflight/distribution_s_track_backfill_service.py"),
    Path("zservices/preflight/distribution_s_track_selector_compare_service.py"),
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def _iter_python_files() -> list[Path]:
    files: list[Path] = []
    for root in _FORMAL_SURFACE_ROOTS:
        if root.is_file() and root.suffix == ".py":
            files.append(root)
            continue
        if root.exists():
            files.extend(path for path in root.rglob("*.py") if "__pycache__" not in path.parts)
    return sorted(files)


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(str(alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(str(node.module))
    return modules


def test_distribution_s_track_does_not_reenter_formal_surfaces() -> None:
    violations: list[str] = []
    for path in _iter_python_files():
        imports = _imported_modules(path)
        for forbidden in sorted(_FORBIDDEN_S_TRACK_MODULES):
            if forbidden in imports:
                violations.append(f"{path.as_posix()}: imports {forbidden}")

    assert violations == []


def test_distribution_s_track_services_stay_retired() -> None:
    assert [path.as_posix() for path in _RETIRED_S_TRACK_FILES if path.exists()] == []


def test_phase5_keeps_s_track_as_retired_marker_only(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    as_of = "2026-05-30"

    out = generate_distribution_phase5_gate_review(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_phase5",
        as_of_date=as_of,
        write=False,
    )

    summary = _require_object(out["summary"])
    assert _require_texts(summary["optional_retired_candidate_tracks"]) == ["s_track", "r_track", "d_track"]
    track_reviews = _require_object(out["track_reviews"])
    assert "s_track" not in track_reviews
    assert "s_track" not in _require_texts(summary["positive_tracks"])
    assert "s_track" not in _require_texts(summary["ready_for_manual_review_tracks"])
    assert _require_texts(summary["blocker_tracks"]) == ["t_track"]
