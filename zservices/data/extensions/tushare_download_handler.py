"""Tushare下载处理器

复用现有TushareLoader的下载逻辑，支持10种数据类型。

设计文档: docs/IMPLEMENTATION_ROADMAP.md
"""

import logging

import pandas as pd

from config.unified_config_v2 import get_data_source_config
from share.types.business.data_types import DataType
from trad_data.sources.tushare.tushare_config import TushareConfig
from trad_data.sources.tushare.tushare_loader import TushareLoader

logger = logging.getLogger(__name__)


class TushareDownloadHandler:
    """Tushare下载处理器

    功能:
    - 支持10种数据类型的下载
    - 复用TushareLoader的频率控制（480次/分钟）
    - 复用TushareLoader的重试机制
    """

    def __init__(self):
        """初始化Tushare下载处理器"""
        self.tushare_loader: TushareLoader | None = None
        self._init_tushare_loader()

    def _init_tushare_loader(self):
        """初始化TushareLoader"""
        try:
            config = get_data_source_config()
            token = config.tushare.get("token", "")

            if not token:
                raise ValueError("Tushare token未配置")

            tushare_config = TushareConfig(token=token)
            self.tushare_loader = TushareLoader(tushare_config)

            logger.info("✅ TushareDownloadHandler initialized (480次/分钟频率控制)")

        except Exception as e:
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
            }:
                return self._download_by_trade_date(data_type=data_type, trade_date=trade_date)

            if data_type == DataType.STOCK:
                return self._download_stock_daily(symbol, start_date, end_date)
            elif data_type == DataType.INDEX_DAILY:
                return self._download_index_daily(symbol, start_date, end_date)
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
            else:
                raise ValueError(f"Unknown data type: {data_type}")

        except Exception as e:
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
        """按 trade_date 批量下载（全市场/全量接口）。"""
        loader = self.tushare_loader
        if loader is None:
            return None

        # 尽量复用 TushareLoader 的限频控制（全局 480 次/分钟）
        wait = getattr(loader, "_wait_rate_limit", None)
        if callable(wait):
            wait()

        pro = getattr(loader, "pro", None)
        if pro is None:
            return None

        try:
            if data_type == DataType.STOCK:
                df = pro.daily(trade_date=trade_date)
            elif data_type == DataType.STOCK_FUNDAMENTAL:
                df = pro.daily_basic(trade_date=trade_date)
            elif data_type == DataType.INDEX_DAILY:
                # Tushare index_daily 需要 ts_code，无法仅凭 trade_date 拉取“全市场指数”。
                # 这里按默认指数列表逐个拉取并拼接，形成 date snapshot（与历史
                # index/daily/{date}_index_daily.csv 口径一致）。
                from config.data_download_config import DEFAULT_INDEX_SYMBOLS

                parts: list[pd.DataFrame] = []
                for ts_code in DEFAULT_INDEX_SYMBOLS:
                    if callable(wait):
                        wait()
                    df_one = pro.index_daily(ts_code=ts_code, trade_date=trade_date)
                    if isinstance(df_one, pd.DataFrame) and not df_one.empty:
                        parts.append(df_one)
                df = pd.concat(parts, ignore_index=True, copy=False) if parts else None
            elif data_type == DataType.FUND_DATA:
                df = pro.moneyflow(trade_date=trade_date)
            elif data_type == DataType.ENHANCED_MONEY_FLOW:
                df = pro.moneyflow(trade_date=trade_date)
            elif data_type == DataType.DRAGON_TIGER_LIST:
                df = pro.top_list(trade_date=trade_date)
            elif data_type == DataType.INSTITUTIONAL_FLOW:
                df = pro.block_trade(trade_date=trade_date)
            else:
                return None

            # Keep the raw provider contract: return a DataFrame even if it is empty,
            # so the caller can decide fail-fast vs allow-empty semantics.
            if isinstance(df, pd.DataFrame):
                return df
            return pd.DataFrame()
        except Exception as e:
            # Fail-fast: bubble up for explicit status tracking upstream.
            raise RuntimeError(
                f"download_by_trade_date failed: {data_type.value}/{trade_date}: {e}"
            ) from e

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

    def _download_fund_flow(self, trade_date: str | None) -> pd.DataFrame | None:
        """下载资金流数据"""
        loader = self.tushare_loader
        if loader is None or not trade_date:
            return None
        try:
            df = loader.pro.moneyflow(trade_date=trade_date)
            return df if df is not None and not df.empty else None
        except Exception as e:
            logger.warning(f"Download fund flow failed for {trade_date}: {e}")
            return None

    def _download_stock_technical(
        self, symbol: str | None, start_date: str | None, end_date: str | None
    ) -> pd.DataFrame | None:
        """下载技术指标数据"""
        loader = self.tushare_loader
        if loader is None or not symbol or not start_date or not end_date:
            return None
        try:
            df = loader.pro.stk_factor(ts_code=symbol, start_date=start_date, end_date=end_date)
            return df if df is not None and not df.empty else None
        except Exception as e:
            logger.warning(f"Download stock technical failed for {symbol}: {e}")
            return None

    def _download_dragon_tiger(self, trade_date: str | None) -> pd.DataFrame | None:
        """下载龙虎榜数据"""
        loader = self.tushare_loader
        if loader is None or not trade_date:
            return None
        try:
            df = loader.pro.top_list(trade_date=trade_date)
            return df if df is not None and not df.empty else None
        except Exception as e:
            logger.warning(f"Download dragon tiger failed for {trade_date}: {e}")
            return None

    def _download_institutional_flow(
        self, symbol: str | None, start_date: str | None, end_date: str | None
    ) -> pd.DataFrame | None:
        """下载机构资金流数据（大股东增减持）"""
        loader = self.tushare_loader
        if loader is None or not symbol or not start_date or not end_date:
            return None
        try:
            df = loader.pro.stk_holdertrade(ts_code=symbol, start_date=start_date, end_date=end_date)
            return df if df is not None and not df.empty else None
        except Exception as e:
            logger.warning(f"Download institutional flow failed for {symbol}: {e}")
            return None

    def _download_stock_fundamental(
        self, symbol: str | None, start_date: str | None, end_date: str | None
    ) -> pd.DataFrame | None:
        """下载基本面指标数据"""
        loader = self.tushare_loader
        if loader is None or not symbol or not start_date or not end_date:
            return None
        try:
            df = loader.pro.daily_basic(ts_code=symbol, start_date=start_date, end_date=end_date)
            return df if df is not None and not df.empty else None
        except Exception as e:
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
        try:
            df = loader.pro.daily_basic(
                ts_code=symbol,
                start_date=start_date,
                end_date=end_date,
            )
            return df if df is not None and not df.empty else None
        except Exception as e:
            logger.warning(f"Download share capital failed for {symbol}: {e}")
            return None
