#!/usr/bin/env python3
"""
交易日历服务 - 适配当前项目架构

提供统一的交易日历管理，支持多级数据源和缓存机制。
这是从333项目借鉴但完全适配当前项目的独立实现。
"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from threading import RLock

import pandas as pd

from zinfra.config.secret_provider import get_secret_provider
from zinfra.logging import get_logger

logger = get_logger(__name__)

_CALENDAR_SERVICE_LOCK = RLock()
_configured_calendar_service_provider: "Callable[[], TradingCalendarService] | None" = None


class CalendarSource(Enum):
    """交易日历数据源枚举"""

    LOCAL_FILE = "local_file"
    LOCAL_CACHE = "local_cache"
    TUSHARE = "tushare"


@dataclass(frozen=True)
class TradingDaysResult:
    """交易日历查询结果（用于上游做降级检测与审计）。"""

    trading_days: list[str]
    source: CalendarSource
    cache_hit: bool
    error_message: str | None = None


class TradingCalendarService:
    """交易日历服务 - 简化版，专注核心功能"""

    def __init__(self) -> None:
        """初始化交易日历服务"""
        # 内存缓存（简化实现，不使用数据库）
        self._memory_cache: dict[str, list[str]] = {}
        self._tushare_pro = None
        logger.info("交易日历服务初始化完成（简化版）")

    def get_trading_dates(
        self,
        start_date: str,
        end_date: str,
        source: CalendarSource | None = None,
        force_refresh: bool = False,
    ) -> list[str]:
        """获取交易日列表（legacy 接口）。

        推荐使用 `get_trading_days()` 以便上游识别降级来源。

        Args:
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)
            source: 指定数据源（可选）
            force_refresh: 是否强制刷新

        Returns:
            交易日列表
        """
        _ = source
        result = self.get_trading_days(
            start_date=start_date,
            end_date=end_date,
            force_refresh=force_refresh,
        )
        return result.trading_days

    def get_trading_days(
        self,
        start_date: str,
        end_date: str,
        force_refresh: bool = False,
    ) -> TradingDaysResult:
        """获取交易日历查询结果（带来源信息）。"""
        try:
            if not self._validate_date_range(start_date, end_date):
                logger.warning("日期范围无效: %s ~ %s", start_date, end_date)
                return TradingDaysResult(
                    trading_days=[],
                    source=CalendarSource.LOCAL_FILE,
                    cache_hit=False,
                    error_message="invalid_date_range",
                )

            cache_key = f"{start_date}_{end_date}"

            if not force_refresh and cache_key in self._memory_cache:
                logger.debug("命中缓存: %s", cache_key)
                return TradingDaysResult(
                    trading_days=self._memory_cache[cache_key],
                    source=CalendarSource.LOCAL_CACHE,
                    cache_hit=True,
                    error_message=None,
                )

            local_days = self._get_from_local_file(start_date, end_date)
            if local_days:
                self._memory_cache[cache_key] = local_days
                return TradingDaysResult(
                    trading_days=local_days,
                    source=CalendarSource.LOCAL_FILE,
                    cache_hit=False,
                    error_message=None,
                )

            return TradingDaysResult(
                trading_days=[],
                source=CalendarSource.LOCAL_FILE,
                cache_hit=False,
                error_message="local_calendar_missing_or_insufficient_coverage",
            )

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            logger.error("获取交易日历失败: %s", e, exc_info=True)
            return TradingDaysResult(
                trading_days=[],
                source=CalendarSource.LOCAL_FILE,
                cache_hit=False,
                error_message=str(e),
            )

    def check_health(self) -> None:
        """健康检查（迁移期最小实现）。"""
        return None

    def is_trading_day(self, check_date: str) -> bool:
        """检查指定日期是否为交易日"""
        try:
            trading_days = self.get_trading_dates(check_date, check_date)
            return check_date in trading_days
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error("检查交易日失败: %s", e)
            return False

    def clear_cache(self) -> bool:
        """清理内存缓存"""
        try:
            self._memory_cache.clear()
            logger.info("缓存清理完成")
            return True
        except (RuntimeError, AttributeError) as e:
            logger.error("清理缓存失败: %s", e)
            return False

    # ==================== 私有方法 ====================

    def _validate_date_range(self, start_date: str, end_date: str) -> bool:
        """验证日期范围"""
        try:
            start_dt = pd.to_datetime(start_date)
            end_dt = pd.to_datetime(end_date)
            return start_dt <= end_dt
        except (TypeError, ValueError):
            return False

    def get_from_tushare(self, start_date: str, end_date: str) -> list[str] | None:
        """从Tushare获取交易日"""
        try:
            if not self._tushare_pro:
                self.initialize_tushare()

            if not self._tushare_pro:
                return None

            # 调用Tushare交易日历API
            df = self._tushare_pro.trade_cal(
                exchange="SSE",
                start_date=start_date.replace("-", ""),
                end_date=end_date.replace("-", ""),
            )

            if df is not None and not df.empty:
                # 筛选交易日
                trading_days = df[df["is_open"] == 1]["cal_date"].tolist()
                # 转换日期格式
                formatted_days = []
                for day in trading_days:
                    try:
                        formatted_day = pd.to_datetime(day).strftime("%Y-%m-%d")
                        formatted_days.append(formatted_day)
                    except (TypeError, ValueError) as e:
                        logger.warning("日期格式转换失败: %s, 错误: %s", day, e)
                        continue

                return formatted_days

            return None
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.warning("从Tushare获取交易日失败: %s", e)
            return None

    def _get_from_local_file(self, start_date: str, end_date: str) -> list[str] | None:
        """从本地统一落盘读取交易日历（SSOT）。"""
        try:
            p = Path("trad_data") / "unified" / "trading_calendar.csv"
            if not p.exists():
                return None

            df = pd.read_csv(p, dtype=str)
            if df.empty:
                return None

            # 兼容列名：优先 trade_date，其次 date/cal_date
            col = None
            for c in ("trade_date", "date", "cal_date"):
                if c in df.columns:
                    col = c
                    break
            if col is None:
                return None

            s_all = df[col].astype(str).str.replace("-", "", regex=False)
            s_all = s_all[s_all.str.len() >= 8]
            if s_all.empty:
                return None

            start_ymd = start_date.replace("-", "")
            end_ymd = end_date.replace("-", "")

            # 严格覆盖校验：本地日历必须覆盖完整窗口，否则交由上游走 Tushare/离线 fail-fast。
            all_unique = sorted(set(s_all.tolist()))
            if not all_unique:
                return None
            if start_ymd < all_unique[0] or end_ymd > all_unique[-1]:
                return None

            s = s_all[(s_all >= start_ymd) & (s_all <= end_ymd)]
            if s.empty:
                return None

            # 输出统一 YYYY-MM-DD
            out: list[str] = []
            for x in s.tolist():
                try:
                    out.append(pd.to_datetime(str(x)).strftime("%Y-%m-%d"))
                except (TypeError, ValueError):
                    continue
            return out
        except (KeyError, TypeError, ValueError):
            return None

    def initialize_tushare(self) -> None:
        """初始化Tushare连接"""
        try:
            import tushare as ts  # type: ignore[import-untyped]  # Upstream has no py.typed marker.
            token = get_secret_provider().get_optional("TUSHARE_TOKEN", default="")

            if token:
                ts.set_token(token)
                self._tushare_pro = ts.pro_api()
                logger.info("Tushare API初始化成功")
            else:
                logger.warning("未配置Tushare token")
                self._tushare_pro = None
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            logger.warning("Tushare初始化失败: %s", e)
            self._tushare_pro = None


def configure_calendar_service(provider: Callable[[], TradingCalendarService]) -> None:
    """由组合根配置唯一的交易日历 provider。"""
    global _configured_calendar_service_provider
    with _CALENDAR_SERVICE_LOCK:
        _configured_calendar_service_provider = provider


def clear_configured_calendar_service_for_tests() -> None:
    """仅供测试隔离交易日历 facade。"""
    global _configured_calendar_service_provider
    with _CALENDAR_SERVICE_LOCK:
        _configured_calendar_service_provider = None


def get_calendar_service() -> TradingCalendarService:
    """返回组合根配置的交易日历 singleton，不在模块内构造或缓存。"""
    with _CALENDAR_SERVICE_LOCK:
        provider = _configured_calendar_service_provider
    if provider is None:
        raise RuntimeError("TradingCalendarService 尚未由组合根配置")
    return provider()
