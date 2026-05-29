from __future__ import annotations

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
