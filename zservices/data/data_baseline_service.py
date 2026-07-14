#!/usr/bin/env python3
"""
数据基准服务 (DataBaselineService)
提供标准化的数据基准计算功能, 支持:
1. 全量股票获取(基于StockPoolManager)
2. 股票生命周期管理(上市/退市/停牌状态)
3. 交易日历集成
4. 不同数据类型的基准计算

设计目标:
- 为缺口分析提供准确的数据基准
- 支持股票状态过滤和生命周期管理
- 可扩展的数据类型支持
- 高性能的批量计算
"""
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zinfra.logging import get_logger
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
import hashlib
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
import json
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from dataclasses import dataclass, fields
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from datetime import datetime, timedelta
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from enum import Enum
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from threading import RLock
from typing import Callable, Protocol, cast
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zservices.trading.calendar_service import get_calendar_service

from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zinfra.persistence.baseline_result_cache import BaselineResultCache
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zinfra.persistence.stock_pool_cache import StockPoolCache
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from share.types import DataType
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from trad_data.loader.data_loader import DataLoader
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from trad_data.stock_pool_manager import StockPoolManager
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zinfra.base.audit import audit_logger

logger = get_logger(__name__)
JsonDict = dict[str, object]



class StockStatus(Enum):
    """股票状态枚举"""
    LISTED = "1"  # 上市
    DELISTED = "0"  # 退市
    SUSPENDED = "2"  # 停牌
    UNKNOWN = "-1"  # 未知状态

@dataclass
class StockLifecycle:
    """股票生命周期信息"""
    symbol: str
    name: str
    list_date: str | None  # 上市日期 YYYY-MM-DD
    delist_date: str | None  # 退市日期 YYYY-MM-DD
    status: StockStatus
    exchange: str  # 交易所

    def is_active_on_date(self, target_date: str) -> bool:
        """判断股票在指定日期是否活跃(可交易)"""
        target = datetime.strptime(target_date, "%Y-%m-%d").date()

        # 检查上市日期
        if self.list_date:
            list_dt = datetime.strptime(self.list_date, "%Y-%m-%d").date()
            if target < list_dt:
                return False

        # 检查当前状态: 如果状态为退市, 则不活跃(优先于退市日期)
        if self.status == StockStatus.DELISTED:
            return False

        # 检查退市日期
        if self.delist_date:
            delist_dt = datetime.strptime(self.delist_date, "%Y-%m-%d").date()
            if target > delist_dt:
                return False

        return True

@dataclass
class DataBaseline:
    """数据基准计算结果"""
    data_type: DataType
    total_stocks: int  # 总股票数
    active_stocks: int  # 活跃股票数
    total_trading_days: int  # 总交易日数
    expected_records: int  # 预期记录数
    start_date: str
    end_date: str
    calculation_time: datetime
    # 详细信息
    stock_details: dict[str, JsonDict]  # 每只股票的详细信息
    trading_days: list[str]  # 交易日列表

    def get(self, key: str, default: object | None = None) -> object | None:
        """字典兼容接口: 获取属性
        Args:
            key: 属性名
            default: 默认值
        Returns:
            属性值或默认值
        """
        return getattr(self, key, default)

    def to_dict(self) -> JsonDict:
        """转换为字典格式
        Returns:
            包含所有属性的字典
        """
        return {
            "data_type": self.data_type.value if hasattr(self.data_type, "value") else str(self.data_type),
            "total_stocks": self.total_stocks,
            "active_stocks": self.active_stocks,
            "total_trading_days": self.total_trading_days,
            "expected_records": self.expected_records,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "calculation_time": self.calculation_time.isoformat() if self.calculation_time else None,
            "stock_details": self.stock_details,
            "trading_days": self.trading_days,
            # 兼容性字段, 为了支持旧代码中可能使用的字段名
            "symbols": list(self.stock_details.keys()) if self.stock_details else [],
        }

