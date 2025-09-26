#!/usr/bin/env python3


"""
GapAnalysisService - 数据缺口分析服务

核心功能:

1. 数据缺口检测: 与 DataGapPlanner、UnifiedDataStatusService 和 UnifiedDataDownloader 协作

2. 元数据管理: 通过 MetaManagerFactory 实现

3. 数据基线: 依赖 DataBaselineService

4. 缺口优先级评估: 根据缺口大小和业务影响评估优先级

5. 下载门禁控制: Gate 控制策略

6. 缓存优化: 避免重复计算

依赖组件:

- DataBaselineService: 提供基准数据覆盖范围
- MetaManager: 元数据管理
- CatalogService: 数据目录服务
- UnifiedDataStatusService: 统一数据状态服务
- Gate: 下载门禁控制
- CacheManager: 缓存管理

"""

import hashlib
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

# 添加 sys.path 配置

sys.path.insert(0, "/app")


from cache.unified_cache_key_manager import get_cache_key_manager
from config.time_window_config import calculate_date_range
from core.audit import audit_logger, generate_trace_id
from core.base.unified_base_manager import UnifiedBaseManager
from core.config.data_type_compatibility import (
    compatible_data_access,
)
from core.config.unified_data_type_manager import unified_data_type_manager
from core.exceptions import GapAnalysisException, ValidationError
from core.services.universe_resolver import AssetType, UniverseResolver
from infra.persistence.cache_strategy_manager import cache_strategy_manager
from infra.persistence.data_consistency_manager import get_data_consistency_manager
from services.calendar_service import CalendarSource, get_calendar_service
from services.data_baseline_service import (
    DataBaseline,
    DataType as BaselineDataType,
    get_data_baseline_service,
)
from trad_data.data_type_definitions import DataType as GapDataType
from trad_data.metadata.manager_factory import MetaManagerFactory


