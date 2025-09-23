#!/usr/bin/env python3
"""
交易日历服务

提供统一的交易日历管理, 支持多数据和缓存机制:
- 优先使用本地缓存的真实交易日历
- Tushare作为备用数据
- 降级到工作日近似
"""

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

import pandas as pd

from config.path_manager import PathManager
from core.audit import audit_logger

logger = logging.getLogger(__name__)


class CalendarSource(Enum):
    """交易日历数据枚举"""

    LOCAL_CACHE = "local_cache"
    TUSHARE = "tushare"
    WORKDAY_FALLBACK = "workday_fallback"


@dataclass
class CalendarResult:
    """交易日历查询结果"""

    trading_days: list[str]
    source: CalendarSource
    cache_hit: bool
    error_message: str | None = None


class TradingCalendarService:
    """交易日历服务

    提供统一的交易日历管理, 支持多级数据和缓存机制.
    """

    def __init__(self, cache_dir: str | None = None):
        """初始化交易日历服务

        Args:
            cache_dir: 缓存目录路径, 默认使用系统配置
        """
        if cache_dir:
            self.cache_dir = Path(cache_dir)
        else:
            path_manager = PathManager()
            self.cache_dir = path_manager.get_data_dir("calendar_cache")
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        # 缓存文件路径
        self.db_path = self.cache_dir / "trading_calendar.db"
        self.json_cache_path = self.cache_dir / "trading_days_cache.json"

        # 内存缓存
        self._memory_cache: dict[str, list[str]] = {}

        # 初始化数据库
        self._init_database()

        # Tushare相关
        self._tushare_pro = None

        logger.info(f"交易日历服务初始化完成, 缓存目录: {self.cache_dir}")

    def get_trading_days(
        self, start_date: str, end_date: str, force_refresh: bool = False
    ) -> CalendarResult:
        """获取交易日列表

        Args:
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)
            force_refresh: 是否强制刷新缓存

        Returns:
            CalendarResult: 交易日历查询结果
        """
        try:
            # 参数校验
            if not self._validate_date_range(start_date, end_date):
                return CalendarResult(
                    trading_days=[],
                    source=CalendarSource.WORKDAY_FALLBACK,
                    cache_hit=False,
                    error_message="日期范围无效",
                )

            cache_key = f"{start_date}_{end_date}"

            # 1. 检查内存缓存
            if not force_refresh and cache_key in self._memory_cache:
                return CalendarResult(
                    trading_days=self._memory_cache[cache_key],
                    source=CalendarSource.LOCAL_CACHE,
                    cache_hit=True,
                )

            # 2. 检查本地数据库缓存
            if not force_refresh:
                cached_days = self._get_from_database(start_date, end_date)
                if cached_days:
                    self._memory_cache[cache_key] = cached_days
                    return CalendarResult(
                        trading_days=cached_days, source=CalendarSource.LOCAL_CACHE, cache_hit=True
                    )

            # 3. 尝试从Tushare获取
            tushare_days = self._get_from_tushare(start_date, end_date)
            if tushare_days:
                # 保存到缓存
                self._save_to_database(tushare_days, start_date, end_date)
                self._memory_cache[cache_key] = tushare_days

                return CalendarResult(
                    trading_days=tushare_days, source=CalendarSource.TUSHARE, cache_hit=False
                )

            # 4. 降级到工作日近似
            workday_fallback = self._get_workday_fallback(start_date, end_date)
            self._memory_cache[cache_key] = workday_fallback

            return CalendarResult(
                trading_days=workday_fallback,
                source=CalendarSource.WORKDAY_FALLBACK,
                cache_hit=False,
                error_message="使用工作日近似, 可能不准确",
            )

        except Exception as e:
            logger.error(f"获取交易日历失败: {e}", exc_info=True)

            # 紧急降级
            emergency_days = self._get_workday_fallback(start_date, end_date)
            return CalendarResult(
                trading_days=emergency_days,
                source=CalendarSource.WORKDAY_FALLBACK,
                cache_hit=False,
                error_message=f"服务异常, 使用工作日近似: {str(e)}",
            )

    def check_health(self) -> None:
        """Validate that the calendar service returns reliable trading days."""

        today = datetime.now().date()
        start = (today - timedelta(days=7)).strftime("%Y-%m-%d")
        end = today.strftime("%Y-%m-%d")
        result = self.get_trading_days(start, end)
        if not result.trading_days:
            raise RuntimeError("Trading calendar returned an empty result; check the data source")
        if result.source == CalendarSource.WORKDAY_FALLBACK:
            raise RuntimeError("Trading calendar is running in workday-fallback mode")

    def is_trading_day(self, check_date: str) -> bool:
        """检查指定日期是否为交易日

        Args:
            check_date: 检查日期 (YYYY-MM-DD)

        Returns:
            bool: 是否为交易日
        """
        try:
            # 获取当天的交易日历
            result = self.get_trading_days(check_date, check_date)
            return check_date in result.trading_days
        except Exception as e:
            logger.error(f"检查交易日失败: {e}")
            # 降级到工作日判断
            try:
                check_dt = pd.to_datetime(check_date)
                return check_dt.weekday() < 5  # 周一到周五
            except Exception:
                return False

    def get_cache_info(self) -> dict[str, Any]:
        """获取缓存信息

        Returns:
            Dict: 缓存统计信息
        """
        try:
            info = {
                "memory_cache_size": len(self._memory_cache),
                "cache_dir": str(self.cache_dir),
                "db_exists": self.db_path.exists(),
                "json_cache_exists": self.json_cache_path.exists(),
            }

            # 数据库统计
            if self.db_path.exists():
                with sqlite3.connect(self.db_path) as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT COUNT(*) FROM trading_calendar")
                    info["db_record_count"] = cursor.fetchone()[0]

            return info
        except Exception as e:
            logger.error(f"获取缓存信息失败: {e}")
            return {"error": str(e)}

    def clear_cache(self, keep_database: bool = True) -> bool:
        """清理缓存

        Args:
            keep_database: 是否保留数据库缓存

        Returns:
            bool: 清理是否成功
        """
        try:
            # 清理内存缓存
            self._memory_cache.clear()

            # 清理JSON缓存
            if self.json_cache_path.exists():
                self.json_cache_path.unlink()

            # 可选清理数据库
            if not keep_database and self.db_path.exists():
                self.db_path.unlink()
                self._init_database()

            logger.info("缓存清理完成")
            return True
        except Exception as e:
            logger.error(f"清理缓存失败: {e}")
            return False

    # ==================== 私有方法 ====================

    def _init_database(self):
        """初始化数据库"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS trading_calendar (
                        trade_date DATE PRIMARY KEY,
                        is_trading_day INTEGER NOT NULL,
                        exchange TEXT DEFAULT 'SSE',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """
                )

                # 创建索引
                cursor.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_trade_date
                    ON trading_calendar(trade_date)
                """
                )

                conn.commit()
                logger.debug("交易日历数据库初始化完成")
        except Exception as e:
            logger.error(f"数据库初始化失败: {e}")

    def _validate_date_range(self, start_date: str, end_date: str) -> bool:
        """验证日期范围"""
        try:
            start_dt = pd.to_datetime(start_date)
            end_dt = pd.to_datetime(end_date)
            return start_dt <= end_dt
        except Exception:
            # 记录日志并返回False表示日期无效
            logger.warning(f"日期范围验证失败: start_date={start_date}, end_date={end_date}")
            return False

    def _get_from_database(self, start_date: str, end_date: str) -> list[str] | None:
        """从数据库获取交易日"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT trade_date FROM trading_calendar
                    WHERE trade_date BETWEEN ? AND ?
                    AND is_trading_day = 1
                    ORDER BY trade_date
                """,
                    (start_date, end_date),
                )

                rows = cursor.fetchall()
                if rows:
                    return [row[0] for row in rows]
                return None
        except Exception as e:
            logger.error(f"从数据库获取交易日失败: {e}")
            return None

    def _get_from_tushare(self, start_date: str, end_date: str) -> list[str] | None:
        """从Tushare获取交易日"""
        try:
            if not self._tushare_pro:
                self._init_tushare()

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
                    except Exception as e:
                        logger.warning(f"日期格式转换失败: {day}, 错误: {e}")
                        continue

                logger.info(f"从Tushare获取交易日: {len(formatted_days)}天")
                return formatted_days

            return None
        except Exception as e:
            logger.error(f"从Tushare获取交易日失败: {e}")
            return None

    def _init_tushare(self):
        """初始化Tushare连接"""
        try:
            import tushare as ts

            from config.unified_config import get_config

            config = get_config()
            token = config.get("tushare", {}).get("token")

            if token:
                ts.set_token(token)
                self._tushare_pro = ts.pro_api()
                logger.info("Tushare API初始化成功")
            else:
                logger.warning("未配置Tushare token, 跳过Tushare数据")
        except Exception as e:
            logger.error(f"Tushare初始化失败: {e}")
            self._tushare_pro = None

    def _save_to_database(self, trading_days: list[str], start_date: str, end_date: str):
        """保存交易日到数据库"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # 生成完整的日期范围
                all_dates = pd.date_range(start=start_date, end=end_date, freq="D")

                # 准备插入数据
                records = []
                for single_date in all_dates:
                    date_str = single_date.strftime("%Y-%m-%d")
                    is_trading = 1 if date_str in trading_days else 0
                    records.append((date_str, is_trading, "SSE"))

                # 批量插入（使用REPLACE避免重复）
                cursor.executemany(
                    """
                    REPLACE INTO trading_calendar (trade_date, is_trading_day, exchange)
                    VALUES (?, ?, ?)
                """,
                    records,
                )

                conn.commit()
                logger.info(f"保存交易日历到数据库: {len(records)}条记录")
        except Exception as e:
            logger.error(f"保存交易日历到数据库失败: {e}")

    def _get_workday_fallback(self, start_date: str, end_date: str) -> list[str]:
        """工作日降级方案"""
        try:
            # 使用pandas工作日范围
            trading_days = pd.bdate_range(
                start=start_date,
                end=end_date,
                freq="C",  # 自定义工作日
                weekmask="Mon Tue Wed Thu Fri",  # 周一到周五
            )

            result = [day.strftime("%Y-%m-%d") for day in trading_days]
            logger.warning(f"使用工作日降级方案: {len(result)}天")
            return result
        except Exception as e:
            logger.error(f"工作日降级方案失败: {e}")
            return []


