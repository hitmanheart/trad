#!/usr/bin/env python3
"""
GapAnalysisService - 统一缺口分析服务

设计目标：
1. 统一缺口分析逻辑，消除DataGapPlanner、UnifiedDataStatusService、UnifiedDataDownloader中的重复代码
2. 基于MetaManagerFactory架构，充分利用现有元数据管理能力
3. 提供标准化的统计口径和参数契约
4. 支持多种数据类型（股票、资金等）的统一缺口分析
5. 集成Gate策略，防止异常缺口数据影响系统稳定性
6. 完整的审计日志和可观察性

【重要】缺口数据统一来源要求：
- 本服务必须通过UnifiedDataAccessService获取数据
- 严禁直接访问文件系统或其他数据源
- 确保与系统统一数据访问架构保持一致

核心功能：
- 统一的缺口分析接口
- 基于MetaManager的快速状态检查
- 标准化的返回格式和统计口径
- 智能缓存和刷新策略
- Gate策略保护机制
- 完整的审计追踪
"""

import hashlib
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from cache.unified_cache_key_manager import get_cache_key_manager
from config.time_window_config import calculate_date_range
from core.audit import audit_logger, generate_trace_id
from core.base.unified_base_manager import UnifiedBaseManager
from core.config.data_type_compatibility import (
    compatible_data_access,
)
from core.config.unified_data_type_manager import unified_data_type_manager
from core.data.cache_strategy_manager import cache_strategy_manager
from core.data.data_consistency_manager import get_data_consistency_manager
from core.exceptions import ValidationError
from core.interfaces.data_catalog_service import IDataCatalogService
from core.interfaces.i_gap_analysis_service import (
    GapDataType,
    GapInfo,
    GateDecision,
    IGapAnalysisService,
    UnifiedGapAnalysisResult,
)
from services.data_baseline_service import (
    DataBaseline,
    DataType as BaselineDataType,
    get_data_baseline_service,
)
from services.universe_resolver import AssetType, UniverseResolver
from trad_data.metadata.manager_factory import MetaManagerFactory

# 移除TradingCalendar依赖，使用内部_get_trading_days方法


