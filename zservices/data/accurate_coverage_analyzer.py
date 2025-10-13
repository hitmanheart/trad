# 重新创建整个文件内容以确保编码正�?
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

class CalendarServiceUnavailableError(Exception):
    """Exception raised when calendar service is unavailable."""
    pass

class AccurateCoverageAnalyzer:
    """基于交易日历分析覆盖准确�?""
    
    def __init__(self, calendar_service, cache_ttl_seconds: int = 3600):
        self.calendar_service = calendar_service
        self.cache_ttl_seconds = cache_ttl_seconds
        self._trading_days_cache = {}
    
    def _get_trading_days(self, start_date: str, end_date: str) -> list[str]:
        """获取交易日列�?""
        cache_key = f"{start_date}:{end_date}"

        # 检查缓�?
        if cache_key in self._trading_days_cache:
            cached_time, cached_days = self._trading_days_cache[cache_key]
            if (datetime.now() - cached_time).total_seconds() < self.cache_ttl_seconds:
                return cached_days

        try:
            calendar_result = self.calendar_service.get_trading_days(start_date, end_date)
            trading_days = calendar_result.trading_days

            # 缓存结果
            self._trading_days_cache[cache_key] = (datetime.now(), trading_days)

            return trading_days

        except Exception as e:
            logger.error(f"获取交易日失�? {e}")
            raise CalendarServiceUnavailableError(f"交易日历服务不可�? {e}") from e

    # 其他方法保持不变...