# 全局单例实例
_calendar_service_instance: TradingCalendarService | None = None


def get_calendar_service() -> TradingCalendarService:
    """获取交易日历服务单例

    Returns:
        TradingCalendarService: 交易日历服务实例
    """
    global _calendar_service_instance
    if _calendar_service_instance is None:
        _calendar_service_instance = TradingCalendarService()
    return _calendar_service_instance


# 兼容性函数, 供现有代码使用
def get_trading_days(start_date: str, end_date: str) -> list[str]:
    """获取交易日列表（兼容性函数）

    Args:
        start_date: 开始日期 (YYYY-MM-DD)
        end_date: 结束日期 (YYYY-MM-DD)

    Returns:
        List[str]: 交易日列表
    """
    service = get_calendar_service()
    result = service.get_trading_days(start_date, end_date)

    # 记录审计日志
    audit_logger.log(
        stage="calendar_service",
        event="get_trading_days",
        data={
            "start_date": start_date,
            "end_date": end_date,
            "source": result.source.value,
            "cache_hit": result.cache_hit,
            "trading_days_count": len(result.trading_days),
            "error_message": result.error_message,
        },
    )

    return result.trading_days


def is_trading_day(date: str) -> bool:
    """判断指定日期是否为交易日（兼容性函数）

    Args:
        date: 日期 (YYYY-MM-DD)

    Returns:
        bool: 是否为交易日
    """
    service = get_calendar_service()
    result = service.is_trading_day(date)

    # 记录审计日志
    audit_logger.log(
        stage="calendar_service",
        event="is_trading_day",
        data={"date": date, "is_trading_day": result},
    )

    return result
