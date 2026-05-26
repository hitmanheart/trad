"""Tushare下载处理器

复用现有TushareLoader的下载逻辑，支持10种数据类型。

设计文档: docs/IMPLEMENTATION_ROADMAP.md
"""

import logging
import threading
import time

import pandas as pd

from share.types.business.data_types import DataType
from trad_data.sources.tushare.tushare_config import TushareConfig, resolve_tushare_token
from trad_data.sources.tushare.tushare_loader import TushareLoader

logger = logging.getLogger(__name__)

_API_RATE_LIMITS_PER_MINUTE: dict[str, int] = {
    "cyq_perf": 390,
    "ths_member": 200,
    "daily_basic": 200,
    "moneyflow": 200,
    "stk_factor": 90,
    "idx_mins": 90,
    "index_daily": 300,
    "top_list": 200,
    "block_trade": 200,
}
_API_RATE_LOCKS_GUARD = threading.Lock()
_API_RATE_LOCKS: dict[str, threading.Lock] = {}
_API_LAST_CALL_TS: dict[str, float] = {}
_RETRYABLE_KEYWORDS = (
    "timed out",
    "timeout",
    "connectionerror",
    "connection reset",
    "429",
    "too many requests",
    "每分钟最多访问",
    "每分钟最大访问",
    "频率限制",
)
TUSHARE_HANDLER_CONFIG_EXCEPTIONS = (RuntimeError, OSError, TypeError, ValueError, AttributeError)
TUSHARE_OPTIONAL_DOWNLOAD_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _wait_api_slot(api_name: str) -> None:
    limit = int(_API_RATE_LIMITS_PER_MINUTE.get(api_name) or 0)
    if limit <= 0:
        return

    with _API_RATE_LOCKS_GUARD:
        api_lock = _API_RATE_LOCKS.setdefault(api_name, threading.Lock())

    with api_lock:
        min_interval_seconds = 60.0 / float(limit)
        now = time.time()
        last_call_ts = float(_API_LAST_CALL_TS.get(api_name, 0.0) or 0.0)
        gap = now - last_call_ts
        if gap < min_interval_seconds:
            time.sleep(min_interval_seconds - gap)
        _API_LAST_CALL_TS[api_name] = time.time()


