from zinfra.logging import get_logger
# 重新创建整个文件内容以确保编码正确
from datetime import datetime

logger = get_logger(__name__)

class CalendarServiceUnavailableError(Exception):
    """Exception raised when calendar service is unavailable."""
    pass

class AccurateCoverageAnalyzer:
    """Accurate coverage analyzer based on trading calendar"""

    def __init__(self, calendar_service, cache_ttl_seconds: int = 3600):
        self.calendar_service = calendar_service
        self.cache_ttl_seconds = cache_ttl_seconds
        # 缓存 key -> (写入时间, 交易日列表)
        self._trading_days_cache: dict[str, tuple[datetime, list[str]]] = {}

    def _get_trading_days(self, start_date: str, end_date: str) -> list[str]:
        """Get trading days list"""
        cache_key = f"{start_date}:{end_date}"

        # Check cache
        if cache_key in self._trading_days_cache:
            cached_time, cached_days = self._trading_days_cache[cache_key]
            if (datetime.now() - cached_time).total_seconds() < self.cache_ttl_seconds:
                return cached_days

        try:
            calendar_result = self.calendar_service.get_trading_days(start_date, end_date)
            trading_days = calendar_result.trading_days

            # Cache result
            self._trading_days_cache[cache_key] = (datetime.now(), trading_days)

            return trading_days

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error(f"Failed to get trading days: {e}")
            raise CalendarServiceUnavailableError(f"Trading calendar service unavailable: {e}") from e

    # Other methods remain unchanged...