class DataBaselineService:
    """数据基准服务

    负责计算各种数据类型的预期基准, 考虑股票生命周期和交易日历
    """
    def __init__(
        self,
        stock_pool_manager: StockPoolManager | None = None,
        data_loader: DataLoader | None = None,
    ) -> None:
        self.logger = get_logger(self.__class__.__name__)
        self.stock_pool_manager = stock_pool_manager or StockPoolManager("data_baseline_stock_pool")
        self.data_loader = data_loader or DataLoader(manager_name="data_baseline_data_loader")
        # 设置数据加载器到股票池管理器
        if self.data_loader:
            self.stock_pool_manager.set_data_loader(self.data_loader)
        # 缓存
        self._stock_lifecycle_cache: dict[str, StockLifecycle] = {}
        self._trading_days_cache: dict[tuple[str, str], list[str]] = {}
        # 股票池文件缓存管理器
        self._stock_pool_file_cache = StockPoolCache()
        # 基准结果缓存管理器
        self._baseline_cache = BaselineResultCache()
        self.logger.info("DataBaselineService 初始化完成")

    def _generate_config_hash(self, **kwargs: object) -> str:
        """生成配置哈希

        Args:
            **kwargs: 配置参数

        Returns:
            str: 配置哈希
        """
        # 按键排序以确保一致性
        sorted_items = sorted(kwargs.items())
        config_str = json.dumps(sorted_items, default=str, separators=(",", ":"))
        return hashlib.md5(config_str.encode("utf-8")).hexdigest()

    def calculate_baseline(
        self,
        data_type: DataType,
        start_date: str,
        end_date: str,
        include_delisted: bool = False,
        include_suspended: bool = True,
        trace_id: str | None = None,
    ) -> DataBaseline:
        """计算数据基准

        Args:
            data_type: 数据类型
            start_date: 开始日期(YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)
            include_delisted: 是否包含退市股票
            include_suspended: 是否包含停牌股票

        Returns:
            数据基准计算结果
        """
        try:
            # 生成缓存键(包含股票池版本号)
            stock_pool_version = self._get_stock_pool_version()
            # 生成缓存参数
            test_name = f"baseline_{data_type.value}"
            config_params = {
                "data_type": data_type.value,
                "start_date": start_date,
                "end_date": end_date,
                "include_delisted": include_delisted,
                "include_suspended": include_suspended,
                "stock_pool_version": stock_pool_version,
            }
            config_hash = self._generate_config_hash(**config_params)
            # 检查缓存
            cached_baseline = self._baseline_cache.get_result(test_name, config_hash)
            if cached_baseline is not None:
                if not isinstance(cached_baseline, dict):
                    raise TypeError(
                        f"基准结果缓存格式错误: expected dict, got {type(cached_baseline).__name__}"
                    )
                self.logger.info(f"基准结果缓存命中: {data_type.value}, {start_date} ~ {end_date}")
                # 记录缓存命中审计日志
                audit_logger.log(
                    stage="data_baseline_cache",
                    event="cache_hit",
                    data={
                        "test_name": test_name,
                        "config_hash": config_hash,
                        "data_type": data_type.value,
                        "start_date": start_date,
                        "end_date": end_date,
                        "expected_records": cached_baseline.get("expected_records", 0),
                        "active_stocks": cached_baseline.get("active_stocks", 0),
                    },
                    trace_id=trace_id,
                )
                # 将字典转换回DataBaseline对象
                field_names = {field.name for field in fields(DataBaseline)}
                filtered_data = {k: v for k, v in cached_baseline.items() if k in field_names}
                # 处理特殊字段
                if "data_type" in filtered_data:
                    filtered_data["data_type"] = DataType(filtered_data["data_type"])
                if "calculation_time" in filtered_data and filtered_data["calculation_time"]:
                    filtered_data["calculation_time"] = datetime.fromisoformat(
                        filtered_data["calculation_time"]
                    )
                return DataBaseline(**filtered_data)
            self.logger.info(f"开始计算数据基准: {data_type.value}, {start_date} ~ {end_date}")
            # 获取全量股票信息
            all_stocks = self._get_all_stocks_with_lifecycle()
            if not all_stocks:
                raise ValueError("无法获取股票信息")
            # 获取交易日列表
            trading_days = self._get_trading_days(start_date, end_date)
            if not trading_days:
                raise ValueError("无法获取交易日信息")
            # 过滤股票
            filtered_stocks = self._filter_stocks_by_status(
                all_stocks, include_delisted, include_suspended
            )
            # 计算每只股票的预期记录数
            stock_details = {}
            total_expected_records = 0
            active_stocks_count = 0
            for symbol, lifecycle in filtered_stocks.items():
                # 计算该股票在时间范围内的活跃交易日
                active_days = self._get_active_trading_days(lifecycle, trading_days)
                expected_count = self._calculate_expected_count_for_stock(
                    data_type, symbol, active_days
                )
                stock_details[symbol] = {
                    "lifecycle": lifecycle,
                    "active_trading_days": len(active_days),
                    "expected_records": expected_count,
                    "first_active_date": active_days[0] if active_days else None,
                    "last_active_date": active_days[-1] if active_days else None,
                }
                total_expected_records += expected_count
                if expected_count > 0:
                    active_stocks_count += 1
            # 构建基准结果
            baseline = DataBaseline(
                data_type=data_type,
                total_stocks=len(all_stocks),
                active_stocks=active_stocks_count,
                total_trading_days=len(trading_days),
                expected_records=total_expected_records,
                start_date=start_date,
                end_date=end_date,
                calculation_time=datetime.now(),
                stock_details=stock_details,
                trading_days=trading_days,
            )
            # 记录审计日志
            audit_logger.log(
                stage="data_baseline_calculation",
                event="baseline_calculated",
                data={
                    "data_type": data_type.value,
                    "start_date": start_date,
                    "end_date": end_date,
                    "total_stocks": baseline.total_stocks,
                    "active_stocks": baseline.active_stocks,
                    "expected_records": baseline.expected_records,
                    "trading_days": len(trading_days),
                    "calculation_time_ms": round(
                        (datetime.now() - baseline.calculation_time).total_seconds() * 1000, 2
                    ),
                },
                trace_id=trace_id,
            )
            self.logger.info(
                f"数据基准计算完成: {data_type.value}, "
                f"总股票数={baseline.total_stocks}, "
                f"活跃股票数={baseline.active_stocks}, "
                f"预期记录数={baseline.expected_records}"
            )
            # 保存到缓存
            baseline_dict = baseline.to_dict()
            cache_saved = self._baseline_cache.set_result(test_name, config_hash, baseline_dict)
            if cache_saved:
                self.logger.debug(f"基准结果已保存到缓存: {test_name}, {config_hash}")
                # 记录缓存存储审计日志
                audit_logger.log(
                    stage="data_baseline_cache",
                    event="cache_store",
                    data={
                        "test_name": test_name,
                        "config_hash": config_hash,
                        "data_type": data_type.value,
                        "expected_records": baseline.expected_records,
                        "active_stocks": baseline.active_stocks,
                    },
                    trace_id=trace_id,
                )
            else:
                self.logger.warning(f"基准结果缓存保存失败: {test_name}, {config_hash}")
                # 记录缓存存储失败审计日志
                audit_logger.log(
                    stage="data_baseline_cache",
                    event="cache_store_failed",
                    data={
                        "test_name": test_name,
                        "config_hash": config_hash,
                        "data_type": data_type.value,
                    },
                    trace_id=trace_id,
                )
            return baseline
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(f"数据基准计算失败: {e}")
            audit_logger.log(
                stage="data_baseline_calculation",
                event="baseline_calculation_failed",
                data={
                    "error": str(e),
                    "data_type": data_type.value,
                    "start_date": start_date,
                    "end_date": end_date,
                    "error_type": type(e).__name__,
                },
                trace_id=trace_id,
            )
            raise

    def _get_all_stocks_with_lifecycle(self) -> dict[str, StockLifecycle]:
        """获取全量股票及其生命周期信息(带文件缓存优化)"""
        try:
            # 优先尝试从文件缓存获取股票池数据
            stocks_df = self._stock_pool_file_cache.get_cached_stock_pool()
            if stocks_df is None or stocks_df.empty:
                self.logger.info("文件缓存无效, 从网络获取股票池数据")
                # 从网络获取全量股票数据
                stocks_df = self.stock_pool_manager.get_all_stocks_full()
                if stocks_df is None or stocks_df.empty:
                    self.logger.warning("未获取到股票信息")
                    return {}
                # 保存到文件缓存
                cache_saved = self._stock_pool_file_cache.save_stock_pool_to_cache(stocks_df)
                if cache_saved:
                    self.logger.info("股票池数据已保存到文件缓存")
                else:
                    self.logger.warning("保存股票池数据到文件缓存失败")
            else:
                self.logger.info(f"从文件缓存加载股票池数据: {len(stocks_df)} 只股票")
            stocks_dict = {}
            for _, row in stocks_df.iterrows():
                symbol = str(row.get("symbol", ""))
                if not symbol:
                    continue
                # 解析股票状态
                status_value = str(row.get("status", "-1"))
                try:
                    status = StockStatus(status_value)
                except ValueError:
                    status = StockStatus.UNKNOWN
                # 构建生命周期对象
                lifecycle = StockLifecycle(
                    symbol=symbol,
                    name=str(row.get("name", "")),
                    list_date=self._normalize_date(row.get("list_date")),
                    delist_date=self._normalize_date(row.get("delist_date")),
                    status=status,
                    exchange=str(row.get("exchange", "UNKNOWN")),
                )
                stocks_dict[symbol] = lifecycle
            self.logger.info(f"获取 {len(stocks_dict)} 只股票的生命周期信息")
            return stocks_dict
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error(f"获取股票生命周期信息失败: {e}")
            return {}

    def check_health(self) -> None:
        """运行轻量级检查以确保依赖项功能正常"""
        issues: list[str] = []
        if self.stock_pool_manager is None:
            issues.append("StockPoolManager 未初始化")
        try:
            _ = self.get_baseline_cache_stats()
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            issues.append(f"基准缓存不可用: {exc}")
        try:
            today = datetime.now().date()
            sample_start = (today - timedelta(days=7)).strftime("%Y-%m-%d")
            sample_end = today.strftime("%Y-%m-%d")
            trading_days = self._get_trading_days(sample_start, sample_end)
            if not trading_days:
                issues.append("交易日历返回空结果")
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            issues.append(f"交易日历检查失败: {exc}")
        if issues:
            message = "; ".join(issues)
            self.logger.error(f"DataBaselineService 健康检查失败: {message}")
            raise RuntimeError(message)

    def get_stock_pool_cache_stats(self) -> JsonDict:
        """获取股票池缓存统计信息"""
        return _json_dict(self._stock_pool_file_cache.get_cache_stats())

    def clear_stock_pool_cache(self) -> bool:
        """清空股票池缓存"""
        return self._stock_pool_file_cache.clear_cache()

    def is_stock_pool_cache_valid(self) -> bool:
        """检查股票池缓存是否有效"""
        return self._stock_pool_file_cache.is_cache_valid()

    def _get_trading_days(self, start_date: str, end_date: str) -> list[str]:
        """从日历服务加载交易日并拒绝降级结果"""
        cache_key = (start_date, end_date)
        if cache_key in self._trading_days_cache:
            return self._trading_days_cache[cache_key]
        try:
            calendar_service = get_calendar_service()
            result = calendar_service.get_trading_days(start_date, end_date)
            if not result.trading_days:
                raise RuntimeError(
                    f"交易日历返回空结果: start={start_date}, end={end_date}"
                )
            source_value = getattr(result.source, "value", result.source)
            if str(source_value) == "workday_fallback":
                raise RuntimeError("交易日历处于工作日回退模式")
            self._trading_days_cache[cache_key] = result.trading_days
            self.logger.debug(
                "加载交易日: %s ~ %s, 数量=%d",
                start_date,
                end_date,
                len(result.trading_days),
            )
            return result.trading_days
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            self.logger.error(f"获取交易日失败: {exc}")
            raise

    def _filter_stocks_by_status(
        self, all_stocks: dict[str, StockLifecycle], include_delisted: bool, include_suspended: bool
    ) -> dict[str, StockLifecycle]:
        """根据状态过滤股票"""
        filtered = {}
        for symbol, lifecycle in all_stocks.items():
            # 检查退市状态
            if lifecycle.status == StockStatus.DELISTED and not include_delisted:
                continue
            # 检查停牌状态
            if lifecycle.status == StockStatus.SUSPENDED and not include_suspended:
                continue
            filtered[symbol] = lifecycle
        self.logger.debug(
            f"股票状态过滤: 原始={len(all_stocks)}, "
            f"过滤后={len(filtered)}, "
            f"包含退市={include_delisted}, 包含停牌={include_suspended}"
        )
        return filtered

    def _get_active_trading_days(
        self, lifecycle: StockLifecycle, trading_days: list[str]
    ) -> list[str]:
        """获取股票在指定交易日列表中的活跃日期"""
        active_days = []
        for day in trading_days:
            if lifecycle.is_active_on_date(day):
                active_days.append(day)
        return active_days

    def _calculate_expected_count_for_stock(
        self, data_type: DataType, symbol: str, active_days: list[str]
    ) -> int:
        """计算单只股票的预期记录数"""
        if not active_days:
            return 0
        if data_type == DataType.STOCK:
            # 股票日线数据: 每个交易日一条记录
            return len(active_days)
        elif data_type == DataType.FUND_DATA:
            # 资金数据: 根据实际业务逻辑计算
            # 假设每个交易日有多种资金类型的数据
            # 这里需要根据实际的资金数据结构调整
            fund_types_per_day = 5  # 假设每天5种资金类型
            return len(active_days) * fund_types_per_day
        elif data_type == DataType.STOCK_BASIC:
            # 股票基本信息: 通常每只股票只有一条记录
            return 1
        elif data_type == DataType.SHARE_CAPITAL:
            # 股本数据: 每个交易日一条记录(如果有更新)
            return len(active_days)
        elif data_type == DataType.INDEX_DAILY:
            # 指数日线数据：按"每个交易日一条记录/每个指数一份文件"的口径进行基准估算
            return len(active_days)
        else:
            self.logger.warning(f"未知数据类型: {data_type}")
            return 0

    def _normalize_date(self, date_value: object) -> str | None:
        """标准化日期格式为 YYYY-MM-DD"""
        if date_value is None:
            return None
        try:
            # 处理不同的日期格式
            date_str = str(date_value).strip()
            if not date_str or date_str.lower() in ["nan", "none", "nat", ""]:
                return None
            # 尝试解析不同格式
            for fmt in ["%Y-%m-%d", "%Y%m%d", "%Y/%m/%d"]:
                try:
                    dt = datetime.strptime(date_str, fmt)
                    return dt.strftime("%Y-%m-%d")
                except ValueError:
                    continue
            # 如果都失败了, 记录警告
            self.logger.warning(f"无法解析日期格式: {date_value}")
            return None
        except (TypeError, ValueError) as e:
            self.logger.warning(f"日期标准化失败: {date_value}, 错误: {e}")
            return None

    def get_baseline_summary(self, baseline: DataBaseline) -> JsonDict:
        """获取基准摘要信息"""
        return {
            "data_type": baseline.data_type.value,
            "total_stocks": baseline.total_stocks,
            "active_stocks": baseline.active_stocks,
            "total_trading_days": baseline.total_trading_days,
            "expected_records": baseline.expected_records,
            "start_date": baseline.start_date,
            "end_date": baseline.end_date,
            "calculation_time": baseline.calculation_time.isoformat(),
            "average_records_per_stock": (
                baseline.expected_records / baseline.active_stocks
                if baseline.active_stocks > 0
                else 0
            ),
            "coverage_rate": (
                baseline.active_stocks / baseline.total_stocks if baseline.total_stocks > 0 else 0
            ),
        }

    def _get_stock_pool_version(self) -> str:
        """获取股票池版本号

        Returns:
            股票池版本号字符串
        """
        try:
            # 获取股票池缓存统计信息作为版本标识
            cache_stats = self._stock_pool_file_cache.get_cache_stats()
            # 使用缓存文件的修改时间和大小作为版本
            if cache_stats and "last_modified" in cache_stats and "file_size" in cache_stats:
                version_components = [
                    str(cache_stats.get("last_modified", 0)),
                    str(cache_stats.get("file_size", 0)),
                    str(cache_stats.get("record_count", 0)),
                ]
                return "_".join(version_components)
            # 如果无法获取缓存统计, 使用当前日期作为版本
            return datetime.now().strftime("%Y%m%d")
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning(f"获取股票池版本号失败: {e}")
            return "unknown"

    def get_baseline_cache_stats(self) -> JsonDict:
        """获取基准结果缓存统计信息

        Returns:
            缓存统计信息
        """
        return _json_dict(self._baseline_cache.get_cache_stats())

    def cleanup_expired_baseline_caches(self) -> int:
        """清理过期的基准结果缓存
        Returns:
            清理的缓存数量
        """
        return self._baseline_cache.cleanup_expired_caches()

    def clear_baseline_caches(self) -> bool:
        """清空所有基准结果缓存
        Returns:
            清理是否成功
        """
        return self._baseline_cache.clear_all_caches()

    def get_baseline(
        self,
        data_type: DataType,
        years: int = 3,
        include_delisted: bool = False,
        include_suspended: bool = True,
        trace_id: str | None = None,
    ) -> DataBaseline:
        """获取数据基线(便捷方法，默认近3年)

        此方法是calculate_baseline()的便捷封装，默认计算从今天往前N年的数据基线。
        用于缺口分析等场景，避免每次都手动计算日期范围。

        Args:
            data_type: 数据类型
            years: 往前计算的年数，默认3年
            include_delisted: 是否包含退市股票
            include_suspended: 是否包含停牌股票
            trace_id: 追踪ID

        Returns:
            DataBaseline: 数据基线对象

        示例:
            # 获取近3年的股票数据基线
            baseline = service.get_baseline(DataType.STOCK)

            # 获取近5年的基金数据基线
            baseline = service.get_baseline(DataType.FUND_DATA, years=5)
        """
        # 计算日期范围：从今天往前N年
        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=years * 365)).strftime("%Y-%m-%d")

        self.logger.info(
            f"获取数据基线: {data_type.value}, 往前{years}年 ({start_date} ~ {end_date})"
        )

        # 调用底层计算方法
        return self.calculate_baseline(
            data_type=data_type,
            start_date=start_date,
            end_date=end_date,
            include_delisted=include_delisted,
            include_suspended=include_suspended,
            trace_id=trace_id,
        )

    def clear_cache(self) -> None:
        """清空缓存"""
        self._stock_lifecycle_cache.clear()
        self._trading_days_cache.clear()
        # 同时清空基准结果缓存
        self.clear_baseline_caches()
        self.logger.info("数据基准服务缓存已清空")