class GateDecision(Enum):
    """门禁决策"""

    PASS = "pass"  # 通过，可以继续下载

    WARN = "warn"  # 警告，降级处理

    BLOCK = "block"  # 阻止，禁止下载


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

    与以下组件协作:

    1. DataGapPlanner: 缺口规划器

    2. UnifiedDataStatusService 和 UnifiedDataDownloader: 统一数据状态服务和下载器

    3. DataBaselineService: 数据基线服务

    4. Gate: 下载门禁控制
    """

    def _initialize(self, **kwargs) -> None:
        """初始化GapAnalysisService"""

        # 导入 - PathManager路径管理器

        from config.path_manager import get_path_manager

        # PathManager路径管理器初始化

        try:
            path_manager = get_path_manager()

            self.data_root = path_manager.get_data_dir("raw")

        except Exception:
            self.data_root = Path(
                self.get_config_value("data_directory", "/app/data/trad_data/unified/raw")
            )

        # 元数据管理器

        self.meta_factory = MetaManagerFactory()

        # StockPoolManager, DataBaselineService初始化

        # self.stock_pool_manager = StockPoolManager(self.config_manager)

        self.universe_resolver = UniverseResolver(self.config_manager)

        # 数据基线服务

        self.data_baseline_service = get_data_baseline_service()

        # 数据一致性管理器

        self.data_consistency_manager = get_data_consistency_manager()

        # 缓存管理器

        self.cache_manager = cache_strategy_manager.get_cache_manager("gap_analysis")

        # 标准化合约配置

        self._load_standardized_contract()

        # Gate门禁控制

        self._load_gate_strategy_config()

        # CatalogService: 数据目录服务

        from config.path_manager import get_path_manager
        from infra.persistence.catalog_service import CatalogService

        path_manager = get_path_manager()

        self.catalog_service = CatalogService(path_manager)

        self._last_dependency_health_check: datetime | None = None
        self._dependency_health_interval = timedelta(minutes=5)

    def _ensure_dependency_health(self, trace_id: str, force_refresh: bool = False) -> None:
        """确保基线服务和日历服务在分析前是健康的"""
        now = datetime.now()
        if (
            not force_refresh
            and self._last_dependency_health_check
            and (now - self._last_dependency_health_check) < self._dependency_health_interval
        ):
            return

        try:
            self.data_baseline_service.check_health()
        except Exception as exc:
            error_msg = f"DataBaselineService健康检查失败: {exc}"
            self.logger.error(error_msg)
            audit_logger.log(
                stage="gap_analysis_dependencies",
                event="baseline_unhealthy",
                data={"error": str(exc)},
                trace_id=trace_id,
            )
            raise GapAnalysisException(error_msg) from exc

        try:
            calendar_service = get_calendar_service()
            calendar_service.check_health()
        except Exception as exc:
            error_msg = f"交易日历服务健康检查失败: {exc}"
            self.logger.error(error_msg)
            audit_logger.log(
                stage="gap_analysis_dependencies",
                event="calendar_unhealthy",
                data={"error": str(exc)},
                trace_id=trace_id,
            )
            raise GapAnalysisException(error_msg) from exc

        self._last_dependency_health_check = now

    def _load_standardized_contract(self) -> None:
        """加载标准化合约配置"""

        # 基金数据组织方式: 按交易日组织

        self.fund_data_organization = "trading_day"  # 基金数据按交易日组织

        # 全市场回看年限: 3年

        self.full_market_lookback_years = 3  # 全市场回看3年

        # 基金数据类型

        self.fund_data_types = self.get_config_value(
            "fund_data.fund_data_types", ["margin", "block_trade", "moneyflow", "hsgt_flow"]
        )

        # 估算参数

        self.estimation_params = {
            "stock": {
                "kb_per_trading_day": 50,  # 每个交易日约50KB
                "seconds_per_trading_day": 2,  # 每个交易日约2秒
            },
            "fund": {
                "kb_per_trading_day": 200,  # 基金数据每交易日约200KB
                "seconds_per_trading_day": 3,  # 每个交易日约3秒
            },
            "index": {
                "kb_per_trading_day": 30,  # 指数数据每交易日约30KB
                "seconds_per_trading_day": 1,  # 每个交易日约1秒
            },
        }

    def _load_gate_strategy_config(self) -> None:
        """加载门禁控制策略配置"""

        # Gate(AI门禁控制策略配置

        self.gate_thresholds = {
            # 最大缺口数量阈值
            "max_gaps_warn": self.get_config_value("gap_analysis.gate.max_gaps_warn", 1000),
            "max_gaps_block": self.get_config_value("gap_analysis.gate.max_gaps_block", 5000),
            # 时间阈值(分钟)
            "max_time_warn_minutes": self.get_config_value(
                "gap_analysis.gate.max_time_warn_minutes", 60
            ),
            "max_time_block_minutes": self.get_config_value(
                "gap_analysis.gate.max_time_block_minutes", 180
            ),
            # 数据量阈值(MB)
            "max_volume_warn_mb": self.get_config_value(
                "gap_analysis.gate.max_volume_warn_mb", 1024
            ),
            "max_volume_block_mb": self.get_config_value(
                "gap_analysis.gate.max_volume_block_mb", 5120
            ),
            # 单股票最大缺口天数阈值
            "max_symbol_gap_days_warn": self.get_config_value(
                "gap_analysis.gate.max_symbol_gap_days_warn", 365
            ),
            "max_symbol_gap_days_block": self.get_config_value(
                "gap_analysis.gate.max_symbol_gap_days_block", 1095
            ),
        }

    @compatible_data_access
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
        """
        分析数据缺口

        Args:
            symbols: 股票代码列表，如果为None则使用use_full_market参数
            data_type: 数据类型 (FUND_DATA/FUND, STOCK)
            use_full_market: 是否使用全市场数据(包含ST和退市股票)
            force_refresh: 是否强制刷新，忽略缓存
            trace_id: 追踪ID，如果为None则自动生成

        Returns:
            GapAnalysisResult: 缺口分析结果
        """

        if trace_id is None:
            trace_id = generate_trace_id()

        analysis_start_time = datetime.now()

        self._ensure_dependency_health(trace_id, force_refresh=force_refresh)

        try:
            # 日期范围验证

            if start_date and end_date:
                try:
                    start_date_obj = datetime.strptime(start_date, "%Y-%m-%d").date()

                    end_date_obj = datetime.strptime(end_date, "%Y-%m-%d").date()

                    if start_date_obj > end_date_obj:
                        raise ValidationError("开始日期不能晚于结束日期")

                except ValueError as e:
                    raise ValidationError(f"日期格式错误: {str(e)}") from e

            # 参数验证

            self._validate_input_parameters(symbols, data_type, use_full_market)

            # 如果symbols为空列表，直接返回空结果

            if symbols is not None and len(symbols) == 0:
                return GapAnalysisResult(
                    data_type=data_type.value,
                    total_symbols=0,
                    total_gaps=0,
                    gaps=[],
                    estimated_time_minutes=0.0,
                    estimated_volume_mb=0,
                    gate_decision=GateDecision.PASS,
                    gate_message="输入股票列表为空",
                    diagnosis={
                        "status": "success",
                        "message": "输入股票列表为空，无需分析",
                        "suggestions": [],
                    },
                    trace_id=trace_id,
                    analysis_timestamp=analysis_start_time.isoformat(),
                    cache_hit=False,
                )

            # 基线数据计算

            baseline = None

            baseline_summary_hash = None

            try:
                # 根据数据类型转换为基线数据类型

                if data_type in [GapDataType.STOCK, GapDataType.FUND_DATA, GapDataType.INDEX_DAILY]:
                    baseline_data_type_str = self._convert_to_baseline_data_type(
                        data_type, trace_id
                    )

                    # 转换为BaselineDataType

                    baseline_data_type = BaselineDataType(baseline_data_type_str)

                    # 计算日期范围

                    end_date_obj = datetime.now().date()

                    try:
                        # 计算基线日期范围

                        start_date_str, end_date_str = calculate_date_range(
                            end_date=end_date_obj, data_type=None
                        )

                        # 验证日期范围

                        if start_date_str and end_date_str:
                            start_date_obj = datetime.strptime(start_date_str, "%Y-%m-%d").date()

                            end_date_parsed = datetime.strptime(end_date_str, "%Y-%m-%d").date()

                            if start_date_obj > end_date_parsed:
                                raise ValidationError("基线开始日期不能晚于结束日期")

                        self.logger.info(
                            f"计算基线数据日期范围: {start_date_str} to {end_date_str}"
                        )

                    except Exception as e:
                        error_msg = f"计算基线数据日期范围失败: {e}"
                        self.logger.error(error_msg)
                        # 不再使用降级模式，直接抛出异常
                        raise GapAnalysisException(error_msg) from e

                    baseline = self.data_baseline_service.calculate_baseline(
                        data_type=baseline_data_type,
                        start_date=start_date_str,
                        end_date=end_date_str,
                        include_delisted=True,
                        include_suspended=True,
                        trace_id=trace_id,
                    )

                    baseline_summary_hash = self._generate_baseline_summary_hash(baseline)

            except GapAnalysisException:
                # 如果已经是GapAnalysisException，直接重新抛出，不要重复包装
                raise
            except Exception as e:
                error_msg = f"基线数据计算失败: {e}"
                self.logger.error(error_msg)
                audit_logger.log(
                    stage="gap_analysis_unified",
                    event="baseline_calculation_failed",
                    data={
                        "error": str(e),
                        "data_type": data_type.value,
                        "symbols_count": len(symbols) if symbols else 0,
                        "fallback_disabled": True,
                    },
                    trace_id=trace_id,
                )
                # 不再使用降级模式，直接抛出异常
                raise GapAnalysisException(error_msg) from e

            # Generate cache key键

            cache_key = self._generate_cache_key(
                symbols, data_type, use_full_market, baseline_summary_hash
            )

            if not force_refresh:
                cached_result = self._get_cached_result(cache_key)

                if cached_result:
                    cached_result.cache_hit = True

                    # 记录缓存命中日志

                    audit_logger.log(
                        stage="gap_analysis_cache",
                        event="cache_hit",
                        data={
                            "cache_key": cache_key,
                            "data_type": data_type.value,
                            "baseline_hash": baseline_summary_hash,
                            "symbols_count": len(symbols) if symbols else 0,
                        },
                        trace_id=trace_id,
                    )

                    return cached_result

            # 解析目标股票

            target_symbols = self._resolve_target_symbols(symbols, data_type, use_full_market)

            # 元数据完整性检查

            metadata_integrity = self._check_metadata_integrity(
                symbols=target_symbols, data_type=data_type, trace_id=trace_id
            )

            # 分析缺口

            gaps = self._analyze_gaps_for_symbols(
                target_symbols, data_type, trace_id, use_full_market
            )

            # 如果返回的是GapAnalysisResult，直接返回

            if isinstance(gaps, GapAnalysisResult):
                return gaps

            # 估算下载时间和数据量

            estimated_time = self._estimate_download_time(gaps, data_type)

            estimated_volume = self._estimate_data_volume(gaps, data_type)

            # 应用Gate门禁策略

            gate_decision, gate_message = self._apply_gate_strategy(
                gaps, estimated_time, estimated_volume
            )

            # Gate门禁处理
            # 移除降级处理逻辑，警告时也直接返回结果

            # 生成诊断信息

            diagnosis = self._generate_diagnosis(target_symbols, gaps, data_type, use_full_market)

            diagnosis["metadata_integrity"] = metadata_integrity

            # 构造结果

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
                analysis_timestamp=analysis_start_time.isoformat(),
                cache_hit=False,
            )

            # 缓存结果

            self._cache_result(cache_key, result)

            # 记录缓存存储日志

            audit_logger.log(
                stage="gap_analysis_cache",
                event="cache_store",
                data={
                    "cache_key": cache_key,
                    "data_type": data_type.value,
                    "baseline_hash": baseline_summary_hash,
                    "symbols_count": len(target_symbols),
                    "gaps_count": len(gaps),
                    "estimated_time_minutes": estimated_time,
                    "estimated_volume_mb": estimated_volume,
                    "gate_decision": gate_decision.value,
                },
                trace_id=trace_id,
            )

            # 记录分析完成日志

            self._log_gap_analysis_audit(result, trace_id)

            return result

        except ValueError as e:
            # 参数错误处理

            error_msg = str(e)

            self.logger.error(f"参数错误: {error_msg}")

            # 记录错误日志

            audit_logger.log(
                stage="rebalance_signals",
                event="gap_analysis_stock_basic_error",
                data={
                    "error": error_msg,
                    "error_type": "ValueError",
                    "data_type": data_type.value,
                    "symbols_count": len(symbols) if symbols else 0,
                    "use_full_market": use_full_market,
                },
                trace_id=trace_id,
            )

            # 返回错误结果

            return GapAnalysisResult(
                data_type=data_type.value,
                total_symbols=0,
                total_gaps=0,
                gaps=[],
                estimated_time_minutes=0.0,
                estimated_volume_mb=0,
                gate_decision=GateDecision.BLOCK,
                gate_message=f"参数错误: {error_msg}",
                diagnosis={
                    "status": "error",
                    "message": error_msg,
                    "suggestions": [
                        "检查输入参数是否正确",
                        "确认Tushare/AKShare token是否有效",
                        "确认数据源配置是否正确",
                    ],
                },
                trace_id=trace_id,
                analysis_timestamp=analysis_start_time.isoformat(),
                cache_hit=False,
            )

        except ValidationError:
            # ValidationError直接抛出

            raise

        except Exception as e:
            # 其他异常处理

            error_msg = str(e)

            self.logger.error(f"缺口分析失败: {error_msg}")

            # 记录错误日志

            audit_logger.log(
                stage="rebalance_signals",
                event="gap_analysis_error",
                data={
                    "error": error_msg,
                    "error_type": type(e).__name__,
                    "data_type": data_type.value,
                    "symbols_count": len(symbols) if symbols else 0,
                    "use_full_market": use_full_market,
                },
                trace_id=trace_id,
            )

            # 返回错误结果

            return GapAnalysisResult(
                data_type=data_type.value,
                total_symbols=0,
                total_gaps=0,
                gaps=[],
                estimated_time_minutes=0.0,
                estimated_volume_mb=0,
                gate_decision=GateDecision.BLOCK,
                gate_message=f"分析失败: {error_msg}",
                diagnosis={
                    "status": "error",
                    "message": error_msg,
                    "error_type": type(e).__name__,
                    "suggestions": [
                        "检查网络连接是否正常",
                        "确认数据源服务是否可用",
                        "联系技术支持",
                    ],
                },
                trace_id=trace_id,
                analysis_timestamp=analysis_start_time.isoformat(),
                cache_hit=False,
            )

    def _validate_input_parameters(
        self, symbols: list[str] | None, data_type: GapDataType, use_full_market: bool
    ) -> None:
        """参数验证"""

        if symbols is not None and not isinstance(symbols, list):
            raise ValueError("symbols必须是列表或None")

        # 如果symbols不为None但为空列表

        # if symbols is not None and len(symbols) == 0:

        #     raise ValueError("symbols列表不能为空")

        if not isinstance(data_type, GapDataType):
            raise ValueError(f"无效的数据类型: {data_type}")

    def _resolve_target_symbols(
        self, symbols: list[str] | None, data_type: GapDataType, use_full_market: bool
    ) -> list[str]:
        """解析目标股票(UniverseResolver)"""

        if symbols is not None:
            return symbols

        try:
            # 根据数据类型解析股票列表

            if data_type == GapDataType.STOCK:
                # 股票数据: 根据use_full_market参数决定是否包含ST和退市股票

                if use_full_market:
                    # 包含ST和退市股票(全市场)

                    return self.universe_resolver.get_symbols_by_type(
                        AssetType.STOCK, include_st=True, include_delisted=True
                    )

                else:
                    # 不包含ST和退市股票(活跃股票)

                    return self.universe_resolver.get_symbols_by_type(
                        AssetType.STOCK, include_st=False, include_delisted=False
                    )

            elif data_type == GapDataType.FUND_DATA:
                # 基金数据: 尝试从DataBaselineService获取

                try:
                    # DataBaselineService, 获取基金数据股票列表

                    baseline_data_type = BaselineDataType.FUND_DATA

                    from datetime import datetime, timedelta

                    end_date = datetime.now().date()

                    start_date = end_date - timedelta(days=7)  # 使用7天数据

                    baseline = self.data_baseline_service.calculate_baseline(
                        data_type=baseline_data_type,
                        start_date=start_date.strftime("%Y-%m-%d"),
                        end_date=end_date.strftime("%Y-%m-%d"),
                        include_delisted=True,
                        include_suspended=True,
                    )

                    if baseline and baseline.stock_details:
                        self.logger.info(
                            f"DataBaselineService获取到基金数据股票列表 "
                            f"{len(baseline.stock_details)} 只"
                        )

                        return list(baseline.stock_details.keys())

                    else:
                        self.logger.warning(
                            "DataBaselineService未获取到基金数据股票列表，使用UniverseResolver"
                        )

                        return self.universe_resolver.get_symbols_by_type(
                            AssetType.STOCK, include_st=True, include_delisted=True
                        )

                except Exception as e:
                    self.logger.warning(
                        f"DataBaselineService获取基金数据股票列表失败: {e}, 使用UniverseResolver"
                    )

                    return self.universe_resolver.get_symbols_by_type(
                        AssetType.STOCK, include_st=True, include_delisted=True
                    )

            elif data_type == GapDataType.INDEX_DAILY:
                # 指数数据: 获取指数列表

                return self.universe_resolver.get_symbols_by_type(AssetType.INDEX)

            elif data_type in [GapDataType.STOCK_TECHNICAL, GapDataType.STOCK_FUNDAMENTAL]:
                # 技术指标和基本面数据: 返回指标类型列表

                indicator_types = {
                    GapDataType.STOCK_TECHNICAL: "technical",
                    GapDataType.STOCK_FUNDAMENTAL: "fundamental",
                }

                # 技术指标和基本面数据类型暂未实现

                return list(indicator_types.values())

            else:
                self.logger.warning(f"不支持的数据类型: {data_type}")

                return []

        except ValueError as e:
            # 参数错误

            self.logger.error(f"解析目标股票时参数错误: {e}")

            raise e

        except Exception as e:
            error_msg = f"解析目标股票时发生错误: {e}"
            self.logger.error(error_msg)
            # 不再使用降级模式，直接抛出异常
            raise GapAnalysisException(error_msg) from e

    def _analyze_gaps_for_symbols(
        self,
        symbols: list[str],
        data_type: GapDataType,
        trace_id: str,
        use_full_market: bool = True,
    ) -> list[GapInfo]:
        """通过DataBaselineService分析缺口"""

        if not symbols:
            return []

        global_end_date = datetime.now().date()
        global_start_date = global_end_date - timedelta(days=self.full_market_lookback_years * 365)

        try:
            baseline_data_type_str = self._convert_to_baseline_data_type(data_type, trace_id)
            baseline_data_type = BaselineDataType(baseline_data_type_str)
            baseline = self.data_baseline_service.calculate_baseline(
                data_type=baseline_data_type,
                start_date=global_start_date.strftime("%Y-%m-%d"),
                end_date=global_end_date.strftime("%Y-%m-%d"),
                include_delisted=True,
                include_suspended=True,
            )

            audit_logger.log(
                stage="gap_analysis_baseline",
                event="baseline_calculated",
                data={
                    "data_type": data_type.value,
                    "total_stocks": baseline.total_stocks,
                    "active_stocks": baseline.active_stocks,
                    "expected_records": baseline.expected_records,
                    "trading_days": baseline.total_trading_days,
                },
                trace_id=trace_id,
            )

        except Exception as exc:
            error_msg = f"基线数据计算失败: {exc}"
            self.logger.error(error_msg)
            audit_logger.log(
                stage="gap_analysis_unified",
                event="baseline_calculation_failed",
                data={
                    "error": str(exc),
                    "data_type": data_type.value,
                    "symbols_count": len(symbols) if symbols else 0,
                    "fallback_disabled": True,
                },
                trace_id=trace_id,
            )
            raise GapAnalysisException(error_msg) from exc

        gaps: list[GapInfo] = []

        for symbol in symbols:
            lifecycle = baseline.stock_details.get(symbol, {}).get("lifecycle")
            if lifecycle is None:
                self.logger.debug(f"股票{symbol}没有生命周期信息，跳过")
                continue

            actual_coverage = self._get_actual_data_coverage(symbol, data_type, lifecycle)

            symbol_gaps = self._calculate_unified_gaps(
                symbol=symbol,
                baseline=baseline,
                actual_coverage=actual_coverage,
                data_type=data_type,
                lifecycle=lifecycle,
            )

            if symbol_gaps:
                gaps.extend(symbol_gaps)

        return gaps

    def _calculate_unified_gaps(
        self,
        symbol: str,
        baseline: Any,  # DataBaseline
        actual_coverage: dict[str, Any],
        data_type: GapDataType,
        lifecycle: Any,  # StockLifecycle
    ) -> list[GapInfo]:
        """
        统一缺口计算

        通过DataBaselineService计算缺口

        Args:
            symbol: 股票代码
            baseline: 基线数据
            actual_coverage: 实际数据覆盖情况
            data_type: 数据类型
            lifecycle: 股票生命周期

        Returns:
            list[GapInfo]: 缺口信息列表
        """

        gaps = []

        # 获取股票详情

        stock_detail = baseline.stock_details[symbol]

        expected_records = stock_detail["expected_records"]

        # 计算基线活跃交易日

        baseline_active_days = []

        for day in baseline.trading_days:
            if lifecycle.is_active_on_date(day):
                baseline_active_days.append(day)

        if not baseline_active_days:
            return gaps

        # 解析实际数据覆盖日期

        covered_dates = self._parse_actual_coverage_dates(actual_coverage, baseline_active_days)

        # 计算缺失日期

        missing_dates = [day for day in baseline_active_days if day not in covered_dates]

        if missing_dates:
            # 合并连续日期为日期范围

            gap_ranges = self._merge_consecutive_dates(missing_dates)

            for start_date, end_date in gap_ranges:
                gap_days = len([d for d in missing_dates if start_date <= d <= end_date])

                # 确定缺口优先级

                priority = self._determine_gap_priority(gap_days)

                # 构造缺口信息

                gap_info = GapInfo(
                    symbol=symbol,
                    data_type=data_type.value,
                    start_date=start_date,
                    end_date=end_date,
                    gap_days=gap_days,
                    priority=priority,
                    metadata=self._build_unified_gap_metadata(
                        symbol,
                        lifecycle,
                        expected_records,
                        len(baseline_active_days),
                        len(covered_dates),
                    ),
                )

                gaps.append(gap_info)

        return gaps

    def _parse_actual_coverage_dates(
        self, actual_coverage: dict[str, Any], baseline_active_days: list[str]
    ) -> set[str]:
        """解析实际数据覆盖日期"""

        covered_dates = set()

        covered_ranges = actual_coverage.get("covered_ranges", [])

        for date_range in covered_ranges:
            start = datetime.strptime(date_range["start"], "%Y-%m-%d").date()

            end = datetime.strptime(date_range["end"], "%Y-%m-%d").date()

            current = start

            while current <= end:
                date_str = current.strftime("%Y-%m-%d")

                # 只保留基线活跃日期中的覆盖日期

                if date_str in baseline_active_days:
                    covered_dates.add(date_str)

                current += timedelta(days=1)

        return covered_dates

    def _determine_gap_priority(self, gap_days: int) -> str:
        """"""

        if gap_days > 365:
            return "critical"

        elif gap_days > 100:
            return "high"

        elif gap_days > 20:
            return "normal"

        else:
            return "low"

    def _build_unified_gap_metadata(
        self,
        symbol: str,
        lifecycle: Any,
        expected_records: int,
        baseline_active_days: int,
        actual_covered_days: int,
    ) -> dict[str, Any]:
        """"""

        return {
            "analysis_method": "unified_baseline",
            "baseline_expected_records": expected_records,
            "baseline_active_days": baseline_active_days,
            "actual_covered_days": actual_covered_days,
            "coverage_ratio": (
                actual_covered_days / baseline_active_days if baseline_active_days > 0 else 0
            ),
            "lifecycle_info": {
                "status": lifecycle.status.value,
                "list_date": lifecycle.list_date,
                "delist_date": lifecycle.delist_date,
                "exchange": lifecycle.exchange,
            },
            "data_quality": {
                "has_lifecycle_data": True,
                "baseline_integration": True,
                "time_window_clipped": lifecycle.delist_date is not None,
            },
        }

    def _get_trading_days(self, start_date: str, end_date: str) -> list[str]:
        """."""

        try:
            calendar_service = get_calendar_service()
            result = calendar_service.get_trading_days(start_date, end_date)

            if not result.trading_days:
                audit_logger.log(
                    stage="gap_analysis_dependencies",
                    event="calendar_no_data",
                    data={"start_date": start_date, "end_date": end_date},
                )
                raise GapAnalysisException(f": start={start_date}, end={end_date}")

            if result.source == CalendarSource.WORKDAY_FALLBACK:
                audit_logger.log(
                    stage="gap_analysis_dependencies",
                    event="calendar_fallback_detected",
                    data={
                        "start_date": start_date,
                        "end_date": end_date,
                        "source": result.source.value,
                    },
                )
                raise GapAnalysisException(", ")

            return result.trading_days

        except GapAnalysisException:
            raise

        except Exception as exc:
            audit_logger.log(
                stage="gap_analysis_dependencies",
                event="calendar_service_error",
                data={"error": str(exc), "start_date": start_date, "end_date": end_date},
            )
            raise GapAnalysisException(f": {exc}") from exc

    def _get_actual_data_coverage(
        self, symbol: str, data_type: GapDataType, asset_info: Any
    ) -> dict[str, Any]:
        """(CatalogService





        Args:


            symbol:


            data_type:


            asset_info:





        Returns:





        """

        # ?

        if hasattr(asset_info, "list_date") and asset_info.list_date:
            start_date = max(
                datetime.strptime(asset_info.list_date, "%Y-%m-%d").date(),
                (datetime.now().date() - timedelta(days=self.full_market_lookback_years * 365)),
            )

        else:
            start_date = datetime.now().date() - timedelta(
                days=self.full_market_lookback_years * 365
            )

        if hasattr(asset_info, "delist_date") and asset_info.delist_date:
            end_date = min(
                datetime.strptime(asset_info.delist_date, "%Y-%m-%d").date(), datetime.now().date()
            )

        else:
            end_date = datetime.now().date()

        # CatalogService(C: )

        catalog_data_type = unified_data_type_manager.get_catalog_string(data_type)

        return self.catalog_service.get_symbol_coverage(
            symbol=symbol,
            data_type=catalog_data_type,
            start_date=start_date.strftime("%Y-%m-%d"),
            end_date=end_date.strftime("%Y-%m-%d"),
        )

    def _identify_gaps_from_coverage(
        self,
        symbol: str,
        coverage_info: dict[str, Any],
        trading_days: list[str],
        data_type: GapDataType,
    ) -> list[GapInfo]:
        """"""

        gaps = []

        # : ,

        if not trading_days:
            self.logger.debug(f"{symbol}? ")

            return gaps

        # ?

        covered_ranges = coverage_info.get("covered_ranges", [])

        if not covered_ranges:
            # ,

            gap_days = len(trading_days)

            gaps.append(
                GapInfo(
                    symbol=symbol,
                    data_type=data_type.value,
                    start_date=trading_days[0],
                    end_date=trading_days[-1],
                    gap_days=gap_days,
                    priority="high" if gap_days > 100 else "normal",
                    metadata={"coverage_status": "no_data"},
                )
            )

            return gaps

        #

        covered_dates = set()

        for date_range in covered_ranges:
            start = datetime.strptime(date_range["start"], "%Y-%m-%d").date()

            end = datetime.strptime(date_range["end"], "%Y-%m-%d").date()

            current = start

            while current <= end:
                if current.strftime("%Y-%m-%d") in trading_days:
                    covered_dates.add(current.strftime("%Y-%m-%d"))

                current += timedelta(days=1)

        #

        missing_dates = [day for day in trading_days if day not in covered_dates]

        if missing_dates:
            # ?

            gap_ranges = self._merge_consecutive_dates(missing_dates)

            for start_date, end_date in gap_ranges:
                gap_days = len([d for d in missing_dates if start_date <= d <= end_date])

                gaps.append(
                    GapInfo(
                        symbol=symbol,
                        data_type=data_type.value,
                        start_date=start_date,
                        end_date=end_date,
                        gap_days=gap_days,
                        priority="critical"
                        if gap_days > 365
                        else "high"
                        if gap_days > 100
                        else "normal",
                        metadata={"coverage_status": "partial_data"},
                    )
                )

        return gaps

    def _merge_consecutive_dates(self, dates: list[str]) -> list[tuple[str, str]]:
        """合并连续日期"""

        if not dates:
            return []

        dates = sorted(dates)

        ranges = []

        start = dates[0]

        end = dates[0]

        for i in range(1, len(dates)):
            current_date = datetime.strptime(dates[i], "%Y-%m-%d").date()

            prev_date = datetime.strptime(dates[i - 1], "%Y-%m-%d").date()

            if (current_date - prev_date).days <= 1:
                # 连续日期，扩展结束日期

                end = dates[i]

            else:
                # 非连续日期，保存当前范围

                ranges.append((start, end))

                start = dates[i]

                end = dates[i]

        # 添加最后一个范围

        ranges.append((start, end))

        return ranges

    def _estimate_download_time(self, gaps: list[GapInfo], data_type: GapDataType) -> float:
        """估算下载时间(分钟)"""

        total_seconds = 0

        params = self.estimation_params.get(data_type.value, self.estimation_params["stock"])

        for gap in gaps:
            total_seconds += gap.gap_days * params["seconds_per_trading_day"]

        return total_seconds / 60  # 转换为分钟

    def _estimate_data_volume(self, gaps: list[GapInfo], data_type: GapDataType) -> int:
        """估算数据量(MB)"""

        total_kb = 0

        params = self.estimation_params.get(data_type.value, self.estimation_params["stock"])

        for gap in gaps:
            total_kb += gap.gap_days * params["kb_per_trading_day"]

        return int(total_kb / 1024)  # 转换为MB

    def _apply_gate_strategy(
        self, gaps: list[GapInfo], estimated_time: float, estimated_volume: int
    ) -> tuple[GateDecision, str]:
        """Evaluate the gap set against gate thresholds."""

        gaps_count = len(gaps)
        if gaps_count >= self.gate_thresholds["max_gaps_block"]:
            return (
                GateDecision.BLOCK,
                f"Too many gaps ({gaps_count}), exceeds block threshold "
                f"{self.gate_thresholds['max_gaps_block']}",
            )

        if gaps_count >= self.gate_thresholds["max_gaps_warn"]:
            return (
                GateDecision.WARN,
                f"Large number of gaps ({gaps_count}), exceeds warn threshold "
                f"{self.gate_thresholds['max_gaps_warn']}",
            )

        if estimated_time >= self.gate_thresholds["max_time_block_minutes"]:
            return (
                GateDecision.BLOCK,
                f"Estimated download time {estimated_time:.1f} minutes, exceeds block threshold "
                f"{self.gate_thresholds['max_time_block_minutes']} minutes",
            )

        if estimated_time >= self.gate_thresholds["max_time_warn_minutes"]:
            return (
                GateDecision.WARN,
                f"Estimated download time {estimated_time:.1f} minutes, exceeds warn threshold "
                f"{self.gate_thresholds['max_time_warn_minutes']} minutes",
            )

        if estimated_volume >= self.gate_thresholds["max_volume_block_mb"]:
            return (
                GateDecision.BLOCK,
                f"Estimated download volume {estimated_volume}MB, exceeds block threshold "
                f"{self.gate_thresholds['max_volume_block_mb']}MB",
            )

        if estimated_volume >= self.gate_thresholds["max_volume_warn_mb"]:
            return (
                GateDecision.WARN,
                f"Estimated download volume {estimated_volume}MB, "
                f"exceeds warn threshold {self.gate_thresholds['max_volume_warn_mb']}MB",
            )

        max_gap_days = max((gap.gap_days for gap in gaps), default=0)
        if max_gap_days >= self.gate_thresholds["max_symbol_gap_days_block"]:
            return (
                GateDecision.BLOCK,
                f"Single symbol gap spans {max_gap_days} days, "
                f"exceeds block threshold {self.gate_thresholds['max_symbol_gap_days_block']}",
            )

        if max_gap_days >= self.gate_thresholds["max_symbol_gap_days_warn"]:
            return (
                GateDecision.WARN,
                f"Single symbol gap spans {max_gap_days} days, "
                f"exceeds warn threshold {self.gate_thresholds['max_symbol_gap_days_warn']}",
            )

        return GateDecision.PASS, "Gate policy passed"

    def _generate_diagnosis(
        self,
        target_symbols: list[str],
        gaps: list[GapInfo],
        data_type: GapDataType,
        use_full_market: bool,
    ) -> dict[str, Any]:
        """Summarise analysis outcome for UI/monitoring."""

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

    def _diagnose_empty_stock_pool(
        self, data_type: GapDataType, use_full_market: bool
    ) -> dict[str, Any]:
        """Explain why the target symbol universe is empty."""

        diagnosis = {
            "status": "warning",
            "message": "Symbol universe is empty; gap analysis cannot proceed",
            "suggestions": [],
        }

        stock_basic_dir = self.data_root / "stock" / "basic"
        has_local_files = stock_basic_dir.exists() and any(stock_basic_dir.glob("*.csv"))

        if not has_local_files:
            diagnosis["message"] += ". Local stock-basic files are missing"
            diagnosis["suggestions"].extend(
                [
                    "1. In the data management page run 'Bulk Update -> Stock Basic Information'",
                    "2. Verify upstream data sources (Tushare / AKShare) are reachable",
                    "3. Confirm DataLoader configuration is correct",
                ]
            )
        else:
            diagnosis["message"] += ". Local files exist but may be malformed"
            diagnosis["suggestions"].extend(
                [
                    "1. Inspect local stock-basic files for format/content issues",
                    "2. Re-download stock-basic information",
                    "3. Review StockPoolManager filters to ensure they are not too strict",
                ]
            )

        if not use_full_market and data_type == GapDataType.STOCK:
            diagnosis["suggestions"].append("4. Enable full-market mode to avoid over-filtering")

        return diagnosis

    def _generate_cache_key(
        self,
        symbols: list[str] | None,
        data_type: GapDataType,
        use_full_market: bool,
        baseline_summary_hash: str | None = None,
    ) -> str:
        """Generate cache key for gap-analysis results."""

        catalog_digest = None
        try:
            snapshot = self.catalog_service.get_current_snapshot()
            if snapshot:
                catalog_digest = getattr(snapshot, "snapshot_digest", None)
        except Exception as exc:
            self.logger.debug(f"Unable to obtain catalog snapshot digest: {exc}")

        try:
            manager = get_cache_key_manager(namespace="gap_analysis")
            parts: list[str] = [data_type.value, "full" if use_full_market else "filtered"]

            if symbols:
                symbols_hash = hashlib.sha256("|".join(sorted(symbols)).encode()).hexdigest()[:12]
                parts.append(f"symbols_{symbols_hash}")
            else:
                parts.append("symbols_none")

            parts.append(f"baseline_{baseline_summary_hash or 'none'}")

            if catalog_digest:
                parts.append(f"catalog_{catalog_digest}")

            return manager.generate_key(*parts, prefix="gap")
        except Exception as exc:
            self.logger.warning(
                "Unified cache key generation failed, falling back to legacy format: %s",
                exc,
            )
            return self._generate_legacy_cache_key(
                symbols, data_type, use_full_market, baseline_summary_hash
            )

    def _generate_legacy_cache_key(
        self,
        symbols: list[str] | None,
        data_type: GapDataType,
        use_full_market: bool,
        baseline_summary_hash: str | None = None,
    ) -> str:
        """Generate legacy cache key for compatibility."""

        if symbols:
            sorted_symbols = sorted(symbols)
            symbols_hash = hashlib.sha256("|".join(sorted_symbols).encode()).hexdigest()[:8]
            symbols_key = f"custom_{len(symbols)}_{symbols_hash}"
        else:
            symbols_key = "full" if use_full_market else "filtered"

        key_components = [
            "gap_analysis_legacy",
            data_type.value,
            symbols_key,
            baseline_summary_hash or "no_baseline",
        ]

        cache_key = ":".join(key_components)

        if len(cache_key) > 200:
            key_hash = hashlib.sha256(cache_key.encode()).hexdigest()[:16]
            cache_key = f"gap_analysis_legacy:{data_type.value}:compressed_{key_hash}"

        return cache_key

    def _generate_baseline_summary_hash(self, baseline: DataBaseline | None) -> str | None:
        """
        生成基线数据摘要哈希

        Args:
            baseline: 基线数据

        Returns:
            str | None: 基线数据摘要哈希(12位)，如果baseline为None则返回None
        """

        if baseline is None:
            return None

        try:
            # 获取基线数据摘要

            summary = self.data_baseline_service.get_baseline_summary(baseline)

            # 提取关键字段

            key_fields = {
                "data_type": summary["data_type"],
                "total_stocks": summary["total_stocks"],
                "active_stocks": summary["active_stocks"],
                "total_trading_days": summary["total_trading_days"],
                "expected_records": summary["expected_records"],
                "start_date": summary["start_date"],
                "end_date": summary["end_date"],
            }

            # 生成摘要字符串

            summary_str = "|".join(f"{k}:{v}" for k, v in sorted(key_fields.items()))

            return hashlib.sha256(summary_str.encode()).hexdigest()[:12]

        except Exception as e:
            self.logger.warning(f"生成基线数据摘要哈希失败: {e}")

            return None

    def _get_cached_result(self, cache_key: str) -> GapAnalysisResult | None:
        """获取缓存结果"""
        if self.cache_manager:
            return self.cache_manager.get(cache_key)
        return None

    def _cache_result(self, cache_key: str, result: GapAnalysisResult) -> None:
        """缓存结果"""
        if self.cache_manager:
            self.cache_manager.set(cache_key, result)

    def _log_gap_analysis_audit(self, result: GapAnalysisResult, trace_id: str) -> None:
        """记录缺口分析审计日志"""
        audit_logger.log(
            stage="rebalance_signals",
            event="gap_analysis_complete",
            data={
                "before": {"total_symbols": result.total_symbols, "analysis_requested": True},
                "after": {
                    "total_gaps": result.total_gaps,
                    "estimated_time_minutes": result.estimated_time_minutes,
                    "estimated_volume_mb": result.estimated_volume_mb,
                    "gate_decision": result.gate_decision.value,
                    "cache_hit": result.cache_hit,
                },
                "parameters": {
                    "data_type": result.data_type,
                    "gate_message": result.gate_message,
                    "diagnosis_status": result.diagnosis.get("status"),
                    "standardized_contract": {
                        "fund_data_organization": self.fund_data_organization,
                        "full_market_lookback_years": self.full_market_lookback_years,
                    },
                },
            },
            trace_id=trace_id,
        )

    def _convert_to_baseline_data_type(self, data_type: GapDataType, trace_id: str) -> str:
        """将GapDataType转换为BaselineDataType字符串"""
        type_mapping = {
            GapDataType.STOCK: "stock_daily",
            GapDataType.FUND_DATA: "fund_data",
            GapDataType.INDEX_DAILY: "index_daily",
            GapDataType.STOCK_TECHNICAL: "stock_technical",
            GapDataType.STOCK_FUNDAMENTAL: "stock_fundamental",
        }
        return type_mapping.get(data_type, "stock_daily")

    def _check_metadata_integrity(
        self, symbols: list[str], data_type: GapDataType, trace_id: str
    ) -> dict[str, Any]:
        """检查元数据完整性"""
        # 简化实现，实际项目中需要根据具体需求实现
        return {
            "status": "unknown",
            "message": "元数据完整性检查未实现",
        }

    def analyze_all_data_types(
        self,
        symbols: list[str] | None = None,
        data_types: list[GapDataType] | None = None,
        use_full_market: bool = True,
        force_refresh: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, GapAnalysisResult]:
        """
        分析所有数据类型的缺口

        用于UI界面，批量分析多种数据类型的缺口

        Args:
            symbols: 股票代码列表，如果为None则使用use_full_market参数
            data_types: 数据类型列表，如果为None则使用默认类型
            use_full_market: 是否使用全市场数据
            force_refresh: 是否强制刷新，忽略缓存
            trace_id: 追踪ID，如果为None则自动生成

        Returns:
            Dict[str, GapAnalysisResult]: 各数据类型的分析结果
        """

        if trace_id is None:
            trace_id = generate_trace_id()

        analysis_start_time = datetime.now()

        self._ensure_dependency_health(trace_id, force_refresh=force_refresh)

        # 默认数据类型

        if data_types is None:
            data_types = [GapDataType.STOCK, GapDataType.FUND_DATA, GapDataType.INDEX_DAILY]

        results = {}

        try:
            # 记录开始日志

            audit_logger.log(
                stage="rebalance_signals",
                event="analyze_all_data_types_start",
                data={
                    "data_types": [dt.value for dt in data_types],
                    "symbols_count": len(symbols) if symbols else 0,
                    "use_full_market": use_full_market,
                    "force_refresh": force_refresh,
                },
                trace_id=trace_id,
            )

            # 逐个分析各数据类型

            for data_type in data_types:
                try:
                    self.logger.info(f"开始分析数据类型: {data_type.value}")

                    # 执行缺口分析

                    result = self.analyze_gaps(
                        symbols=symbols,
                        data_type=data_type,
                        use_full_market=use_full_market,
                        force_refresh=force_refresh,
                        trace_id=trace_id,
                    )

                    results[data_type.value] = result

                    self.logger.info(
                        f"数据类型 {data_type.value} 分析完成: "
                        f"股票数{result.total_symbols}, 缺口数{result.total_gaps}, "
                        f"Gate={result.gate_decision.value}"
                    )

                except Exception as e:
                    # 记录单个数据类型分析错误

                    error_msg = f"数据类型 {data_type.value} 分析失败: {str(e)}"

                    self.logger.error(error_msg)

                    # 返回错误结果

                    error_result = GapAnalysisResult(
                        data_type=data_type.value,
                        total_symbols=0,
                        total_gaps=0,
                        gaps=[],
                        estimated_time_minutes=0.0,
                        estimated_volume_mb=0,
                        gate_decision=GateDecision.BLOCK,
                        gate_message=f"分析失败: {str(e)}",
                        diagnosis={
                            "status": "error",
                            "message": error_msg,
                            "error_type": type(e).__name__,
                            "suggestions": [
                                "检查网络连接是否正常",
                                "确认数据源服务是否可用",
                                "联系技术支持",
                            ],
                        },
                        trace_id=trace_id,
                        analysis_timestamp=analysis_start_time.isoformat(),
                        cache_hit=False,
                    )

                    results[data_type.value] = error_result

            # 记录完成日志

            total_symbols = sum(r.total_symbols for r in results.values())

            total_gaps = sum(r.total_gaps for r in results.values())

            total_time = sum(r.estimated_time_minutes for r in results.values())

            total_volume = sum(r.estimated_volume_mb for r in results.values())

            audit_logger.log(
                stage="rebalance_signals",
                event="analyze_all_data_types_complete",
                data={
                    "before": {
                        "data_types_requested": [dt.value for dt in data_types],
                        "analysis_requested": True,
                    },
                    "after": {
                        "data_types_analyzed": list(results.keys()),
                        "total_symbols": total_symbols,
                        "total_gaps": total_gaps,
                        "total_estimated_time_minutes": total_time,
                        "total_estimated_volume_mb": total_volume,
                        "success_count": len(
                            [r for r in results.values() if r.gate_decision != GateDecision.BLOCK]
                        ),
                        "error_count": len(
                            [r for r in results.values() if r.gate_decision == GateDecision.BLOCK]
                        ),
                    },
                    "parameters": {
                        "symbols_count": len(symbols) if symbols else 0,
                        "use_full_market": use_full_market,
                        "force_refresh": force_refresh,
                        "analysis_duration_seconds": (
                            datetime.now() - analysis_start_time
                        ).total_seconds(),
                    },
                },
                trace_id=trace_id,
            )

            return results

        except Exception as e:
            # 系统级错误处理

            error_msg = f"批量分析失败: {str(e)}"

            self.logger.error(error_msg)

            audit_logger.log(
                stage="rebalance_signals",
                event="analyze_all_data_types_system_error",
                data={
                    "error": error_msg,
                    "error_type": type(e).__name__,
                    "data_types": [dt.value for dt in data_types],
                    "symbols_count": len(symbols) if symbols else 0,
                },
                trace_id=trace_id,
            )

            # 返回系统错误结果

            error_results = {}

            for data_type in data_types:
                error_results[data_type.value] = GapAnalysisResult(
                    data_type=data_type.value,
                    total_symbols=0,
                    total_gaps=0,
                    gaps=[],
                    estimated_time_minutes=0.0,
                    estimated_volume_mb=0,
                    gate_decision=GateDecision.BLOCK,
                    gate_message=f"系统错误: {str(e)}",
                    diagnosis={
                        "status": "system_error",
                        "message": error_msg,
                        "error_type": type(e).__name__,
                        "suggestions": [
                            "检查系统日志",
                            "联系技术支持",
                            "重启服务",
                        ],
                    },
                    trace_id=trace_id,
                    analysis_timestamp=analysis_start_time.isoformat(),
                    cache_hit=False,
                )

            return error_results

    def analyze_all_gaps(
        self,
        symbols: list[str] | None = None,
        data_types: list[GapDataType] | None = None,
        use_full_market: bool = True,
        force_refresh: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, GapAnalysisResult]:
        """analyze_all_data_types的别名方法

        用于向后兼容

        Args:
            symbols: 股票代码列表，如果为None则使用use_full_market参数
            data_types: 数据类型列表，如果为None则使用默认类型
            use_full_market: 是否使用全市场数据
            force_refresh: 是否强制刷新，忽略缓存
            trace_id: 追踪ID，如果为None则自动生成

        Returns:
            Dict[str, GapAnalysisResult]: 各数据类型的分析结果
        """

        return self.analyze_all_data_types(
            symbols=symbols,
            data_types=data_types,
            use_full_market=use_full_market,
            force_refresh=force_refresh,
            trace_id=trace_id,
        )


# 全局实例


_gap_analysis_service_instance = None


def get_gap_analysis_service() -> GapAnalysisService:
    """获取GapAnalysisService单例实例"""

    global _gap_analysis_service_instance

    if _gap_analysis_service_instance is None:
        _gap_analysis_service_instance = GapAnalysisService()

    return _gap_analysis_service_instance

    def clear_cache(self) -> None:
        """清除缓存"""

        if self.cache_manager:
            self.cache_manager.clear()

        audit_logger.log(
            stage="rebalance_signals",
            event="gap_analysis_cache_cleared",
            data={"message": "缺口分析缓存已清除"},
        )

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""

        if self.cache_manager:
            stats = self.cache_manager.get_stats()
            return stats if isinstance(stats, dict) else {}
        return {}
