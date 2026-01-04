import json
import os
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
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

        # 注意：历史实现使用单一 self.stock_pool + self.last_update_date，
        # 会导致“先构建 full 再取 lightweight”时返回错误模式。
        # 保持 self.stock_pool 作为兼容别名，但内部按 mode 分离存储/更新日期。
        self.stock_pool = pd.DataFrame()  # backward-compat alias（最近一次返回的结果）
        self._stock_pool_by_mode: dict[str, pd.DataFrame] = {
            "lightweight": pd.DataFrame(),
            "full": pd.DataFrame(),
        }
        self._last_update_date_by_mode: dict[str, str | None] = {
            "lightweight": None,
            "full": None,
        }

        # 本地派生特征缓存（full 模式使用：避免每次重复读多个 CSV）
        # key: as_of_yyyymmdd -> features df
        self._local_market_features_cache: dict[str, pd.DataFrame] = {}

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

        # 离线优先：本地已有 stock_basic 落盘时，优先使用 LocalLoader，避免业务模块
        # 隐式触发外部请求。
        try:
            from trad_data.sources.local.local_loader import LocalLoader

            local_loader = LocalLoader()
            stock_basic_local = local_loader.get_stock_basic()
            if (
                stock_basic_local is not None
                and isinstance(stock_basic_local, pd.DataFrame)
                and not stock_basic_local.empty
            ):
                self.logger.info(
                    f"优先使用本地 stock_basic（LocalLoader），{len(stock_basic_local)} 只"
                )
                self._cache_current_data(stock_basic_local)
                self._record_success(is_fallback=True)
                return stock_basic_local
        except Exception:
            # 本地读取失败不阻断：继续走既有 data_loader 逻辑
            pass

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

    def _mode_key(self, *, lightweight: bool) -> str:
        return "lightweight" if lightweight else "full"

    def _is_test_env(self) -> bool:
        return bool(os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("UNITTEST_RUNNING"))

    def _persist_last_built_stock_pool_meta(self, *, lightweight: bool, stock_pool: pd.DataFrame) -> None:
        """落盘“最近一次生成的股票池”元数据，供 Web 只读展示。

        注意：
        - 这是运行态事实（runtime_data），不改变 unified/raw 的 SSOT 数据事实。
        - 仅在 build/update 真正生成新结果时写入；避免“每次读取都写盘”。
        - pytest 环境默认跳过，避免污染宿主机挂载目录与测试数据隔离约束。
        """
        if self._is_test_env():
            return

        try:
            runtime_dir = Path("runtime_data")
            runtime_dir.mkdir(parents=True, exist_ok=True)

            mode_key = self._mode_key(lightweight=lightweight)
            meta_path = runtime_dir / f"stock_pool_{mode_key}_last.json"

            stock_pool_cfg = self._config.get("stock_pool", {}) if isinstance(self._config, dict) else {}
            cfg_keys = [
                "st_threshold",
                "loss_threshold",
                "float_cap_threshold",
                "avg_volume_threshold",
                "price_threshold",
                "delisting_risk",
                "update_frequency",
            ]
            cfg_view = {k: stock_pool_cfg.get(k) for k in cfg_keys if k in stock_pool_cfg}

            meta: dict[str, Any] = {
                "mode": mode_key,
                "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "stock_count": int(len(stock_pool)) if isinstance(stock_pool, pd.DataFrame) else 0,
                "config": cfg_view,
            }

            # full 模式附加“本地快照来源”信息，便于解释为何某天过滤生效/不生效。
            if not lightweight:
                latest_daily = self._pick_latest_snapshot_file(
                    directory=self._get_unified_stock_daily_dir(),
                    suffix="stock_daily",
                )
                if latest_daily is not None:
                    meta["local_stock_daily_snapshot_yyyymmdd"] = latest_daily[0]

                latest_sc = self._pick_latest_snapshot_file(
                    directory=self._get_unified_share_capital_daily_dir(),
                    suffix="share_capital",
                )
                if latest_sc is not None:
                    meta["local_share_capital_snapshot_yyyymmdd"] = latest_sc[0]

            payload = json.dumps(meta, ensure_ascii=False, indent=2) + "\n"
            tmp = meta_path.with_suffix(meta_path.suffix + ".tmp")
            tmp.write_text(payload, encoding="utf-8", newline="\n")
            tmp.replace(meta_path)
        except Exception as exc:  # noqa: BLE001
            try:
                self.logger.warning("写入股票池元数据失败（将忽略）: %s", exc)
            except Exception:
                pass

    def _get_unified_stock_daily_dir(self) -> Path:
        return Path("trad_data") / "unified" / "raw" / "stock" / "stock_daily" / "daily"

    def _get_unified_share_capital_daily_dir(self) -> Path:
        return Path("trad_data") / "unified" / "raw" / "stock" / "share_capital" / "daily"

    def _list_snapshot_files(
        self,
        *,
        directory: Path,
        suffix: str,
        end_yyyymmdd: str | None = None,
    ) -> list[Path]:
        if not directory.exists():
            return []
        files: list[Path] = []
        for p in directory.glob(f"*_{suffix}.csv"):
            name = p.name
            if len(name) < 8 or not name[:8].isdigit():
                continue
            ymd = name[:8]
            if end_yyyymmdd is not None and ymd > end_yyyymmdd:
                continue
            files.append(p)
        return sorted(files, key=lambda x: x.name)

    def _pick_latest_snapshot_file(
        self,
        *,
        directory: Path,
        suffix: str,
        end_yyyymmdd: str | None = None,
    ) -> tuple[str, Path] | None:
        files = self._list_snapshot_files(directory=directory, suffix=suffix, end_yyyymmdd=end_yyyymmdd)
        if not files:
            return None
        p = files[-1]
        return p.name[:8], p

    def _compute_local_market_features(
        self,
        *,
        symbols: list[str],
        as_of_yyyymmdd: str | None = None,
        window_trade_days: int = 60,
        return_trade_days: int = 20,
        vol_trade_days: int = 20,
    ) -> pd.DataFrame:
        """从本地 date snapshot（SSOT）派生完整模式所需关键字段。

        字段集合（本地派生）：
        - `avg_amount_60d`：近 60 个交易日成交额均值
        - `close_latest`：最近交易日收盘价
        - `return_20d`：近 20 个交易日收益率
        - `volatility_20d`：近 20 个交易日收益波动率（pct_change std）
        - `float_mv_wan` / `float_mv_billion`：来自 share_capital 最新快照

        设计原则：
        - full 模式默认不再触发逐 symbol 外部请求；
        - 阈值过滤对缺失值采取“未知不剔除”的保守策略，避免数据缺失导致过度收缩。
        """
        if not symbols:
            return pd.DataFrame()

        end = as_of_yyyymmdd
        if end is None:
            latest = self._pick_latest_snapshot_file(
                directory=self._get_unified_stock_daily_dir(),
                suffix="stock_daily",
            )
            end = latest[0] if latest else None

        if end is None:
            return pd.DataFrame()

        cached = self._local_market_features_cache.get(end)
        if cached is not None and not cached.empty:
            # 缓存为“全市场特征”；此处再按 symbols 过滤。
            sym_set = {str(s) for s in symbols}
            return cached[cached["symbol"].astype(str).isin(sym_set)].copy()

        daily_dir = self._get_unified_stock_daily_dir()
        files = self._list_snapshot_files(directory=daily_dir, suffix="stock_daily", end_yyyymmdd=end)
        if not files:
            return pd.DataFrame()
        files = files[-max(1, int(window_trade_days)) :]

        frames: list[pd.DataFrame] = []
        for p in files:
            try:
                df = pd.read_csv(p, usecols=["symbol", "close", "amount"])
            except Exception:
                try:
                    df = pd.read_csv(p)
                    keep = [c for c in ["symbol", "close", "amount"] if c in df.columns]
                    df = df.loc[:, keep]
                except Exception:
                    continue
            if df is None or df.empty:
                continue
            df = df.copy()
            df["trade_date_yyyymmdd"] = int(p.name[:8])
            frames.append(df)

        if not frames:
            return pd.DataFrame()

        panel = pd.concat(frames, ignore_index=True, copy=False)
        panel["symbol"] = panel["symbol"].astype(str)
        panel["close"] = pd.to_numeric(panel.get("close"), errors="coerce")
        panel["amount"] = pd.to_numeric(panel.get("amount"), errors="coerce")
        panel = panel.sort_values(by=["symbol", "trade_date_yyyymmdd"], kind="mergesort")

        def _calc_one(grp: pd.DataFrame) -> pd.Series:
            close_s = grp["close"].dropna()
            amt_s = grp["amount"]

            close_latest = float(close_s.iloc[-1]) if not close_s.empty else None
            avg_amount_60d = float(amt_s.mean()) if not amt_s.empty else None

            ret_20d = None
            if len(close_s) >= int(return_trade_days) + 1 and close_latest is not None:
                base = close_s.iloc[-(int(return_trade_days) + 1)]
                if base and base == base:
                    ret_20d = float(close_latest / float(base) - 1.0)

            vol_20d = None
            if len(close_s) >= int(vol_trade_days) + 2:
                r = close_s.pct_change().dropna()
                if len(r) >= int(vol_trade_days):
                    vol_20d = float(r.tail(int(vol_trade_days)).std())

            return pd.Series(
                {
                    "avg_amount_60d": avg_amount_60d,
                    "close_latest": close_latest,
                    "return_20d": ret_20d,
                    "volatility_20d": vol_20d,
                }
            )

        try:
            feats = (
                panel.groupby("symbol", sort=False)
                .apply(_calc_one, include_groups=False)  # pandas>=2.2
                .reset_index()
            )
        except TypeError:
            # pandas<2.2 fallback
            feats = panel.groupby("symbol", sort=False).apply(_calc_one).reset_index()
        feats["symbol"] = feats["symbol"].astype(str)

        # 合并 share_capital 最新快照（float_mv）
        sc_latest = self._pick_latest_snapshot_file(
            directory=self._get_unified_share_capital_daily_dir(),
            suffix="share_capital",
            end_yyyymmdd=end,
        )
        if sc_latest is not None:
            _, sc_path = sc_latest
            try:
                sc = pd.read_csv(sc_path, usecols=["symbol", "float_market_value"])
                sc = sc.copy()
                sc["symbol"] = sc["symbol"].astype(str)
                sc["float_mv_wan"] = pd.to_numeric(sc["float_market_value"], errors="coerce")
                sc["float_mv_billion"] = sc["float_mv_wan"] / 10000.0
                sc = sc.loc[:, ["symbol", "float_mv_wan", "float_mv_billion"]]
                feats = feats.merge(sc, on="symbol", how="left")
            except Exception:
                pass

        # 缓存全市场特征，供 UI/工作流复用
        self._local_market_features_cache[end] = feats.copy()

        sym_set = {str(s) for s in symbols}
        return feats[feats["symbol"].astype(str).isin(sym_set)].copy()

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

        # full 模式：从本地快照派生关键字段（避免逐 symbol 外部请求）
        if (not lightweight) and (not filtered_stocks.empty):
            try:
                if "symbol" in filtered_stocks.columns:
                    feats = self._compute_local_market_features(
                        symbols=filtered_stocks["symbol"].astype(str).tolist(),
                    )
                    if not feats.empty:
                        filtered_stocks = filtered_stocks.merge(feats, on="symbol", how="left")
            except Exception as exc:
                self.logger.warning(f"本地市场特征派生失败，将继续执行（完整模式可能降级）: {exc}")

        # 2. 排除连续亏损的股票（轻量级模式跳过）
        loss_threshold = stock_pool_config.get("loss_threshold", 0)
        if (
            (not lightweight)
            and loss_threshold > 0
        ):
            self.logger.info(
                f"完整模式：跳过连续亏损筛选（缺少本地财报 SSOT，years={loss_threshold}）"
            )
        elif lightweight and loss_threshold > 0:
            self.logger.info(f"轻量级模式：跳过连续亏损筛选（需要{loss_threshold}年财务数据）")

        # 3. 排除市值过小的股票（轻量级模式跳过）
        float_cap_threshold = stock_pool_config.get("float_cap_threshold", 0)
        if not lightweight and float_cap_threshold > 0 and "float_mv_billion" in filtered_stocks.columns:
            self.logger.info(f"排除流通市值低于{float_cap_threshold}亿的股票（本地快照）")
            try:
                mv = pd.to_numeric(filtered_stocks["float_mv_billion"], errors="coerce")
                # 缺失视为未知：不作为“低市值”剔除，避免数据缺失导致过度收缩。
                filtered_stocks = filtered_stocks[(mv.isna()) | (mv >= float(float_cap_threshold))]
                self.logger.info(f"排除小市值股票后: {len(filtered_stocks)}")
            except Exception as e:
                self.logger.error(f"本地市值筛选失败: {e}")
        elif not lightweight and float_cap_threshold > 0 and self.data_loader:
            # 兼容旧路径：仅在本地快照无法提供 float_mv 时才回退外部数据源
            self.logger.info(f"排除流通市值低于{float_cap_threshold}亿的股票（外部数据源）")
            try:
                market_cap_data = self.data_loader.get_market_cap(list(filtered_stocks["symbol"]))
                if market_cap_data is not None and (not getattr(market_cap_data, "empty", True)):
                    market_cap_data = market_cap_data.copy()
                    market_cap_data["float_mv_wan"] = market_cap_data["circ_mv"]
                    market_cap_data["float_mv_billion"] = market_cap_data["circ_mv"] / 10000

                    valid_stocks = market_cap_data[market_cap_data["float_mv_billion"] >= float_cap_threshold][
                        "symbol"
                    ].tolist()
                    filtered_stocks = filtered_stocks[filtered_stocks["symbol"].isin(valid_stocks)]
                    try:
                        filtered_stocks = filtered_stocks.merge(
                            market_cap_data.loc[:, ["symbol", "float_mv_wan", "float_mv_billion"]],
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
        if not lightweight and avg_volume_threshold > 0 and "avg_amount_60d" in filtered_stocks.columns:
            self.logger.info(f"排除日均成交额低于{avg_volume_threshold}的股票（本地快照）")
            try:
                avg_amt = pd.to_numeric(filtered_stocks["avg_amount_60d"], errors="coerce")
                # 缺失视为未知：不作为“低成交额”剔除。
                filtered_stocks = filtered_stocks[(avg_amt.isna()) | (avg_amt >= float(avg_volume_threshold))]
                self.logger.info(f"排除低成交额股票后: {len(filtered_stocks)}")
            except Exception as e:
                self.logger.error(f"本地成交额筛选失败: {e}")
        elif not lightweight and avg_volume_threshold > 0 and self.data_loader:
            # 兼容旧路径：仅在本地快照无法提供 avg_amount_60d 时才回退外部数据源
            self.logger.info(f"排除日均成交额低于{avg_volume_threshold}的股票（外部数据源）")
            low_volume_stocks = []
            end_date = datetime.now().strftime("%Y%m%d")
            start_date = (datetime.now() - timedelta(days=60)).strftime("%Y%m%d")
            for symbol in filtered_stocks["symbol"]:
                try:
                    daily_data = self.data_loader.get_daily_data(symbol, start_date, end_date)
                    if daily_data is None or daily_data.empty or "amount" not in daily_data.columns:
                        continue
                    try:
                        if float(pd.to_numeric(daily_data["amount"], errors="coerce").mean()) < avg_volume_threshold:  # type: ignore[call-overload]
                            low_volume_stocks.append(symbol)
                    except Exception:
                        pass
                except Exception as e:
                    self.logger.error(f"计算股票{symbol}日均成交额失败: {e}")
            filtered_stocks = filtered_stocks[~filtered_stocks["symbol"].isin(low_volume_stocks)]
            self.logger.info(f"排除低成交额股票后: {len(filtered_stocks)}")
        elif lightweight and avg_volume_threshold > 0:
            self.logger.info("轻量级模式：跳过成交额筛选（需要60天历史数据）")

        # 5. 排除股价过低的股票（轻量级模式跳过）
        price_threshold = stock_pool_config.get("price_threshold", 0)
        if not lightweight and price_threshold > 0 and "close_latest" in filtered_stocks.columns:
            self.logger.info(f"排除股价低于{price_threshold}元的股票（本地快照）")
            try:
                close_latest = pd.to_numeric(filtered_stocks["close_latest"], errors="coerce")
                # 缺失视为未知：不作为“低价”剔除。
                filtered_stocks = filtered_stocks[(close_latest.isna()) | (close_latest >= float(price_threshold))]
                self.logger.info(f"排除低价股后: {len(filtered_stocks)}")
            except Exception as e:
                self.logger.error(f"本地股价筛选失败: {e}")
        elif not lightweight and price_threshold > 0 and self.data_loader:
            # 兼容旧路径：仅在本地快照无法提供 close_latest 时才回退外部数据源
            self.logger.info(f"排除股价低于{price_threshold}元的股票（外部数据源）")
            low_price_stocks = []
            try:
                latest_prices = self.data_loader.get_latest_prices(list(filtered_stocks["symbol"]))
                if latest_prices is not None and (not getattr(latest_prices, "empty", True)):
                    low_price_stocks = latest_prices[latest_prices["close"] < price_threshold]["symbol"].tolist()
                    filtered_stocks = filtered_stocks[~filtered_stocks["symbol"].isin(low_price_stocks)]
                    try:
                        latest_prices = latest_prices.copy().rename(columns={"close": "close_latest"})
                        price_map = dict(
                            zip(
                                latest_prices["symbol"].astype(str).tolist(),
                                latest_prices["close_latest"].tolist(),
                            )
                        )
                        filtered_stocks = filtered_stocks.copy()
                        filtered_stocks["close_latest"] = filtered_stocks["symbol"].astype(str).map(price_map)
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
        - 完整模式默认使用本地快照派生字段；仅在本地缺失时才会回退到 data_loader。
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

        # full 模式：本地快照派生关键字段（用于解释“完整模式为何无效/为何降级”）
        enabled = not lightweight
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details = {}
        error = ""
        depends_on = ["local_stock_daily_snapshot", "local_share_capital_snapshot"]
        if not enabled:
            skip_reason = "lightweight mode"
        elif filtered_stocks.empty:
            skip_reason = "empty after st_filter"
        elif "symbol" not in filtered_stocks.columns:
            skip_reason = "missing 'symbol' column"
        else:
            try:
                feats = self._compute_local_market_features(
                    symbols=filtered_stocks["symbol"].astype(str).tolist(),
                )
                if feats is None or feats.empty:
                    skip_reason = "local features empty (no snapshots?)"
                else:
                    executed = True
                    filtered_stocks = filtered_stocks.merge(feats, on="symbol", how="left")
                    cols = [
                        "avg_amount_60d",
                        "close_latest",
                        "return_20d",
                        "volatility_20d",
                        "float_mv_billion",
                    ]
                    coverage = {}
                    for c in cols:
                        if c in filtered_stocks.columns:
                            coverage[c] = float(filtered_stocks[c].notna().mean())
                    details = {
                        "feature_columns": [c for c in cols if c in filtered_stocks.columns],
                        "coverage_ratio": coverage,
                    }
            except Exception as exc:  # noqa: BLE001
                error = str(exc)
        _add_step(
            step="local_market_features",
            enabled=enabled,
            executed=executed,
            before_count=before,
            after_count=int(len(filtered_stocks)),
            skip_reason=skip_reason,
            depends_on=depends_on,
            details=details,
            error=error,
        )

        # 2. 排除连续亏损的股票（轻量级模式跳过）
        loss_threshold = int(stock_pool_config.get("loss_threshold", 0) or 0)
        enabled = loss_threshold > 0
        before = int(len(filtered_stocks))
        executed = False
        skip_reason = ""
        details = {"loss_threshold_years": int(loss_threshold)}
        error = ""
        depends_on = ["local_financial_reports_snapshot (not_available)"]
        if not enabled:
            skip_reason = "disabled by config (loss_threshold<=0)"
        elif lightweight:
            skip_reason = "lightweight mode"
        else:
            skip_reason = "missing local SSOT for financial reports (skip to avoid online requests)"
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
        depends_on = ["local_share_capital_snapshot"]
        has_method = bool(getattr(self.data_loader, "get_market_cap", None)) if self.data_loader else False
        if not enabled:
            skip_reason = "disabled by config (float_cap_threshold<=0)"
        elif lightweight:
            skip_reason = "lightweight mode"
        elif "float_mv_billion" in filtered_stocks.columns:
            executed = True
            try:
                mv = pd.to_numeric(filtered_stocks["float_mv_billion"], errors="coerce")
                filtered_stocks = filtered_stocks[(mv.isna()) | (mv >= float_cap_threshold)]
                details["used_column"] = "float_mv_billion"
            except Exception as e:  # noqa: BLE001
                error = str(e)
        elif not self.data_loader:
            skip_reason = "data_loader is None"
        elif not has_method:
            skip_reason = "data_loader missing get_market_cap"
        else:
            depends_on = ["data_loader.get_market_cap"]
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
        depends_on = ["local_stock_daily_snapshot"]
        has_method = bool(getattr(self.data_loader, "get_daily_data", None)) if self.data_loader else False
        if not enabled:
            skip_reason = "disabled by config (avg_volume_threshold<=0)"
        elif lightweight:
            skip_reason = "lightweight mode"
        elif "avg_amount_60d" in filtered_stocks.columns:
            executed = True
            try:
                avg_amt = pd.to_numeric(filtered_stocks["avg_amount_60d"], errors="coerce")
                filtered_stocks = filtered_stocks[(avg_amt.isna()) | (avg_amt >= avg_volume_threshold)]
                details["used_column"] = "avg_amount_60d"
            except Exception as e:  # noqa: BLE001
                error = str(e)
        elif not self.data_loader:
            skip_reason = "data_loader is None"
        elif not has_method:
            skip_reason = "data_loader missing get_daily_data"
        else:
            depends_on = ["data_loader.get_daily_data(amount)"]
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
        depends_on = ["local_stock_daily_snapshot"]
        has_method = bool(getattr(self.data_loader, "get_latest_prices", None)) if self.data_loader else False
        if not enabled:
            skip_reason = "disabled by config (price_threshold<=0)"
        elif lightweight:
            skip_reason = "lightweight mode"
        elif "close_latest" in filtered_stocks.columns:
            executed = True
            try:
                close_latest = pd.to_numeric(filtered_stocks["close_latest"], errors="coerce")
                filtered_stocks = filtered_stocks[(close_latest.isna()) | (close_latest >= price_threshold)]
                details["used_column"] = "close_latest"
            except Exception as e:  # noqa: BLE001
                error = str(e)
        elif not self.data_loader:
            skip_reason = "data_loader is None"
        elif not has_method:
            skip_reason = "data_loader missing get_latest_prices"
        else:
            depends_on = ["data_loader.get_latest_prices(close)"]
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
        mode_key = self._mode_key(lightweight=lightweight)
        self._stock_pool_by_mode[mode_key] = self.stock_pool
        self._last_update_date_by_mode[mode_key] = datetime.now().strftime("%Y-%m-%d")

        # 运行态元数据：记录“最近一次生成”的结果规模与时间，供 Web 只读展示。
        self._persist_last_built_stock_pool_meta(lightweight=lightweight, stock_pool=self.stock_pool)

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
        mode_key = self._mode_key(lightweight=lightweight)
        last_update_date = self._last_update_date_by_mode.get(mode_key)
        current_pool = self._stock_pool_by_mode.get(mode_key, pd.DataFrame())

        if last_update_date:
            last_update = datetime.strptime(last_update_date, "%Y-%m-%d")
            days_since_update = (datetime.now() - last_update).days
            update_frequency = self._config.get("stock_pool", {}).get("update_frequency", 30)
            if days_since_update < update_frequency:
                mode_desc = "轻量级" if lightweight else "完整"
                self.logger.info(f"{mode_desc}股票池无需更新，距离上次更新仅{days_since_update}天")
                if isinstance(current_pool, pd.DataFrame) and not current_pool.empty:
                    self.stock_pool = current_pool  # compat alias
                    return current_pool
                return self.build_stock_pool(lightweight=lightweight)

        mode_desc = "轻量级" if lightweight else "完整"
        self.logger.info(f"开始更新{mode_desc}股票池")
        return self.build_stock_pool(lightweight=lightweight)

    def get_stock_pool(self, lightweight: bool = True) -> pd.DataFrame:
        """获取股票池
        :param lightweight: 是否使用轻量级模式（默认True，避免大量API调用）
        :return: 股票池DataFrame
        """
        mode_key = self._mode_key(lightweight=lightweight)
        pool = self._stock_pool_by_mode.get(mode_key, pd.DataFrame())

        if isinstance(pool, pd.DataFrame) and not pool.empty:
            self.stock_pool = pool  # compat alias
            return self.update_stock_pool(lightweight=lightweight)

        # 尝试从缓存加载（区分 lightweight/full）
        if self.cache:
            try:
                cache_key = "stock_pool_lightweight" if lightweight else "stock_pool_full"
                cached_pool = self.cache.get(cache_key)
                if cached_pool is not None and isinstance(cached_pool, pd.DataFrame) and not cached_pool.empty:
                    pool = cached_pool

                    # Normalize legacy merge suffixes (close_latest_x/close_latest_y).
                    if (not lightweight) and ("close_latest" not in pool.columns):
                        try:
                            if ("close_latest_x" in pool.columns) or ("close_latest_y" in pool.columns):
                                pool = pool.copy()
                                x = pool["close_latest_x"] if "close_latest_x" in pool.columns else None
                                y = pool["close_latest_y"] if "close_latest_y" in pool.columns else None
                                if x is not None and y is not None:
                                    pool["close_latest"] = y.combine_first(x)
                                elif y is not None:
                                    pool["close_latest"] = y
                                elif x is not None:
                                    pool["close_latest"] = x
                                pool = pool.drop(
                                    columns=[c for c in ("close_latest_x", "close_latest_y") if c in pool.columns],
                                )
                        except Exception:
                            pass

                    self._stock_pool_by_mode[mode_key] = pool
                    self.stock_pool = pool  # compat alias
                    mode_desc = "轻量级" if lightweight else "完整"
                    self.logger.info(f"从缓存加载{mode_desc}股票池，包含{len(pool)}只股票")
                    return self.update_stock_pool(lightweight=lightweight)
            except Exception as e:
                self.logger.error(f"从缓存加载股票池失败: {e}")

        # 如果缓存没有或加载失败，则构建
        return self.build_stock_pool(lightweight=lightweight)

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