class DataBaselineServiceLike(Protocol):
    def get_baseline(
        self,
        data_type: DataType,
        years: int = 3,
        include_delisted: bool = False,
        include_suspended: bool = True,
        trace_id: str | None = None,
    ) -> DataBaseline:
        ...


_DATA_BASELINE_SERVICE_LOCK = RLock()
_configured_data_baseline_service_provider: "Callable[[], DataBaselineService] | None" = None


def configure_data_baseline_service(provider: Callable[[], DataBaselineService]) -> None:
    """由组合根注入唯一的 DataBaselineService provider。"""
    global _configured_data_baseline_service_provider

    with _DATA_BASELINE_SERVICE_LOCK:
        _configured_data_baseline_service_provider = provider


def clear_configured_data_baseline_service_for_tests() -> None:
    """仅供测试隔离组合根注入的 baseline facade。"""
    global _configured_data_baseline_service_provider

    with _DATA_BASELINE_SERVICE_LOCK:
        _configured_data_baseline_service_provider = None


def get_data_baseline_service() -> DataBaselineService:
    """返回组合根配置的 baseline singleton，不在模块内构造或缓存。"""
    with _DATA_BASELINE_SERVICE_LOCK:
        provider = _configured_data_baseline_service_provider
    if provider is not None:
        return provider()
    raise RuntimeError(
        "DataBaselineService 尚未由组合根配置；请先调用 "
        "bootstrap_app_services.register_di_lifecycle_services()"
    )


def set_data_baseline_service(service: DataBaselineService | None) -> None:
    """测试兼容 hook：显式配置 facade provider，不在模块内创建服务。"""
    if service is None:
        clear_configured_data_baseline_service_for_tests()
        return
    configure_data_baseline_service(lambda: service)


def resolve_data_baseline_service(
    data_baseline_service: DataBaselineServiceLike | None = None,
    *,
    owner: object | None = None,
) -> DataBaselineServiceLike:
    """Resolve data-baseline service: injected, owner, then legacy singleton getter."""
    if data_baseline_service is not None:
        return data_baseline_service

    if owner is not None:
        injected = getattr(owner, "data_baseline_service", None)
        if injected is not None:
            return cast(DataBaselineServiceLike, injected)
        injected_private = getattr(owner, "_data_baseline_service", None)
        if injected_private is not None:
            return cast(DataBaselineServiceLike, injected_private)

    return get_data_baseline_service()
