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
import hashlib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

from zcore.kernel.exceptions import ValidationError as KernelValidationError  # noqa: F401
from zinfra.persistence.data_consistency_manager import get_data_consistency_manager

from share.types.data_types import DataType as GapDataType
from trad_data.metadata.manager_factory import MetaManagerFactory
from zcore.kernel.exceptions import GapAnalysisException
from zinfra.base.audit import generate_trace_id
from zinfra.base.unified_base_manager import UnifiedBaseManager
from zinfra.web_performance.unified_cache_engine.cache_strategy_manager import (
    get_cache_strategy_manager,
)
from zservices.data.data_baseline_service import (
    DataBaseline,
    DataType as BaselineDataType,
    get_data_baseline_service,
)
from zservices.trading.calendar_service import CalendarSource, get_calendar_service

# 导入统一的覆盖率分析器
from zservices.trading.universe_resolver import AssetType, UniverseResolver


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

    def _initialize(self, **kwargs) -> None:
        """初始化GapAnalysisService"""
        # 导入PathManager路径管理器
        from config.path_manager import get_path_manager
        
        # PathManager路径管理器初始化
        try:
            path_manager = get_path_manager()
            self.data_root = path_manager.get_data_dir("raw")
        except Exception:
            self.data_root = Path(self.get_config_value("data_directory", "/app/data/trad_data/unified/raw"))
        
        # 元数据管理器
        self.meta_factory = MetaManagerFactory()
        # StockPoolManager, DataBaselineService初始化
        self.universe_resolver = UniverseResolver(self.config_manager)
        # 数据基线服务
        self.data_baseline_service = get_data_baseline_service()
        # 数据一致性管理器
        self.data_consistency_manager = get_data_consistency_manager()
        # 缓存管理器
        self.cache_manager = get_cache_strategy_manager().get_cache_manager("gap_analysis")
        # 标准化合约加载
        self._load_standardized_contract()
        # Gate配置
        self._load_gate_config()
        # 估算参数
        self._load_estimation_params()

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
        # 默认Gate阈值
        default_thresholds = {
            "max_gaps_warn": 1000,
            "max_gaps_block": 5000,
            "max_time_warn_minutes": 60,
            "max_time_block_minutes": 180,
            "max_volume_warn_mb": 1024,
            "max_volume_block_mb": 5120,
            "max_symbol_gap_days_warn": 365,
            "max_symbol_gap_days_block": 1095,
        }
        self.gate_thresholds = {**default_thresholds, **gate_config}

    def _load_estimation_params(self) -> None:
        """加载估算参数"""
        estimation_config = self.get_config_value("estimation_params", {})
        # 默认估算参数
        default_params = {
            "stock": {
                "kb_per_trading_day": 50,
                "seconds_per_trading_day": 2,
            },
            "fund_data": {
                "kb_per_trading_day": 200,
                "seconds_per_trading_day": 3,
            },
            "index": {
                "kb_per_trading_day": 30,
                "seconds_per_trading_day": 1,
            },
        }
        self.estimation_params = {**default_params, **estimation_config}

    def analyze_gaps(
        self,
        symbols: list[str] | None = None,
        data_type: GapDataType = GapDataType.STOCK_DAILY,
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
            
        self.logger.info(
            f"开始缺口分析 data_type={data_type.value}, symbols_count={len(symbols) if symbols else 'auto'}, "
            f"use_full_market={use_full_market}, force_refresh={force_refresh}",
            extra={"trace_id": trace_id}
        )
        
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
            
            self.logger.info(
                f"缺口分析完成: total_symbols={result.total_symbols}, total_gaps={result.total_gaps}, "
                f"gate_decision={result.gate_decision.value}",
                extra={"trace_id": trace_id}
            )
            
            return result
            
        except Exception as e:
            self.logger.error(f"缺口分析失败: {e}", extra={"trace_id": trace_id})
            raise GapAnalysisException(f"缺口分析失败: {e}") from e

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
        trace_id: str,
    ) -> list[str]:
        """解析目标标的"""
        if symbols:
            return symbols
        if use_full_market:
            try:
                # 根据数据类型获取对应的资产类型
                asset_type = self._map_data_type_to_asset_type(data_type)
                return self.universe_resolver.get_universe(asset_type)
            except Exception as e:
                self.logger.warning(f"获取全市场标的失败: {e}", extra={"trace_id": trace_id})
                return []
        return []

    def _map_data_type_to_asset_type(self, data_type: GapDataType) -> AssetType:
        """映射数据类型到资产类型"""
        mapping = {
            GapDataType.STOCK_DAILY: AssetType.STOCK,
            GapDataType.INDEX_DAILY: AssetType.INDEX,
            GapDataType.FUND_DAILY: AssetType.FUND,
            # 新增资金数据类型映射
            GapDataType.DRAGON_TIGER_LIST: AssetType.STOCK,
            GapDataType.ENHANCED_MONEY_FLOW: AssetType.STOCK,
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
            GapDataType.STOCK_DAILY: BaselineDataType.STOCK_DAILY,
            GapDataType.INDEX_DAILY: BaselineDataType.INDEX_DAILY,
            GapDataType.FUND_DAILY: BaselineDataType.FUND_DAILY,
            # 新增资金数据类型映射到基线类型
            GapDataType.DRAGON_TIGER_LIST: BaselineDataType.STOCK_DAILY,
            GapDataType.ENHANCED_MONEY_FLOW: BaselineDataType.STOCK_DAILY,
            GapDataType.INSTITUTIONAL_FLOW: BaselineDataType.STOCK_DAILY,
        }
        return mapping.get(data_type, BaselineDataType.STOCK_DAILY)

    def _detect_gaps(
        self,
        symbols: list[str],
        data_type: GapDataType,
        date_range: tuple[str, str],
        trace_id: str,
    ) -> list[GapInfo]:
        """检测数据缺口"""
        gaps = []
        start_date, end_date = date_range
        for symbol in symbols:
            try:
                symbol_gaps = self._detect_symbol_gaps(symbol, data_type, start_date, end_date, trace_id)
                gaps.extend(symbol_gaps)
            except Exception as e:
                self.logger.warning(f"检测标的{symbol}缺口失败: {e}", extra={"trace_id": trace_id})
        return gaps

    def _detect_symbol_gaps(
        self,
        symbol: str,
        data_type: GapDataType,
        start_date: str,
        end_date: str,
        trace_id: str,
    ) -> list[GapInfo]:
        """检测单个标的的数据缺口"""
        gaps = []
        try:
            # 获取已有数据的日期列表
            existing_dates = self._get_existing_dates(symbol, data_type, start_date, end_date)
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
                        metadata={"detection_method": "file_based"}
                    ))
        except Exception as e:
            self.logger.warning(f"检测标的{symbol}缺口时出错: {e}", extra={"trace_id": trace_id})
        return gaps

    def _get_existing_dates(self, symbol: str, data_type: GapDataType, start_date: str, end_date: str) -> list[str]:
        """获取已有数据的日期列表"""
        # 这里应该根据实际的数据存储结构来实现
        # 暂时返回空列表，表示没有数据
        return []

    def _get_expected_dates(self, data_type: GapDataType, start_date: str, end_date: str) -> list[str]:
        """获取期望的交易日列表"""
        try:
            calendar_service = get_calendar_service()
            return calendar_service.get_trading_dates(
                start_date=start_date,
                end_date=end_date,
                source=CalendarSource.TUSHARE
            )
        except Exception:
            # 如果获取交易日历失败，使用简单的日期范围
            dates = []
            current = datetime.strptime(start_date, "%Y-%m-%d")
            end = datetime.strptime(end_date, "%Y-%m-%d")
            while current <= end:
                # 简单过滤周末
                if current.weekday() < 5:
                    dates.append(current.strftime("%Y-%m-%d"))
                current += timedelta(days=1)
            return dates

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
        """获取数据类别"""
        if data_type in [GapDataType.FUND_DAILY]:
            return "fund_data"
        elif data_type in [GapDataType.INDEX_DAILY]:
            return "index"
        else:
            return "stock"

    def _make_gate_decision(self, gaps: list[GapInfo], estimated_time: float, estimated_volume: int) -> tuple[GateDecision, str]:
        """做出Gate决策"""
        # 检查各种阈值
        if len(gaps) >= self.gate_thresholds["max_gaps_block"]:
            return GateDecision.BLOCK, f"缺口数量过多({len(gaps)}),超过阻塞阈值"
        if estimated_time >= self.gate_thresholds["max_time_block_minutes"]:
            return GateDecision.BLOCK, f"预估时间过长({estimated_time:.1f}分钟),超过阻塞阈值"
        if estimated_volume >= self.gate_thresholds["max_volume_block_mb"]:
            return GateDecision.BLOCK, f"预估数据量过大({estimated_volume}MB),超过阻塞阈值"
        # 检查单个标的的最大缺口天数
        max_symbol_gap_days = max((gap.gap_days for gap in gaps), default=0)
        if max_symbol_gap_days >= self.gate_thresholds["max_symbol_gap_days_block"]:
            return GateDecision.BLOCK, f"单个标的缺口天数过多({max_symbol_gap_days}),超过阻塞阈值"
        # 检查警告阈值
        if (len(gaps) >= self.gate_thresholds["max_gaps_warn"] or
            estimated_time >= self.gate_thresholds["max_time_warn_minutes"] or
            estimated_volume >= self.gate_thresholds["max_volume_warn_mb"] or
            max_symbol_gap_days >= self.gate_thresholds["max_symbol_gap_days_warn"]):
            return GateDecision.WARN, "存在较多缺口,建议分批处理"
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

# 工厂函数
def get_gap_analysis_service() -> GapAnalysisService:
    """获取缺口分析服务实例"""
    return GapAnalysisService()
