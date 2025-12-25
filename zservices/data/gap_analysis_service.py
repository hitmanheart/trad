#!/usr/bin/env python3
"""
GapAnalysisService - 数据缺口分析服务
主要功能:
1. 数据缺口检测与DataGapPlanner、UnifiedDataStatusService、UnifiedDataDownloader协作)
2. 元数据管理通过MetaManagerFactory实现)
3. 数据基线服务: 依赖DataBaselineService
4. 缺口优先级评估根据缺口大小、业务影响评估优先级)
5. 下载门控: Gate策略
6. 缓存优化 (避免重复计算)
依赖组件:
- DataBaselineService: 提供数据基线需求范围
- MetaManager: 元数据管理
- CatalogService: 数据目录服务
- UnifiedDataStatusService: 统一数据状态服务
- Gate: 下载门控
- CacheManager: 缓存管理
"""
import logging
import functools
import hashlib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

# 导入统一的标的解析器
from ..trading.universe_resolver import AssetType, UniverseResolver
from ..trading.calendar_service import CalendarSource, get_calendar_service

from share.types import DataType as GapDataType
from trad_data.metadata.manager_factory import MetaManagerFactory
from share.exceptions import (
    GapAnalysisException,
    ValidationError as KernelValidationError,  # noqa: F401
)
from zinfra.exceptions import BusinessLogicError
from zinfra.base.audit import generate_trace_id
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.persistence.data_consistency_manager import get_data_consistency_manager
from zinfra.persistence.cache_strategy_manager import get_cache_strategy_manager
from .data_baseline_service import (
    DataBaseline,
    DataType as BaselineDataType,
    get_data_baseline_service,
)

_module_logger = logging.getLogger(__name__)


class _AuditLogger:
    """最小审计日志器（测试可 monkeypatch audit_logger.log）。"""

    def log(self, *args, **kwargs) -> None:  # noqa: ANN001
        _module_logger.info("audit_log", extra={"args": args, "kwargs": kwargs})


audit_logger = _AuditLogger()


DEFAULT_GATE_THRESHOLDS: dict[str, int] = {
    # ✅ Phase 2.3: 调整为更合理的阈值，避免夸张的预估被Pass
    "max_gaps_warn": 500,      # 降低：500个缺口就应该警告
    "max_gaps_block": 2000,    # 降低：2000个缺口阻塞（原5000太高）
    "max_time_warn_minutes": 30,   # 降低：30分钟警告（原60）
    "max_time_block_minutes": 120,  # 降低：2小时阻塞（原3小时）
    "max_volume_warn_mb": 512,      # 降低：512MB警告（原1GB）
    "max_volume_block_mb": 2048,    # 降低：2GB阻塞（原5GB）
    "max_symbol_gap_days_warn": 180,   # 降低：半年警告（原1年）
    "max_symbol_gap_days_block": 730,  # 降低：2年阻塞（原3年）
}

DEFAULT_ESTIMATION_PARAMS: dict[str, dict[str, int]] = {
    # ✅ Phase 3.1: 差异化估算参数（基于10种数据类型的实际特征）
    "stock": {
        "kb_per_trading_day": 50,    # 股票日线：OHLCV + 基础字段
        "seconds_per_trading_day": 2,
    },
    "fund_data": {
        "kb_per_trading_day": 30,    # 基金数据：字段较少
        "seconds_per_trading_day": 1,
    },
    "index": {
        "kb_per_trading_day": 20,    # 指数：数量少，字段简单
        "seconds_per_trading_day": 1,
    },
    # ✅ 新增：技术指标类（数据量大）
    "stock_technical": {
        "kb_per_trading_day": 100,   # 技术指标：多列指标数据
        "seconds_per_trading_day": 3,
    },
    # ✅ 新增：资金流类（中等）
    "money_flow": {
        "kb_per_trading_day": 40,    # 龙虎榜/资金流：中等大小
        "seconds_per_trading_day": 2,
    },
    # ✅ 新增：基本面类（变化慢，按季度/年度更新）
    "fundamental": {
        "kb_per_trading_day": 15,    # 基本面：变化慢，数据量小
        "seconds_per_trading_day": 1,
        "update_frequency": "quarterly",  # 季度更新
    },
    # ✅ 新增：基本信息类（几乎不变）
    "basic_info": {
        "kb_per_trading_day": 5,     # 股票基本信息：几乎不变
        "seconds_per_trading_day": 0.5,
        "update_frequency": "rare",   # 很少更新
    },
}


def _clone_default_gate_thresholds() -> dict[str, int]:
    """Return a shallow copy of the default gate thresholds."""
    return DEFAULT_GATE_THRESHOLDS.copy()


def _clone_default_estimation_params() -> dict[str, dict[str, int]]:
    """Return a copy of the default estimation parameters."""
    return {category: params.copy() for category, params in DEFAULT_ESTIMATION_PARAMS.items()}


def calculate_date_range(
    data_type: GapDataType,
    start_date: str | None = None,
    end_date: str | None = None,
    trace_id: str | None = None,
    service: Any | None = None,
) -> tuple[str, str]:
    """Legacy shim：委托到实例方法，供旧入口/测试 monkeypatch 使用。"""
    if service and hasattr(service, "_calculate_date_range"):
        return service._calculate_date_range(data_type, start_date, end_date, trace_id or generate_trace_id())
    raise BusinessLogicError("calculate_date_range requires service instance")


class GateDecision(Enum):
    """门控决策"""
    PASS = "pass"  # 通过，可以继续下载
    WARN = "warn"  # 警告，降级处理
    BLOCK = "block"  # 阻塞，禁止下载
@dataclass
class GapInfo:
    """缺口信息"""
    symbol: str
    data_type: str
    start_date: str  # YYYY-MM-DD
    end_date: str  # YYYY-MM-DD
    gap_days: int  # 缺口天数
    priority: str = "normal"  # normal, high, critical
    metadata: dict[str, Any] = field(default_factory=dict)  # 元数据
@dataclass
class GapAnalysisResult:
    """缺口分析结果"""
    data_type: str
    total_symbols: int
    total_gaps: int
    gaps: list[GapInfo]
    estimated_time_minutes: float
    estimated_volume_mb: int
    gate_decision: GateDecision
    gate_message: str
    diagnosis: dict[str, Any]
    trace_id: str
    analysis_timestamp: str
    cache_hit: bool = False

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        result = asdict(self)
        # gaps格式转换
        result["gaps"] = [
            {
                "symbol": gap.symbol,
                "date_range": {"start": gap.start_date, "end": gap.end_date},
                "gap_days": gap.gap_days,
                "priority": gap.priority,
                "metadata": gap.metadata,
            }
            for gap in self.gaps
        ]
        result["gate_decision"] = self.gate_decision.value
        return result

