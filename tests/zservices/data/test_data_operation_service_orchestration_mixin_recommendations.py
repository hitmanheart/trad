from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from zservices.data.data_operation_service_orchestration_mixin import (
    DataOperationServiceOrchestrationMixin,
)


class _GapResult:
    def __init__(self, total_gaps: int, unknown_gaps: int = 0) -> None:
        self.total_gaps = total_gaps
        self.gaps = [
            SimpleNamespace(metadata={"status": "metadata_unavailable"})
            for _ in range(unknown_gaps)
        ]


class _Mixin(DataOperationServiceOrchestrationMixin):
    pass


def test_data_operation_orchestration_mixin_import_surface_stays_internal() -> None:
    root = Path(__file__).resolve().parents[3]
    mixin_module = "zservices.data.data_operation_service_orchestration_mixin"
    allowed_paths = {
        Path("zservices/data/data_operation_service.py"),
    }
    scan_roots = [
        root / "tools",
        root / "zservices",
        root / "zui",
    ]

    violations: list[str] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            relative_path = path.relative_to(root)
            if relative_path in allowed_paths:
                continue

            src = path.read_text(encoding="utf-8", errors="ignore")
            if "data_operation_service_orchestration_mixin" not in src:
                continue

            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == mixin_module:
                            violations.append(f"{relative_path.as_posix()}: import {mixin_module}")
                elif isinstance(node, ast.ImportFrom) and node.module == mixin_module:
                    violations.append(f"{relative_path.as_posix()}: from {mixin_module} import ...")

    assert not violations, (
        "data_operation_service_orchestration_mixin 只允许 DataOperationService 内部组合；"
        "外部消费者应通过 zservices.data.data_operation_service.DataOperationService 接入。\n"
        + "\n".join(violations)
    )


def test_generate_recommendations_includes_metadata_and_high_gap_guidance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mixin = _Mixin()

    class _PatchedGapAnalysisResult(_GapResult):
        pass

    monkeypatch.setitem(
        __import__("sys").modules,
        "zservices.data.gap_analysis_service",
        SimpleNamespace(GapAnalysisResult=_PatchedGapAnalysisResult),
    )

    analysis_results = {
        "stock": _PatchedGapAnalysisResult(total_gaps=1201, unknown_gaps=1),
        "fund": _PatchedGapAnalysisResult(total_gaps=12, unknown_gaps=0),
    }

    out = mixin._generate_recommendations(
        analysis_results=analysis_results,
        total_gaps=1213,
        total_estimated_time=180.0,
        total_estimated_volume=11 * 1024,
        gate_counts={"pass": 0, "warn": 1, "block": 0},
    )

    joined = "\n".join(out)
    assert "元数据未就绪" in joined
    assert "缺口较多" in joined
    assert "磁盘空间充足" in joined
    assert "Gate警告" in joined


def test_generate_recommendations_returns_complete_message_when_no_gaps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mixin = _Mixin()

    class _PatchedGapAnalysisResult(_GapResult):
        pass

    monkeypatch.setitem(
        __import__("sys").modules,
        "zservices.data.gap_analysis_service",
        SimpleNamespace(GapAnalysisResult=_PatchedGapAnalysisResult),
    )

    analysis_results = {"stock": _PatchedGapAnalysisResult(total_gaps=0, unknown_gaps=0)}

    out = mixin._generate_recommendations(
        analysis_results=analysis_results,
        total_gaps=0,
        total_estimated_time=10.0,
        total_estimated_volume=1,
        gate_counts={"pass": 1, "warn": 0, "block": 0},
    )

    assert out == ["🎉 所有数据都已完整，无需下载！"]
