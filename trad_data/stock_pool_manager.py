import threading
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from trad_data.loader.data_loader import DataLoader
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager


class StockPoolManager(UnifiedBaseManager):
    """股票池管理器，负责筛选非垃圾股并维护股票池
    继承BaseManager以统一配置管理和初始化模式
    """

    def __init__(self, config_manager=None, data_cache=None):
        """初始化股票池管理器"""
        super().__init__(name="StockPoolManager", config=config_manager or {})
        # data_cache将在_initialize中使用
        self._init_data_cache = data_cache

    def _initialize_impl(self) -> None:
        """UnifiedBaseManager要求的初始化实现"""
        # 调用原有的初始化逻辑
        self._initialize()

    def _start_impl(self) -> None:
        """UnifiedBaseManager要求的启动实现"""
        # StockPoolManager 不需要特殊的启动逻辑
        pass

    def _stop_impl(self) -> None:
        """UnifiedBaseManager要求的停止实现"""
        # 停止自动重试调度器（仅在已初始化时）
        if hasattr(self, "_retry_lock"):
            self.stop_auto_retry()

    def _initialize(self, data_cache: Any | None = None, **kwargs) -> None:
        """股票池管理器特定的初始化逻辑

        Args:
            data_cache: 数据缓存实例
            **kwargs: 其他初始化参数

        """
        # 保持向后兼容的属性名（使用父类的_config）
        self.cm = self._config
        # 使用__init__中传入的data_cache或参数中的data_cache
        self.data_cache = data_cache or getattr(self, "_init_data_cache", None)
        # 只在data_loader未设置时才初始化为None（保留工厂注入的DataLoader）
        if not hasattr(self, "data_loader") or self.data_loader is None:
            self.data_loader: DataLoader | None = None

        # 获取股票池特定配置，如果不存在则使用默认值
        stock_pool_config = self._config.get(
            "stock_pool",
            {
                # 垃圾股筛选参数
                "st_threshold": True,  # 排除ST/*ST股票
                "loss_threshold": 2,  # 排除连续亏损年数
                "float_cap_threshold": 12,  # 流通市值阈值(亿)
                "avg_volume_threshold": 5000,  # 日均成交额阈值(万元)
                "price_threshold": 1,  # 股价阈值(元)
                "delisting_risk": True,  # 排除有退市风险的股票
                # 股票池更新频率(天)
                "update_frequency": 30,
            },
        )

        # 更新配置以包含股票池配置
        self.update_config({"stock_pool": stock_pool_config})

        # 初始化数据缓存（统一配置）
        if self.data_cache:
            self.cache = self.data_cache
        else:
            from trad_data.data_cache import DataCache

            # 使用父类的config属性
            full_config = self.config if self._config else {}
            self.cache = DataCache.get_instance(config=full_config)

        self.stock_pool = pd.DataFrame()
        self.last_update_date: str | None = None

        # 错误状态管理
        self._last_error: str | None = None
        self._last_error_time: datetime | None = None
        self._error_count = 0
        self._consecutive_error_days = 0
        self._last_success_time: datetime | None = None

        # 重试机制相关
        self._retry_scheduler: BackgroundScheduler | None = None
        self._retry_lock = threading.Lock()
        self._daily_retry_count = 0
        self._last_retry_date: date | None = None
        self._max_daily_retries = 3
        self._retry_interval_minutes = 60
        self._auto_retry_enabled = True

        # 历史数据缓存策略相关
        self._fallback_data_cache: dict[str, pd.DataFrame] = {}  # 历史数据缓存
        self._fallback_usage_days = 0  # 连续使用历史数据的天数
        self._last_fallback_date: date | None = None  # 最后一次使用历史数据的日期
        self._fallback_data_retention_days = 30  # 历史数据保留天数

        # 启动自动重试机制
        if self._auto_retry_enabled:
            self.start_auto_retry()

    def _get_default_config(self) -> dict[str, Any]:
        """获取股票池管理器的默认配置

        Returns:
            默认配置字典

        """
        return {
            "stock_pool": {
                # 垃圾股筛选参数
                "st_threshold": True,  # 排除ST/*ST股票
                "loss_threshold": 2,  # 排除连续亏损年数
                "float_cap_threshold": 12,  # 流通市值阈值(亿)
                "avg_volume_threshold": 5000,  # 日均成交额阈值(万元)
                "price_threshold": 1,  # 股价阈值(元)
                "delisting_risk": True,  # 排除有退市风险的股票
                # 股票池更新频率(天)
                "update_frequency": 30,
            },
            "data_cache": {
                "enabled": True,
                "ttl": 3600,  # 缓存过期时间(秒)
            },
            "retry": {
                "max_daily_retries": 3,
                "retry_interval_minutes": 60,
                "auto_retry_enabled": True,
            },
            "fallback": {
                "data_retention_days": 30,
                "max_fallback_usage_days": 7,
            },
        }

    def __del__(self):
        """析构函数，确保调度器正确关闭"""
        try:
            self.stop_auto_retry()
        except Exception as e:
            self.logger.warning(f"析构时发生异常: {e}")  # 记录析构时的异常

    def set_data_loader(self, data_loader: "DataLoader"):
        """注入 DataLoader 实例
        :param data_loader: DataLoader实例
        """
        self.data_loader = data_loader

    def get_all_stocks(self) -> pd.DataFrame:
        """获取所有A股股票基本信息
        优先使用DataLoader，失败时尝试LocalLoader作为备用方案
        当天3次失败后自动使用历史数据
        :return: 股票基本信息DataFrame
        """
        # 允许被“直接构造后调用”使用：确保初始化逻辑已执行，避免访问未初始化的重试/缓存字段。
        if not getattr(self, "_initialized", False):
            self.initialize()

        self.logger.info("🔍 [StockPoolManager] get_all_stocks() 被调用")

        # 检查是否应该直接使用历史数据（当天已达到最大重试次数）
        if self._should_use_fallback_data():
            self.logger.info("🔍 [StockPoolManager] 使用历史数据（达到最大重试次数）")
            return self._get_fallback_data()

        self.logger.info(f"🔍 [StockPoolManager] data_loader 状态: {self.data_loader is not None}")
        if not self.data_loader:
            error_msg = "DataLoader未初始化，无法获取股票基本信息"
            self.logger.error(error_msg)
            self.logger.info("🔍 [StockPoolManager] 调用 _try_local_fallback()")
            self._record_error(error_msg)
            return self._try_local_fallback()

        try:
            self.logger.info("🔍 [StockPoolManager] 使用 DataLoader 获取股票基本信息")
            self.logger.info("获取所有A股股票基本信息")
            stock_basic = self.data_loader.get_stock_basic()
            self.logger.info(
                f"🔍 [StockPoolManager] DataLoader 返回结果: {stock_basic is not None}, "
                f"empty={stock_basic.empty if stock_basic is not None else 'N/A'}"
            )

            # 检查返回结果是否有效
            if stock_basic is None or (isinstance(stock_basic, pd.DataFrame) and stock_basic.empty):
                error_msg = "DataLoader返回空数据"
                self.logger.warning(f"{error_msg}，尝试使用本地文件备用方案")
                self.logger.info(
                    "🔍 [StockPoolManager] DataLoader 失败，调用 _try_local_fallback()"
                )
                self._record_error(error_msg)
                return self._try_local_fallback()

            # 成功获取数据，缓存当前数据并记录成功状态
            self.logger.info(
                f"🔍 [StockPoolManager] DataLoader 成功，返回 {len(stock_basic)} 只股票"
            )
            self._cache_current_data(stock_basic)
            self._record_success()
            return stock_basic
        except Exception as e:
            error_msg = f"获取股票基本信息失败: {e}"
            self.logger.error(f"{error_msg}，尝试使用本地文件备用方案")
            self.logger.info(
                f"🔍 [StockPoolManager] DataLoader 异常: {e}，调用 _try_local_fallback()"
            )
            self._record_error(error_msg)
            return self._try_local_fallback()

    def _try_local_fallback(self) -> pd.DataFrame:
        """尝试使用LocalLoader作为备用方案获取股票基本信息
        如果本地方案也失败，则尝试使用历史数据
        :return: 股票基本信息DataFrame
        """
        self.logger.info("🔍 [StockPoolManager] _try_local_fallback() 被调用")
        try:
            from trad_data.sources.local.local_loader import LocalLoader

            self.logger.info("🔍 [StockPoolManager] 导入 LocalLoader 成功")
            self.logger.info("尝试使用LocalLoader获取股票基本信息")
            local_loader = LocalLoader()
            self.logger.info(f"🔍 [StockPoolManager] LocalLoader 实例创建成功: {local_loader}")

            stock_basic = local_loader.get_stock_basic()
            self.logger.info(
                f"🔍 [StockPoolManager] LocalLoader 返回结果: {stock_basic is not None}, "
                f"empty={stock_basic.empty if stock_basic is not None else 'N/A'}"
            )

            if stock_basic is not None and not stock_basic.empty:
                self.logger.info(f"LocalLoader成功获取{len(stock_basic)}只股票信息")
                # 备用方案成功，缓存数据并记录为部分成功
                self._cache_current_data(stock_basic)
                self._record_success(is_fallback=True)
                return stock_basic
            error_msg = "LocalLoader也无法获取股票基本信息"
            self.logger.warning(error_msg)
            self._record_error(error_msg)
            # 尝试使用历史数据作为最后的降级方案
            self.logger.info("🔍 [StockPoolManager] LocalLoader 失败，调用 _get_fallback_data()")
            return self._get_fallback_data()

        except Exception as e:
            error_msg = f"LocalLoader备用方案失败: {e}"
            self.logger.error(error_msg)
            self.logger.error(f"🔍 [StockPoolManager] LocalLoader 异常: {e}")
            import traceback

            self.logger.error(f"🔍 [StockPoolManager] 异常堆栈:\n{traceback.format_exc()}")
            self._record_error(error_msg)
            # 尝试使用历史数据作为最后的降级方案
            self.logger.info("🔍 [StockPoolManager] 调用 _get_fallback_data()")
            return self._get_fallback_data()

    def filter_junk_stocks(self, stocks: pd.DataFrame, lightweight: bool = False) -> pd.DataFrame:
        """筛选出非垃圾股
        :param stocks: 股票基本信息DataFrame
        :param lightweight: 是否使用轻量级筛选模式（仅基于基本信息，不调用历史数据API）
        :return: 筛选后的股票池DataFrame
        """
        if stocks.empty:
            self.logger.warning("没有股票数据可供筛选")
            return pd.DataFrame()

        mode_desc = "轻量级" if lightweight else "完整"
        self.logger.info(f"开始{mode_desc}筛选垃圾股，初始股票数量: {len(stocks)}")
        filtered_stocks = stocks.copy()

        # 1. 排除ST/*ST股票
        stock_pool_config = self._config.get("stock_pool", {})
        if stock_pool_config.get("st_threshold"):
            if "is_st" in filtered_stocks.columns:
                filtered_stocks = filtered_stocks[filtered_stocks["is_st"] == 0]
            elif "name" in filtered_stocks.columns:
                st_count = filtered_stocks[filtered_stocks["name"].str.contains(r"ST|\*ST")].shape[
                    0
                ]
                filtered_stocks = filtered_stocks[~filtered_stocks["name"].str.contains(r"ST|\*ST")]
                self.logger.info(f"'is_st'字段缺失，已基于名称推断并过滤了 {st_count} 只ST/*ST股票")
            else:
                self.logger.warning("'is_st'和'name'字段均缺失，无法执行ST股过滤，将跳过此步骤")
            self.logger.info(f"排除ST/*ST股票后: {len(filtered_stocks)}")

        # 2. 排除连续亏损的股票（轻量级模式跳过）
        loss_threshold = stock_pool_config.get("loss_threshold", 0)
        if (
            (not lightweight)
            and loss_threshold > 0
            and self.data_loader
            and not hasattr(self.data_loader, "get_financial_reports")
        ):
            # Skip loudly, do not spam per-symbol errors.
            self.logger.info(
                f"完整模式：跳过连续亏损筛选（data_loader missing get_financial_reports, years={loss_threshold}）"
            )
        elif not lightweight and loss_threshold > 0 and self.data_loader:
            self.logger.info(f"排除连续{loss_threshold}年亏损的股票")
            losing_stocks = []
            for symbol in filtered_stocks["symbol"]:
                try:
                    # 获取最近几年的财务数据
                    financial_data = self.data_loader.get_financial_reports(
                        symbol,
                        years=loss_threshold,
                    )
                    if len(financial_data) >= loss_threshold:
                        consecutive_losses = 0
                        for report in financial_data:
                            if report.get("net_profit", 0) < 0:
                                consecutive_losses += 1
                            else:
                                break
                        if consecutive_losses >= loss_threshold:
                            losing_stocks.append(symbol)
                except Exception as e:
                    self.logger.error(f"检查股票{symbol}连续亏损情况失败: {e}")
            filtered_stocks = filtered_stocks[~filtered_stocks["symbol"].isin(losing_stocks)]
            self.logger.info(f"排除连续亏损股票后: {len(filtered_stocks)}")
        elif lightweight and loss_threshold > 0:
            self.logger.info(f"轻量级模式：跳过连续亏损筛选（需要{loss_threshold}年财务数据）")

        # 3. 排除市值过小的股票（轻量级模式跳过）
        float_cap_threshold = stock_pool_config.get("float_cap_threshold", 0)
        if not lightweight and float_cap_threshold > 0 and self.data_loader:
            self.logger.info(f"排除流通市值低于{float_cap_threshold}亿的股票")
            try:
                market_cap_data = self.data_loader.get_market_cap(
                    list(filtered_stocks["symbol"])
                )
                if not market_cap_data.empty:
                    # Keep both raw (wan RMB) and derived (billion RMB) for downstream explainability.
                    market_cap_data = market_cap_data.copy()
                    market_cap_data["float_mv_wan"] = market_cap_data["circ_mv"]
                    market_cap_data["float_mv_billion"] = market_cap_data["circ_mv"] / 10000

                    valid_stocks = market_cap_data[
                        market_cap_data["float_mv_billion"] >= float_cap_threshold
                    ]["symbol"].tolist()
                    filtered_stocks = filtered_stocks[filtered_stocks["symbol"].isin(valid_stocks)]
                    # Enrich pool with derived fields (real data, may be used by Layer-1 policies).
                    try:
                        filtered_stocks = filtered_stocks.merge(
                            market_cap_data.loc[
                                :, ["symbol", "float_mv_wan", "float_mv_billion"]
                            ],
                            on="symbol",
                            how="left",
                        )
                    except Exception:
                        pass
                    self.logger.info(f"排除小市值股票后: {len(filtered_stocks)}")
            except Exception as e:
                self.logger.error(f"获取市值数据失败: {e}")
        elif lightweight and float_cap_threshold > 0:
            self.logger.info("轻量级模式：跳过市值筛选（需要实时市值数据）")

        # 4. 排除日均成交额过低的股票（轻量级模式跳过）
        avg_volume_threshold = stock_pool_config.get("avg_volume_threshold", 0)
        if not lightweight and avg_volume_threshold > 0 and self.data_loader:
            self.logger.info(f"排除日均成交额低于{avg_volume_threshold}万元的股票")
            low_volume_stocks = []
            # Enrich metrics for downstream policies (real data only; missing -> NaN).
            avg_amount_60d: dict[str, float] = {}
            ret_20d: dict[str, float] = {}
            vol_20d: dict[str, float] = {}
            last_close: dict[str, float] = {}
            end_date = datetime.now().strftime("%Y%m%d")
            start_date = (datetime.now() - timedelta(days=60)).strftime("%Y%m%d")
            for symbol in filtered_stocks["symbol"]:
                try:
                    daily_data = self.data_loader.get_daily_data(symbol, start_date, end_date)
                    if daily_data is None or daily_data.empty:
                        continue

                    if "amount" in daily_data.columns:
                        try:
                            amt_mean = float(pd.to_numeric(daily_data["amount"], errors="coerce").mean())  # type: ignore[call-overload]
                            if amt_mean == amt_mean:  # not NaN
                                avg_amount_60d[str(symbol)] = amt_mean
                        except Exception:
                            pass

                    if "close" in daily_data.columns:
                        try:
                            close_s = pd.to_numeric(daily_data["close"], errors="coerce").dropna()
                            if not close_s.empty:
                                last_close[str(symbol)] = float(close_s.iloc[-1])
                                if len(close_s) >= 21:
                                    base = float(close_s.iloc[-21])
                                    if base:
                                        ret_20d[str(symbol)] = float(close_s.iloc[-1] / base - 1.0)
                                if len(close_s) >= 22:
                                    r = close_s.pct_change().dropna()
                                    if not r.empty:
                                        vol_20d[str(symbol)] = float(r.tail(20).std())
                        except Exception:
                            pass

                    if not daily_data.empty and "amount" in daily_data.columns:
                        try:
                            if float(pd.to_numeric(daily_data["amount"], errors="coerce").mean()) < avg_volume_threshold:  # type: ignore[call-overload]
                                low_volume_stocks.append(symbol)
                        except Exception:
                            pass
                except Exception as e:
                    self.logger.error(f"计算股票{symbol}日均成交额失败: {e}")
            filtered_stocks = filtered_stocks[~filtered_stocks["symbol"].isin(low_volume_stocks)]
            # Attach metrics (best-effort; no fake defaults).
            try:
                filtered_stocks = filtered_stocks.copy()
                if avg_amount_60d:
                    filtered_stocks["avg_amount_60d"] = filtered_stocks["symbol"].map(avg_amount_60d)
                if ret_20d:
                    filtered_stocks["return_20d"] = filtered_stocks["symbol"].map(ret_20d)
                if vol_20d:
                    filtered_stocks["volatility_20d"] = filtered_stocks["symbol"].map(vol_20d)
                if last_close and "close_latest" not in filtered_stocks.columns:
                    filtered_stocks["close_latest"] = filtered_stocks["symbol"].map(last_close)
            except Exception:
                pass
            self.logger.info(f"排除低成交额股票后: {len(filtered_stocks)}")
        elif lightweight and avg_volume_threshold > 0:
            self.logger.info("轻量级模式：跳过成交额筛选（需要60天历史数据）")

        # 5. 排除股价过低的股票（轻量级模式跳过）
        price_threshold = stock_pool_config.get("price_threshold", 0)
        if not lightweight and price_threshold > 0 and self.data_loader:
            self.logger.info(f"排除股价低于{price_threshold}元的股票")
            low_price_stocks = []
            try:
                latest_prices = self.data_loader.get_latest_prices(list(filtered_stocks["symbol"]))
                if not latest_prices.empty:
                    low_price_stocks = latest_prices[latest_prices["close"] < price_threshold][
                        "symbol"
                    ].tolist()
                    filtered_stocks = filtered_stocks[
                        ~filtered_stocks["symbol"].isin(low_price_stocks)
                    ]
                    # Enrich pool with latest close for downstream explainability/policies.
                    # Avoid merge suffixes (close_latest_x/close_latest_y).
                    try:
                        latest_prices = latest_prices.copy()
                        latest_prices = latest_prices.rename(
                            columns={"close": "close_latest"},
                        )
                        price_map = dict(
                            zip(
                                latest_prices["symbol"].astype(str).tolist(),
                                latest_prices["close_latest"].tolist(),
                            )
                        )
                        filtered_stocks = filtered_stocks.copy()
                        filtered_stocks["close_latest"] = filtered_stocks["symbol"].astype(
                            str,
                        ).map(price_map)
                    except Exception:
                        pass
                    self.logger.info(f"排除低价股后: {len(filtered_stocks)}")
            except Exception as e:
                self.logger.error(f"获取最新股价失败: {e}")
        elif lightweight and price_threshold > 0:
            self.logger.info("轻量级模式：跳过股价筛选（需要最新价格数据）")

        # 6. 排除有退市风险的股票
        if stock_pool_config.get("delisting_risk"):
            # 简化处理，假设delist_date不为空的股票有退市风险
            if "delist_date" in filtered_stocks.columns:
                filtered_stocks = filtered_stocks[filtered_stocks["delist_date"].isnull()]
                self.logger.info(f"排除退市风险股票后: {len(filtered_stocks)}")

        self.logger.info(f"筛选完成，最终股票池数量: {len(filtered_stocks)}")
        return filtered_stocks

    def filter_junk_stocks_with_report(
        self,
        stocks: pd.DataFrame,
        *,
        lightweight: bool = False,
    ) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
        """筛选出非垃圾股，并返回每一步的可观测诊断报告。

        说明：
        - 该方法不改变既有业务行为，仅用于解释“完整模式为何与轻量模式一致”等问题；
        - 报告包含：是否启用、是否执行、执行前后数量变化、跳过原因/依赖能力等；
        - 完整模式的部分步骤会依赖 data_loader 能力，可能触发外部数据调用。
        """
        report: list[dict[str, Any]] = []

        def _add_step(
            *,
            step: str,
            enabled: bool,
            executed: bool,
            before_count: int,
            after_count: int,
            skip_reason: str = "",
            depends_on: list[str] | None = None,
            details: dict[str, Any] | None = None,
            error: str = "",
        ) -> None:
            report.append(
                {
                    "step": step,
                    "enabled": bool(enabled),
                    "executed": bool(executed),
                    "before_count": int(before_count),
                    "after_count": int(after_count),
                    "removed_count": int(max(0, before_count - after_count)),
                    "skip_reason": str(skip_reason or ""),
                    "depends_on": list(depends_on or []),
                    "details": dict(details or {}),
                    "error": str(error or ""),
                }
            )

        if stocks.empty:
            self.logger.warning("没有股票数据可供筛选")
            _add_step(
                step="input_empty",
                enabled=False,
                executed=False,
                before_count=0,
                after_count=0,
                skip_reason="input stocks is empty",
            )
            return pd.DataFrame(), report

        mode_desc = "轻量级" if lightweight else "完整"
        self.logger.info(f"开始{mode_desc}筛选垃圾股，初始股票数量: {len(stocks)}")
        filtered_stocks = stocks.copy()

        # 1. 排除ST/*ST股票
        stock_pool_config = self._config.get("stock_pool", {})
        st_enabled = bool(stock_pool_config.get("st_threshold"))
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details: dict[str, Any] = {}
        if st_enabled:
            executed = True
            if "is_st" in filtered_stocks.columns:
                filtered_stocks = filtered_stocks[filtered_stocks["is_st"] == 0]
            elif "name" in filtered_stocks.columns:
                st_count = filtered_stocks[
                    filtered_stocks["name"].astype(str).str.contains(r"ST|\\*ST")
                ].shape[0]
                filtered_stocks = filtered_stocks[
                    ~filtered_stocks["name"].astype(str).str.contains(r"ST|\\*ST")
                ]
                details["st_count_by_name"] = int(st_count)
                self.logger.info(
                    f"'is_st'字段缺失，已基于名称推断并过滤了 {st_count} 只ST/*ST股票"
                )
            else:
                executed = False
                skip_reason = "missing both 'is_st' and 'name'"
                self.logger.warning("'is_st'和'name'字段均缺失，无法执行ST股过滤，将跳过此步骤")
            self.logger.info(f"排除ST/*ST股票后: {len(filtered_stocks)}")
        else:
            skip_reason = "disabled by config (st_threshold=False)"
        _add_step(
            step="st_filter",
            enabled=st_enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            details=details,
        )

        # 2. 排除连续亏损的股票（轻量级模式跳过）
        loss_threshold = int(stock_pool_config.get("loss_threshold", 0) or 0)
        enabled = loss_threshold > 0
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details = {"loss_threshold_years": int(loss_threshold)}
        error = ""
        depends_on = ["data_loader.get_financial_reports"]
        has_method = bool(getattr(self.data_loader, "get_financial_reports", None)) if self.data_loader else False
        if not enabled:
            skip_reason = "disabled by config (loss_threshold<=0)"
        elif lightweight:
            skip_reason = "lightweight mode"
        elif not self.data_loader:
            skip_reason = "data_loader is None"
        elif not has_method:
            skip_reason = "data_loader missing get_financial_reports"
        else:
            executed = True
            losing_stocks: list[str] = []
            checked = 0
            errors = 0
            for symbol in filtered_stocks["symbol"]:
                checked += 1
                try:
                    financial_data = self.data_loader.get_financial_reports(
                        symbol,
                        years=loss_threshold,
                    )
                    if len(financial_data) >= loss_threshold:
                        consecutive_losses = 0
                        for report_item in financial_data:
                            getter = getattr(report_item, "get", None)
                            if getter and getter("net_profit", 0) < 0:
                                consecutive_losses += 1
                            else:
                                break
                        if consecutive_losses >= loss_threshold:
                            losing_stocks.append(symbol)
                except Exception as e:  # noqa: BLE001
                    errors += 1
                    self.logger.error(f"检查股票{symbol}连续亏损情况失败: {e}")
            details.update(
                {
                    "checked_symbols": int(checked),
                    "losing_symbols": int(len(losing_stocks)),
                    "errors": int(errors),
                }
            )
            filtered_stocks = filtered_stocks[~filtered_stocks["symbol"].isin(losing_stocks)]
            self.logger.info(f"排除连续亏损股票后: {len(filtered_stocks)}")
        _add_step(
            step="loss_filter",
            enabled=enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            depends_on=depends_on,
            details=details,
            error=error,
        )

        # 3. 排除市值过小的股票（轻量级模式跳过）
        float_cap_threshold = float(stock_pool_config.get("float_cap_threshold", 0) or 0)
        enabled = float_cap_threshold > 0
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details = {"float_cap_threshold_yi": float(float_cap_threshold)}
        error = ""
        depends_on = ["data_loader.get_market_cap"]
        has_method = bool(getattr(self.data_loader, "get_market_cap", None)) if self.data_loader else False
        if not enabled:
            skip_reason = "disabled by config (float_cap_threshold<=0)"
        elif lightweight:
            skip_reason = "lightweight mode"
        elif not self.data_loader:
            skip_reason = "data_loader is None"
        elif not has_method:
            skip_reason = "data_loader missing get_market_cap"
        else:
            executed = True
            try:
                market_cap_data = self.data_loader.get_market_cap(list(filtered_stocks["symbol"]))
                if market_cap_data is None or market_cap_data.empty:
                    details["market_cap_empty"] = True
                else:
                    details["market_cap_empty"] = False
                    if "circ_mv" in market_cap_data.columns:
                        market_cap_data = market_cap_data.copy()
                        market_cap_data["circ_mv"] = market_cap_data["circ_mv"] / 10000
                        valid_stocks = market_cap_data[
                            market_cap_data["circ_mv"] >= float_cap_threshold
                        ]["symbol"].astype(str).tolist()
                        filtered_stocks = filtered_stocks[
                            filtered_stocks["symbol"].astype(str).isin(valid_stocks)
                        ]
                        self.logger.info(f"排除小市值股票后: {len(filtered_stocks)}")
                    else:
                        skip_reason = "market_cap_data missing 'circ_mv' column"
            except Exception as e:  # noqa: BLE001
                error = str(e)
        _add_step(
            step="float_cap_filter",
            enabled=enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            depends_on=depends_on,
            details=details,
            error=error,
        )

        # 4. 排除日均成交额过低的股票（轻量级模式跳过）
        avg_volume_threshold = float(stock_pool_config.get("avg_volume_threshold", 0) or 0)
        enabled = avg_volume_threshold > 0
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details = {"avg_volume_threshold_wan": float(avg_volume_threshold)}
        error = ""
        depends_on = ["data_loader.get_daily_data(amount)"]
        has_method = bool(getattr(self.data_loader, "get_daily_data", None)) if self.data_loader else False
        if not enabled:
            skip_reason = "disabled by config (avg_volume_threshold<=0)"
        elif lightweight:
            skip_reason = "lightweight mode"
        elif not self.data_loader:
            skip_reason = "data_loader is None"
        elif not has_method:
            skip_reason = "data_loader missing get_daily_data"
        else:
            executed = True
            low_volume_stocks: list[str] = []
            checked = 0
            errors = 0
            end_date = datetime.now().strftime("%Y%m%d")
            start_date = (datetime.now() - timedelta(days=60)).strftime("%Y%m%d")
            for symbol in filtered_stocks["symbol"]:
                checked += 1
                try:
                    daily_data = self.data_loader.get_daily_data(symbol, start_date, end_date)
                    if (
                        daily_data is not None
                        and not daily_data.empty
                        and "amount" in daily_data.columns
                        and float(daily_data["amount"].mean()) < avg_volume_threshold
                    ):
                        low_volume_stocks.append(symbol)
                except Exception as e:  # noqa: BLE001
                    errors += 1
                    self.logger.error(f"计算股票{symbol}日均成交额失败: {e}")
            details.update(
                {
                    "checked_symbols": int(checked),
                    "low_volume_symbols": int(len(low_volume_stocks)),
                    "errors": int(errors),
                    "window_days": 60,
                }
            )
            filtered_stocks = filtered_stocks[~filtered_stocks["symbol"].isin(low_volume_stocks)]
            self.logger.info(f"排除低成交额股票后: {len(filtered_stocks)}")
        _add_step(
            step="avg_amount_filter",
            enabled=enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            depends_on=depends_on,
            details=details,
            error=error,
        )

        # 5. 排除股价过低的股票（轻量级模式跳过）
        price_threshold = float(stock_pool_config.get("price_threshold", 0) or 0)
        enabled = price_threshold > 0
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details = {"price_threshold_yuan": float(price_threshold)}
        error = ""
        depends_on = ["data_loader.get_latest_prices(close)"]
        has_method = bool(getattr(self.data_loader, "get_latest_prices", None)) if self.data_loader else False
        if not enabled:
            skip_reason = "disabled by config (price_threshold<=0)"
        elif lightweight:
            skip_reason = "lightweight mode"
        elif not self.data_loader:
            skip_reason = "data_loader is None"
        elif not has_method:
            skip_reason = "data_loader missing get_latest_prices"
        else:
            executed = True
            try:
                latest_prices = self.data_loader.get_latest_prices(list(filtered_stocks["symbol"]))
                if latest_prices is None or latest_prices.empty:
                    details["latest_prices_empty"] = True
                else:
                    details["latest_prices_empty"] = False
                    if "close" in latest_prices.columns:
                        low_price_stocks = latest_prices[latest_prices["close"] < price_threshold][
                            "symbol"
                        ].astype(str).tolist()
                        filtered_stocks = filtered_stocks[
                            ~filtered_stocks["symbol"].astype(str).isin(low_price_stocks)
                        ]
                        details["low_price_symbols"] = int(len(low_price_stocks))
                        self.logger.info(f"排除低价股后: {len(filtered_stocks)}")
                    else:
                        skip_reason = "latest_prices missing 'close' column"
            except Exception as e:  # noqa: BLE001
                error = str(e)
        _add_step(
            step="price_filter",
            enabled=enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            depends_on=depends_on,
            details=details,
            error=error,
        )

        # 6. 排除有退市风险的股票
        enabled = bool(stock_pool_config.get("delisting_risk"))
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details = {}
        if not enabled:
            skip_reason = "disabled by config (delisting_risk=False)"
        else:
            if "delist_date" in filtered_stocks.columns:
                executed = True
                filtered_stocks = filtered_stocks[filtered_stocks["delist_date"].isnull()]
                self.logger.info(f"排除退市风险股票后: {len(filtered_stocks)}")
            else:
                skip_reason = "missing 'delist_date' column"
        _add_step(
            step="delisting_risk_filter",
            enabled=enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            details=details,
        )

        self.logger.info(f"筛选完成，最终股票池数量: {len(filtered_stocks)}")
        return filtered_stocks, report

    def get_all_stocks_full(self) -> pd.DataFrame:
        """获取全量A股股票数据（不进行垃圾股过滤）
        用于新的下载逻辑，支持全量数据下载
        :return: 全量股票DataFrame
        """
        if not getattr(self, "_initialized", False):
            self.initialize()

        self.logger.info("获取全量A股股票数据")
        all_stocks = self.get_all_stocks()
        if all_stocks.empty:
            self.logger.error("无法获取股票基本信息")
            return pd.DataFrame()

        self.logger.info(f"获取到{len(all_stocks)}只A股股票")
        return all_stocks

    def apply_junk_filter(self, stocks: pd.DataFrame) -> pd.DataFrame:
        """对股票列表应用垃圾股过滤
        这是一个独立的过滤方法，可以在任何阶段调用
        :param stocks: 待过滤的股票DataFrame
        :return: 过滤后的股票DataFrame
        """
        if stocks.empty:
            return stocks

        self.logger.info(f"开始对{len(stocks)}只股票应用垃圾股过滤")
        filtered_stocks = self.filter_junk_stocks(stocks)
        self.logger.info(f"垃圾股过滤完成，剩余{len(filtered_stocks)}只股票")
        return filtered_stocks

    def build_stock_pool(self, lightweight: bool = True) -> pd.DataFrame:
        """构建股票池
        :param lightweight: 是否使用轻量级模式（默认True，避免大量API调用）
        :return: 股票池DataFrame
        """
        mode_desc = "轻量级" if lightweight else "完整"
        self.logger.info(f"开始构建{mode_desc}股票池")
        all_stocks = self.get_all_stocks()
        if all_stocks.empty:
            self.logger.error("无法获取股票基本信息，股票池构建失败")
            return pd.DataFrame()

        self.stock_pool = self.filter_junk_stocks(all_stocks, lightweight=lightweight)
        self.last_update_date = datetime.now().strftime("%Y-%m-%d")

        # 缓存股票池（区分轻量级和完整模式）
        if self.cache:
            cache_key = "stock_pool_lightweight" if lightweight else "stock_pool_full"
            self.cache.set(cache_key, self.stock_pool)
        self.logger.info(f"{mode_desc}股票池构建完成，包含{len(self.stock_pool)}只股票")
        return self.stock_pool

    def update_stock_pool(self, lightweight: bool = True) -> pd.DataFrame:
        """更新股票池
        :param lightweight: 是否使用轻量级模式（默认True，避免大量API调用）
        :return: 更新后的股票池DataFrame
        """
        if self.last_update_date:
            last_update = datetime.strptime(self.last_update_date, "%Y-%m-%d")
            days_since_update = (datetime.now() - last_update).days
            update_frequency = self._config.get("stock_pool", {}).get("update_frequency", 30)
            if days_since_update < update_frequency:
                mode_desc = "轻量级" if lightweight else "完整"
                self.logger.info(f"{mode_desc}股票池无需更新，距离上次更新仅{days_since_update}天")
                return self.stock_pool

        mode_desc = "轻量级" if lightweight else "完整"
        self.logger.info(f"开始更新{mode_desc}股票池")
        return self.build_stock_pool(lightweight=lightweight)

    def get_stock_pool(self, lightweight: bool = True) -> pd.DataFrame:
        """获取股票池
        :param lightweight: 是否使用轻量级模式（默认True，避免大量API调用）
        :return: 股票池DataFrame
        """
        if self.stock_pool.empty:
            # 尝试从缓存加载
            if self.cache:
                try:
                    # 使用标准接口替代兼容接口
                    cache_key = "stock_pool_lightweight" if lightweight else "stock_pool_full"
                    cached_pool = self.cache.get(cache_key)
                    if cached_pool is not None and not cached_pool.empty:
                        self.stock_pool = cached_pool
                        # Normalize legacy merge suffixes (close_latest_x/close_latest_y).
                        if (not lightweight) and ("close_latest" not in self.stock_pool.columns):
                            try:
                                if ("close_latest_x" in self.stock_pool.columns) or (
                                    "close_latest_y" in self.stock_pool.columns
                                ):
                                    self.stock_pool = self.stock_pool.copy()
                                    x = (
                                        self.stock_pool["close_latest_x"]
                                        if "close_latest_x" in self.stock_pool.columns
                                        else None
                                    )
                                    y = (
                                        self.stock_pool["close_latest_y"]
                                        if "close_latest_y" in self.stock_pool.columns
                                        else None
                                    )
                                    if x is not None and y is not None:
                                        self.stock_pool["close_latest"] = y.combine_first(x)
                                    elif y is not None:
                                        self.stock_pool["close_latest"] = y
                                    elif x is not None:
                                        self.stock_pool["close_latest"] = x
                                    self.stock_pool = self.stock_pool.drop(
                                        columns=[c for c in ("close_latest_x", "close_latest_y") if c in self.stock_pool.columns],
                                    )
                            except Exception:
                                pass

                        # If cached full pool misses required enrichment fields (config-dependent),
                        # rebuild once to avoid silent "full == lightweight" behavior.
                        if not lightweight:
                            stock_pool_cfg = self._config.get("stock_pool", {})
                            required_cols: list[str] = []
                            try:
                                if float(stock_pool_cfg.get("float_cap_threshold", 0) or 0) > 0:
                                    required_cols.append("float_mv_billion")
                            except Exception:
                                pass
                            try:
                                if float(stock_pool_cfg.get("avg_volume_threshold", 0) or 0) > 0:
                                    required_cols.extend(
                                        [
                                            "avg_amount_60d",
                                            "return_20d",
                                            "volatility_20d",
                                            "close_latest",
                                        ]
                                    )
                            except Exception:
                                pass
                            try:
                                if float(stock_pool_cfg.get("price_threshold", 0) or 0) > 0:
                                    if "close_latest" not in required_cols:
                                        required_cols.append("close_latest")
                            except Exception:
                                pass

                            missing_cols = [c for c in required_cols if c not in self.stock_pool.columns]
                            if missing_cols:
                                try:
                                    self.logger.info(
                                        f"Cached full stock pool missing fields {missing_cols}; rebuilding full pool",
                                    )
                                except Exception:
                                    pass
                                self.stock_pool = pd.DataFrame()
                                return self.build_stock_pool(lightweight=False)

                        # Backward-compat: older full pool schema without enrich fields.
                        if (not lightweight) and ("avg_amount_60d" not in self.stock_pool.columns):
                            try:
                                self.logger.info(
                                    "Cached full stock pool missing enrichment fields; rebuilding full pool",
                                )
                            except Exception:
                                pass
                            self.stock_pool = pd.DataFrame()
                            return self.build_stock_pool(lightweight=False)
                        mode_desc = "轻量级" if lightweight else "完整"
                        self.logger.info(
                            f"从缓存加载{mode_desc}股票池，包含{len(self.stock_pool)}只股票",
                        )
                        # 简单的过期检查
                        # 注意：更复杂的逻辑可能需要检查缓存的元数据中的时间戳
                        return self.update_stock_pool(lightweight=lightweight)
                except Exception as e:
                    self.logger.error(f"从缓存加载股票池失败: {e}")

            # 如果缓存没有或加载失败，则构建
            return self.build_stock_pool(lightweight=lightweight)
        # 检查是否需要更新
        return self.update_stock_pool(lightweight=lightweight)

    def load_all_stocks_data(
        self,
        start_date: str,
        end_date: str,
        apply_filter: bool = False,
    ) -> dict[str, pd.DataFrame]:
        """加载全量或过滤后的股票数据
        :param start_date: 开始日期
        :param end_date: 结束日期
        :param apply_filter: 是否应用垃圾股过滤
        :return: 股票数据字典 {股票代码: 数据DataFrame}
        """
        # 获取股票列表
        if apply_filter:
            stocks = self.get_stock_pool()  # 使用过滤后的股票池
            self.logger.info(f"加载过滤后的股票池数据，共{len(stocks)}只股票")
        else:
            stocks = self.get_all_stocks_full()  # 使用全量股票
            self.logger.info(f"加载全量股票数据，共{len(stocks)}只股票")

        if stocks.empty:
            self.logger.warning("股票列表为空，无法加载数据")
            return {}

        if not self.data_loader:
            self.logger.error("DataLoader未初始化，无法加载股票数据")
            return {}

        stock_data = {}
        for _, row in stocks.iterrows():
            symbol = row["symbol"]
            try:
                self.logger.info(f"加载股票数据: {symbol} ({row.get('name', '')})")
                df = self.data_loader.get_daily_data(symbol, start_date, end_date)
                if not df.empty:
                    stock_data[symbol] = df
            except Exception as e:
                self.logger.error(f"加载股票{symbol}数据失败: {e}")

        self.logger.info(f"成功加载{len(stock_data)}/{len(stocks)}只股票的数据")
        return stock_data

    def load_stock_pool_data(self, start_date: str, end_date: str) -> dict[str, pd.DataFrame]:
        """加载股票池中的所有股票数据（保持向后兼容）
        :param start_date: 开始日期
        :param end_date: 结束日期
        :return: 股票数据字典 {股票代码: 数据DataFrame}
        """
        return self.load_all_stocks_data(start_date, end_date, apply_filter=True)

    def _record_error(self, error_message: str) -> None:
        """记录错误状态
        :param error_message: 错误信息
        """
        current_time = datetime.now()
        self._last_error = error_message
        self._last_error_time = current_time
        self._error_count += 1

        # 检查是否是连续错误天数
        if self._last_success_time is None or (
            current_time.date() != self._last_success_time.date()
        ):
            # 如果今天还没有成功记录，增加连续错误天数
            today = current_time.date()
            if self._last_error_time and self._last_error_time.date() == today:
                # 同一天的错误不重复计算连续天数
                pass
            else:
                self._consecutive_error_days += 1

    def _record_success(self, is_fallback: bool = False) -> None:
        """记录成功状态
        :param is_fallback: 是否为备用方案成功
        """
        current_time = datetime.now()
        self._last_success_time = current_time

        # 成功后重置连续错误天数
        if not is_fallback:
            # 主要数据源成功，完全重置错误状态
            self._consecutive_error_days = 0
            self._last_error = None
        # 备用方案成功时，不完全重置错误状态，但记录成功时间

    def get_error_status(self) -> dict[str, Any]:
        """获取当前错误状态信息
        :return: 错误状态字典
        """
        return {
            "has_error": self._last_error is not None,
            "last_error": self._last_error,
            "last_error_time": self._last_error_time.isoformat() if self._last_error_time else None,
            "error_count": self._error_count,
            "consecutive_error_days": self._consecutive_error_days,
            "last_success_time": self._last_success_time.isoformat()
            if self._last_success_time
            else None,
            "status_level": self._get_status_level(),
        }

    def _get_status_level(self) -> str:
        """根据错误状态确定状态级别
        :return: 状态级别 ("OK", "WARNING", "ERROR", "CRITICAL")
        """
        if self._consecutive_error_days == 0:
            return "OK"
        if self._consecutive_error_days <= 3:
            return "WARNING"
        if self._consecutive_error_days == 4:
            return "CRITICAL"
        return "ERROR"

    def should_stop_analysis(self) -> bool:
        """判断是否应该停止数据分析
        :return: True表示应该停止分析
        """
        return self._consecutive_error_days >= 4

    def start_auto_retry(self) -> None:
        """启动自动重试调度器"""
        if not self._auto_retry_enabled:
            self.logger.info("自动重试功能已禁用")
            return

        with self._retry_lock:
            # 如果调度器已存在且正在运行，先停止
            if self._retry_scheduler is not None:
                if self._retry_scheduler.running:
                    self.logger.info("停止现有的自动重试调度器")
                    self._retry_scheduler.shutdown()
                self._retry_scheduler = None

            # 创建新的调度器
            self._retry_scheduler = BackgroundScheduler()

            # 添加重试任务
            self._retry_scheduler.add_job(
                self._auto_retry_task,
                IntervalTrigger(minutes=self._retry_interval_minutes),
                id="stock_pool_auto_retry",
                replace_existing=True,
            )

            self._retry_scheduler.start()
            self.logger.info(
                f"股票池自动重试调度器已启动，间隔: {self._retry_interval_minutes}分钟",
            )

    def stop_auto_retry(self) -> None:
        """停止自动重试调度器"""
        with self._retry_lock:
            if self._retry_scheduler is not None:
                self._retry_scheduler.shutdown()
                self._retry_scheduler = None
                self.logger.info("股票池自动重试调度器已停止")

    def _auto_retry_task(self) -> None:
        """自动重试任务的核心逻辑"""
        try:
            # 检查是否需要重试
            if not self._should_retry():
                return

            # 检查今日重试次数
            today = datetime.now().date()
            if self._last_retry_date != today:
                # 新的一天，重置重试计数
                self._daily_retry_count = 0
                self._last_retry_date = today

            if self._daily_retry_count >= self._max_daily_retries:
                self.logger.warning(
                    f"今日重试次数已达上限({self._max_daily_retries}次)，跳过本次重试",
                )
                return

            # 先增加重试计数
            self._daily_retry_count += 1

            self.logger.info(f"开始自动重试获取基础股票信息 (今日第{self._daily_retry_count}次)")

            # 执行重试
            result = self.get_all_stocks()

            # 检查重试结果
            if result is not None and not result.empty:
                self.logger.info(f"自动重试成功，获取到{len(result)}只股票信息")
                # 重试成功后可以选择停止调度器或继续监控
                # 这里选择继续监控以防后续出现问题
            else:
                self.logger.warning("自动重试失败，未获取到有效数据")

        except Exception as e:
            self.logger.error(f"自动重试任务执行失败: {e}")
            # 异常情况下不需要再次增加计数，因为已经在开始时增加了

    def _should_retry(self) -> bool:
        """判断是否应该进行重试
        :return: True表示应该重试
        """
        # 如果没有错误，不需要重试
        if self._last_error is None:
            return False

        # 如果连续错误天数超过4天，停止重试
        if self._consecutive_error_days >= 4:
            self.logger.warning("连续错误天数超过4天，停止自动重试")
            return False

        # 如果最近有成功记录且在今天，不需要重试
        if self._last_success_time:
            today = datetime.now().date()
            if self._last_success_time.date() == today:
                return False

        return True

    def get_retry_status(self) -> dict[str, Any]:
        """获取重试机制状态信息
        :return: 重试状态字典
        """
        return {
            "auto_retry_enabled": self._auto_retry_enabled,
            "retry_scheduler_running": self._retry_scheduler is not None
            and self._retry_scheduler.running
            if self._retry_scheduler
            else False,
            "daily_retry_count": self._daily_retry_count,
            "max_daily_retries": self._max_daily_retries,
            "retry_interval_minutes": self._retry_interval_minutes,
            "last_retry_date": self._last_retry_date.isoformat() if self._last_retry_date else None,
            "should_retry": self._should_retry(),
        }

    def set_retry_config(
        self,
        max_daily_retries: int | None = None,
        retry_interval_minutes: int | None = None,
        auto_retry_enabled: bool | None = None,
    ) -> None:
        """设置重试配置
        :param max_daily_retries: 每日最大重试次数
        :param retry_interval_minutes: 重试间隔(分钟)
        :param auto_retry_enabled: 是否启用自动重试
        """
        if max_daily_retries is not None:
            self._max_daily_retries = max_daily_retries
            self.logger.info(f"设置每日最大重试次数: {max_daily_retries}")

        if retry_interval_minutes is not None:
            self._retry_interval_minutes = retry_interval_minutes
            self.logger.info(f"设置重试间隔: {retry_interval_minutes}分钟")

            # 如果调度器正在运行，需要重新配置
            if self._retry_scheduler and self._retry_scheduler.running:
                self.stop_auto_retry()
                self.start_auto_retry()

    def _should_use_fallback_data(self) -> bool:
        """判断是否应该使用历史数据
        当天重试次数达到上限时使用历史数据
        :return: 是否使用历史数据
        """
        today = datetime.now().date()

        # 重置每日重试计数
        if self._last_retry_date != today:
            self._daily_retry_count = 0
            self._last_retry_date = today

        # 当天重试次数已达上限，且存在历史数据
        if self._daily_retry_count >= self._max_daily_retries:
            if self._has_valid_fallback_data():
                self.logger.warning(
                    f"当天重试次数已达上限({self._max_daily_retries})，使用历史数据",
                )
                return True

        return False

    def _has_valid_fallback_data(self) -> bool:
        """检查是否有有效的历史数据
        :return: 是否有有效历史数据
        """
        if not self._fallback_data_cache:
            return False

        # 检查历史数据是否在有效期内
        today = datetime.now().date()
        for date_key in list(self._fallback_data_cache.keys()):
            cache_date = datetime.strptime(date_key, "%Y-%m-%d").date()
            if (today - cache_date).days > self._fallback_data_retention_days:
                # 清理过期数据
                del self._fallback_data_cache[date_key]
                self.logger.info(f"清理过期历史数据: {date_key}")

        return len(self._fallback_data_cache) > 0

    def _get_fallback_data(self) -> pd.DataFrame:
        """获取历史数据作为降级方案
        优先使用前1天的数据
        :return: 历史股票数据DataFrame
        """
        if not self._fallback_data_cache:
            self.logger.error("没有可用的历史数据")
            return pd.DataFrame()

        today = datetime.now().date()

        # 优先使用前1天的数据
        for days_back in range(1, self._fallback_data_retention_days + 1):
            target_date = today - timedelta(days=days_back)
            date_key = target_date.strftime("%Y-%m-%d")

            if date_key in self._fallback_data_cache:
                fallback_data = self._fallback_data_cache[date_key]

                # 更新降级使用统计
                self._update_fallback_usage_stats(target_date)

                self.logger.warning(
                    f"使用{days_back}天前({date_key})的历史数据，连续使用历史数据{self._fallback_usage_days}天",
                )

                # 检查告警条件
                self._check_fallback_alerts()

                return fallback_data

        self.logger.error("没有找到可用的历史数据")
        return pd.DataFrame()

    def _cache_current_data(self, data: pd.DataFrame) -> None:
        """缓存当前成功获取的数据
        :param data: 当前股票数据
        """
        if data.empty:
            return

        today = datetime.now().date()
        date_key = today.strftime("%Y-%m-%d")

        # 缓存当前数据
        self._fallback_data_cache[date_key] = data.copy()

        # 重置降级使用统计（成功获取新数据）
        self._fallback_usage_days = 0
        self._last_fallback_date = None

        # 清理过期数据
        self._cleanup_expired_cache()

        self.logger.info(f"缓存当前数据: {date_key}, 数据量: {len(data)}")

    def _update_fallback_usage_stats(self, fallback_date: date) -> None:
        """更新降级使用统计
        :param fallback_date: 使用的历史数据日期
        """
        today = datetime.now().date()

        # 如果是连续使用历史数据
        if self._last_fallback_date and (today - self._last_fallback_date).days == 1:
            self._fallback_usage_days += 1
        else:
            # 重新开始计算连续天数
            self._fallback_usage_days = 1

        self._last_fallback_date = today

    def _check_fallback_alerts(self) -> None:
        """检查降级使用告警条件
        连用3天告警，第4天严重告警并停止数据差异分析
        """
        if self._fallback_usage_days >= 4:
            # 第4天严重告警
            self.logger.error(
                f"严重告警：连续使用历史数据{self._fallback_usage_days}天，数据差异分析功能已停止",
            )
            # 这里可以添加停止数据差异分析的逻辑
            # 由于用户确认其他功能继续，所以只记录日志
        elif self._fallback_usage_days >= 3:
            # 连用3天告警
            self.logger.warning(
                f"告警：连续使用历史数据{self._fallback_usage_days}天，请检查数据源状态",
            )

    def _cleanup_expired_cache(self) -> None:
        """清理过期的历史数据缓存"""
        today = datetime.now().date()
        expired_keys = []

        for date_key in self._fallback_data_cache.keys():
            cache_date = datetime.strptime(date_key, "%Y-%m-%d").date()
            if (today - cache_date).days > self._fallback_data_retention_days:
                expired_keys.append(date_key)

        for key in expired_keys:
            del self._fallback_data_cache[key]
            self.logger.info(f"清理过期历史数据: {key}")

    def get_fallback_status(self) -> dict[str, Any]:
        """获取历史数据降级状态
        :return: 降级状态信息
        """
        return {
            "fallback_usage_days": self._fallback_usage_days,
            "last_fallback_date": self._last_fallback_date.strftime("%Y-%m-%d")
            if self._last_fallback_date
            else None,
            "cached_data_count": len(self._fallback_data_cache),
            "cached_dates": list(self._fallback_data_cache.keys()),
            "retention_days": self._fallback_data_retention_days,
            "alert_level": self._get_fallback_alert_level(),
        }

    def _get_fallback_alert_level(self) -> str:
        """获取降级告警级别
        :return: 告警级别
        """
        if self._fallback_usage_days >= 4:
            return "CRITICAL"  # 严重告警
        if self._fallback_usage_days >= 3:
            return "WARNING"  # 告警
        if self._fallback_usage_days > 0:
            return "INFO"  # 信息
        return "NORMAL"  # 正常