class GapAnalysisService(UnifiedBaseManager):
    """数据缺口分析服务

    与以下组件协作：
    1. DataGapPlanner: 缺口规划器
    2. UnifiedDataStatusService / UnifiedDataDownloader: 统一数据状态服务和下载器
    3. DataBaselineService: 数据基线服务
    4. Gate: 下载门控
    """

    def __init__(self, name: str = "GapAnalysisService", config: dict[str, Any] | None = None, **kwargs):
        """初始化缺口分析服务"""
        super().__init__(name=name, config=config)

        # 设置缺口门控与资源评估的基础默认值, 防止未初始化时调用
        self.gate_thresholds = _clone_default_gate_thresholds()
        self.estimation_params = _clone_default_estimation_params()

        # ✅ 延迟初始化 - 在start()时自动初始化
        # self.initialize() 不在这里调用，避免config_manager等未就绪

    @property
    def logger(self):
        """兼容测试：允许替换 logger（BaseManager.logger 默认只读）。"""
        return self._logger

    @logger.setter
    def logger(self, value) -> None:
        self._logger = value

    def _initialize_impl(self, **kwargs) -> None:
        """初始化GapAnalysisService"""
        try:
            # 导入PathManager路径管理器
            from config.path_manager import get_path_manager

            # PathManager路径管理器初始化
            try:
                path_manager = get_path_manager()
                self.data_root = path_manager.get_data_dir("raw")
                self.logger.info(f"✅ PathManager初始化成功: {self.data_root}")
            except Exception as e:
                self.data_root = Path(self.get_config_value("data_directory", "/app/trad_data/unified/raw"))
                self.logger.warning(f"PathManager初始化失败，使用默认路径: {self.data_root}, 错误: {e}")

            # 元数据管理器
            self.meta_factory = MetaManagerFactory()
            self.logger.info("✅ MetaManagerFactory初始化成功")

            # StockPoolManager, DataBaselineService初始化
            try:
                self.universe_resolver = UniverseResolver(self.config_manager)
                self.logger.info("✅ UniverseResolver初始化成功")
            except Exception as e:
                self.logger.warning(f"UniverseResolver初始化失败: {e}，将使用降级方案")
                self.universe_resolver = None

            # 数据基线服务
            try:
                self.data_baseline_service = get_data_baseline_service()
                self.logger.info("✅ DataBaselineService初始化成功")
            except Exception as e:
                self.logger.warning(f"DataBaselineService初始化失败: {e}")
                self.data_baseline_service = None

            # 数据一致性管理器
            try:
                self.data_consistency_manager = get_data_consistency_manager()
                self.logger.info("✅ DataConsistencyManager初始化成功")
            except Exception as e:
                self.logger.warning(f"DataConsistencyManager初始化失败: {e}")
                self.data_consistency_manager = None

            # 缓存管理器
            try:
                cache_strategy_manager = get_cache_strategy_manager()
                self.cache_manager = cache_strategy_manager.get_cache_manager("data")
                self.logger.info("✅ CacheManager初始化成功")
            except Exception as e:
                self.logger.warning(f"CacheManager初始化失败: {e}，缓存功能将不可用")
                self.cache_manager = None

            # 标准化合约加载
            self._load_standardized_contract()
            # Gate配置
            self._load_gate_config()
            # 估算参数
            self._load_estimation_params()

            # ✅ Phase 1.1: 元数据预热（确保缺口分析的准确性）
            # 暂时禁用预热，避免启动时间过长
            # if self.get_config_value("preload_metadata", True):
            #     self._preload_metadata()

            self.logger.info("✅ GapAnalysisService初始化完成")

        except Exception as e:
            self.logger.error(f"❌ GapAnalysisService初始化失败: {e}")
            import traceback
            self.logger.error(f"初始化异常堆栈:\n{traceback.format_exc()}")
            raise

    def _load_standardized_contract(self) -> None:
        """加载标准化合约配置"""
        try:
            # 从配置中加载标准化合约
            contract_config = self.get_config_value("standardized_contract", {})
            self.standardized_contract = contract_config
        except Exception as e:
            self.logger.warning(f"Failed to load standardized contract: {e}")
            self.standardized_contract = {}

    def _load_gate_config(self) -> None:
        """加载Gate配置"""
        gate_config = self.get_config_value("gate_thresholds", {})
        base_thresholds = _clone_default_gate_thresholds()
        base_thresholds.update(gate_config)
        self.gate_thresholds = base_thresholds

    def _load_estimation_params(self) -> None:
        """加载估算参数"""
        estimation_config = self.get_config_value("estimation_params", {})
        base_params = _clone_default_estimation_params()
        for category, overrides in estimation_config.items():
            if isinstance(overrides, dict):
                merged = {**base_params.get(category, {}), **overrides}
                base_params[category] = merged
            else:
                base_params[category] = overrides
        self.estimation_params = base_params

    def _ensure_dependency_health(self, trace_id: str, force_refresh: bool = False) -> None:
        """依赖健康检查（fail-fast）。

        - 依赖不可用时抛出 BusinessLogicError，避免缺口分析静默降级；
        - 失败时写入审计日志（测试会 monkeypatch audit_logger.log）。
        """
        now = datetime.now()
        last_check = getattr(self, "_last_dependency_health_check", None)
        interval = getattr(self, "_dependency_health_interval", timedelta(minutes=5))

        if not force_refresh and last_check and (now - last_check) < interval:
            return

        try:
            baseline = getattr(self, "data_baseline_service", None)
            if baseline is None or not hasattr(baseline, "check_health"):
                raise RuntimeError("DataBaselineService not available")
            baseline.check_health()

            calendar_service = get_calendar_service()
            if hasattr(calendar_service, "check_health"):
                calendar_service.check_health()

            self._last_dependency_health_check = now
        except Exception as e:
            audit_logger.log(
                "dependency_health_check_failed",
                trace_id=trace_id,
                error=str(e),
            )
            raise BusinessLogicError(f"dependency health check failed: {e}") from e

    def _get_trading_days(self, start_date: str, end_date: str):  # noqa: ANN001
        """获取交易日并检测降级来源。

        若检测到 WORKDAY_FALLBACK，直接抛出 BusinessLogicError（缺口分析需要精确日历）。
        """
        calendar_service = get_calendar_service()
        if hasattr(calendar_service, "get_trading_days"):
            result = calendar_service.get_trading_days(
                start_date=start_date,
                end_date=end_date,
            )
            if getattr(result, "source", None) == CalendarSource.WORKDAY_FALLBACK:
                audit_logger.log(
                    "calendar_fallback_detected",
                    start_date=start_date,
                    end_date=end_date,
                    source=str(getattr(result, "source", None)),
                )
                raise BusinessLogicError("calendar fallback detected: workday_fallback")
            return result

        trading_dates = calendar_service.get_trading_dates(
            start_date=start_date,
            end_date=end_date,
            source=CalendarSource.TUSHARE,
        )
        return {
            "trading_days": trading_dates,
            "source": CalendarSource.TUSHARE,
            "cache_hit": False,
            "error_message": None,
        }

    def _preload_metadata(self) -> None:
        """预加载常用数据类型的元数据

        在初始化时强制刷新元数据，确保：
        1. symbol_index 已构建完成
        2. date_range 统计可用
        3. 避免缺口分析时出现"元数据未知"的虚假缺口
        """
        # 需要预加载的核心数据类型（按使用频率排序）
        preload_types = [
            GapDataType.STOCK,              # 股票日线（最常用）
            GapDataType.INDEX_DAILY,        # 指数日线
            GapDataType.FUND_DATA,          # 基金数据
            GapDataType.STOCK_TECHNICAL,    # 技术指标
            GapDataType.DRAGON_TIGER_LIST,  # 龙虎榜
            GapDataType.INSTITUTIONAL_FLOW, # 机构资金流
        ]

        self.logger.info("开始预加载元数据...")
        success_count = 0
        failed_types = []

        for data_type in preload_types:
            try:
                meta_manager = self.meta_factory.get_meta_manager(data_type.value)
                if meta_manager:
                    # 强制刷新元数据，确保 symbol_index 已构建
                    metadata = meta_manager.get_metadata(force_refresh=True)

                    if metadata:
                        symbol_count = len(metadata.get("symbol_index", {}))
                        file_count = len(metadata.get("files", []))
                        self.logger.info(
                            f"✅ 预加载 {data_type.value} 元数据成功: "
                            f"{symbol_count} 个标的, {file_count} 个文件"
                        )
                        success_count += 1
                    else:
                        self.logger.warning(f"⚠️ {data_type.value} 元数据为空")
                        failed_types.append(data_type.value)
                else:
                    self.logger.warning(f"⚠️ 未找到 {data_type.value} 的 MetaManager")
                    failed_types.append(data_type.value)

            except Exception as e:
                self.logger.warning(f"⚠️ 预加载 {data_type.value} 元数据失败: {e}")
                failed_types.append(data_type.value)

        self.logger.info(
            f"元数据预加载完成: 成功 {success_count}/{len(preload_types)} 个类型"
        )

        if failed_types:
            self.logger.warning(
                f"以下数据类型的元数据预加载失败: {', '.join(failed_types)}"
            )

    def _convert_accurate_coverage_to_legacy_format(self, accurate_coverage: Any) -> dict[str, Any]:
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

        covered_ranges: list[dict[str, Any]] = []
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
        coverage_result: dict[str, Any],
        baseline_active_days: list[str],
    ) -> set[str]:
        """从覆盖结果中解析“实际覆盖到的交易日集合”（YYYY-MM-DD 字符串）

        规则：
        - 仅在 baseline_active_days（交易日基线）集合内取交集；
        - covered_ranges 使用合约字段名 `start`/`end`（兼容旧 start_date/end_date 输入）。
        """
        ranges = coverage_result.get("covered_ranges") or coverage_result.get("coverage_ranges") or []
        baseline_set = set(baseline_active_days)
        covered: set[str] = set()

        for r in ranges:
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
        start_date: str | None = None,
        end_date: str | None = None,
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

        # 兼容 __new__ 创建的裸实例，补齐基础生命周期标记
        if not hasattr(self, "_initialized"):
            self._initialized = False
        if not hasattr(self, "_started"):
            self._started = False

        # 🔍 临时调试日志 - 检查服务状态
        self.logger.info(
            f"🔍 [DEBUG-ANALYZE] analyze_gaps 开始: "
            f"is_initialized={self.is_initialized}, "
            f"is_started={self.is_started}, "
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
                    symbols, data_type, use_full_market, start_date, end_date, trace_id
                )
                if cached_result:
                    self.logger.info("使用缓存结果", extra={"trace_id": trace_id})
                    cached_result.cache_hit = True
                    return cached_result

            # 解析目标标的
            target_symbols = self._resolve_target_symbols(symbols, data_type, use_full_market, trace_id)
            # 计算日期范围
            date_range = self._calculate_date_range(data_type, start_date, end_date, trace_id)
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
            self._cache_result(result, symbols, data_type, use_full_market, start_date, end_date, trace_id)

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

        except Exception as e:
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
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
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

        import random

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
            sample_symbols = random.sample(all_symbols, actual_sample_size)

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

        except Exception as e:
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
        except Exception as exc:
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

    def _get_cached_result(
        self,
        symbols: list[str] | None,
        data_type: GapDataType,
        use_full_market: bool,
        start_date: str | None,
        end_date: str | None,
        trace_id: str,
    ) -> GapAnalysisResult | None:
        """获取缓存结果"""
        try:
            cache_key = self._generate_cache_key(symbols, data_type, use_full_market, start_date, end_date)
            cached_data = self.cache_manager.get(cache_key)
            if cached_data:
                # 重建GapAnalysisResult对象
                gaps = [GapInfo(**gap_data) for gap_data in cached_data["gaps"]]
                cached_data["gaps"] = gaps
                cached_data["gate_decision"] = GateDecision(cached_data["gate_decision"])
                return GapAnalysisResult(**cached_data)
        except Exception as e:
            self.logger.warning(f"缓存读取失败: {e}", extra={"trace_id": trace_id})
        return None

    def _cache_result(
        self,
        result: GapAnalysisResult,
        symbols: list[str] | None,
        data_type: GapDataType,
        use_full_market: bool,
        start_date: str | None,
        end_date: str | None,
        trace_id: str,
    ) -> None:
        """缓存结果"""
        try:
            cache_key = self._generate_cache_key(symbols, data_type, use_full_market, start_date, end_date)
            # 序列化结果
            cache_data = result.to_dict()
            # 缓存1小时
            self.cache_manager.set(cache_key, cache_data, ttl=3600)
        except Exception as e:
            self.logger.warning(f"缓存写入失败: {e}", extra={"trace_id": trace_id})

    def _generate_metadata_integrity_cache_key(
        self,
        symbols: list[str],
        data_type: GapDataType,
    ) -> str:
        symbols_hash = hashlib.md5("|".join(sorted(symbols)).encode()).hexdigest()[:10]
        return f"gap_analysis:metadata_integrity:data_type:{data_type.value}|symbols_hash:{symbols_hash}"

    def _check_metadata_integrity(
        self,
        symbols: list[str],
        data_type: GapDataType,
        trace_id: str | None = None,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """检查元数据是否可用/可覆盖，并对结果做缓存。

        说明：
        - 本方法是给缺口分析前的“快速健康度检查”使用，避免因为元数据不可用导致误报缺口。
        - 缓存键不包含 trace_id/force_refresh，确保“先刷新、后命中缓存”的语义成立。
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        if not symbols:
            return {"status": "unknown", "cache_used": False, "reason": "empty_symbols"}

        cache_key = self._generate_metadata_integrity_cache_key(symbols, data_type)

        if not force_refresh and getattr(self, "cache_manager", None) is not None:
            try:
                cached = self.cache_manager.get(cache_key)
                if isinstance(cached, dict):
                    cached = {**cached, "cache_used": True}
                    return cached
            except Exception as e:
                self.logger.warning(f"元数据完整性缓存读取失败: {e}", extra={"trace_id": trace_id})

        # 计算/刷新元数据
        try:
            meta_manager = self.meta_factory.get_manager(data_type.value)
            if not meta_manager:
                result = {
                    "status": "unknown",
                    "cache_used": False,
                    "reason": f"meta_manager_not_found:{data_type.value}",
                }
            else:
                metadata = meta_manager.get_metadata(force_refresh=force_refresh)
                symbol_index = (metadata or {}).get("symbol_index", {}) or {}
                missing_symbols = [s for s in symbols if s not in symbol_index]

                if not metadata or (metadata.get("file_count", 0) == 0 and not symbol_index):
                    status = "unknown"
                elif missing_symbols:
                    status = "warning"
                else:
                    status = "healthy"

                result = {
                    "status": status,
                    "cache_used": False,
                    "data_type": data_type.value,
                    "file_count": int((metadata or {}).get("file_count", 0) or 0),
                    "missing_symbols": missing_symbols,
                    "missing_symbols_count": len(missing_symbols),
                }
        except Exception as e:
            self.logger.warning(f"元数据完整性检查失败: {e}", extra={"trace_id": trace_id})
            result = {"status": "unknown", "cache_used": False, "reason": "exception"}

        if getattr(self, "cache_manager", None) is not None:
            try:
                # 允许短 TTL，避免长期绑定过时元数据状态
                self.cache_manager.set(cache_key, result, ttl=600)
            except Exception as e:
                self.logger.warning(f"元数据完整性缓存写入失败: {e}", extra={"trace_id": trace_id})

        return result

    def _generate_cache_key(
        self,
        symbols: list[str] | None,
        data_type: GapDataType,
        use_full_market: bool,
        start_date: str | None,
        end_date: str | None,
    ) -> str:
        """生成缓存键"""
        key_parts = [
            f"data_type:{data_type.value}",
            f"use_full_market:{use_full_market}",
            f"start_date:{start_date or 'auto'}",
            f"end_date:{end_date or 'auto'}",
        ]
        if symbols:
            symbols_hash = hashlib.md5("|".join(sorted(symbols)).encode()).hexdigest()[:8]
            key_parts.append(f"symbols_hash:{symbols_hash}")
        else:
            key_parts.append("symbols:auto")
        return "gap_analysis:" + "|".join(key_parts)

    def _resolve_target_symbols(
        self,
        symbols: list[str] | None,
        data_type: GapDataType,
        use_full_market: bool,
        trace_id: str | None = None,
    ) -> list[str]:
        """解析目标标的"""
        trace_id = trace_id or generate_trace_id()

        if symbols:
            return symbols

        if use_full_market:
            try:
                # 根据数据类型获取对应的资产类型
                asset_type = self._map_data_type_to_asset_type(data_type)
                resolver = self.universe_resolver

                if resolver is None:
                    raise BusinessLogicError("Target symbol resolution error: resolver unavailable")

                if hasattr(resolver, "get_symbols_by_type"):
                    return resolver.get_symbols_by_type(asset_type)
                return resolver.get_universe(asset_type)
            except Exception as e:
                self.logger.error(
                    f"获取全市场标的失败: {e}",
                    extra={"trace_id": trace_id},
                )
                raise BusinessLogicError("Target symbol resolution error") from e

        return []

    def _map_data_type_to_asset_type(self, data_type: GapDataType) -> AssetType:
        """映射数据类型到资产类型"""
        mapping = {
            GapDataType.STOCK: AssetType.STOCK,
            GapDataType.INDEX_DAILY: AssetType.INDEX,
            GapDataType.FUND_DATA: AssetType.FUND,
            # 新增资金数据类型映射
            GapDataType.DRAGON_TIGER_LIST: AssetType.STOCK,
            GapDataType.INSTITUTIONAL_FLOW: AssetType.STOCK,
        }
        return mapping.get(data_type, AssetType.STOCK)

    def _calculate_date_range(
        self,
        data_type: GapDataType,
        start_date: str | None,
        end_date: str | None,
        trace_id: str,
    ) -> tuple[str, str]:
        """计算日期范围"""
        if start_date and end_date:
            return start_date, end_date
        try:
            # 使用数据基线服务获取默认范围
            baseline = self._get_data_baseline(data_type)
            if baseline:
                return baseline.start_date, baseline.end_date
        except Exception as e:
            self.logger.warning(f"获取数据基线失败: {e}", extra={"trace_id": trace_id})
        # 默认范围:过去一年到今天
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y-%m-%d")
        end_date = datetime.now().strftime("%Y-%m-%d")
        return start_date, end_date

    def _get_data_baseline(self, data_type: GapDataType) -> DataBaseline | None:
        """获取数据基线"""
        try:
            baseline_type = self._map_gap_to_baseline_type(data_type)
            return self.data_baseline_service.get_baseline(baseline_type)
        except Exception:
            return None

    def _map_gap_to_baseline_type(self, data_type: GapDataType) -> BaselineDataType:
        """映射缺口数据类型到基线数据类型"""
        mapping = {
            GapDataType.STOCK: BaselineDataType.STOCK,
            GapDataType.INDEX_DAILY: BaselineDataType.INDEX_DAILY,
            GapDataType.FUND_DATA: BaselineDataType.FUND_DATA,
            # 新增资金数据类型映射到基线类型
            GapDataType.DRAGON_TIGER_LIST: BaselineDataType.STOCK,
            GapDataType.INSTITUTIONAL_FLOW: BaselineDataType.STOCK,
        }
        return mapping.get(data_type, BaselineDataType.STOCK)

    def _detect_gaps(
        self,
        symbols: list[str],
        data_type: GapDataType,
        date_range: tuple[str, str],
        trace_id: str,
    ) -> list[GapInfo]:
        """检测数据缺口"""
        # ===== 临时调试日志 START =====
        self.logger.debug(
            f"🔍 [GAP-DETECT] 开始检测缺口: {len(symbols)} symbols, "
            f"date_range={date_range[0]}~{date_range[1]}",
            extra={"trace_id": trace_id}
        )
        # ===== 临时调试日志 END =====

        gaps = []
        start_date, end_date = date_range
        for symbol in symbols:
            try:
                symbol_gaps = self._detect_symbol_gaps(symbol, data_type, start_date, end_date, trace_id)
                gaps.extend(symbol_gaps)
            except Exception as e:
                self.logger.warning(f"检测标的{symbol}缺口失败: {e}", extra={"trace_id": trace_id})

        # ===== 临时调试日志 START =====
        self.logger.debug(
            f"✅ [GAP-DETECT] 检测完成: 发现 {len(gaps)} 个缺口",
            extra={"trace_id": trace_id}
        )
        # ===== 临时调试日志 END =====

        return gaps

    def _detect_symbol_gaps(
        self,
        symbol: str,
        data_type: GapDataType,
        start_date: str,
        end_date: str,
        trace_id: str,
    ) -> list[GapInfo]:
        """检测单个标的的数据缺口

        ✅ Phase 1.2: 区分"真实缺口"和"元数据未知"状态
        """
        gaps = []
        try:
            # 获取已有数据的日期列表（可能返回 None 表示元数据不可用）
            existing_dates = self._get_existing_dates(symbol, data_type, start_date, end_date)

            # ✅ 元数据不可用时，跳过缺口检测，避免虚假缺口
            if existing_dates is None:
                self.logger.debug(
                    f"[{symbol}] 元数据不可用，跳过缺口检测",
                    extra={"trace_id": trace_id}
                )
                # 返回一个特殊的 GapInfo，标记为"元数据未知"
                gaps.append(GapInfo(
                    symbol=symbol,
                    data_type=data_type.value,
                    start_date=start_date,
                    end_date=end_date,
                    gap_days=0,  # 不计入缺口天数
                    priority="unknown",
                    metadata={
                        "status": "metadata_unavailable",
                        "detection_method": "skipped",
                        "reason": "元数据不可用，无法判断数据缺口"
                    }
                ))
                return gaps

            # 获取应有的交易日列表
            expected_dates = self._get_expected_dates(data_type, start_date, end_date)

            # 找出缺失的日期
            missing_dates = set(expected_dates) - set(existing_dates)
            if missing_dates:
                # 将连续的缺失日期合并为缺口
                gap_ranges = self._merge_consecutive_dates(sorted(missing_dates))
                for gap_start, gap_end in gap_ranges:
                    gap_days = (datetime.strptime(gap_end, "%Y-%m-%d") - datetime.strptime(gap_start, "%Y-%m-%d")).days + 1
                    priority = self._calculate_gap_priority(gap_days, symbol, data_type)
                    gaps.append(GapInfo(
                        symbol=symbol,
                        data_type=data_type.value,
                        start_date=gap_start,
                        end_date=gap_end,
                        gap_days=gap_days,
                        priority=priority,
                        metadata={
                            "status": "confirmed_gap",
                            "detection_method": "file_based"
                        }
                    ))
        except Exception as e:
            self.logger.warning(f"检测标的{symbol}缺口时出错: {e}", extra={"trace_id": trace_id})
        return gaps

    def _get_existing_dates(self, symbol: str, data_type: GapDataType, start_date: str, end_date: str) -> list[str] | None:
        """获取已有数据的日期列表 (优化版 - 使用symbol索引)

        通过MetaManager获取元数据,优先使用symbol_index进行O(1)查询。
        如果索引不可用,则回退到遍历所有文件的传统方法。

        ✅ Phase 1.2: 元数据不可用时返回 None，而非空列表

        Args:
            symbol: 标的代码
            data_type: 数据类型
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)

        Returns:
            已有数据的日期列表 (YYYY-MM-DD格式)，或 None（元数据不可用时）
        """
        try:
            # ✅ 确保服务已初始化
            if not hasattr(self, 'meta_factory') or self.meta_factory is None:
                self.logger.warning(f"🔍 [DEBUG-EXISTING] [{symbol}] meta_factory 未初始化")
                return None

            # 🔍 临时调试日志
            self.logger.debug(f"🔍 [DEBUG-EXISTING] [{symbol}] 开始获取已有日期，meta_factory={type(self.meta_factory).__name__}")

            # 1. 获取对应数据类型的MetaManager
            meta_manager = self.meta_factory.get_manager(data_type.value)
            if not meta_manager:
                self.logger.warning(f"未找到 {data_type.value} 的MetaManager")
                return None  # ✅ 返回 None 表示元数据管理器不可用

            # 2. 获取元数据(使用缓存)
            metadata = meta_manager.get_metadata(force_refresh=False)
            if not metadata:
                self.logger.debug(f"[{symbol}] 未获取到 {data_type.value} 的元数据")
                return None  # ✅ 返回 None 表示元数据未初始化

            # 3. ✅ 优化：优先使用symbol_index进行O(1)查询
            symbol_index = metadata.get("symbol_index", {})
            if symbol_index and symbol in symbol_index:
                # 使用symbol索引，直接获取该标的的所有文件
                symbol_data = symbol_index[symbol]

                # ✅ 修复：支持两种元数据格式
                # 格式1：symbol_index[symbol] = {file_info}  (单文件字典)
                # 格式2：symbol_index[symbol] = [file_info1, file_info2, ...]  (文件列表)
                if isinstance(symbol_data, dict):
                    # 格式1：直接是字典，包装成列表
                    symbol_files = [symbol_data]
                elif isinstance(symbol_data, list):
                    # 格式2：已经是列表
                    symbol_files = symbol_data
                else:
                    self.logger.warning(
                        f"[{symbol}] symbol_index 数据格式异常: {type(symbol_data).__name__}"
                    )
                    symbol_files = []

                self.logger.debug(
                    f"[{symbol}] 使用symbol索引查询，找到 {len(symbol_files)} 个文件"
                )
            else:
                # 降级：symbol_index不可用或该标的不在索引中，使用传统遍历方法
                self.logger.debug(
                    f"[{symbol}] symbol索引不可用，使用传统遍历方法"
                )
                symbol_files = self._get_symbol_files_legacy(metadata, symbol, data_type)

            # 4. 从文件信息中提取日期范围
            existing_dates = []
            for file_info in symbol_files:
                # ✅ 修复：支持两种日期字段格式
                # 格式1：直接的 start_date/end_date 字段 (YYYYMMDD格式)
                # 格式2：嵌套的 date_range.start/date_range.end (ISO格式)
                start_str = None
                end_str = None

                # 尝试格式1：直接字段
                if "start_date" in file_info and "end_date" in file_info:
                    start_str = file_info["start_date"]
                    end_str = file_info["end_date"]

                    # 转换 YYYYMMDD 为 YYYY-MM-DD
                    if start_str and len(start_str) == 8 and start_str.isdigit():
                        start_str = f"{start_str[:4]}-{start_str[4:6]}-{start_str[6:8]}"
                    if end_str and len(end_str) == 8 and end_str.isdigit():
                        end_str = f"{end_str[:4]}-{end_str[4:6]}-{end_str[6:8]}"

                # 尝试格式2：嵌套字段
                if not start_str or not end_str:
                    date_range = file_info.get("date_range", {})
                    start_str = date_range.get("start")
                    end_str = date_range.get("end")

                if start_str and end_str:
                    # 将日期范围扩展为日期列表
                    dates = self._expand_date_range(start_str, end_str)
                    existing_dates.extend(dates)

            # 5. 过滤到指定日期范围内的日期
            start_dt = datetime.strptime(start_date, "%Y-%m-%d")
            end_dt = datetime.strptime(end_date, "%Y-%m-%d")

            filtered_dates = []
            for date_str in existing_dates:
                date_dt = datetime.strptime(date_str, "%Y-%m-%d")
                if start_dt <= date_dt <= end_dt:
                    filtered_dates.append(date_str)

            # 6. 去重并排序
            unique_dates = sorted(list(set(filtered_dates)))

            self.logger.debug(
                f"[{symbol}] {data_type.value} 在 {start_date}~{end_date} 范围内找到 {len(unique_dates)} 个已有日期"
            )

            return unique_dates  # ✅ 返回实际日期列表（可能为空列表，表示确实没有数据）

        except Exception as e:
            self.logger.warning(f"获取 {symbol} 的已有日期失败: {e}")
            # ✅ 失败时返回 None，表示无法确定元数据状态
            return None

    def _get_symbol_files_legacy(
        self,
        metadata: dict[str, Any],
        symbol: str,
        data_type: GapDataType
    ) -> list[dict[str, Any]]:
        """传统方法：遍历所有文件查找指定标的的文件（降级方法）

        当symbol_index不可用时使用此方法。

        Args:
            metadata: 元数据字典
            symbol: 标的代码
            data_type: 数据类型

        Returns:
            该标的的文件信息列表
        """
        symbol_files = []
        files = metadata.get("files", [])

        for file_info in files:
            # 从文件路径中提取标的代码
            file_path = file_info.get("path", "")
            file_symbol = self._extract_symbol_from_path(file_path, data_type)

            # 如果是目标标的，加入列表
            if file_symbol == symbol:
                symbol_files.append(file_info)

        return symbol_files

    def _expand_date_range(self, start_str: str, end_str: str) -> list[str]:
        """将日期范围扩展为日期列表 (带LRU缓存优化)

        使用functools.lru_cache缓存结果,避免重复计算相同的日期范围。
        对于大规模缺口分析，这可以带来10-50倍的性能提升。

        Args:
            start_str: 开始日期 (ISO格式: YYYY-MM-DD)
            end_str: 结束日期 (ISO格式: YYYY-MM-DD)

        Returns:
            日期列表 (YYYY-MM-DD格式)
        """
        # 使用内部缓存函数
        return self._expand_date_range_cached(start_str, end_str)

    @staticmethod
    @functools.lru_cache(maxsize=2048)
    def _expand_date_range_cached(start_str: str, end_str: str) -> tuple[str, ...]:
        """将日期范围扩展为日期列表（静态缓存方法）

        使用静态方法+LRU缓存，确保缓存在多个实例间共享。
        返回tuple而非list以支持LRU缓存（需要hashable类型）。

        Args:
            start_str: 开始日期 (ISO格式: YYYY-MM-DD)
            end_str: 结束日期 (ISO格式: YYYY-MM-DD)

        Returns:
            日期元组 (YYYY-MM-DD格式)
        """
        try:
            # 解析ISO格式日期(可能包含时间部分)
            if "T" in start_str:
                start_dt = datetime.fromisoformat(start_str).date()
            else:
                start_dt = datetime.strptime(start_str, "%Y-%m-%d").date()

            if "T" in end_str:
                end_dt = datetime.fromisoformat(end_str).date()
            else:
                end_dt = datetime.strptime(end_str, "%Y-%m-%d").date()

            # 扩展日期范围
            dates = []
            current = start_dt
            while current <= end_dt:
                dates.append(current.strftime("%Y-%m-%d"))
                current += timedelta(days=1)

            return tuple(dates)  # 返回tuple以支持LRU缓存

        except Exception:
            # 解析失败，返回空元组
            return tuple()

    def _extract_symbol_from_path(self, file_path: str, data_type: GapDataType) -> str | None:
        """从文件路径中提取标的代码

        根据不同数据类型的文件命名规则提取标的代码

        Args:
            file_path: 文件路径 (相对路径或文件名)
            data_type: 数据类型

        Returns:
            标的代码,失败返回None

        示例:
            stock/000001.SZ/20240101.csv -> 000001.SZ
            fund_data/159915.SZ_20240101_20240131.csv -> 159915.SZ
            index_daily/000001.SH/2024.csv -> 000001.SH
        """
        try:
            import re
            from pathlib import Path

            # 标准化路径
            path = Path(file_path)

            # 方法1: 从父目录提取(适用于按标的组织的数据结构)
            # 例如: stock/000001.SZ/20240101.csv
            if len(path.parts) >= 2:
                parent_dir = path.parts[-2]
                # 检查是否为标的代码格式 (6位数字.SZ/SH/BJ)
                if re.match(r"^\d{6}\.(SZ|SH|BJ)$", parent_dir):
                    return parent_dir

            # 方法2: 从文件名提取(适用于单文件包含多日期数据)
            # 例如: 159915.SZ_20240101_20240131.csv
            filename = path.stem  # 不含扩展名的文件名
            symbol_match = re.match(r"^(\d{6}\.(SZ|SH|BJ))", filename)
            if symbol_match:
                return symbol_match.group(1)

            # 方法3: 特殊类型处理
            if data_type in [GapDataType.STOCK, GapDataType.STOCK_BASIC, GapDataType.STOCK_FUNDAMENTAL]:
                # 股票类数据: 尝试各种可能的格式
                patterns = [
                    r"(\d{6}\.(SZ|SH|BJ))",  # 标准格式
                    r"stock_(\d{6})[_\.]",    # stock_000001_xxx
                ]
                for pattern in patterns:
                    match = re.search(pattern, filename)
                    if match:
                        if "." in match.group(1):
                            return match.group(1)
                        # 补充后缀(默认SZ)
                        code = match.group(1)
                        return f"{code}.SZ"

            elif data_type in [GapDataType.FUND_DATA]:
                # 基金数据: 可能是ETF代码
                patterns = [
                    r"(\d{6}\.(SZ|SH))",
                    r"fund_(\d{6})[_\.]",
                ]
                for pattern in patterns:
                    match = re.search(pattern, filename)
                    if match:
                        if "." in match.group(1):
                            return match.group(1)

            elif data_type in [GapDataType.INDEX_DAILY]:
                # 指数数据
                patterns = [
                    r"(\d{6}\.(SH|SZ|CSI))",  # 指数可能有CSI后缀
                    r"index_(\d{6})[_\.]",
                ]
                for pattern in patterns:
                    match = re.search(pattern, filename)
                    if match:
                        if "." in match.group(1):
                            return match.group(1)

            # 未匹配到
            return None

        except Exception as e:
            self.logger.debug(f"从路径提取标的失败 {file_path}: {e}")
            return None

    def _get_expected_dates(self, data_type: GapDataType, start_date: str, end_date: str) -> list[str]:
        """获取期望的交易日列表

        ✅ Phase 1.3: 移除降级机制，确保交易日历服务强制可用
        降级到简单周末过滤会导致缺口计算不准确（例如忽略节假日）
        """
        try:
            # 使用交易日历服务获取精确的交易日
            calendar_service = get_calendar_service()
            trading_dates = calendar_service.get_trading_dates(
                start_date=start_date,
                end_date=end_date,
                source=CalendarSource.TUSHARE
            )

            if not trading_dates:
                raise GapAnalysisException(
                    f"交易日历服务返回空列表: {start_date} ~ {end_date}"
                )

            return trading_dates

        except Exception as e:
            # ✅ 不再降级，直接抛出异常，确保数据准确性
            error_msg = (
                f"交易日历服务不可用: {e}。"
                "缺口分析需要精确的交易日历，请确保 CalendarService 正常工作。"
            )
            self.logger.error(error_msg)
            raise GapAnalysisException(error_msg) from e

    def _merge_consecutive_dates(self, dates: list[str]) -> list[tuple[str, str]]:
        """将连续的日期合并为范围"""
        if not dates:
            return []
        ranges = []
        start = dates[0]
        end = dates[0]
        for i in range(1, len(dates)):
            current_date = datetime.strptime(dates[i], "%Y-%m-%d")
            prev_date = datetime.strptime(dates[i-1], "%Y-%m-%d")
            if (current_date - prev_date).days == 1:
                # 连续日期，扩展范围
                end = dates[i]
            else:
                # 不连续，保存当前范围并开始新范围
                ranges.append((start, end))
                start = dates[i]
                end = dates[i]
        # 添加最后一个范围
        ranges.append((start, end))
        return ranges

    def _calculate_gap_priority(self, gap_days: int, symbol: str, data_type: GapDataType) -> str:
        """计算缺口优先级"""
        if gap_days >= 90:
            return "critical"
        elif gap_days >= 30:
            return "high"
        else:
            return "normal"

    def _estimate_download_requirements(self, gaps: list[GapInfo], data_type: GapDataType) -> tuple[float, int]:
        """估算下载时间和数据量"""
        if not gaps:
            return 0.0, 0
        # 根据数据类型获取估算参数
        data_category = self._get_data_category(data_type)
        params = self.estimation_params.get(data_category, self.estimation_params["stock"])
        total_days = sum(gap.gap_days for gap in gaps)
        # 估算时间(分钟)
        estimated_seconds = total_days * params["seconds_per_trading_day"]
        estimated_minutes = estimated_seconds / 60.0
        # 估算数据量(MB)
        estimated_kb = total_days * params["kb_per_trading_day"]
        estimated_mb = int(estimated_kb / 1024)
        return estimated_minutes, estimated_mb

    def _get_data_category(self, data_type: GapDataType) -> str:
        """获取数据类别（扩展支持10种数据类型）

        ✅ Phase 3.1: 映射9种数据类型到差异化估算参数

        分类用于估算下载时间和数据量，根据数据类型的特征分为：
        - basic_info: 基本信息类（STOCK_BASIC, SHARE_CAPITAL）- 几乎不变
        - fundamental: 基本面类（STOCK_FUNDAMENTAL）- 按季度/年度更新
        - money_flow: 资金流类（DRAGON_TIGER_LIST, INSTITUTIONAL_FLOW）
        - stock_technical: 技术指标类（STOCK_TECHNICAL）- 数据量大
        - index: 指数数据（INDEX_DAILY）
        - fund_data: 基金数据（FUND_DATA）
        - stock: 股票类数据（STOCK）- 默认类别
        """
        # 基本信息类（几乎不变）
        if data_type in [
            GapDataType.STOCK_BASIC,      # 股票基本信息
            GapDataType.SHARE_CAPITAL,    # 股本结构
        ]:
            return "basic_info"

        # 基本面类（变化慢）
        elif data_type in [GapDataType.STOCK_FUNDAMENTAL]:
            return "fundamental"

        # 资金流类（中等大小，下载较快）
        elif data_type in [
            GapDataType.FUND_DATA,
            GapDataType.DRAGON_TIGER_LIST,      # 龙虎榜数据
            GapDataType.INSTITUTIONAL_FLOW,     # 机构资金流
        ]:
            return "money_flow"

        # 技术指标类（数据量大）
        elif data_type in [GapDataType.STOCK_TECHNICAL]:
            return "stock_technical"

        # 指数相关数据（下载最快）
        elif data_type in [GapDataType.INDEX_DAILY]:
            return "index"

        # 股票相关数据（默认类别）
        else:
            # 包括：STOCK 等
            return "stock"

    def _make_gate_decision(self, gaps: list[GapInfo], estimated_time: float, estimated_volume: int) -> tuple[GateDecision, str]:
        """做出Gate决策"""
        # ===== 临时调试日志 START =====
        self.logger.debug(
            f"🚪 [GATE-DECISION] 评估下载请求: gaps={len(gaps)}, "
            f"time={estimated_time:.1f}min, volume={estimated_volume}MB"
        )
        # ===== 临时调试日志 END =====

        # 检查各种阈值
        if len(gaps) >= self.gate_thresholds["max_gaps_block"]:
            decision_msg = f"缺口数量过多({len(gaps)}),超过阻塞阈值"
            # ===== 临时调试日志 START =====
            self.logger.warning(f"❌ [GATE-DECISION] BLOCK: {decision_msg}")
            # ===== 临时调试日志 END =====
            return GateDecision.BLOCK, decision_msg
        if estimated_time >= self.gate_thresholds["max_time_block_minutes"]:
            decision_msg = f"预估时间过长({estimated_time:.1f}分钟),超过阻塞阈值"
            # ===== 临时调试日志 START =====
            self.logger.warning(f"❌ [GATE-DECISION] BLOCK: {decision_msg}")
            # ===== 临时调试日志 END =====
            return GateDecision.BLOCK, decision_msg
        if estimated_volume >= self.gate_thresholds["max_volume_block_mb"]:
            decision_msg = f"预估数据量过大({estimated_volume}MB),超过阻塞阈值"
            # ===== 临时调试日志 START =====
            self.logger.warning(f"❌ [GATE-DECISION] BLOCK: {decision_msg}")
            # ===== 临时调试日志 END =====
            return GateDecision.BLOCK, decision_msg
        # 检查单个标的的最大缺口天数
        max_symbol_gap_days = max((gap.gap_days for gap in gaps), default=0)
        if max_symbol_gap_days >= self.gate_thresholds["max_symbol_gap_days_block"]:
            decision_msg = f"单个标的缺口天数过多({max_symbol_gap_days}),超过阻塞阈值"
            # ===== 临时调试日志 START =====
            self.logger.warning(f"❌ [GATE-DECISION] BLOCK: {decision_msg}")
            # ===== 临时调试日志 END =====
            return GateDecision.BLOCK, decision_msg
        # 检查警告阈值
        if (len(gaps) >= self.gate_thresholds["max_gaps_warn"] or
            estimated_time >= self.gate_thresholds["max_time_warn_minutes"] or
            estimated_volume >= self.gate_thresholds["max_volume_warn_mb"] or
            max_symbol_gap_days >= self.gate_thresholds["max_symbol_gap_days_warn"]):
            decision_msg = "存在较多缺口,建议分批处理"
            # ===== 临时调试日志 START =====
            self.logger.info(f"⚠️ [GATE-DECISION] WARN: {decision_msg}")
            # ===== 临时调试日志 END =====
            return GateDecision.WARN, decision_msg

        # ===== 临时调试日志 START =====
        self.logger.info(f"✅ [GATE-DECISION] PASS: 缺口分析通过,可以进行下载")
        # ===== 临时调试日志 END =====
        return GateDecision.PASS, "缺口分析通过,可以进行下载"

    def _generate_diagnosis(
        self,
        target_symbols: list[str],
        gaps: list[GapInfo],
        data_type: GapDataType,
        use_full_market: bool,
    ) -> dict[str, Any]:
        """生成诊断信息"""
        if not target_symbols:
            return self._diagnose_empty_stock_pool(data_type, use_full_market)
        if not gaps:
            return {
                "status": "success",
                "message": f"{data_type.value} data is complete with no gaps",
                "suggestions": [],
            }
        gap_by_priority: dict[str, int] = {}
        for gap in gaps:
            gap_by_priority[gap.priority] = gap_by_priority.get(gap.priority, 0) + 1
        suggestions: list[str] = []
        if gap_by_priority.get("critical", 0) > 0:
            suggestions.append("Critical gaps detected, handle immediately")
        if gap_by_priority.get("high", 0) > 10:
            suggestions.append("High-priority gaps are numerous, consider staged downloads")
        if len(gaps) > 100:
            suggestions.append("Many gaps detected, review data stability and downloader capacity")
        status = "warning" if suggestions else "info"
        return {
            "status": status,
            "message": f"Detected {len(gaps)} {data_type.value} gaps",
            "gap_distribution": gap_by_priority,
            "suggestions": suggestions,
        }

    def _diagnose_empty_stock_pool(self, data_type: GapDataType, use_full_market: bool) -> dict[str, Any]:
        """诊断空标的池"""
        diagnosis = {
            "status": "warning",
            "message": "Symbol universe is empty; gap analysis cannot proceed",
            "suggestions": [],
        }
        if use_full_market:
            diagnosis["suggestions"].append("Check universe resolver configuration")
            diagnosis["suggestions"].append("Verify data source connectivity")
        else:
            diagnosis["suggestions"].append("Provide explicit symbol list")
        return diagnosis

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "cache_ttl_seconds": 3600,  # 缓存1小时
            "gate_thresholds": {
                "max_gaps_warn": 1000,
                "max_gaps_block": 5000,
                "max_time_warn_minutes": 60,
                "max_time_block_minutes": 180,
                "max_volume_warn_mb": 1024,
                "max_volume_block_mb": 5120,
                "max_symbol_gap_days_warn": 365,
                "max_symbol_gap_days_block": 1095,
            },
            "estimation_params": {
                "base_time_per_symbol_seconds": 0.5,
                "base_volume_per_symbol_kb": 10,
                "complexity_multiplier": 1.2,
            },
            "diagnosis": {
                "enable_detailed_analysis": True,
                "max_sample_gaps": 100,
            }
        }

    # UnifiedBaseManager抽象方法实现
    def _post_stop(self) -> None:
        """停止后处理"""
        pass


# 工厂函数
def get_gap_analysis_service() -> GapAnalysisService:
    """获取缺口分析服务实例

    ✅ 工厂函数会自动初始化并启动服务
    """
    service = GapAnalysisService()
    try:
        # 先初始化
        if not service.is_initialized:
            service.initialize()
        # 再启动
        if not service.is_started:
            service.start()
    except Exception as e:
        # 如果已经启动过，忽略错误
        pass
    return service
