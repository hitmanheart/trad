"""
文件路径：zservices/data/gap_analysis/mixins/api_mixin.py
文件名：api_mixin.py
主要职责：GapAnalysisService 的 GapAnalysisApiMixin（从原超大文件拆分）。
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import TYPE_CHECKING

from share.types import DataType as GapDataType
from share.exceptions import GapAnalysisException
from share.exceptions.core_exceptions import BusinessLogicError
from zinfra.base.audit import generate_trace_id
from zservices.data.gap_analysis.types import GapAnalysisResult, GapInfo, JsonDict

if TYPE_CHECKING:
    import logging

    from zservices.data.data_baseline_service import DataType as BaselineDataType
    from zservices.data.gap_analysis.defaults import _EstimationParams
    from zservices.data.gap_analysis.types import GateDecision


def _deterministic_sample_symbols(
    all_symbols: list[str],
    sample_size: int,
    *,
    salt: str,
) -> list[str]:
    """确定性抽样：同入参同输出（与输入顺序无关），用于可回放/可复现的诊断与估算。

    注意：这里不是“随机抽样”，而是“稳定抽样”。目标是避免同一输入在不同运行中产出
    不同日志/诊断，影响回放与审计一致性。
    """
    actual_sample_size = min(sample_size, len(all_symbols))
    if actual_sample_size <= 0:
        return []

    def _stable_key(sym: str) -> str:
        return hashlib.sha256(f"{salt}|{sym}".encode("utf-8")).hexdigest()

    return sorted(all_symbols, key=_stable_key)[:actual_sample_size]


class GapAnalysisApiMixin:
    if TYPE_CHECKING:
        _initialized: bool
        _started: bool
        estimation_params: dict[str, _EstimationParams]
        logger: logging.Logger

        def _get_cached_result(
            self,
            symbols: list[str] | None,
            data_type: GapDataType,
            use_full_market: bool,
            start_date: str | None,
            end_date: str | None,
            trace_id: str,
        ) -> GapAnalysisResult | None: ...

        def _cache_result(
            self,
            result: GapAnalysisResult,
            symbols: list[str] | None,
            data_type: GapDataType,
            use_full_market: bool,
            start_date: str | None,
            end_date: str | None,
            trace_id: str,
        ) -> None: ...

        def _resolve_target_symbols(
            self,
            symbols: list[str] | None,
            data_type: GapDataType,
            use_full_market: bool,
            trace_id: str | None = None,
        ) -> list[str]: ...

        def _calculate_date_range(
            self,
            data_type: GapDataType,
            start_date: str | None,
            end_date: str | None,
            trace_id: str,
        ) -> tuple[str, str]: ...

        def _detect_gaps(
            self,
            symbols: list[str],
            data_type: GapDataType,
            date_range: tuple[str, str],
            trace_id: str,
        ) -> list[GapInfo]: ...

        def _estimate_download_requirements(
            self,
            gaps: list[GapInfo],
            data_type: GapDataType,
        ) -> tuple[float, int]: ...

        def _make_gate_decision(
            self,
            gaps: list[GapInfo],
            estimated_time: float,
            estimated_volume: int,
        ) -> tuple[GateDecision, str]: ...

        def _generate_diagnosis(
            self,
            target_symbols: list[str],
            gaps: list[GapInfo],
            data_type: GapDataType,
            use_full_market: bool,
        ) -> JsonDict: ...

        def _get_data_category(self, data_type: GapDataType) -> str: ...

        def _map_gap_to_baseline_type(self, data_type: GapDataType) -> BaselineDataType: ...

    def _convert_accurate_coverage_to_legacy_format(self, accurate_coverage: object) -> JsonDict:
        """将“准确覆盖率对象”转换为旧版 dict 结构（用于兼容历史调用与测试）

        关键约束：
        - covered_ranges 中使用合约字段名 `start`/`end`（而不是 start_date/end_date）。
        - 仅做字段映射/归一化，不引入新的业务口径。
        """
        ranges = getattr(accurate_coverage, "covered_ranges", None)
        if not isinstance(ranges, (list, tuple)):
            ranges = getattr(accurate_coverage, "coverage_ranges", None)
        if not isinstance(ranges, (list, tuple)):
            ranges = []

        covered_ranges: list[JsonDict] = []
        for r in ranges:
            # 支持多种形态：contract(CoverageRange.date_range) / legacy(start_date/end_date) / dict
            start = None
            end = None

            if isinstance(r, dict):
                start = r.get("start") or r.get("start_date")
                end = r.get("end") or r.get("end_date")
            else:
                dr = getattr(r, "date_range", None)
                if dr is not None:
                    dr_start = getattr(dr, "start", None)
                    dr_end = getattr(dr, "end", None)
                    if isinstance(dr_start, str) and isinstance(dr_end, str):
                        start = dr_start
                        end = dr_end

                if start is None or end is None:
                    s = getattr(r, "start", None)
                    e = getattr(r, "end", None)
                    if isinstance(s, str) and isinstance(e, str):
                        start = s
                        end = e

                if start is None or end is None:
                    s = getattr(r, "start_date", None)
                    e = getattr(r, "end_date", None)
                    if isinstance(s, str) and isinstance(e, str):
                        start = s
                        end = e

            if start is None or end is None:
                continue

            covered_ranges.append(
                {
                    "start": start,
                    "end": end,
                    # 以下字段不属于合约 DateRange，但保留为兼容辅助信息（可选）
                    "trading_days": getattr(r, "trading_days", 0),
                    "file_count": getattr(r, "file_count", 0),
                    "total_size_bytes": getattr(r, "total_size_bytes", 0),
                    "record_count": getattr(r, "record_count", 0),
                }
            )

        analysis_period = getattr(accurate_coverage, "analysis_period", None)
        period_start = getattr(analysis_period, "start_date", None) if analysis_period else None
        period_end = getattr(analysis_period, "end_date", None) if analysis_period else None

        quality_metrics = getattr(accurate_coverage, "quality_metrics", None)
        overall_score = getattr(quality_metrics, "overall_score", None) if quality_metrics else None

        return {
            "symbol": getattr(accurate_coverage, "symbol", None),
            "data_type": getattr(accurate_coverage, "data_type", None),
            "covered_ranges": covered_ranges,
            "total_files": getattr(accurate_coverage, "total_files", 0),
            "total_size_bytes": getattr(accurate_coverage, "total_size_bytes", 0),
            "total_records": getattr(accurate_coverage, "total_records", 0),
            "coverage_ratio": getattr(accurate_coverage, "coverage_ratio", 0.0),
            "analysis_period": {"start_date": period_start, "end_date": period_end},
            "quality_metrics": {"overall_score": overall_score},
            "business_ready": getattr(accurate_coverage, "business_ready", None),
            "last_updated": getattr(accurate_coverage, "last_updated", None),
        }

    def _parse_actual_coverage_dates(
        self,
        coverage_result: JsonDict,
        baseline_active_days: list[str],
    ) -> set[str]:
        """从覆盖结果中解析“实际覆盖到的交易日集合”（YYYY-MM-DD 字符串）

        规则：
        - 仅在 baseline_active_days（交易日基线）集合内取交集；
        - covered_ranges 使用合约字段名 `start`/`end`（兼容旧 start_date/end_date 输入）。
        """
        ranges = coverage_result.get("covered_ranges") or coverage_result.get("coverage_ranges") or []
        if not isinstance(ranges, (list, tuple)):
            ranges = []
        baseline_set = set(baseline_active_days)
        covered: set[str] = set()

        for r in ranges:
            if not isinstance(r, dict):
                continue
            start = r.get("start") or r.get("start_date")
            end = r.get("end") or r.get("end_date")
            if not start or not end:
                continue
            if not isinstance(start, str) or not isinstance(end, str):
                continue

            # YYYY-MM-DD 字符串可按字典序比较
            for day in baseline_active_days:
                if start <= day <= end and day in baseline_set:
                    covered.add(day)

        return covered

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
        """统一缺口分析接口

        Args:
            symbols: 指定标的代码列表，None时根据use_full_market决定范围
            data_type: 数据类型
            use_full_market: 是否使用全市场数据
            force_refresh: 是否强制刷新，忽略缓存
            trace_id: 追踪ID，用于审计日志贯穿
            start_date: 开始日期，YYYY-MM-DD格式
            end_date: 结束日期，YYYY-MM-DD格式

        Returns:
            标准化的缺口分析结果
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        # 统一收敛日期入参：对外契约为 YYYY-MM-DD 字符串；允许 datetime 作为便捷输入。
        start_date_str = (
            start_date.strftime("%Y-%m-%d")
            if isinstance(start_date, datetime)
            else (str(start_date) if start_date is not None else None)
        )
        end_date_str = (
            end_date.strftime("%Y-%m-%d")
            if isinstance(end_date, datetime)
            else (str(end_date) if end_date is not None else None)
        )

        # 兼容 __new__ 创建的裸实例，补齐基础生命周期标记
        if not hasattr(self, "_initialized"):
            self._initialized = False
        if not hasattr(self, "_started"):
            self._started = False

        # 🔍 临时调试日志 - 检查服务状态
        self.logger.info(
            f"🔍 [DEBUG-ANALYZE] analyze_gaps 开始: "
            f"_initialized={self._initialized}, "
            f"_started={self._started}, "
            f"has_meta_factory={hasattr(self, 'meta_factory')}, "
            f"meta_factory_is_None={getattr(self, 'meta_factory', 'ATTR_NOT_EXIST') is None}"
        )

        # ===== 临时调试日志 START =====
        self.logger.info(
            f"🔍 [GAP-ANALYSIS] 开始缺口分析: data_type={data_type.value}, "
            f"symbols_count={len(symbols) if symbols else 'auto'}, "
            f"use_full_market={use_full_market}, force_refresh={force_refresh}",
            extra={"trace_id": trace_id}
        )
        # ===== 临时调试日志 END =====

        try:
            # 缓存检查
            if not force_refresh:
                cached_result = self._get_cached_result(
                    symbols,
                    data_type,
                    use_full_market,
                    start_date_str,
                    end_date_str,
                    trace_id,
                )
                if cached_result:
                    self.logger.info("使用缓存结果", extra={"trace_id": trace_id})
                    cached_result.cache_hit = True
                    return cached_result

            # 解析目标标的
            target_symbols = self._resolve_target_symbols(symbols, data_type, use_full_market, trace_id)
            # 计算日期范围
            date_range = self._calculate_date_range(
                data_type,
                start_date_str,
                end_date_str,
                trace_id,
            )
            # 执行缺口检测
            gaps = self._detect_gaps(target_symbols, data_type, date_range, trace_id)
            # 估算下载时间和数据量
            estimated_time, estimated_volume = self._estimate_download_requirements(gaps, data_type)
            # Gate决策
            gate_decision, gate_message = self._make_gate_decision(gaps, estimated_time, estimated_volume)
            # 生成诊断信息
            diagnosis = self._generate_diagnosis(target_symbols, gaps, data_type, use_full_market)

            # 构建结果
            result = GapAnalysisResult(
                data_type=data_type.value,
                total_symbols=len(target_symbols),
                total_gaps=len(gaps),
                gaps=gaps,
                estimated_time_minutes=estimated_time,
                estimated_volume_mb=estimated_volume,
                gate_decision=gate_decision,
                gate_message=gate_message,
                diagnosis=diagnosis,
                trace_id=trace_id,
                analysis_timestamp=datetime.now().isoformat(),
            )

            # 缓存结果
            self._cache_result(
                result,
                symbols,
                data_type,
                use_full_market,
                start_date_str,
                end_date_str,
                trace_id,
            )

            # ===== 临时调试日志 START =====
            self.logger.info(
                f"✅ [GAP-ANALYSIS] 缺口分析完成: total_symbols={result.total_symbols}, "
                f"total_gaps={result.total_gaps}, gate_decision={result.gate_decision.value}, "
                f"estimated_time={result.estimated_time_minutes:.1f}min, "
                f"estimated_volume={result.estimated_volume_mb}MB",
                extra={"trace_id": trace_id}
            )
            # ===== 临时调试日志 END =====

            return result

        except (
            RuntimeError,
            OSError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
            BusinessLogicError,
            GapAnalysisException,
        ) as e:
            self.logger.error(f"缺口分析失败: {e}", extra={"trace_id": trace_id})
            raise GapAnalysisException(f"缺口分析失败: {e}") from e

    def analyze_gaps_with_sampling(
        self,
        symbols: list[str] | None = None,
        data_type: GapDataType = GapDataType.STOCK,
        sample_size: int = 100,
        use_full_market: bool = True,
        force_refresh: bool = False,
        trace_id: str | None = None,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
    ) -> JsonDict:
        """带抽样的缺口分析（Phase 2.1）

        通过抽样减少分析时间，然后外推全量估算。
        适用于全市场分析，避免一次性分析上万个标的。

        Args:
            symbols: 指定标的代码列表，None时根据use_full_market决定范围
            data_type: 数据类型
            sample_size: 抽样数量，默认100
            use_full_market: 是否使用全市场数据
            force_refresh: 是否强制刷新，忽略缓存
            trace_id: 追踪ID
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            {
                "sample_result": GapAnalysisResult,  # 抽样分析结果
                "projected_result": {  # 外推的全量估算
                    "total_gaps": int,
                    "estimated_time_minutes": float,
                    "estimated_volume_mb": int,
                    "confidence": "low" | "medium" | "high"
                },
                "sampling_info": {
                    "sample_size": int,
                    "total_symbols": int,
                    "sample_ratio": float
                }
            }
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        self.logger.info(
            f"开始抽样缺口分析 data_type={data_type.value}, sample_size={sample_size}",
            extra={"trace_id": trace_id}
        )

        try:
            # 1. 解析全量标的列表
            all_symbols = self._resolve_target_symbols(symbols, data_type, use_full_market, trace_id)

            if not all_symbols:
                raise GapAnalysisException("无法获取标的列表")

            # 2. 抽样
            actual_sample_size = min(sample_size, len(all_symbols))
            # 关键约束：抽样必须确定性（同入参同输出），避免“同输入不同日志/诊断”的不可复现。
            start_key = (
                start_date.strftime("%Y-%m-%d")
                if isinstance(start_date, datetime)
                else (str(start_date) if start_date is not None else "")
            )
            end_key = (
                end_date.strftime("%Y-%m-%d")
                if isinstance(end_date, datetime)
                else (str(end_date) if end_date is not None else "")
            )
            sample_salt = f"{data_type.value}|{start_key}|{end_key}|gap_sample_v1"
            sample_symbols = _deterministic_sample_symbols(
                all_symbols,
                actual_sample_size,
                salt=sample_salt,
            )

            self.logger.info(
                f"从 {len(all_symbols)} 个标的中抽样 {actual_sample_size} 个",
                extra={"trace_id": trace_id}
            )

            # 3. 对抽样进行缺口分析
            sample_result = self.analyze_gaps(
                symbols=sample_symbols,
                data_type=data_type,
                use_full_market=False,  # 已经指定了symbols，不需要use_full_market
                force_refresh=force_refresh,
                trace_id=trace_id,
                start_date=start_date,
                end_date=end_date,
            )

            # 4. 统计抽样结果
            # 过滤掉"元数据未知"的缺口
            confirmed_gaps = [
                gap for gap in sample_result.gaps
                if gap.metadata.get("status") != "metadata_unavailable"
            ]

            if not confirmed_gaps:
                # 所有抽样都是"元数据未知"，无法外推
                return {
                    "sample_result": sample_result,
                    "projected_result": {
                        "total_gaps": 0,
                        "estimated_time_minutes": 0.0,
                        "estimated_volume_mb": 0,
                        "confidence": "none",
                        "reason": "所有抽样标的的元数据均不可用，无法外推"
                    },
                    "sampling_info": {
                        "sample_size": actual_sample_size,
                        "total_symbols": len(all_symbols),
                        "sample_ratio": actual_sample_size / len(all_symbols),
                        "confirmed_gaps_count": 0
                    }
                }

            # 5. 计算平均值
            avg_gaps_per_symbol = len(confirmed_gaps) / actual_sample_size
            avg_days_per_gap = sum(gap.gap_days for gap in confirmed_gaps) / len(confirmed_gaps)

            # 6. 外推全量估算
            projected_total_gaps = int(avg_gaps_per_symbol * len(all_symbols))

            # 重新估算时间和数据量（基于外推的缺口数）
            data_category = self._get_data_category(data_type)
            params = self.estimation_params.get(data_category, self.estimation_params["stock"])

            projected_total_days = int(projected_total_gaps * avg_days_per_gap)
            projected_time_minutes = (projected_total_days * params["seconds_per_trading_day"]) / 60.0
            projected_volume_mb = int((projected_total_days * params["kb_per_trading_day"]) / 1024)

            # 7. 计算置信度
            sample_ratio = actual_sample_size / len(all_symbols)
            if sample_ratio >= 0.1:  # 抽样率>=10%
                confidence = "high"
            elif sample_ratio >= 0.05:  # 抽样率>=5%
                confidence = "medium"
            else:
                confidence = "low"

            self.logger.info(
                f"抽样分析完成: 抽样{actual_sample_size}个, 发现{len(confirmed_gaps)}个缺口, "
                f"外推全量约{projected_total_gaps}个缺口, 置信度={confidence}",
                extra={"trace_id": trace_id}
            )

            return {
                "sample_result": sample_result,
                "projected_result": {
                    "total_gaps": projected_total_gaps,
                    "estimated_time_minutes": projected_time_minutes,
                    "estimated_volume_mb": projected_volume_mb,
                    "confidence": confidence,
                    "avg_gaps_per_symbol": round(avg_gaps_per_symbol, 2),
                    "avg_days_per_gap": round(avg_days_per_gap, 2),
                },
                "sampling_info": {
                    "sample_size": actual_sample_size,
                    "total_symbols": len(all_symbols),
                    "sample_ratio": round(sample_ratio, 4),
                    "confirmed_gaps_count": len(confirmed_gaps),
                }
            }

        except (
            RuntimeError,
            OSError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
            BusinessLogicError,
            GapAnalysisException,
        ) as e:
            self.logger.error(f"抽样缺口分析失败: {e}", extra={"trace_id": trace_id})
            raise GapAnalysisException(f"抽样缺口分析失败: {e}") from e

    def _analyze_gaps_for_symbols(
        self,
        symbols: list[str],
        data_type: GapDataType,
        trace_id: str | None = None,
        use_full_market: bool = False,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[GapInfo]:
        """针对指定标的的缺口分析（无降级版）。

        - 基线计算失败直接抛 BusinessLogicError，禁止降级/默认回退。
        - 返回缺口列表（GapInfo），供上层包装或测试直接断言。
        """
        trace_id = trace_id or generate_trace_id()

        baseline_service = getattr(self, "data_baseline_service", None)
        if baseline_service is None or not hasattr(baseline_service, "calculate_baseline"):
            raise BusinessLogicError("Baseline data calculation failed: service unavailable")

        try:
            baseline_type = self._map_gap_to_baseline_type(data_type)
            baseline_start, baseline_end = (
                (start_date, end_date)
                if start_date and end_date
                else self._calculate_date_range(data_type, start_date, end_date, trace_id)
            )
            baseline_service.calculate_baseline(
                data_type=baseline_type,
                start_date=baseline_start,
                end_date=baseline_end,
                trace_id=trace_id,
            )
        except (
            RuntimeError,
            OSError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
            BusinessLogicError,
            GapAnalysisException,
        ) as exc:
            self.logger.error(
                f"Baseline data calculation failed: {exc}",
                extra={"trace_id": trace_id},
            )
            raise BusinessLogicError("Baseline data calculation failed") from exc

        return self._detect_gaps(
            symbols=symbols,
            data_type=data_type,
            date_range=(baseline_start, baseline_end),
            trace_id=trace_id,
        )
