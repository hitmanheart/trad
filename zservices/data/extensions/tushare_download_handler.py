"""Tushare下载处理器

复用现有TushareLoader的下载逻辑，支持10种数据类型。

设计文档: docs/IMPLEMENTATION_ROADMAP.md
"""

import logging
from datetime import datetime
from typing import Optional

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
        self.tushare_loader: Optional[TushareLoader] = None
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
        symbol: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        trade_date: Optional[str] = None,
    ) -> Optional[pd.DataFrame]:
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
            else:
                logger.warning(f"Unknown data type: {data_type}")
                return None

        except Exception as e:
            # ===== 临时调试日志 START =====
            logger.error(
                f"❌ [DOWNLOAD] 下载失败: {data_type.value}/{symbol or trade_date}: {e}"
            )
            # ===== 临时调试日志 END =====
            return None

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
    ) -> Optional[pd.DataFrame]:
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

            if isinstance(df, pd.DataFrame) and not df.empty:
                return df
            return None
        except Exception as e:
            logger.warning(f"download_by_trade_date failed: {data_type.value}/{trade_date}: {e}")
            return None

    # ========== 具体下载方法 ==========

    def _download_stock_daily(
        self, symbol: Optional[str], start_date: Optional[str], end_date: Optional[str]
    ) -> Optional[pd.DataFrame]:
        """下载股票日线数据"""
        loader = self.tushare_loader
        if loader is None or not symbol or not start_date or not end_date:
            return None
        return loader.load_stock_daily(symbol=symbol, start_date=start_date, end_date=end_date)

    def _download_index_daily(
        self, symbol: Optional[str], start_date: Optional[str], end_date: Optional[str]
    ) -> Optional[pd.DataFrame]:
        """下载指数日线数据"""
        loader = self.tushare_loader
        if loader is None or not symbol or not start_date or not end_date:
            return None
        return loader.load_index_daily(symbol=symbol, start_date=start_date, end_date=end_date)

    def _download_fund_flow(self, trade_date: Optional[str]) -> Optional[pd.DataFrame]:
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
        self, symbol: Optional[str], start_date: Optional[str], end_date: Optional[str]
    ) -> Optional[pd.DataFrame]:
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

    def _download_dragon_tiger(self, trade_date: Optional[str]) -> Optional[pd.DataFrame]:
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
        self, symbol: Optional[str], start_date: Optional[str], end_date: Optional[str]
    ) -> Optional[pd.DataFrame]:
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
        self, symbol: Optional[str], start_date: Optional[str], end_date: Optional[str]
    ) -> Optional[pd.DataFrame]:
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

    def _download_stock_basic(self) -> Optional[pd.DataFrame]:
        """下载股票基本信息"""
        loader = self.tushare_loader
        if loader is None:
            return None
        return loader.load_stock_basic()

    def _download_share_capital(
        self,
        symbol: Optional[str],
        start_date: Optional[str],
        end_date: Optional[str],
    ) -> Optional[pd.DataFrame]:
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