class GapAnalysisService(UnifiedBaseManager, IGapAnalysisService):
    """统一缺口分析服务

    基于MetaManagerFactory架构，提供统一的缺口分析能力：
    1. 替代DataGapPlanner中的重复逻辑
    2. 统一UnifiedDataStatusService和UnifiedDataDownloader的缺口计算
    3. 提供标准化的统计口径和参数契约
    4. 集成Gate策略保护机制
    """

    def _initialize(self, catalog_service: IDataCatalogService = None, **kwargs) -> None:
        """初始化GapAnalysisService

        Args:
            catalog_service: 数据目录服务实例（可选，支持依赖注入）
            **kwargs: 其他初始化参数
        """
        # 初始化数据根目录 - 使用PathManager确保路径一致性
        from config.path_manager import get_path_manager

        # 优先使用PathManager的路径配置，确保与系统其他组件一致
        try:
            path_manager = get_path_manager()
            self.data_root = path_manager.get_data_dir("raw")
        except Exception:
            # 降级到配置文件或默认路径
            self.data_root = Path(
                self.get_config_value("data_directory", "/app/data/trad_data/unified/raw")
            )

        # 初始化核心组件
        self.meta_factory = MetaManagerFactory()
        # 移除直接依赖StockPoolManager，统一通过DataBaselineService获取股票池数据
        # self.stock_pool_manager = StockPoolManager(self.config_manager)  # 已移除
        self.universe_resolver = UniverseResolver(self.config_manager)

        # 集成数据基准服务（统一股票池数据获取入口）
        self.data_baseline_service = get_data_baseline_service()

        # 数据口径管理器
        self.data_consistency_manager = get_data_consistency_manager()

        # 使用统一缓存策略管理器
        self.cache_manager = cache_strategy_manager.get_cache_manager("gap_analysis")

        # 统计口径标准化契约
        self._load_standardized_contract()

        # Gate策略配置
        self._load_gate_strategy_config()

        # 初始化Catalog服务 - 支持依赖注入
        if catalog_service is not None:
            self.catalog_service = catalog_service
            self.logger.info("使用注入的数据目录服务")
        else:
            # 向后兼容：使用适配器包装传统服务
            self._initialize_default_catalog_service()

    def _initialize_default_catalog_service(self) -> None:
        """初始化默认的目录服务（向后兼容）

        使用统一适配器替代传统CatalogService，支持渐进式迁移。
        """
        try:
            # 使用统一适配器（合并后的标准实现）
            from core.data.unified_catalog_adapter import create_unified_catalog_adapter

            self.catalog_service = create_unified_catalog_adapter()
            self.logger.info("使用统一目录服务适配器")

        except Exception as e:
            self.logger.error(f"初始化统一目录服务适配器失败: {e}")
            # Fallback到传统CatalogService
            try:
                from config.path_manager import get_path_manager
                from core.data.catalog_service import CatalogService

                path_manager = get_path_manager()
                self.catalog_service = CatalogService(path_manager)
                self.logger.warning("Fallback到传统CatalogService")
            except Exception as fallback_error:
                self.logger.error(f"Fallback目录服务初始化也失败: {fallback_error}")
                self.catalog_service = None

    def _load_standardized_contract(self) -> None:
        """加载统计口径标准化契约"""
        # 资金数据文件组织：交易日口径
        self.fund_data_organization = "trading_day"  # 用户确认：交易日口径

        # 全市场与近3年策略：从当前日期回溯3年内的所有交易日
        self.full_market_lookback_years = 3  # 用户确认：近3年定义

        # 数据类型配置
        self.fund_data_types = self.get_config_value(
            "fund_data.fund_data_types", ["margin", "block_trade", "moneyflow", "hsgt_flow"]
        )

        # 估算参数（基于历史经验优化）
        self.estimation_params = {
            "stock": {
                "kb_per_trading_day": 50,  # 股票数据：价格、成交量等基础数据
                "seconds_per_trading_day": 2,  # 下载时间估算
            },
            "fund": {
                "kb_per_trading_day": 200,  # 资金数据：融资融券、大宗交易、资金流向等
                "seconds_per_trading_day": 3,  # 资金数据下载相对较慢
            },
            "index": {
                "kb_per_trading_day": 30,  # 指数数据：开高低收成交量等，数据量较小
                "seconds_per_trading_day": 1,  # 指数数据下载最快
            },
        }

    def _load_gate_strategy_config(self) -> None:
        """加载Gate策略配置"""
        # Gate策略阈值（用户授权AI确定最佳策略）
        self.gate_thresholds = {
            # 缺口数量阈值
            "max_gaps_warn": self.get_config_value("gap_analysis.gate.max_gaps_warn", 1000),
            "max_gaps_block": self.get_config_value("gap_analysis.gate.max_gaps_block", 5000),
            # 估算时间阈值（分钟）
            "max_time_warn_minutes": self.get_config_value(
                "gap_analysis.gate.max_time_warn_minutes", 60
            ),
            "max_time_block_minutes": self.get_config_value(
                "gap_analysis.gate.max_time_block_minutes", 180
            ),
            # 估算数据量阈值（MB）
            "max_volume_warn_mb": self.get_config_value(
                "gap_analysis.gate.max_volume_warn_mb", 1024
            ),
            "max_volume_block_mb": self.get_config_value(
                "gap_analysis.gate.max_volume_block_mb", 5120
            ),
            # 单个标的缺口天数阈值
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
        data_type: GapDataType = GapDataType.STOCK_DAILY,
        use_full_market: bool = True,
        force_refresh: bool = False,
        trace_id: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> UnifiedGapAnalysisResult:
        """统一的缺口分析接口

        Args:
            symbols: 指定的标的代码列表，None时根据use_full_market决定范围
            data_type: 数据类型，支持新旧键名 (FUND_DATA/FUND, STOCK等)
            use_full_market: 是否使用全市场数据（仅对股票数据有效，资金数据始终全市场）
            force_refresh: 是否强制刷新，忽略缓存
            trace_id: 追踪ID，用于审计日志贯通

        Returns:
            UnifiedGapAnalysisResult: 标准化的缺口分析结果
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        analysis_start_time = datetime.now()

        try:
            # 验证日期范围参数
            if start_date and end_date:
                try:
                    start_date_obj = datetime.strptime(start_date, "%Y-%m-%d").date()
                    end_date_obj = datetime.strptime(end_date, "%Y-%m-%d").date()
                    if start_date_obj > end_date_obj:
                        raise ValidationError("开始日期不能晚于结束日期")
                except ValueError as e:
                    raise ValidationError(f"日期格式无效: {str(e)}") from e

            # 入口Guard校验
            self._validate_input_parameters(symbols, data_type, use_full_market)

            # 特殊处理：空symbols列表返回空结果
            if symbols is not None and len(symbols) == 0:
                result = UnifiedGapAnalysisResult(
                    data_type=data_type.value,
                    total_symbols=0,
                    total_gaps=0,
                    gaps=[],
                    estimated_time_minutes=0.0,
                    estimated_volume_mb=0.0,
                    gate_decision=GateDecision.PASS,
                    gate_message="无需分析：标的列表为空",
                    diagnosis={
                        "status": "success",
                        "message": "标的列表为空，无需进行缺口分析",
                        "suggestions": [],
                    },
                    trace_id=trace_id,
                    analysis_timestamp=analysis_start_time.isoformat(),
                    cache_hit=False,
                )

                # 记录审计日志
                self._log_gap_analysis_audit(result, trace_id)

                return result

            # 获取基准数据用于缓存键生成
            baseline = None
            baseline_summary_hash = None

            try:
                # 为缓存键生成获取基准摘要哈希
                if data_type in [
                    GapDataType.STOCK_DAILY,
                    GapDataType.FUND_DATA,
                    GapDataType.INDEX_DAILY,
                ]:
                    baseline_data_type_str = self._convert_to_baseline_data_type(
                        data_type, trace_id
                    )

                    # 将字符串转换回BaselineDataType枚举
                    baseline_data_type = BaselineDataType(baseline_data_type_str)

                    # 使用配置化的时间窗口获取基准摘要（仅用于缓存键）
                    end_date = datetime.now().date()
                    try:
                        # 使用配置化的时间窗口（默认7天用于基准摘要）
                        start_date_str, end_date_str = calculate_date_range(
                            end_date=end_date, data_type="baseline_summary"
                        )

                        # 验证日期范围有效性
                        if start_date_str and end_date_str:
                            start_date_obj = datetime.strptime(start_date_str, "%Y-%m-%d").date()
                            end_date_obj = datetime.strptime(end_date_str, "%Y-%m-%d").date()
                            if start_date_obj > end_date_obj:
                                raise ValidationError("开始日期不能晚于结束日期")

                        self.logger.info(
                            f"使用配置化时间窗口获取基准摘要: {start_date_str} to {end_date_str}"
                        )
                    except Exception as e:
                        # 向后兼容：配置加载失败时使用默认值
                        start_date_fallback = end_date - timedelta(days=7)
                        start_date_str = start_date_fallback.strftime("%Y-%m-%d")
                        end_date_str = end_date.strftime("%Y-%m-%d")
                        self.logger.warning(f"配置化时间窗口加载失败，使用默认7天窗口: {e}")

                    baseline = self.data_baseline_service.calculate_baseline(
                        data_type=baseline_data_type,
                        start_date=start_date_str,
                        end_date=end_date_str,
                        include_delisted=True,
                        include_suspended=True,
                        trace_id=trace_id,
                    )

                    baseline_summary_hash = self._generate_baseline_summary_hash(baseline)

            except Exception as e:
                self.logger.warning(f"获取基准摘要哈希失败: {e}，使用默认缓存键")
                baseline_summary_hash = None

            # 检查缓存（使用包含基准摘要哈希的缓存键）
            cache_key = self._generate_cache_key(
                symbols, data_type, use_full_market, baseline_summary_hash
            )

            if not force_refresh:
                cached_result = self._get_cached_result(cache_key)
                if cached_result:
                    cached_result.cache_hit = True

                    # 记录缓存命中审计日志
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

            # 获取目标标的列表
            target_symbols = self._resolve_target_symbols(symbols, data_type, use_full_market)

            # 元数据完整性检查
            metadata_integrity = self._check_metadata_integrity(
                symbols=target_symbols, data_type=data_type, trace_id=trace_id
            )

            # 执行缺口分析
            gaps = self._analyze_gaps_for_symbols(
                target_symbols, data_type, trace_id, use_full_market
            )

            # 检查gaps是否为UnifiedGapAnalysisResult类型
            if isinstance(gaps, UnifiedGapAnalysisResult):
                return gaps

            # 计算估算指标
            estimated_time = self._estimate_download_time(gaps, data_type)
            estimated_volume = self._estimate_data_volume(gaps, data_type)

            # Gate策略检查
            gate_decision, gate_message = self._apply_gate_strategy(
                gaps, estimated_time, estimated_volume
            )

            # 根据Gate决策调整结果
            if gate_decision == GateDecision.WARN:
                gaps = self._apply_warn_degradation(gaps)
            elif gate_decision == GateDecision.BLOCK:
                gaps = []  # 阻断时清空缺口

            # 生成诊断信息（包含元数据完整性检查结果）
            diagnosis = self._generate_diagnosis(target_symbols, gaps, data_type, use_full_market)
            diagnosis["metadata_integrity"] = metadata_integrity

            # 构建结果
            result = UnifiedGapAnalysisResult(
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

            # 记录缓存存储审计日志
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

            # 记录审计日志
            self._log_gap_analysis_audit(result, trace_id)

            return result

        except ValueError as e:
            # 股票基础信息获取失败的特定处理
            error_msg = str(e)
            self.logger.error(f"缺口分析失败: {error_msg}")

            # 记录错误审计日志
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

            # 返回错误状态的结果，而不是抛出异常
            return UnifiedGapAnalysisResult(
                data_type=data_type.value,
                total_symbols=0,
                total_gaps=0,
                gaps=[],
                estimated_time_minutes=0.0,
                estimated_volume_mb=0.0,
                gate_decision=GateDecision.BLOCK,
                gate_message=f"股票基础信息获取失败: {error_msg}",
                diagnosis={
                    "status": "error",
                    "message": error_msg,
                    "suggestions": [
                        "检查数据源配置是否正确",
                        "确认网络连接正常",
                        "检查tushare token是否有效",
                        "尝试重启数据服务",
                    ],
                },
                trace_id=trace_id,
                analysis_timestamp=analysis_start_time.isoformat(),
                cache_hit=False,
            )

        except ValidationError:
            # ValidationError需要直接抛出，不进行处理
            raise
        except Exception as e:
            # 其他异常的处理
            error_msg = str(e)
            self.logger.error(f"缺口分析发生未预期异常: {error_msg}")

            # 记录错误审计日志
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

            # 返回错误状态的结果，而不是抛出异常
            return UnifiedGapAnalysisResult(
                data_type=data_type.value,
                total_symbols=0,
                total_gaps=0,
                gaps=[],
                estimated_time_minutes=0.0,
                estimated_volume_mb=0.0,
                gate_decision=GateDecision.BLOCK,
                gate_message=f"缺口分析发生异常: {error_msg}",
                diagnosis={
                    "status": "error",
                    "message": error_msg,
                    "error_type": type(e).__name__,
                    "suggestions": [
                        "检查系统日志获取详细错误信息",
                        "确认相关服务运行正常",
                        "检查数据源连接状态",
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
        """入口Guard校验"""
        if symbols is not None and not isinstance(symbols, list):
            raise ValueError("symbols参数必须是列表类型或None")

        # 空symbols列表不再抛出异常，而是在后续处理中返回None
        # if symbols is not None and len(symbols) == 0:
        #     raise ValueError("symbols列表不能为空，请传入None使用默认股票池")

        if not isinstance(data_type, GapDataType):
            raise ValueError(f"不支持的数据类型: {data_type}")

    def _resolve_target_symbols(
        self, symbols: list[str] | None, data_type: GapDataType, use_full_market: bool
    ) -> list[str]:
        """解析目标标的列表（集成UniverseResolver统一处理）"""
        if symbols is not None:
            return symbols

        try:
            # 根据数据类型获取标的列表
            if data_type == GapDataType.STOCK_DAILY:
                # 股票数据：根据use_full_market参数决定范围
                if use_full_market:
                    # 全市场A股（含ST、退市整理期）
                    return self.universe_resolver.get_symbols_by_type(
                        AssetType.STOCK, include_st=True, include_delisted=True
                    )
                else:
                    # 过滤后的股票池（排除ST和退市股票）
                    return self.universe_resolver.get_symbols_by_type(
                        AssetType.STOCK, include_st=False, include_delisted=False
                    )

            elif data_type == GapDataType.FUND_DATA:
                # 资金数据始终使用全市场A股数据，优先复用DataBaselineService的股票池缓存
                try:
                    # 通过DataBaselineService获取缓存的股票池，避免重复网络请求
                    baseline_data_type = BaselineDataType.FUND_DATA
                    from datetime import datetime, timedelta

                    end_date = datetime.now().date()
                    start_date = end_date - timedelta(days=7)  # 近7天基准足够获取股票池

                    baseline = self.data_baseline_service.calculate_baseline(
                        data_type=baseline_data_type,
                        start_date=start_date.strftime("%Y-%m-%d"),
                        end_date=end_date.strftime("%Y-%m-%d"),
                        include_delisted=True,
                        include_suspended=True,
                    )

                    if baseline and baseline.stock_details:
                        self.logger.info(
                            f"资金数据复用DataBaselineService股票池: "
                            f"{len(baseline.stock_details)} 只股票"
                        )
                        return list(baseline.stock_details.keys())
                    else:
                        # 降级到UniverseResolver
                        self.logger.warning("DataBaselineService股票池为空，降级到UniverseResolver")
                        return self.universe_resolver.get_symbols_by_type(
                            AssetType.STOCK, include_st=True, include_delisted=True
                        )
                except Exception as e:
                    self.logger.warning(
                        f"复用DataBaselineService股票池失败: {e}，降级到UniverseResolver"
                    )
                    # 降级到原有逻辑
                    return self.universe_resolver.get_symbols_by_type(
                        AssetType.STOCK, include_st=True, include_delisted=True
                    )

            elif data_type == GapDataType.INDEX_DAILY:
                # 指数数据：获取大盘指数列表
                return self.universe_resolver.get_symbols_by_type(AssetType.INDEX)

            elif data_type in [GapDataType.STOCK_TECHNICAL, GapDataType.STOCK_FUNDAMENTAL]:
                # 技术指标数据：使用股票池，但返回指标类型作为"标的"
                indicator_types = {
                    GapDataType.STOCK_TECHNICAL: "technical",
                    GapDataType.STOCK_FUNDAMENTAL: "fundamental",
                }
                # 对于指标数据，返回指标类型列表而不是股票代码
                return list(indicator_types.values())

            else:
                self.logger.warning(f"不支持的数据类型: {data_type}")
                return []

        except ValueError as e:
            # 股票基础信息获取失败的特定异常，直接向上传播
            self.logger.error(f"股票基础信息获取失败: {e}")
            raise e
        except Exception as e:
            self.logger.error(f"解析目标标的列表失败: {e}")
            # 其他异常：降级到通过DataBaselineService获取股票池数据
            if data_type in [GapDataType.STOCK_DAILY, GapDataType.FUND_DATA]:
                try:
                    # 使用DataBaselineService获取股票池数据，避免重复获取
                    # 生成新的trace_id用于审计日志
                    fallback_trace_id = generate_trace_id()
                    baseline_data_type_str = self._convert_to_baseline_data_type(
                        data_type, fallback_trace_id
                    )

                    # 将字符串转换回BaselineDataType枚举
                    baseline_data_type = BaselineDataType(baseline_data_type_str)

                    # 获取近期基准数据以获取股票池
                    from datetime import datetime, timedelta

                    end_date = datetime.now().date()
                    start_date = end_date - timedelta(days=30)  # 近30天基准
                    baseline = self.data_baseline_service.calculate_baseline(
                        data_type=baseline_data_type,
                        start_date=start_date.strftime("%Y-%m-%d"),
                        end_date=end_date.strftime("%Y-%m-%d"),
                        include_delisted=True,
                        include_suspended=True,
                    )
                    return list(baseline.stock_details.keys()) if baseline.stock_details else []
                except Exception as baseline_error:
                    self.logger.error(f"通过DataBaselineService获取股票池失败: {baseline_error}")
                    return []
            else:
                return []

    def _analyze_gaps_for_symbols(
        self,
        symbols: list[str],
        data_type: GapDataType,
        trace_id: str,
        use_full_market: bool = True,
    ) -> list[GapInfo]:
        """为指定标的列表分析缺口（集成DataBaselineService提供准确基准）"""
        if not symbols:
            return []

        gaps = []

        # 获取全局分析时间窗口（近3年）
        global_end_date = datetime.now().date()
        global_start_date = global_end_date - timedelta(days=self.full_market_lookback_years * 365)

        try:
            # 使用DataBaselineService计算数据基准
            baseline_data_type_str = self._convert_to_baseline_data_type(data_type, trace_id)

            # 将字符串转换回BaselineDataType枚举
            baseline_data_type = BaselineDataType(baseline_data_type_str)

            baseline = self.data_baseline_service.calculate_baseline(
                data_type=baseline_data_type,
                start_date=global_start_date.strftime("%Y-%m-%d"),
                end_date=global_end_date.strftime("%Y-%m-%d"),
                include_delisted=True,  # 包含退市股票以获得完整基准
                include_suspended=True,  # 包含停牌股票
            )

            # 记录基准计算审计日志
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

        except Exception as e:
            self.logger.error(f"数据基准计算失败: {e}")
            # 记录审计日志
            audit_logger.log(
                stage="gap_analysis_unified",
                event="baseline_calculation_failed",
                data={
                    "error": str(e),
                    "data_type": data_type.value,
                    "symbols_count": len(symbols) if symbols else 0,
                },
                trace_id=trace_id,
            )
            # 降级到传统模式进行缺口分析
            self.logger.warning(f"基准计算失败，降级到传统模式: {e}")
            trading_days = self._get_trading_days(
                global_start_date.strftime("%Y-%m-%d"), global_end_date.strftime("%Y-%m-%d")
            )
            gaps = self._analyze_gaps_legacy_mode(symbols, data_type, trading_days, trace_id)

            # 构建降级模式的结果
            diagnosis = {
                "status": "warning",
                "message": f"降级模式：基准计算失败，使用传统缺口分析。发现{len(gaps)}个缺口",
                "fallback_reason": str(e),
                "suggestions": [
                    "检查DataBaselineService服务状态",
                    "确认数据源连接正常",
                    "降级模式结果可能不够精确，建议修复基准服务后重新分析",
                ],
            }

            result = UnifiedGapAnalysisResult(
                data_type=data_type.value,
                total_symbols=len(symbols),
                total_gaps=len(gaps),
                gaps=gaps,
                estimated_time_minutes=0.0,
                estimated_volume_mb=0.0,
                gate_decision=GateDecision.PASS,
                gate_message="降级模式：基准服务不可用，使用传统分析",
                diagnosis=diagnosis,
                trace_id=trace_id,
                analysis_timestamp=datetime.now().isoformat(),
                cache_hit=False,
            )

            # 记录审计日志
            self._log_gap_analysis_audit(result, trace_id)

            return result

        # 使用统一的基准数据进行缺口分析
        return self._analyze_gaps_with_unified_baseline(
            symbols, baseline_data_type, baseline, trace_id, use_full_market
        )

    def _convert_to_baseline_data_type(
        self, gap_data_type: GapDataType, trace_id: str | None = None
    ) -> str:
        """转换缺口分析数据类型到基准服务数据类型

        Args:
            gap_data_type: 缺口分析数据类型
            trace_id: 追踪ID，用于审计日志串联

        Returns:
            基准服务数据类型的字符串值
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        # 使用数据口径管理器进行类型转换和一致性验证
        try:
            result = self.data_consistency_manager.convert_gap_to_baseline_type(gap_data_type)

            # 验证转换结果的一致性
            consistency_check = self.data_consistency_manager.validate_type_consistency(
                source_type=gap_data_type,
                target_type=result,
                service_pair=("gap_analysis", "data_baseline"),
            )

            # 记录数据类型转换审计日志
            audit_logger.log(
                stage="type_conversion",
                event="gap_to_baseline_type",
                data={
                    "input_type": gap_data_type.name if gap_data_type else None,
                    "result_type": result,
                    "consistency_level": consistency_check.level.value,
                    "consistency_valid": consistency_check.is_valid,
                    "consistency_message": consistency_check.message,
                },
                trace_id=trace_id,
            )

            return result

        except Exception as e:
            # 降级到原有映射逻辑
            self.logger.warning(f"数据口径管理器转换失败，降级到原有逻辑: {e}")

            mapping = {
                GapDataType.STOCK_DAILY: "stock",
                GapDataType.STOCK_DAILY: "stock_daily",
                GapDataType.FUND_DATA: "fund_data",
                GapDataType.INDEX_DAILY: "index_daily",
            }

            result = mapping.get(gap_data_type, "stock")

            # 记录降级审计日志
            audit_logger.log(
                stage="type_conversion",
                event="gap_to_baseline_type_fallback",
                data={
                    "input_type": gap_data_type.name if gap_data_type else None,
                    "result_type": result,
                    "fallback_reason": str(e),
                    "mapping_used": gap_data_type in mapping,
                },
                trace_id=trace_id,
            )

            return result

    # 注意：_convert_gap_to_catalog_data_type方法已移除
    # 现在直接使用unified_type_manager.get_catalog_string(data_type)

    def _check_metadata_integrity(
        self,
        symbols: list[str],
        data_type: GapDataType,
        start_date: str | None = None,
        end_date: str | None = None,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """检查元数据完整性

        Args:
            symbols: 标的代码列表
            data_type: 数据类型
            start_date: 开始日期（可选）
            end_date: 结束日期（可选）
            trace_id: 追踪ID

        Returns:
            Dict: 元数据完整性检查结果
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        start_time = datetime.now()

        # 检查缓存
        cache_key = f"metadata_integrity_{data_type.name}_{len(symbols)}_{start_date}_{end_date}"
        if hasattr(self, "_metadata_cache") and cache_key in self._metadata_cache:
            cached_result = self._metadata_cache[cache_key].copy()
            cached_result["cache_hit"] = True
            return cached_result

        result = {
            "status": "success",  # 添加status字段
            "is_valid": True,
            "total_symbols": len(symbols),
            "valid_symbols": [],
            "invalid_symbols": [],
            "valid_count": 0,
            "invalid_count": 0,
            "symbol_status": {},
            "error": None,
            "fallback_mode": False,
            "cache_hit": False,
            "execution_time_seconds": 0.0,
        }

        try:
            # 获取元数据管理器
            meta_manager = self.meta_factory.get_manager(data_type)

            # 获取可用标的列表
            available_symbols = set(meta_manager.get_available_symbols())

            # 获取日期范围信息
            date_ranges = meta_manager.get_date_range()

            # 检查每个标的的元数据完整性
            for symbol in symbols:
                symbol_status = {
                    "has_metadata": symbol in available_symbols,
                    "date_range_valid": True,
                    "date_coverage_valid": True,
                }

                if symbol in available_symbols:
                    # 检查日期范围有效性
                    if symbol in date_ranges:
                        symbol_range = date_ranges[symbol]
                        if (
                            not symbol_range
                            or not symbol_range.get("start")
                            or not symbol_range.get("end")
                        ):
                            symbol_status["date_range_valid"] = False

                        # 检查日期覆盖（如果指定了日期范围）
                        if start_date and end_date and hasattr(meta_manager, "check_date_coverage"):
                            coverage_result = meta_manager.check_date_coverage()
                            symbol_status["date_coverage_valid"] = coverage_result.get(
                                symbol, False
                            )
                    else:
                        symbol_status["date_range_valid"] = False

                # 更新统计
                if all(symbol_status.values()):
                    result["valid_symbols"].append(symbol)
                    result["valid_count"] += 1
                else:
                    result["invalid_symbols"].append(symbol)
                    result["invalid_count"] += 1
                    result["is_valid"] = False

                result["symbol_status"][symbol] = symbol_status

            # 根据结果设置状态
            if result["invalid_count"] == 0:
                result["status"] = "success"
            elif result["valid_count"] > 0:
                result["status"] = "partial_invalid"
            else:
                result["status"] = "all_invalid"

        except Exception as e:
            self.logger.warning(f"元数据完整性检查失败，进入降级模式: {e}")
            result["error"] = str(e)
            result["fallback_mode"] = True
            result["is_valid"] = False

            # 降级模式：假设所有标的都有效
            for symbol in symbols:
                result["symbol_status"][symbol] = {
                    "has_metadata": True,
                    "date_range_valid": True,
                    "date_coverage_valid": True,
                }
                result["valid_symbols"].append(symbol)
                result["valid_count"] += 1
            result["status"] = "error"
            result["fallback_used"] = True

        # 计算执行时间
        end_time = datetime.now()
        result["execution_time_seconds"] = (end_time - start_time).total_seconds()
        result["check_duration_ms"] = result["execution_time_seconds"] * 1000

        # 缓存结果
        if not hasattr(self, "_metadata_cache"):
            self._metadata_cache = {}
        self._metadata_cache[cache_key] = result.copy()

        # 记录审计日志
        audit_logger.log(
            stage="metadata_integrity_check",
            event="check_completed",
            data={
                "data_type": data_type.name,
                "total_symbols": result["total_symbols"],
                "valid_symbols": result["valid_symbols"],
                "invalid_symbols": result["invalid_symbols"],
                "is_valid": result["is_valid"],
                "execution_time_seconds": result["execution_time_seconds"],
                "fallback_mode": result["fallback_mode"],
            },
            trace_id=trace_id,
        )

        return result

    def _analyze_gaps_with_unified_baseline(
        self,
        symbols: list[str],
        data_type: GapDataType,
        baseline: DataBaseline,
        trace_id: str,
        use_full_market: bool = True,
    ) -> UnifiedGapAnalysisResult:
        """使用统一基准数据进行缺口分析

        基于DataBaselineService提供的股票生命周期管理，进行统一的缺口计算。
        股票的停牌、退市、新上市等状态已在基准数据构建时充分考虑，
        缺口计算只需基于已经设计好的基准数据进行。
        """
        gaps = []

        # 使用MetaManager进行快速状态检查
        # meta_manager = self.meta_factory.get_manager(data_type.value)

        # 只分析在基准数据中有记录的股票
        valid_symbols = [s for s in symbols if s in baseline.stock_details]

        audit_logger.log(
            stage="gap_analysis_unified",
            event="baseline_filtering",
            data={
                "requested_symbols": len(symbols),
                "valid_symbols": len(valid_symbols),
                "filtered_out": len(symbols) - len(valid_symbols),
                "data_type": data_type.value,
            },
            trace_id=trace_id,
        )

        for symbol in valid_symbols:
            try:
                stock_detail = baseline.stock_details[symbol]
                lifecycle = stock_detail["lifecycle"]
                expected_records = stock_detail["expected_records"]
                active_trading_days = stock_detail["active_trading_days"]

                # 如果该股票在分析期间无预期记录，跳过
                if expected_records == 0 or active_trading_days == 0:
                    self.logger.debug(
                        f"标的{symbol}在分析期间无预期记录 "
                        f"(expected={expected_records}, active_days={active_trading_days})，跳过"
                    )
                    continue

                # 获取实际数据覆盖状态（传入lifecycle用于资产信息）
                actual_coverage = self._get_actual_data_coverage(symbol, data_type, lifecycle)

                # 基于基准数据和实际覆盖计算缺口
                symbol_gaps = self._calculate_unified_gaps(
                    symbol, baseline, actual_coverage, data_type, lifecycle
                )

                gaps.extend(symbol_gaps)

            except Exception as e:
                # 单个标的分析失败不影响整体流程
                self.logger.warning(f"标的{symbol}缺口分析失败: {e}")
                audit_logger.log(
                    stage="gap_analysis_unified",
                    event="symbol_analysis_error",
                    data={
                        "symbol": symbol,
                        "error": str(e),
                        "data_type": data_type.value,
                        "error_type": type(e).__name__,
                    },
                    trace_id=trace_id,
                )
                continue

        # 计算估算指标
        estimated_time = self._estimate_download_time(gaps, data_type)
        estimated_volume = self._estimate_data_volume(gaps, data_type)

        # 应用Gate策略检查
        gate_decision, gate_message = self._apply_gate_strategy(
            gaps, estimated_time, estimated_volume
        )

        # 生成诊断信息
        diagnosis = self._generate_diagnosis(valid_symbols, gaps, data_type, use_full_market)

        # 记录统一分析完成审计日志
        audit_logger.log(
            stage="gap_analysis_unified",
            event="analysis_completed",
            data={
                "data_type": data_type.value,
                "total_symbols": len(symbols),
                "analyzed_symbols": len(valid_symbols),
                "total_gaps": len(gaps),
                "filtered_gaps": len(gaps),
                "gate_decision": gate_decision.value,
                "estimated_time_minutes": estimated_time,
                "estimated_volume_mb": estimated_volume,
            },
            trace_id=trace_id,
        )

        result = UnifiedGapAnalysisResult(
            data_type=data_type.value,
            total_symbols=len(symbols),
            total_gaps=len(gaps),
            gaps=gaps,
            estimated_time_minutes=estimated_time,
            estimated_volume_mb=estimated_volume,
            gate_decision=gate_decision,
            gate_message=gate_message,
            diagnosis=diagnosis,
            trace_id=trace_id,
            analysis_timestamp=datetime.now().isoformat(),
            cache_hit=False,
        )

        # 记录审计日志
        self._log_gap_analysis_audit(result, trace_id)

        return result

    def _calculate_unified_gaps(
        self,
        symbol: str,
        baseline: Any,  # DataBaseline对象
        actual_coverage: dict[str, Any],
        data_type: GapDataType,
        lifecycle: Any,  # StockLifecycle对象
    ) -> list[GapInfo]:
        """统一的缺口计算方法

        基于DataBaselineService提供的基准数据进行缺口计算。
        股票生命周期管理已在基准数据中完成，此处只需对比基准与实际覆盖。

        Args:
            symbol: 股票代码
            baseline: 数据基准对象
            actual_coverage: 实际数据覆盖信息
            data_type: 数据类型
            lifecycle: 股票生命周期对象

        Returns:
            该标的的缺口列表
        """
        gaps = []

        # 获取该股票的基准信息
        stock_detail = baseline.stock_details[symbol]
        expected_records = stock_detail["expected_records"]

        # 获取基准数据中该股票的活跃交易日
        baseline_active_days = []
        for day in baseline.trading_days:
            if lifecycle.is_active_on_date(day):
                baseline_active_days.append(day)

        if not baseline_active_days:
            return gaps

        # 解析实际覆盖的日期
        covered_dates = self._parse_actual_coverage_dates(actual_coverage, baseline_active_days)

        # 找出缺失的交易日（基准中有，实际覆盖中没有）
        missing_dates = [day for day in baseline_active_days if day not in covered_dates]

        if missing_dates:
            # 将连续的缺失日期合并为缺口范围
            gap_ranges = self._merge_consecutive_dates(missing_dates)

            for start_date, end_date in gap_ranges:
                gap_days = len([d for d in missing_dates if start_date <= d <= end_date])

                # 统一的优先级判断逻辑
                priority = self._determine_gap_priority(gap_days)

                # 构建统一的缺口信息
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
        """解析实际覆盖的日期集合"""
        covered_dates = set()
        covered_ranges = actual_coverage.get("covered_ranges", [])

        for date_range in covered_ranges:
            start = datetime.strptime(date_range["start"], "%Y-%m-%d").date()
            end = datetime.strptime(date_range["end"], "%Y-%m-%d").date()
            current = start

            while current <= end:
                date_str = current.strftime("%Y-%m-%d")
                # 只记录在基准活跃日中的覆盖日期
                if date_str in baseline_active_days:
                    covered_dates.add(date_str)
                current += timedelta(days=1)

        return covered_dates

    def _determine_gap_priority(self, gap_days: int) -> str:
        """统一的缺口优先级判断逻辑"""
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
        """构建统一的缺口元数据"""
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

    def _analyze_gaps_legacy_mode(
        self, symbols: list[str], data_type: GapDataType, trading_days: list[str], trace_id: str
    ) -> list[GapInfo]:
        """降级模式：使用原有逻辑进行缺口分析"""
        gaps = []

        # 获取全局分析时间窗口
        global_end_date = datetime.now().date()
        global_start_date = global_end_date - timedelta(days=self.full_market_lookback_years * 365)

        # 使用MetaManager进行快速状态检查
        # 注释掉未使用的变量
        # meta_manager = self.meta_factory.get_manager(data_type.value)

        for symbol in symbols:
            try:
                # Phase 1: 退市感知窗口裁剪（原有逻辑）
                # 根据标的生命周期裁剪时间窗口
                clipped_start, clipped_end = (
                    self.universe_resolver.clip_time_window_by_asset_lifecycle(
                        symbol,
                        global_start_date.strftime("%Y-%m-%d"),
                        global_end_date.strftime("%Y-%m-%d"),
                    )
                )

                # 如果裁剪后窗口为空，跳过该标的
                if clipped_start >= clipped_end:
                    self.logger.debug(f"标的{symbol}的有效时间窗口为空，跳过缺口分析")
                    continue

                # 获取裁剪后的交易日历
                clipped_trading_days = self._get_trading_days(clipped_start, clipped_end)
                if not clipped_trading_days:
                    continue

                # 获取标的在裁剪窗口内的数据覆盖状态
                # 使用统一的覆盖状态获取方法
                try:
                    # 获取标的资产信息
                    asset_info = self.universe_resolver._get_asset_info(symbol)
                    coverage_info = self._get_actual_data_coverage(symbol, data_type, asset_info)
                except Exception as coverage_error:
                    self.logger.warning(
                        f"获取标的{symbol}覆盖状态失败: {coverage_error}，假设无数据"
                    )
                    coverage_info = {"files": [], "date_range": None}

                # 分析缺口
                symbol_gaps = self._identify_gaps_from_coverage(
                    symbol, coverage_info, clipped_trading_days, data_type
                )

                # 为缺口添加退市感知元数据
                for gap in symbol_gaps:
                    gap.metadata = gap.metadata or {}
                    gap.metadata.update(
                        {
                            "window_clipped": clipped_start
                            != global_start_date.strftime("%Y-%m-%d")
                            or clipped_end != global_end_date.strftime("%Y-%m-%d"),
                            "original_window": {
                                "start": global_start_date.strftime("%Y-%m-%d"),
                                "end": global_end_date.strftime("%Y-%m-%d"),
                            },
                            "clipped_window": {"start": clipped_start, "end": clipped_end},
                        }
                    )

                gaps.extend(symbol_gaps)

            except Exception as e:
                # 单个标的分析失败不影响整体流程
                audit_logger.log(
                    stage="rebalance_signals",
                    event="symbol_gap_analysis_error",
                    data={
                        "symbol": symbol,
                        "error": str(e),
                        "data_type": data_type.value,
                        "error_type": type(e).__name__,
                    },
                    trace_id=trace_id,
                )
                continue

        return gaps

    def _get_trading_days(self, start_date: str, end_date: str) -> list[str]:
        """获取交易日列表

        Args:
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)

        Returns:
            交易日列表
        """
        try:
            # 使用统一的交易日历服务
            from services.calendar_service import get_trading_days

            return get_trading_days(start_date, end_date)
        except Exception as e:
            audit_logger.log(
                stage="rebalance_signals", event="trading_days_error", data={"error": str(e)}
            )
            return []

    # 已移除：_get_symbol_coverage_from_filesystem 方法
    # 重构说明：统一使用CatalogService作为数据源，不再直接扫描文件系统

    def _get_actual_data_coverage(
        self, symbol: str, data_type: GapDataType, asset_info: Any
    ) -> dict[str, Any]:
        """获取实际数据覆盖状态（基于CatalogService的重构版本）

        Args:
            symbol: 股票代码
            data_type: 数据类型
            asset_info: 股票资产信息

        Returns:
            实际数据覆盖信息
        """
        # 基于资产信息确定有效的时间窗口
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

        # 使用CatalogService获取数据覆盖状态（方案C：统一类型管理）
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
        """从覆盖信息中识别缺口"""
        gaps = []

        # 边界情况处理：如果没有交易日历数据，无法分析缺口
        if not trading_days:
            self.logger.debug(f"标的{symbol}无交易日历数据，跳过缺口分析")
            return gaps

        # 解析覆盖的日期范围
        covered_ranges = coverage_info.get("covered_ranges", [])
        if not covered_ranges:
            # 完全没有数据，整个时间窗口都是缺口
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

        # 找出未覆盖的日期范围
        covered_dates = set()
        for date_range in covered_ranges:
            start = datetime.strptime(date_range["start"], "%Y-%m-%d").date()
            end = datetime.strptime(date_range["end"], "%Y-%m-%d").date()
            current = start
            while current <= end:
                if current.strftime("%Y-%m-%d") in trading_days:
                    covered_dates.add(current.strftime("%Y-%m-%d"))
                current += timedelta(days=1)

        # 识别缺口
        missing_dates = [day for day in trading_days if day not in covered_dates]
        if missing_dates:
            # 将连续的缺失日期合并为缺口范围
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
        """将连续的日期合并为日期范围"""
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
                # 连续日期，扩展范围
                end = dates[i]
            else:
                # 非连续，结束当前范围，开始新范围
                ranges.append((start, end))
                start = dates[i]
                end = dates[i]

        # 添加最后一个范围
        ranges.append((start, end))
        return ranges

    def _estimate_download_time(self, gaps: list[GapInfo], data_type: GapDataType) -> float:
        """估算下载时间（分钟）"""
        total_seconds = 0
        params = self.estimation_params.get(data_type.value, self.estimation_params["stock"])

        for gap in gaps:
            total_seconds += gap.gap_days * params["seconds_per_trading_day"]

        return total_seconds / 60  # 转换为分钟

    def _estimate_data_volume(self, gaps: list[GapInfo], data_type: GapDataType) -> int:
        """估算数据量（MB）"""
        total_kb = 0
        params = self.estimation_params.get(data_type.value, self.estimation_params["stock"])

        for gap in gaps:
            total_kb += gap.gap_days * params["kb_per_trading_day"]

        return int(total_kb / 1024)  # 转换为MB

    def _apply_gate_strategy(
        self, gaps: list[GapInfo], estimated_time: float, estimated_volume: int
    ) -> tuple[GateDecision, str]:
        """应用Gate策略"""
        # 检查缺口数量
        if len(gaps) >= self.gate_thresholds["max_gaps_block"]:
            return (
                GateDecision.BLOCK,
                f"缺口数量过多({len(gaps)})，超过阻断阈值({self.gate_thresholds['max_gaps_block']})",
            )
        elif len(gaps) >= self.gate_thresholds["max_gaps_warn"]:
            return (
                GateDecision.WARN,
                f"缺口数量较多({len(gaps)})，超过警告阈值({self.gate_thresholds['max_gaps_warn']})",
            )

        # 检查估算时间
        if estimated_time >= self.gate_thresholds["max_time_block_minutes"]:
            return (
                GateDecision.BLOCK,
                f"估算时间过长({estimated_time:.1f}分钟)，超过阻断阈值({self.gate_thresholds['max_time_block_minutes']}分钟)",
            )
        elif estimated_time >= self.gate_thresholds["max_time_warn_minutes"]:
            return (
                GateDecision.WARN,
                f"估算时间较长({estimated_time:.1f}分钟)，超过警告阈值({self.gate_thresholds['max_time_warn_minutes']}分钟)",
            )

        # 检查估算数据量
        if estimated_volume >= self.gate_thresholds["max_volume_block_mb"]:
            return (
                GateDecision.BLOCK,
                f"估算数据量过大({estimated_volume}MB)，超过阻断阈值({self.gate_thresholds['max_volume_block_mb']}MB)",
            )
        elif estimated_volume >= self.gate_thresholds["max_volume_warn_mb"]:
            return (
                GateDecision.WARN,
                f"估算数据量较大({estimated_volume}MB)，超过警告阈值({self.gate_thresholds['max_volume_warn_mb']}MB)",
            )

        # 检查单个标的缺口天数
        max_gap_days = max((gap.gap_days for gap in gaps), default=0)
        if max_gap_days >= self.gate_thresholds["max_symbol_gap_days_block"]:
            return (
                GateDecision.BLOCK,
                f"单个标的缺口天数过多({max_gap_days}天)，超过阻断阈值({self.gate_thresholds['max_symbol_gap_days_block']}天)",
            )
        elif max_gap_days >= self.gate_thresholds["max_symbol_gap_days_warn"]:
            return (
                GateDecision.WARN,
                f"单个标的缺口天数较多({max_gap_days}天)，超过警告阈值({self.gate_thresholds['max_symbol_gap_days_warn']}天)",
            )

        return GateDecision.PASS, "通过Gate策略检查"

    def _apply_warn_degradation(self, gaps: list[GapInfo]) -> list[GapInfo]:
        """应用警告级别的降级策略"""
        # 降级策略：只保留高优先级和关键优先级的缺口
        return [gap for gap in gaps if gap.priority in ["high", "critical"]]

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
                "message": f"{data_type.value}数据完整，无缺口",
                "suggestions": [],
            }

        # 分析缺口分布
        gap_by_priority = {}
        for gap in gaps:
            priority = gap.priority
            if priority not in gap_by_priority:
                gap_by_priority[priority] = 0
            gap_by_priority[priority] += 1

        suggestions = []
        if gap_by_priority.get("critical", 0) > 0:
            suggestions.append("发现关键缺口，建议优先处理")
        if gap_by_priority.get("high", 0) > 10:
            suggestions.append("高优先级缺口较多，建议分批处理")
        if len(gaps) > 100:
            suggestions.append("缺口数量较多，建议检查数据源稳定性")

        return {
            "status": "warning" if suggestions else "info",
            "message": f"发现{len(gaps)}个{data_type.value}数据缺口",
            "gap_distribution": gap_by_priority,
            "suggestions": suggestions,
        }

    def _diagnose_empty_stock_pool(
        self, data_type: GapDataType, use_full_market: bool
    ) -> dict[str, Any]:
        """诊断股票池为空的原因"""
        diagnosis = {
            "status": "warning",
            "message": "股票池为空，无法进行缺口分析",
            "suggestions": [],
        }

        # 检查本地数据文件
        stock_basic_dir = self.data_root / "stock" / "basic"
        has_local_files = stock_basic_dir.exists() and any(stock_basic_dir.glob("*.csv"))

        if not has_local_files:
            diagnosis["message"] += "。本地股票基本信息文件不存在"
            diagnosis["suggestions"].extend(
                [
                    "1. 首先下载股票基本信息：在数据管理页面选择'批量更新'→'股票基本信息'",
                    "2. 或者使用在线数据源：检查网络连接，确保可以访问Tushare/AKShare等数据源",
                    "3. 检查DataLoader配置：确认数据源配置正确",
                ]
            )
        else:
            diagnosis["message"] += "。本地文件存在但可能格式不正确或为空"
            diagnosis["suggestions"].extend(
                [
                    "1. 检查本地股票基本信息文件格式和内容",
                    "2. 重新下载股票基本信息数据",
                    "3. 检查StockPoolManager的过滤条件是否过于严格",
                ]
            )

        if not use_full_market and data_type == GapDataType.STOCK_DAILY:
            diagnosis["suggestions"].append("4. 尝试使用'全量市场数据'选项，避免过滤条件影响")

        return diagnosis

    def _generate_cache_key(
        self,
        symbols: list[str] | None,
        data_type: GapDataType,
        use_full_market: bool,
        baseline_summary_hash: str | None = None,
    ) -> str:
        """生成统一格式的缓存键

        使用UnifiedCacheKeyManager确保缓存与数据指纹强绑定：
        - baseline_digest: 基准摘要哈希
        - catalog_snapshot: 目录快照摘要
        - business_params: 业务参数（symbols、data_type、use_full_market）
        """
        try:
            # 获取统一缓存键管理器
            cache_manager = get_cache_key_manager()

            # 获取目录快照摘要
            catalog_snapshot = None
            try:
                # 获取当前数据类型的目录快照
                current_snapshot = self.catalog_service.get_current_snapshot()
                if current_snapshot:
                    catalog_snapshot = current_snapshot.snapshot_digest
            except Exception as e:
                self.logger.warning(f"获取目录快照失败: {e}")

            # 构建业务参数
            business_params = {"data_type": data_type.value, "use_full_market": use_full_market}

            # 处理symbols参数
            if symbols:
                # 对自定义符号列表进行排序，确保一致性
                business_params["symbols"] = sorted(symbols)
                business_params["symbols_count"] = len(symbols)
            else:
                business_params["symbols"] = None
                business_params["symbols_count"] = 0

            # 生成统一缓存键
            cache_key = cache_manager.generate_cache_key(
                cache_type="gap_analysis",
                baseline_digest=baseline_summary_hash,
                catalog_snapshot=catalog_snapshot,
                business_params=business_params,
            )

            return cache_key

        except Exception as e:
            self.logger.error(f"生成统一缓存键失败: {e}")
            # 降级到原有逻辑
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
        """生成传统格式缓存键（降级使用）"""
        # 符号键生成
        if symbols:
            sorted_symbols = sorted(symbols)
            symbols_hash = hashlib.sha256("|".join(sorted_symbols).encode()).hexdigest()[:8]
            symbols_key = f"custom_{len(symbols)}_{symbols_hash}"
        else:
            symbols_key = "full" if use_full_market else "filtered"

        # 构建缓存键组件
        key_components = [
            "gap_analysis_legacy",
            data_type.value,
            symbols_key,
            baseline_summary_hash or "no_baseline",
        ]

        cache_key = ":".join(key_components)

        # 如果键过长，使用哈希压缩
        if len(cache_key) > 200:
            key_hash = hashlib.sha256(cache_key.encode()).hexdigest()[:16]
            cache_key = f"gap_analysis_legacy:{data_type.value}:compressed_{key_hash}"

        return cache_key

    def _generate_baseline_summary_hash(self, baseline: DataBaseline | None) -> str | None:
        """生成基准摘要哈希

        Args:
            baseline: 数据基准对象

        Returns:
            基准摘要的MD5哈希值，如果baseline为None则返回None
        """
        if baseline is None:
            return None

        try:
            # 获取基准摘要
            summary = self.data_baseline_service.get_baseline_summary(baseline)

            # 提取关键字段用于哈希计算
            key_fields = {
                "data_type": summary["data_type"],
                "total_stocks": summary["total_stocks"],
                "active_stocks": summary["active_stocks"],
                "total_trading_days": summary["total_trading_days"],
                "expected_records": summary["expected_records"],
                "start_date": summary["start_date"],
                "end_date": summary["end_date"],
            }

            # 生成哈希
            summary_str = "|".join(f"{k}:{v}" for k, v in sorted(key_fields.items()))
            return hashlib.sha256(summary_str.encode()).hexdigest()[:12]

        except Exception as e:
            self.logger.warning(f"生成基准摘要哈希失败: {e}")
            return None

    # 注意：_convert_to_baseline_data_type方法已在第665行定义，此处删除重复定义

    def _get_cached_result(self, cache_key: str) -> UnifiedGapAnalysisResult | None:
        """获取缓存结果"""
        return self.cache_manager.get(cache_key)

    def _cache_result(self, cache_key: str, result: UnifiedGapAnalysisResult) -> None:
        """缓存结果"""
        self.cache_manager.set(cache_key, result)

    def _log_gap_analysis_audit(self, result: UnifiedGapAnalysisResult, trace_id: str) -> None:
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

    def analyze_all_data_types(
        self,
        symbols: list[str] | None = None,
        data_types: list[GapDataType] | None = None,
        use_full_market: bool = True,
        force_refresh: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, UnifiedGapAnalysisResult]:
        """批量分析多种数据类型的缺口情况

        这是UI层调用的主要接口，支持同时分析多种数据类型的缺口情况。

        Args:
            symbols: 指定的标的代码列表，None时根据use_full_market决定范围
            data_types: 要分析的数据类型列表，None时使用默认类型
            use_full_market: 是否使用全市场数据
            force_refresh: 是否强制刷新，忽略缓存
            trace_id: 追踪ID，用于审计日志贯通

        Returns:
            Dict[str, UnifiedGapAnalysisResult]: 以数据类型为键的分析结果字典
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        analysis_start_time = datetime.now()

        # 默认分析的数据类型
        if data_types is None:
            data_types = [GapDataType.STOCK_DAILY, GapDataType.FUND_DATA, GapDataType.INDEX_DAILY]

        results = {}

        try:
            # 记录批量分析开始的审计日志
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

            # 逐个分析每种数据类型
            for data_type in data_types:
                try:
                    self.logger.info(f"开始分析数据类型: {data_type.value}")

                    # 调用单个数据类型的分析方法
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
                        f"标的数={result.total_symbols}, 缺口数={result.total_gaps}, "
                        f"Gate决策={result.gate_decision.value}"
                    )

                except Exception as e:
                    # 单个数据类型分析失败时，记录错误但继续分析其他类型
                    error_msg = f"数据类型 {data_type.value} 分析失败: {str(e)}"
                    self.logger.error(error_msg)

                    # 创建错误结果
                    error_result = UnifiedGapAnalysisResult(
                        data_type=data_type.value,
                        total_symbols=0,
                        total_gaps=0,
                        gaps=[],
                        estimated_time_minutes=0.0,
                        estimated_volume_mb=0.0,
                        gate_decision=GateDecision.BLOCK,
                        gate_message=f"分析失败: {str(e)}",
                        diagnosis={
                            "status": "error",
                            "message": error_msg,
                            "error_type": type(e).__name__,
                            "suggestions": [
                                "检查该数据类型的配置是否正确",
                                "确认相关数据源可用",
                                "查看详细日志获取更多信息",
                            ],
                        },
                        trace_id=trace_id,
                        analysis_timestamp=analysis_start_time.isoformat(),
                        cache_hit=False,
                    )

                    results[data_type.value] = error_result

            # 记录批量分析完成的审计日志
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
            # 批量分析过程中的系统级异常
            error_msg = f"批量分析发生系统异常: {str(e)}"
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

            # 返回所有数据类型的错误结果
            error_results = {}
            for data_type in data_types:
                error_results[data_type.value] = UnifiedGapAnalysisResult(
                    data_type=data_type.value,
                    total_symbols=0,
                    total_gaps=0,
                    gaps=[],
                    estimated_time_minutes=0.0,
                    estimated_volume_mb=0.0,
                    gate_decision=GateDecision.BLOCK,
                    gate_message=f"系统异常: {str(e)}",
                    diagnosis={
                        "status": "system_error",
                        "message": error_msg,
                        "error_type": type(e).__name__,
                        "suggestions": [
                            "检查系统资源使用情况",
                            "确认所有依赖服务正常运行",
                            "联系技术支持获取帮助",
                        ],
                    },
                    trace_id=trace_id,
                    analysis_timestamp=analysis_start_time.isoformat(),
                    cache_hit=False,
                )

            return error_results

    def clear_cache(self) -> None:
        """清空缓存"""
        self.cache_manager.clear()
        audit_logger.log(
            stage="rebalance_signals",
            event="gap_analysis_cache_cleared",
            data={"message": "缓存已清空"},
        )

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        return self.cache_manager.get_stats()

    def analyze_all_gaps(
        self,
        symbols: list[str] | None = None,
        data_types: list[GapDataType] | None = None,
        use_full_market: bool = True,
        force_refresh: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, UnifiedGapAnalysisResult]:
        """analyze_all_data_types的别名方法，保持向后兼容性

        这是为了兼容现有测试代码中使用的方法名。
        实际功能完全委托给analyze_all_data_types方法。
        """
        return self.analyze_all_data_types(
            symbols=symbols,
            data_types=data_types,
            use_full_market=use_full_market,
            force_refresh=force_refresh,
            trace_id=trace_id,
        )

    # === CatalogService兼容接口 ===
    # 以下方法提供与CatalogService兼容的标准化接口

    @compatible_data_access
    def get_data_type_coverage(
        self,
        data_type: str,
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        """获取数据类型的整体覆盖状态（兼容CatalogService接口）

        Args:
            data_type: 数据类型字符串
            symbols: 指定标的列表，None表示所有标的
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)

        Returns:
            Dict[str, Any]: 覆盖状态信息
        """
        try:
            # 转换数据类型
            gap_data_type = self._convert_string_to_gap_data_type(data_type)

            # 执行缺口分析
            result = self.analyze_gaps(
                symbols=symbols,
                data_type=gap_data_type,
                use_full_market=(symbols is None),
                start_date=start_date,
                end_date=end_date,
            )

            # 转换为CatalogService兼容格式
            return {
                "data_type": data_type,
                "total_symbols": result.total_symbols,
                "symbols_with_gaps": len([g for g in result.gaps]),
                "coverage_rate": max(
                    0.0, 1.0 - (result.total_gaps / max(1, result.total_symbols * 30))
                ),
                "total_gaps": result.total_gaps,
                "estimated_volume_mb": result.estimated_volume_mb,
                "gate_decision": result.gate_decision.value,
                "analysis_timestamp": result.analysis_timestamp,
                "trace_id": result.trace_id,
            }
        except Exception as e:
            self.logger.error(f"获取数据类型覆盖状态失败: {e}")
            return {
                "data_type": data_type,
                "total_symbols": 0,
                "symbols_with_gaps": 0,
                "coverage_rate": 0.0,
                "total_gaps": 0,
                "estimated_volume_mb": 0,
                "gate_decision": "error",
                "error": str(e),
            }

    @compatible_data_access
    def get_symbol_coverage(
        self,
        symbol: str,
        data_type: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        """获取单个标的的覆盖状态（兼容CatalogService接口）

        Args:
            symbol: 标的代码
            data_type: 数据类型字符串
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)

        Returns:
            Dict[str, Any]: 标的覆盖状态信息
        """
        try:
            # 转换数据类型
            gap_data_type = self._convert_string_to_gap_data_type(data_type)

            # 执行单标的缺口分析
            result = self.analyze_gaps(
                symbols=[symbol],
                data_type=gap_data_type,
                use_full_market=False,
                start_date=start_date,
                end_date=end_date,
            )

            # 查找该标的的缺口信息
            symbol_gaps = [g for g in result.gaps if g.symbol == symbol]

            # 转换为CatalogService兼容格式
            covered_ranges = []
            for gap in symbol_gaps:
                covered_ranges.append(
                    {
                        "start": gap.start_date,
                        "end": gap.end_date,
                        "gap_days": gap.gap_days,
                        "priority": gap.priority,
                    }
                )

            return {
                "symbol": symbol,
                "data_type": data_type,
                "covered_ranges": covered_ranges,
                "total_gaps": len(symbol_gaps),
                "coverage_rate": 1.0 - (len(symbol_gaps) / max(1, 30)),  # 简化计算
                "analysis_timestamp": result.analysis_timestamp,
                "trace_id": result.trace_id,
            }
        except Exception as e:
            self.logger.error(f"获取标的覆盖状态失败: {e}")
            return {
                "symbol": symbol,
                "data_type": data_type,
                "covered_ranges": [],
                "total_gaps": 0,
                "coverage_rate": 0.0,
                "error": str(e),
            }

    def _convert_string_to_gap_data_type(self, data_type_str: str) -> GapDataType:
        """将字符串数据类型转换为GapDataType枚举

        Args:
            data_type_str: 数据类型字符串

        Returns:
            GapDataType: 对应的枚举值
        """
        # 标准化映射
        type_mapping = {
            "stock_daily": GapDataType.STOCK_DAILY,
            "stock": GapDataType.STOCK_DAILY,
            "fund_data": GapDataType.FUND_DATA,
            "fund": GapDataType.FUND_DATA,
            "index_daily": GapDataType.INDEX_DAILY,
            "index": GapDataType.INDEX_DAILY,
        }

        normalized_type = data_type_str.lower()
        if normalized_type in type_mapping:
            return type_mapping[normalized_type]

        # 默认返回股票类型
        self.logger.warning(f"未识别的数据类型: {data_type_str}，使用默认股票类型")
        return GapDataType.STOCK_DAILY

    # === 实现IGapAnalysisService接口的抽象方法 ===

    def get_symbol_gaps(
        self,
        symbol: str,
        data_type: GapDataType = GapDataType.STOCK_DAILY,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[GapInfo]:
        """获取单个标的的缺口信息

        Args:
            symbol: 标的代码
            data_type: 数据类型
            start_date: 开始日期，YYYY-MM-DD格式
            end_date: 结束日期，YYYY-MM-DD格式

        Returns:
            缺口信息列表
        """
        try:
            result = self.analyze_gaps(
                symbols=[symbol],
                data_type=data_type,
                use_full_market=False,
                start_date=start_date,
                end_date=end_date,
            )
            return [gap for gap in result.gaps if gap.symbol == symbol]
        except Exception as e:
            self.logger.error(f"获取标的{symbol}缺口信息失败: {e}")
            return []

    def estimate_download_resources(
        self, gaps: list[GapInfo], data_type: GapDataType = GapDataType.STOCK_DAILY
    ) -> dict[str, int | float]:
        """估算下载资源需求

        Args:
            gaps: 缺口信息列表
            data_type: 数据类型

        Returns:
            资源估算字典，包含时间（分钟）、存储空间（MB）等
        """
        try:
            estimated_time = self._estimate_download_time(gaps, data_type)
            estimated_volume = self._estimate_data_volume(gaps, data_type)

            return {
                "estimated_time_minutes": estimated_time,
                "estimated_volume_mb": estimated_volume,
                "total_gaps": len(gaps),
                "symbols_count": len(set(gap.symbol for gap in gaps)),
            }
        except Exception as e:
            self.logger.error(f"估算下载资源失败: {e}")
            return {
                "estimated_time_minutes": 0.0,
                "estimated_volume_mb": 0.0,
                "total_gaps": 0,
                "symbols_count": 0,
            }

    def apply_gate_strategy(
        self, analysis_result: UnifiedGapAnalysisResult
    ) -> UnifiedGapAnalysisResult:
        """应用Gate策略

        Args:
            analysis_result: 原始分析结果

        Returns:
            应用Gate策略后的分析结果
        """
        try:
            # 重新应用Gate策略
            gate_decision, gate_message = self._apply_gate_strategy(
                analysis_result.gaps,
                analysis_result.estimated_time_minutes,
                analysis_result.estimated_volume_mb,
            )

            # 创建新的结果对象
            return UnifiedGapAnalysisResult(
                data_type=analysis_result.data_type,
                total_symbols=analysis_result.total_symbols,
                total_gaps=analysis_result.total_gaps,
                gaps=analysis_result.gaps,
                estimated_time_minutes=analysis_result.estimated_time_minutes,
                estimated_volume_mb=analysis_result.estimated_volume_mb,
                gate_decision=gate_decision,
                gate_message=gate_message,
                diagnosis=analysis_result.diagnosis,
                trace_id=analysis_result.trace_id,
                analysis_timestamp=analysis_result.analysis_timestamp,
                cache_hit=analysis_result.cache_hit,
            )
        except Exception as e:
            self.logger.error(f"应用Gate策略失败: {e}")
            return analysis_result

    def get_gap_statistics(
        self, data_type: GapDataType = GapDataType.STOCK_DAILY, time_range_days: int = 30
    ) -> dict[str, Any]:
        """获取缺口统计信息

        Args:
            data_type: 数据类型
            time_range_days: 统计时间范围（天数）

        Returns:
            缺口统计信息字典
        """
        try:
            # 计算时间范围
            end_date = datetime.now()
            start_date = end_date - timedelta(days=time_range_days)

            # 执行缺口分析
            result = self.analyze_gaps(
                symbols=None,
                data_type=data_type,
                use_full_market=True,
                start_date=start_date.strftime("%Y-%m-%d"),
                end_date=end_date.strftime("%Y-%m-%d"),
            )

            # 统计信息
            gaps_by_priority = {}
            gaps_by_symbol = {}

            for gap in result.gaps:
                # 按优先级统计
                priority = gap.priority
                if priority not in gaps_by_priority:
                    gaps_by_priority[priority] = 0
                gaps_by_priority[priority] += 1

                # 按标的统计
                symbol = gap.symbol
                if symbol not in gaps_by_symbol:
                    gaps_by_symbol[symbol] = 0
                gaps_by_symbol[symbol] += 1

            return {
                "data_type": data_type.value,
                "time_range_days": time_range_days,
                "total_symbols": result.total_symbols,
                "total_gaps": result.total_gaps,
                "gaps_by_priority": gaps_by_priority,
                "symbols_with_gaps": len(gaps_by_symbol),
                "estimated_time_minutes": result.estimated_time_minutes,
                "estimated_volume_mb": result.estimated_volume_mb,
                "gate_decision": result.gate_decision.value,
                "analysis_timestamp": result.analysis_timestamp,
            }
        except Exception as e:
            self.logger.error(f"获取缺口统计信息失败: {e}")
            return {
                "data_type": data_type.value,
                "time_range_days": time_range_days,
                "total_symbols": 0,
                "total_gaps": 0,
                "gaps_by_priority": {},
                "symbols_with_gaps": 0,
                "estimated_time_minutes": 0.0,
                "estimated_volume_mb": 0.0,
                "gate_decision": "error",
                "error": str(e),
            }

    def validate_gap_parameters(
        self,
        symbols: list[str] | None,
        data_type: GapDataType,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        """验证缺口分析参数

        Args:
            symbols: 标的代码列表
            data_type: 数据类型
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            验证结果字典，包含is_valid和error_messages
        """
        error_messages = []

        try:
            # 验证数据类型
            if not isinstance(data_type, GapDataType):
                error_messages.append("数据类型必须是GapDataType枚举")

            # 验证标的代码
            if symbols is not None:
                if not isinstance(symbols, list):
                    error_messages.append("标的代码必须是列表类型")
                elif len(symbols) == 0:
                    error_messages.append("标的代码列表不能为空")
                else:
                    # 检查标的代码格式
                    invalid_symbols = [s for s in symbols if not isinstance(s, str) or len(s) == 0]
                    if invalid_symbols:
                        error_messages.append(f"无效的标的代码: {invalid_symbols}")

            # 验证日期格式
            if start_date is not None:
                try:
                    datetime.strptime(start_date, "%Y-%m-%d")
                except ValueError:
                    error_messages.append("开始日期格式无效，应为YYYY-MM-DD")

            if end_date is not None:
                try:
                    datetime.strptime(end_date, "%Y-%m-%d")
                except ValueError:
                    error_messages.append("结束日期格式无效，应为YYYY-MM-DD")

            # 验证日期逻辑
            if start_date and end_date:
                try:
                    start_dt = datetime.strptime(start_date, "%Y-%m-%d")
                    end_dt = datetime.strptime(end_date, "%Y-%m-%d")
                    if start_dt > end_dt:
                        error_messages.append("开始日期不能晚于结束日期")
                except ValueError:
                    pass  # 日期格式错误已在上面检查

            return {
                "is_valid": len(error_messages) == 0,
                "error_messages": error_messages,
                "validation_timestamp": datetime.now().isoformat(),
            }

        except Exception as e:
            self.logger.error(f"参数验证失败: {e}")
            return {
                "is_valid": False,
                "error_messages": [f"参数验证异常: {str(e)}"],
                "validation_timestamp": datetime.now().isoformat(),
            }

    def clear_gap_cache(
        self, data_type: GapDataType | None = None, symbols: list[str] | None = None
    ) -> bool:
        """清理缺口分析缓存

        Args:
            data_type: 数据类型，None时清理所有类型
            symbols: 标的代码列表，None时清理所有标的

        Returns:
            是否成功清理
        """
        try:
            if data_type is None and symbols is None:
                # 清理所有缓存
                self.cache_manager.clear()
                self.logger.info("已清理所有缺口分析缓存")
                return True
            else:
                # 选择性清理缓存（简化实现）
                # 实际实现中可以根据data_type和symbols生成特定的缓存键进行清理

                if data_type is not None:
                    # 根据数据类型生成缓存键模式
                    # 这里简化处理，实际可以实现更精确的缓存键匹配
                    self.logger.info(f"清理数据类型{data_type.value}的缓存")

                if symbols is not None:
                    # 根据标的代码生成缓存键模式
                    for symbol in symbols:
                        self.logger.info(f"清理标的{symbol}的缓存")

                # 简化实现：清理所有缓存
                self.cache_manager.clear()
                return True

        except Exception as e:
            self.logger.error(f"清理缓存失败: {e}")
            return False


# 单例模式
_gap_analysis_service_instance = None


def get_gap_analysis_service() -> GapAnalysisService:
    """获取GapAnalysisService单例实例"""
    global _gap_analysis_service_instance
    if _gap_analysis_service_instance is None:
        _gap_analysis_service_instance = GapAnalysisService()
    return _gap_analysis_service_instance


# 向后兼容的类型别名
GapAnalysisResult = UnifiedGapAnalysisResult