class TushareDownloadHandler:
    """Tushare下载处理器

    功能:
    - 支持14种数据类型的下载
    - 复用TushareLoader的共享频率控制（450次/分钟）
    - 对低频接口叠加接口级独立频控（例如 `cyq_perf=390/min`、`daily_basic=200/min`）
    - 复用TushareLoader的重试机制
    """

    def __init__(self):
        """初始化Tushare下载处理器"""
        self.tushare_loader: TushareLoader | None = None
        self._init_tushare_loader()

    def _init_tushare_loader(self):
        """初始化TushareLoader"""
        try:
            token = resolve_tushare_token()

            if not token:
                raise ValueError("Tushare token未配置（请设置环境变量 TUSHARE_TOKEN）")

            tushare_config = TushareConfig(token=token)
            self.tushare_loader = TushareLoader(tushare_config)

            logger.info("✅ TushareDownloadHandler initialized (共享450次/分钟；低频接口按独立频控表执行)")

        except TUSHARE_HANDLER_CONFIG_EXCEPTIONS as e:
            logger.error(f"❌ TushareDownloadHandler初始化失败: {e}")
            raise

    def download(
        self,
        data_type: DataType,
        symbol: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        trade_date: str | None = None,
    ) -> pd.DataFrame | None:
        """统一下载接口

        Args:
            data_type: 数据类型
            symbol: 标的代码（可选，用于symbol-based数据）
            start_date: 开始日期（可选，格式YYYYMMDD）
            end_date: 结束日期（可选，格式YYYYMMDD）
            trade_date: 交易日期（可选，用于date-based数据）

        Returns:
            DataFrame 或 None
        """
        # ===== 临时调试日志 START =====
        logger.debug(
            f"📥 [DOWNLOAD] 请求下载: {data_type.value}/{symbol or trade_date or 'global'}, "
            f"date_range={start_date}~{end_date if start_date else ''}"
        )
        # ===== 临时调试日志 END =====

        try:
            # date snapshot：按交易日批量下载（避免逐 symbol 5000+ 请求）
            if trade_date and symbol is None and data_type in {
                DataType.STOCK,
                DataType.STOCK_FUNDAMENTAL,
                DataType.INDEX_DAILY,
                DataType.FUND_DATA,
                DataType.ENHANCED_MONEY_FLOW,
                DataType.DRAGON_TIGER_LIST,
                DataType.INSTITUTIONAL_FLOW,
                DataType.STK_LIMIT,
                DataType.SUSPEND,
                DataType.ADJ_FACTOR,
                DataType.MARGIN,
                DataType.THS_DAILY,
                DataType.MONEYFLOW_IND_THS,
                DataType.MONEYFLOW_CNT_THS,
            }:
                return self._download_by_trade_date(data_type=data_type, trade_date=trade_date)

            if data_type == DataType.STOCK:
                return self._download_stock_daily(symbol, start_date, end_date)
            elif data_type == DataType.INDEX_DAILY:
                return self._download_index_daily(symbol, start_date, end_date)
            elif data_type == DataType.INDEX_MINUTE_30M:
                return self._download_index_minute_30m(symbol, start_date, end_date)
            elif data_type == DataType.FUND_DATA:
                return self._download_fund_flow(trade_date)
            elif data_type == DataType.STOCK_TECHNICAL:
                return self._download_stock_technical(symbol, start_date, end_date)
            elif data_type == DataType.DRAGON_TIGER_LIST:
                return self._download_dragon_tiger(trade_date)
            elif data_type == DataType.INSTITUTIONAL_FLOW:
                return self._download_institutional_flow(symbol, start_date, end_date)
            elif data_type == DataType.STOCK_FUNDAMENTAL:
                return self._download_stock_fundamental(symbol, start_date, end_date)
            elif data_type == DataType.STOCK_BASIC:
                return self._download_stock_basic()
            elif data_type == DataType.SHARE_CAPITAL:
                return self._download_share_capital(symbol, start_date, end_date)
            elif data_type == DataType.MACRO:
                return self._download_macro()
            elif data_type == DataType.THS_INDEX:
                return self._download_ths_index()
            elif data_type == DataType.THS_MEMBER:
                return self._download_ths_member()
            elif data_type == DataType.CYQ_PERF:
                return self._download_cyq_perf(symbol, start_date, end_date)
            else:
                raise ValueError(f"Unknown data type: {data_type}")

        except TUSHARE_OPTIONAL_DOWNLOAD_EXCEPTIONS as e:
            # ===== 临时调试日志 START =====
            logger.error(
                f"❌ [DOWNLOAD] 下载失败: {data_type.value}/{symbol or trade_date}: {e}",
                exc_info=True,
            )
            # ===== 临时调试日志 END =====
            raise

        finally:
            # ===== 临时调试日志 START =====
            # 注意：这里无法判断df是否为None，因为在except中已经return
            # 实际的成功/失败日志在 unified_download_core.py 的 _download_single_symbol 中
            # ===== 临时调试日志 END =====
            pass

    def _download_by_trade_date(
        self,
        *,
        data_type: DataType,
        trade_date: str,
    ) -> pd.DataFrame | None:
        """按 trade_date 批量下载（全市场/全量接口）。

        对超时/连接类错误自动重试（最多 3 次，指数退避）。
        数据落盘是覆盖写入（幂等），重试不会产生重复。
        """
        loader = self.tushare_loader
        if loader is None:
            return None

        # 尽量复用 TushareLoader 的共享限频控制（全局 450 次/分钟）
        wait = getattr(loader, "_wait_rate_limit", None)

        pro = getattr(loader, "pro", None)
        if pro is None:
            return None

        max_attempts = getattr(loader, "rate_limit_retry_count", 3)
        base_delay = getattr(loader, "base_retry_delay", 20)
        max_delay = getattr(loader, "max_retry_delay", 120)

        for attempt in range(max_attempts):
            try:
                df = self._call_provider(pro=pro, data_type=data_type, trade_date=trade_date, wait=wait)
                if data_type == DataType.MARGIN and (df is None or getattr(df, "empty", True)):
                    if attempt < max_attempts - 1:
                        delay = min(max(float(base_delay) / 4.0, 2.0), 10.0)
                        logger.warning(
                            "download_by_trade_date %s/%s returned empty on attempt %d/%d, retrying in %.0fs...",
                            data_type.value,
                            trade_date,
                            attempt + 1,
                            max_attempts,
                            delay,
                        )
                        time.sleep(delay)
                        continue
                return df
            except Exception as e:
                err_lower = str(e).lower()
                retryable = any(kw in err_lower for kw in _RETRYABLE_KEYWORDS)
                if retryable and attempt < max_attempts - 1:
                    delay = min(base_delay * (2 ** attempt), max_delay)
                    logger.warning(
                        "download_by_trade_date %s/%s attempt %d/%d failed (%s), "
                        "retrying in %.0fs...",
                        data_type.value, trade_date, attempt + 1, max_attempts, e, delay,
                    )
                    time.sleep(delay)
                    continue
                raise RuntimeError(
                    f"download_by_trade_date failed: {data_type.value}/{trade_date}: {e}"
                ) from e

        return None  # unreachable, satisfies type checker

    def download_period_snapshot(
        self,
        *,
        data_type: DataType,
        period: str,
        symbols: list[str] | None = None,
    ) -> pd.DataFrame | None:
        """按报告期批量下载（period snapshot）。

        当前仅支持:
        - DataType.FINA_INDICATOR（季报财务指标）
        """
        loader = self.tushare_loader
        if loader is None:
            return None

        pro = getattr(loader, "pro", None)
        if pro is None:
            return None

        period_yyyymmdd = str(period).replace("-", "").strip()
        if not period_yyyymmdd or len(period_yyyymmdd) != 8:
            raise ValueError(f"invalid period: {period!r}")

        if data_type != DataType.FINA_INDICATOR:
            raise ValueError(f"unsupported period snapshot data_type: {data_type}")

        # 尽量复用 TushareLoader 的共享限频控制（全局 450 次/分钟）
        wait = getattr(loader, "_wait_rate_limit", None)

        max_attempts = getattr(loader, "rate_limit_retry_count", 3)
        base_delay = getattr(loader, "base_retry_delay", 20)
        max_delay = getattr(loader, "max_retry_delay", 120)

        _RETRYABLE_KEYWORDS = (
            "timed out",
            "timeout",
            "connectionerror",
            "connection reset",
            "每分钟最多访问",
            "429",
            "too many requests",
        )

        codes = [c for c in (symbols or []) if isinstance(c, str) and c.strip()]
        if not codes:
            return pd.DataFrame()

        # Tushare fina_indicator 每次最多返回 100 条左右；按 ts_code 分批可以稳定控制返回行数。
        batch_size = 50
        fields = ",".join(
            [
                "ts_code",
                "ann_date",
                "end_date",
                "roe",
                "gross_margin",
                "debt_to_assets",
                "ocf_to_or",
                "current_ratio",
            ]
        )

        parts: list[pd.DataFrame] = []
        for i in range(0, len(codes), batch_size):
            batch = codes[i : i + batch_size]
            ts_code = ",".join(batch)

            last_err: Exception | None = None
            for attempt in range(max_attempts):
                try:
                    if callable(wait):
                        wait()
                    df_one = pro.fina_indicator(ts_code=ts_code, period=period_yyyymmdd, fields=fields)
                    if isinstance(df_one, pd.DataFrame) and not df_one.empty:
                        parts.append(df_one)
                    last_err = None
                    break
                except Exception as e:
                    last_err = e
                    err_lower = str(e).lower()
                    retryable = any(kw in err_lower for kw in _RETRYABLE_KEYWORDS)
                    if retryable and attempt < max_attempts - 1:
                        delay = min(base_delay * (2 ** attempt), max_delay)
                        logger.warning(
                            "download_period_snapshot %s/%s batch=%d attempt %d/%d failed (%s), retrying in %.0fs...",
                            data_type.value,
                            period_yyyymmdd,
                            (i // batch_size) + 1,
                            attempt + 1,
                            max_attempts,
                            e,
                            delay,
                        )
                        time.sleep(delay)
                        continue
                    break

            if last_err is not None:
                raise RuntimeError(
                    f"download_period_snapshot failed: {data_type.value}/{period_yyyymmdd} batch={(i // batch_size) + 1}: {last_err}"
                ) from last_err

        return pd.concat(parts, ignore_index=True, copy=False) if parts else pd.DataFrame()

    @staticmethod
    def _wait_loader_rate_limit(wait) -> None:
        if callable(wait):
            wait()

    def _call_rate_limited(self, *, api_name: str, call, wait=None):
        self._wait_loader_rate_limit(wait)
        _wait_api_slot(api_name)
        return call()

    def _call_with_retries(
        self,
        *,
        api_name: str,
        call,
        wait=None,
        log_label: str,
    ):
        loader = self.tushare_loader
        max_attempts = int(getattr(loader, "rate_limit_retry_count", 3) or 3)
        base_delay = float(getattr(loader, "base_retry_delay", 20) or 20)
        max_delay = float(getattr(loader, "max_retry_delay", 120) or 120)

        for attempt in range(max_attempts):
            try:
                return self._call_rate_limited(api_name=api_name, call=call, wait=wait)
            except Exception as e:
                err_lower = str(e).lower()
                retryable = any(kw in err_lower for kw in _RETRYABLE_KEYWORDS)
                if retryable and attempt < max_attempts - 1:
                    delay = min(base_delay * (2 ** attempt), max_delay)
                    logger.warning(
                        "%s attempt %d/%d failed (%s), retrying in %.0fs...",
                        log_label,
                        attempt + 1,
                        max_attempts,
                        e,
                        delay,
                    )
                    time.sleep(delay)
                    continue
                raise

        raise RuntimeError(f"{log_label} exhausted retries")

    def _call_provider(
        self,
        *,
        pro,
        data_type: DataType,
        trade_date: str,
        wait=None,
    ) -> pd.DataFrame | None:
        """Single-attempt provider call (extracted for retry loop clarity)."""
        if data_type == DataType.STOCK:
            df = self._call_rate_limited(
                api_name="daily",
                call=lambda: pro.daily(trade_date=trade_date),
                wait=wait,
            )
        elif data_type == DataType.STOCK_FUNDAMENTAL:
            df = self._call_rate_limited(
                api_name="daily_basic",
                call=lambda: pro.daily_basic(trade_date=trade_date),
                wait=wait,
            )
        elif data_type == DataType.INDEX_DAILY:
            from config.data_download_config import DEFAULT_INDEX_SYMBOLS

            parts: list[pd.DataFrame] = []
            for ts_code in DEFAULT_INDEX_SYMBOLS:
                df_one = self._call_rate_limited(
                    api_name="index_daily",
                    call=lambda ts_code=ts_code: pro.index_daily(ts_code=ts_code, trade_date=trade_date),
                    wait=wait,
                )
                if isinstance(df_one, pd.DataFrame) and not df_one.empty:
                    parts.append(df_one)
            df = pd.concat(parts, ignore_index=True, copy=False) if parts else None
        elif data_type == DataType.FUND_DATA:
            df = self._call_rate_limited(
                api_name="moneyflow",
                call=lambda: pro.moneyflow(trade_date=trade_date),
                wait=wait,
            )
        elif data_type == DataType.ENHANCED_MONEY_FLOW:
            df = self._call_rate_limited(
                api_name="moneyflow",
                call=lambda: pro.moneyflow(trade_date=trade_date),
                wait=wait,
            )
        elif data_type == DataType.DRAGON_TIGER_LIST:
            df = self._call_rate_limited(
                api_name="top_list",
                call=lambda: pro.top_list(trade_date=trade_date),
                wait=wait,
            )
        elif data_type == DataType.INSTITUTIONAL_FLOW:
            df = self._call_rate_limited(
                api_name="block_trade",
                call=lambda: pro.block_trade(trade_date=trade_date),
                wait=wait,
            )
        elif data_type == DataType.STK_LIMIT:
            df = self._call_rate_limited(
                api_name="stk_limit",
                call=lambda: pro.stk_limit(trade_date=trade_date),
                wait=wait,
            )
        elif data_type == DataType.SUSPEND:
            df = self._call_rate_limited(
                api_name="suspend_d",
                call=lambda: pro.suspend_d(suspend_type="S", trade_date=trade_date),
                wait=wait,
            )
        elif data_type == DataType.ADJ_FACTOR:
            df = self._call_rate_limited(
                api_name="adj_factor",
                call=lambda: pro.adj_factor(trade_date=trade_date),
                wait=wait,
            )
        elif data_type == DataType.MARGIN:
            df = self._call_rate_limited(
                api_name="margin_detail",
                call=lambda: pro.margin_detail(trade_date=trade_date),
                wait=wait,
            )
        elif data_type == DataType.THS_DAILY:
            df = self._call_rate_limited(
                api_name="ths_daily",
                call=lambda: pro.ths_daily(trade_date=trade_date),
                wait=wait,
            )
        elif data_type == DataType.MONEYFLOW_IND_THS:
            df = self._call_rate_limited(
                api_name="moneyflow_ind_ths",
                call=lambda: pro.moneyflow_ind_ths(trade_date=trade_date),
                wait=wait,
            )
        elif data_type == DataType.MONEYFLOW_CNT_THS:
            df = self._call_rate_limited(
                api_name="moneyflow_cnt_ths",
                call=lambda: pro.moneyflow_cnt_ths(trade_date=trade_date),
                wait=wait,
            )
        else:
            return None

        if isinstance(df, pd.DataFrame):
            return df
        return pd.DataFrame()

    # ========== 具体下载方法 ==========

    def _download_stock_daily(
        self, symbol: str | None, start_date: str | None, end_date: str | None
    ) -> pd.DataFrame | None:
        """下载股票日线数据"""
        loader = self.tushare_loader
        if loader is None or not symbol or not start_date or not end_date:
            return None
        return loader.load_stock_daily(symbol=symbol, start_date=start_date, end_date=end_date)

    def _download_index_daily(
        self, symbol: str | None, start_date: str | None, end_date: str | None
    ) -> pd.DataFrame | None:
        """下载指数日线数据"""
        loader = self.tushare_loader
        if loader is None or not symbol or not start_date or not end_date:
            return None
        return loader.load_index_daily(symbol=symbol, start_date=start_date, end_date=end_date)

    def _download_index_minute_30m(
        self, symbol: str | None, start_date: str | None, end_date: str | None
    ) -> pd.DataFrame | None:
        """下载指数30分钟线数据（idx_mins，专项触发）。"""
        loader = self.tushare_loader
        if loader is None or not symbol or not start_date or not end_date:
            return None
        pro = getattr(loader, "pro", None)
        if pro is None:
            return None

        wait = getattr(loader, "_wait_rate_limit", None)
        try:
            df = self._call_with_retries(
                api_name="idx_mins",
                call=lambda: pro.idx_mins(
                    ts_code=symbol,
                    freq="30min",
                    start_date=start_date,
                    end_date=end_date,
                ),
                wait=wait,
                log_label=f"idx_mins 30min {symbol}",
            )
            return df if isinstance(df, pd.DataFrame) and not df.empty else None
        except TUSHARE_OPTIONAL_DOWNLOAD_EXCEPTIONS as e:
            logger.warning(f"Download index minute 30m failed for {symbol}: {e}")
            return None

    def _download_fund_flow(self, trade_date: str | None) -> pd.DataFrame | None:
        """下载资金流数据"""
        loader = self.tushare_loader
        if loader is None or not trade_date:
            return None
        wait = getattr(loader, "_wait_rate_limit", None)
        try:
            df = self._call_with_retries(
                api_name="moneyflow",
                call=lambda: loader.pro.moneyflow(trade_date=trade_date),
                wait=wait,
                log_label=f"fund_flow {trade_date}",
            )
            return df if df is not None and not df.empty else None
        except TUSHARE_OPTIONAL_DOWNLOAD_EXCEPTIONS as e:
            logger.warning(f"Download fund flow failed for {trade_date}: {e}")
            return None

    def _download_stock_technical(
        self, symbol: str | None, start_date: str | None, end_date: str | None
    ) -> pd.DataFrame | None:
        """下载技术指标数据"""
        loader = self.tushare_loader
        if loader is None or not symbol or not start_date or not end_date:
            return None
        wait = getattr(loader, "_wait_rate_limit", None)
        try:
            df = self._call_with_retries(
                api_name="stk_factor",
                call=lambda: loader.pro.stk_factor(ts_code=symbol, start_date=start_date, end_date=end_date),
                wait=wait,
                log_label=f"stk_factor {symbol}",
            )
            return df if df is not None and not df.empty else None
        except TUSHARE_OPTIONAL_DOWNLOAD_EXCEPTIONS as e:
            logger.warning(f"Download stock technical failed for {symbol}: {e}")
            return None

    def _download_cyq_perf(
        self, symbol: str | None, start_date: str | None, end_date: str | None
    ) -> pd.DataFrame | None:
        """下载筹码分布表现数据。"""
        loader = self.tushare_loader
        if loader is None or not symbol or not start_date or not end_date:
            return None
        pro = getattr(loader, "pro", None)
        if pro is None:
            return None

        wait = getattr(loader, "_wait_rate_limit", None)
        try:
            df = self._call_with_retries(
                api_name="cyq_perf",
                call=lambda: pro.cyq_perf(ts_code=symbol, start_date=start_date, end_date=end_date),
                wait=wait,
                log_label=f"cyq_perf {symbol}",
            )
            return df if df is not None and not df.empty else None
        except TUSHARE_OPTIONAL_DOWNLOAD_EXCEPTIONS as e:
            logger.warning(f"Download cyq_perf failed for {symbol}: {e}")
            return None

    def _download_dragon_tiger(self, trade_date: str | None) -> pd.DataFrame | None:
        """下载龙虎榜数据"""
        loader = self.tushare_loader
        if loader is None or not trade_date:
            return None
        wait = getattr(loader, "_wait_rate_limit", None)
        try:
            df = self._call_with_retries(
                api_name="top_list",
                call=lambda: loader.pro.top_list(trade_date=trade_date),
                wait=wait,
                log_label=f"top_list {trade_date}",
            )
            return df if df is not None and not df.empty else None
        except TUSHARE_OPTIONAL_DOWNLOAD_EXCEPTIONS as e:
            logger.warning(f"Download dragon tiger failed for {trade_date}: {e}")
            return None

    def _download_institutional_flow(
        self, symbol: str | None, start_date: str | None, end_date: str | None
    ) -> pd.DataFrame | None:
        """下载机构资金流数据（大股东增减持）"""
        loader = self.tushare_loader
        if loader is None or not symbol or not start_date or not end_date:
            return None
        wait = getattr(loader, "_wait_rate_limit", None)
        try:
            df = self._call_with_retries(
                api_name="stk_holdertrade",
                call=lambda: loader.pro.stk_holdertrade(ts_code=symbol, start_date=start_date, end_date=end_date),
                wait=wait,
                log_label=f"stk_holdertrade {symbol}",
            )
            return df if df is not None and not df.empty else None
        except TUSHARE_OPTIONAL_DOWNLOAD_EXCEPTIONS as e:
            logger.warning(f"Download institutional flow failed for {symbol}: {e}")
            return None

    def _download_stock_fundamental(
        self, symbol: str | None, start_date: str | None, end_date: str | None
    ) -> pd.DataFrame | None:
        """下载基本面指标数据"""
        loader = self.tushare_loader
        if loader is None or not symbol or not start_date or not end_date:
            return None
        wait = getattr(loader, "_wait_rate_limit", None)
        try:
            df = self._call_with_retries(
                api_name="daily_basic",
                call=lambda: loader.pro.daily_basic(ts_code=symbol, start_date=start_date, end_date=end_date),
                wait=wait,
                log_label=f"daily_basic {symbol}",
            )
            return df if df is not None and not df.empty else None
        except TUSHARE_OPTIONAL_DOWNLOAD_EXCEPTIONS as e:
            logger.warning(f"Download stock fundamental failed for {symbol}: {e}")
            return None

    def _download_stock_basic(self) -> pd.DataFrame | None:
        """下载股票基本信息"""
        loader = self.tushare_loader
        if loader is None:
            return None
        return loader.load_stock_basic()

    @staticmethod
    def _download_macro() -> pd.DataFrame:
        """下载宏观数据（当前：CPI 最新月快照）并归一到历史 SSOT 列结构。

        说明：
        - 本项目的 macro SSOT 事实文件是按“运行日版本”落盘：
          trad_data/unified/raw/macro/{YYYYMMDD}_macro.csv
        - 单文件内容为“最新月”的 1 行快照（降低体积，便于每日闭环引用）。
        """
        import re

        import akshare as ak

        df = ak.macro_china_cpi()
        if df is None or df.empty:
            return pd.DataFrame()

        # Akshare 部分列名可能带前后空格，先清理。
        df = df.rename(columns=lambda c: c.strip() if isinstance(c, str) else c).copy()

        if "月份" not in df.columns:
            raise ValueError("macro_china_cpi returned unexpected schema: missing column '月份'")

        def to_yyyymm(v: object) -> str | None:
            if not isinstance(v, str):
                return None
            m = re.match(r"^(\d{4})年(\d{1,2})月", v.strip())
            if not m:
                return None
            year = int(m.group(1))
            month = int(m.group(2))
            return f"{year}{month:02d}"

        df["_yyyymm"] = df["月份"].map(to_yyyymm)
        df = df[df["_yyyymm"].notna()].copy()
        if df.empty:
            return pd.DataFrame()

        # 最新月：排序后取最后一行（更稳健，不依赖上游排序）。
        df = df.sort_values(by=["_yyyymm"], ascending=True, kind="mergesort")
        latest = df.iloc[-1]

        out = pd.DataFrame(
            [
                {
                    "month": latest["_yyyymm"],
                    "nt_val": latest.get("全国-当月"),
                    "nt_yoy": latest.get("全国-同比增长"),
                    "nt_mom": latest.get("全国-环比增长"),
                    "nt_accu": latest.get("全国-累计"),
                    "town_val": latest.get("城市-当月"),
                    "town_yoy": latest.get("城市-同比增长"),
                    "town_mom": latest.get("城市-环比增长"),
                    "town_accu": latest.get("城市-累计"),
                    "cnt_val": latest.get("农村-当月"),
                    "cnt_yoy": latest.get("农村-同比增长"),
                    "cnt_mom": latest.get("农村-环比增长"),
                    "cnt_accu": latest.get("农村-累计"),
                }
            ]
        )
        for c in out.columns:
            if c == "month":
                continue
            out[c] = pd.to_numeric(out[c], errors="coerce")
        return out

    def _download_share_capital(
        self,
        symbol: str | None,
        start_date: str | None,
        end_date: str | None,
    ) -> pd.DataFrame | None:
        """下载股本/估值/市值数据（daily_basic）。

        注意：
        - 本项目的 share_capital 语义对应 daily_basic 的股本/估值/市值字段；
        - share_float（解禁事件）属于不同数据类型，不应落入 share_capital。
        """
        loader = self.tushare_loader
        if loader is None or not symbol or not start_date or not end_date:
            return None
        wait = getattr(loader, "_wait_rate_limit", None)
        try:
            df = self._call_with_retries(
                api_name="daily_basic",
                call=lambda: loader.pro.daily_basic(
                    ts_code=symbol,
                    start_date=start_date,
                    end_date=end_date,
                ),
                wait=wait,
                log_label=f"share_capital daily_basic {symbol}",
            )
            return df if df is not None and not df.empty else None
        except TUSHARE_OPTIONAL_DOWNLOAD_EXCEPTIONS as e:
            logger.warning(f"Download share capital failed for {symbol}: {e}")
            return None

    # ==================== THS Sector (同花顺板块) ====================

    def _download_ths_index(self) -> pd.DataFrame | None:
        """下载同花顺板块列表（ths_index，全量快照）。"""
        loader = self.tushare_loader
        if loader is None:
            return None
        pro = getattr(loader, "pro", None)
        if pro is None:
            return None

        wait = getattr(loader, "_wait_rate_limit", None)
        df = self._call_rate_limited(
            api_name="ths_index",
            call=lambda: pro.ths_index(exchange="A"),
            wait=wait,
        )
        return df if isinstance(df, pd.DataFrame) and not df.empty else None

    def _download_ths_member(self) -> pd.DataFrame | None:
        """下载同花顺板块成分股映射（ths_member，全量快照）。

        业务语义（不造假）：
        - ths_member 需要按板块代码循环调用；若循环过程中失败，必须显式失败（fail-fast），
          避免“写入不完整快照但被标记为成功”的假能力。
        - API 限频：ths_member 官方限制 200 次/分钟；这里在 Loader 的共享限频（450/min）
          之外再加保守节流，避免 429/频率限制错误。
        """
        loader = self.tushare_loader
        if loader is None:
            return None
        pro = getattr(loader, "pro", None)
        if pro is None:
            return None

        wait = getattr(loader, "_wait_rate_limit", None)

        # 1) 先获取板块代码列表（一次调用，成本低）。
        df_index = self._call_rate_limited(
            api_name="ths_index",
            call=lambda: pro.ths_index(exchange="A"),
            wait=wait,
        )
        if (
            not isinstance(df_index, pd.DataFrame)
            or df_index.empty
            or "ts_code" not in df_index.columns
        ):
            return None
        codes = [str(x).strip() for x in df_index["ts_code"].tolist() if str(x).strip()]
        if not codes:
            return None

        parts: list[pd.DataFrame] = []

        for code in codes:
            try:
                df_one = self._call_with_retries(
                    api_name="ths_member",
                    call=lambda code=code: pro.ths_member(ts_code=code),
                    wait=wait,
                    log_label=f"ths_member {code}",
                )
                if isinstance(df_one, pd.DataFrame) and not df_one.empty:
                    parts.append(df_one)
            except TUSHARE_OPTIONAL_DOWNLOAD_EXCEPTIONS as e:
                raise RuntimeError(f"ths_member failed for ts_code={code}: {e}") from e

        if not parts:
            return None
        return pd.concat(parts, ignore_index=True, copy=False)
