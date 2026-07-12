"""
文件路径：tests/unit/zservices/data/test_gap_analysis_api_mixin_type_boundaries.py
文件名：test_gap_analysis_api_mixin_type_boundaries.py
文件职责：验证 GapAnalysisApiMixin 的 coverage 与 sampling 类型边界。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import logging

from share.types import DataType as GapDataType
from zservices.data.gap_analysis.mixins.api_mixin import GapAnalysisApiMixin
from zservices.data.gap_analysis.types import GapAnalysisResult, GapInfo, GateDecision


@dataclass
class _DateRange:
    start: str
    end: str


@dataclass
class _CoverageRange:
    date_range: _DateRange
    trading_days: int = 1
    file_count: int = 1
    total_size_bytes: int = 128
    record_count: int = 10


@dataclass
class _LegacyCoverageRange:
    start_date: str
    end_date: str
    trading_days: int = 1
    file_count: int = 1
    total_size_bytes: int = 128
    record_count: int = 10


@dataclass
class _AnalysisPeriod:
    start_date: str
    end_date: str


@dataclass
class _QualityMetrics:
    overall_score: float


@dataclass
class _AccurateCoverage:
    symbol: str
    data_type: str
    covered_ranges: list[object]
    total_files: int = 2
    total_size_bytes: int = 256
    total_records: int = 20
    coverage_ratio: float = 0.5
    analysis_period: _AnalysisPeriod = field(
        default_factory=lambda: _AnalysisPeriod("2024-01-01", "2024-01-10")
    )
    quality_metrics: _QualityMetrics = field(default_factory=lambda: _QualityMetrics(0.8))
    business_ready: bool = True
    last_updated: str = "2024-01-10T00:00:00"


class _SamplingHarness(GapAnalysisApiMixin):
    def __init__(self, sample_gaps: list[GapInfo]) -> None:
        self.logger = logging.getLogger("test.gap_analysis_api_mixin")
        self.estimation_params = {
            "stock": {
                "seconds_per_trading_day": 2.0,
                "kb_per_trading_day": 50,
            }
        }
        self.sample_gaps = sample_gaps
        self.last_sample_symbols: list[str] = []

    def _resolve_target_symbols(
        self,
        symbols: list[str] | None,
        data_type: GapDataType,
        use_full_market: bool,
        trace_id: str | None = None,
    ) -> list[str]:
        del data_type, use_full_market, trace_id
        return symbols or ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"]

    def analyze_gaps(
        self,
        symbols: list[str] | None = None,
        data_type: GapDataType = GapDataType.STOCK,
        use_full_market: bool = True,
        force_refresh: bool = False,
        trace_id: str | None = None,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
    ) -> GapAnalysisResult:
        del use_full_market, force_refresh, start_date, end_date
        self.last_sample_symbols = symbols or []
        return GapAnalysisResult(
            data_type=data_type.value,
            total_symbols=len(self.last_sample_symbols),
            total_gaps=len(self.sample_gaps),
            gaps=self.sample_gaps,
            estimated_time_minutes=0.0,
            estimated_volume_mb=0,
            gate_decision=GateDecision.PASS,
            gate_message="ok",
            diagnosis={},
            trace_id=trace_id or "trace-test",
            analysis_timestamp="2024-01-10T00:00:00",
        )

    def _get_data_category(self, data_type: GapDataType) -> str:
        del data_type
        return "stock"


def test_convert_accurate_coverage_accepts_contract_and_legacy_ranges() -> None:
    service = GapAnalysisApiMixin()
    coverage = _AccurateCoverage(
        symbol="000001.SZ",
        data_type="stock",
        covered_ranges=[
            _CoverageRange(_DateRange("2024-01-01", "2024-01-02")),
            _LegacyCoverageRange("2024-01-05", "2024-01-06"),
            {"start": "2024-01-08", "end": "2024-01-09"},
            object(),
        ],
    )

    result = service._convert_accurate_coverage_to_legacy_format(coverage)

    assert result["symbol"] == "000001.SZ"
    assert result["data_type"] == "stock"
    assert result["covered_ranges"] == [
        {
            "start": "2024-01-01",
            "end": "2024-01-02",
            "trading_days": 1,
            "file_count": 1,
            "total_size_bytes": 128,
            "record_count": 10,
        },
        {
            "start": "2024-01-05",
            "end": "2024-01-06",
            "trading_days": 1,
            "file_count": 1,
            "total_size_bytes": 128,
            "record_count": 10,
        },
        {
            "start": "2024-01-08",
            "end": "2024-01-09",
            "trading_days": 0,
            "file_count": 0,
            "total_size_bytes": 0,
            "record_count": 0,
        },
    ]


def test_parse_actual_coverage_dates_ignores_malformed_rows() -> None:
    service = GapAnalysisApiMixin()
    result = service._parse_actual_coverage_dates(
        {
            "covered_ranges": [
                {"start": "2024-01-01", "end": "2024-01-03"},
                {"start_date": "2024-01-05", "end_date": "2024-01-05"},
                {"start": 20240106, "end": "2024-01-06"},
                {"start": "2024-01-07"},
                object(),
            ]
        },
        [
            "2024-01-01",
            "2024-01-02",
            "2024-01-03",
            "2024-01-04",
            "2024-01-05",
            "2024-01-06",
            "2024-01-07",
        ],
    )

    assert result == {
        "2024-01-01",
        "2024-01-02",
        "2024-01-03",
        "2024-01-05",
    }


def test_sampling_returns_none_confidence_when_confirmed_gaps_are_absent() -> None:
    service = _SamplingHarness(
        [
            GapInfo(
                symbol="000001.SZ",
                data_type="stock",
                start_date="2024-01-01",
                end_date="2024-01-02",
                gap_days=2,
                metadata={"status": "metadata_unavailable"},
            )
        ]
    )

    result = service.analyze_gaps_with_sampling(
        data_type=GapDataType.STOCK,
        sample_size=2,
        trace_id="trace-test",
        start_date="2024-01-01",
        end_date="2024-01-10",
    )

    sample_result = result["sample_result"]
    projected_result = result["projected_result"]
    sampling_info = result["sampling_info"]

    assert len(service.last_sample_symbols) == 2
    assert set(service.last_sample_symbols) <= {"000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"}
    assert isinstance(sample_result, GapAnalysisResult)
    assert sample_result.total_gaps == 1
    assert projected_result == {
        "total_gaps": 0,
        "estimated_time_minutes": 0.0,
        "estimated_volume_mb": 0,
        "confidence": "none",
        "reason": "所有抽样标的的元数据均不可用，无法外推",
    }
    assert sampling_info == {
        "sample_size": 2,
        "total_symbols": 4,
        "sample_ratio": 0.5,
        "confirmed_gaps_count": 0,
    }
