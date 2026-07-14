"""
文件路径：zservices/data/gap_analysis/mixins/init_config_mixin.py
文件名：init_config_mixin.py
主要职责：GapAnalysisService 的 GapAnalysisInitConfigMixin（从原超大文件拆分）。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, cast

from zservices.trading.universe_resolver import UniverseResolver
from zservices.trading.calendar_service import CalendarSource, get_calendar_service

from share.types import DataType as GapDataType
from share.exceptions.core_exceptions import BusinessLogicError
from zinfra.persistence.data_consistency_manager import resolve_data_consistency_manager
from zinfra.persistence.cache_strategy_manager import resolve_cache_strategy_manager

from zservices.data.data_baseline_service import (
    DataBaselineServiceLike,
    resolve_data_baseline_service,
)
from zservices.data.gap_analysis.audit import audit_logger
from zservices.data.gap_analysis.mixins.cache_mixin import _CacheManagerLike
from zservices.data.gap_analysis.defaults import (
    _EstimationParams,
    _clone_default_estimation_params,
    _clone_default_gate_thresholds,
)
from zservices.data.gap_analysis.types import JsonDict


class GapAnalysisInitConfigMixin:
    universe_resolver: UniverseResolver | None
    data_baseline_service: DataBaselineServiceLike | None
    data_consistency_manager: object | None
    cache_manager: _CacheManagerLike | None
    metadata_manager: object | None
    # B2（元数据统一 SSOT）后：不再支持 legacy MetaManagerFactory。
    # 为避免脑裂，保留该字段名但固定为 None，方便旧调用点快速暴露问题（fail-fast）。
    meta_factory: object | None

    def __init__(
        self,
        name: str = "GapAnalysisService",
        config: JsonDict | None = None,
        data_baseline_service: DataBaselineServiceLike | None = None,
        **kwargs: object,
    ):
        """初始化缺口分析服务"""
        base_init = getattr(super(), "__init__", None)
        if callable(base_init):
            base_init(name=name, config=config)

        self._data_baseline_service = data_baseline_service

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

    if TYPE_CHECKING:
        config_manager: object

        def get_config_value(self, key: str, default: object = None) -> object: ...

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
            except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
                raw_data_dir = self.get_config_value("data_directory", "/app/trad_data/unified/raw")
                data_dir = raw_data_dir if isinstance(raw_data_dir, str | Path) else "/app/trad_data/unified/raw"
                self.data_root = Path(data_dir)
                self.logger.warning(f"PathManager初始化失败，使用默认路径: {self.data_root}, 错误: {e}")

            # legacy 元数据管理器（仅 fallback/诊断）
            self.meta_factory = None
            self.logger.info("✅ legacy MetaManagerFactory 已退役（B2）；gap analysis 使用 unified metadata SSOT")

            # unified metadata SSOT（优先读侧使用；legacy 仅作为 fallback）
            try:
                from zservices.data.core.metadata_manager import MetadataManager

                self.metadata_manager = MetadataManager(metadata_root=str(path_manager.get_data_dir("metadata")))
                self.logger.info("✅ MetadataManager(SSOT) 初始化成功")
            except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
                # B2：SSOT 是唯一元数据来源；不可用时必须 fail-fast，避免“看似可用但口径漂移”。
                self.metadata_manager = None
                raise BusinessLogicError(
                    "metadata_ssot_unavailable: GapAnalysisService requires unified metadata SSOT. "
                    f"error={e}. "
                    "建议先运行索引回填/校验："
                    "python tools/diagnostics/backfill_unified_metadata_ssot.py --sample-n 50 "
                    "或 recent check：python tools/diagnostics/unified_metadata_recent_consistency_check.py --recent-days 7"
                ) from e

            # StockPoolManager, DataBaselineService初始化
            try:
                self.universe_resolver = UniverseResolver(self.config_manager)
                self.logger.info("✅ UniverseResolver初始化成功")
            except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.warning(f"UniverseResolver初始化失败: {e}，将使用降级方案")
                self.universe_resolver = None

            # 数据基线服务
            try:
                self.data_baseline_service = resolve_data_baseline_service(owner=self)
                self.logger.info("✅ DataBaselineService初始化成功")
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.warning(f"DataBaselineService初始化失败: {e}")
                self.data_baseline_service = None

            # 数据一致性管理器
            try:
                self.data_consistency_manager = resolve_data_consistency_manager(owner=self)
                self.logger.info("✅ DataConsistencyManager初始化成功")
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.warning(f"DataConsistencyManager初始化失败: {e}")
                self.data_consistency_manager = None

            # 缓存管理器
            try:
                cache_strategy_manager = resolve_cache_strategy_manager(owner=self)
                self.cache_manager = cache_strategy_manager.get_cache_manager("data")
                self.logger.info("✅ CacheManager初始化成功")
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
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

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(f"❌ GapAnalysisService初始化失败: {e}")
            import traceback
            self.logger.error(f"初始化异常堆栈:\n{traceback.format_exc()}")
            raise

    def _load_standardized_contract(self) -> None:
        """加载标准化合约配置"""
        try:
            # 从配置中加载标准化合约
            contract_config = self.get_config_value("standardized_contract", {})
            self.standardized_contract = dict(contract_config) if isinstance(contract_config, Mapping) else {}
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning(f"Failed to load standardized contract: {e}")
            self.standardized_contract = {}

    def _load_gate_config(self) -> None:
        """加载Gate配置"""
        gate_config = self.get_config_value("gate_thresholds", {})
        base_thresholds = _clone_default_gate_thresholds()
        if isinstance(gate_config, Mapping):
            base_thresholds.update(dict(gate_config))
        self.gate_thresholds = base_thresholds

    def _load_estimation_params(self) -> None:
        """加载估算参数"""
        estimation_config = self.get_config_value("estimation_params", {})
        base_params = _clone_default_estimation_params()
        estimation_items = estimation_config.items() if isinstance(estimation_config, Mapping) else []
        for category, overrides in estimation_items:
            category_key = str(category)
            if isinstance(overrides, Mapping):
                existing = base_params.get(category, cast(_EstimationParams, {}))
                merged_dict = {**existing, **dict(overrides)}
                base_params[category_key] = cast(_EstimationParams, merged_dict)
            elif isinstance(overrides, (int, float)):
                # 兼容历史标量配置：视为 complexity_multiplier
                existing = base_params.get(category, cast(_EstimationParams, {}))
                merged_dict = {**existing, "complexity_multiplier": float(overrides)}
                base_params[category_key] = cast(_EstimationParams, merged_dict)
                self.logger.debug("estimation_params[%s] 标量覆盖为 complexity_multiplier=%s", category, overrides)
            else:
                # 非 dict/数值的覆盖保持默认值，避免无意义告警
                self.logger.debug(
                    "estimation_params[%s] 非法类型(%s)，保持默认值", category, type(overrides).__name__
                )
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
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            audit_logger.log(
                "dependency_health_check_failed",
                trace_id=trace_id,
                error=str(e),
            )
            raise BusinessLogicError(f"dependency health check failed: {e}") from e

    def _get_trading_days(self, start_date: str, end_date: str):  # noqa: ANN001
        """获取交易日并检测降级来源。

        若检测到历史工作日推断来源，直接抛出 BusinessLogicError（缺口分析需要精确日历）。
        """
        calendar_service = get_calendar_service()
        if hasattr(calendar_service, "get_trading_days"):
            result = calendar_service.get_trading_days(
                start_date=start_date,
                end_date=end_date,
            )
            source_value = getattr(getattr(result, "source", None), "value", getattr(result, "source", None))
            if str(source_value) == "workday_fallback":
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

        mm = getattr(self, "metadata_manager", None)
        if mm is None:
            raise BusinessLogicError("metadata_ssot_unavailable: can not preload metadata without MetadataManager")

        self.logger.info("开始预加载 unified metadata SSOT ...")
        success_count = 0
        failed_types = []

        for data_type in preload_types:
            try:
                # SSOT-only：只读 meta.json 进入内存缓存；不扫盘、不触发 legacy 刷新。
                mm.load(data_type)
                stats = mm.get_statistics(data_type) or {}
                self.logger.info(
                    f"✅ 预加载 {data_type.value} SSOT 成功: "
                    f"total_files={stats.get('total_files')}, latest={stats.get('latest_version_date') or stats.get('latest_date')}"
                )
                success_count += 1

            except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
                self.logger.warning(f"⚠️ 预加载 {data_type.value} 元数据失败: {e}")
                failed_types.append(data_type.value)

        self.logger.info(
            f"元数据预加载完成: 成功 {success_count}/{len(preload_types)} 个类型"
        )

        if failed_types:
            self.logger.warning(
                f"以下数据类型的元数据预加载失败: {', '.join(failed_types)}"
            )

    def _get_default_config(self) -> JsonDict:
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
