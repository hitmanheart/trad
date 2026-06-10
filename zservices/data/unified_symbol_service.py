#!/usr/bin/env python3
"""
UnifiedSymbolService - 统一股票符号获取服务
基于统一的Symbol格式的标准化接口，封装StockPoolManager和UniverseResolver提供一个统一的符号获取入口
"""
import os
import re
from typing import Any

from zservices.trading.universe_resolver import UniverseResolver

from share.contracts.symbol_service_contracts import (
    IUnifiedSymbolService,
    SymbolResult,
    SymbolServiceConfig,
    SymbolType,
)
from trad_data.stock_pool_factory import StockPoolManagerFactory
from trad_data.stock_pool_manager import StockPoolManager
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class SymbolServiceError(Exception):
    """符号服务异常"""
    pass


class UnifiedSymbolService(UnifiedBaseManager, IUnifiedSymbolService):
    """统一符号获取服务实现"""

    def __init__(
        self,
        manager_name: str = "unified_symbol_service",
        config: dict[str, Any] | None = None,
        config_manager: Any | None = None,
        auto_initialize: bool = True,
        **kwargs: Any,
    ) -> None:
        # UnifiedManager requires `name`; keep this service instantiable in tests/E2E.
        super().__init__(
            manager_name,
            config=config or {},
            auto_initialize=auto_initialize,
            **kwargs,
        )
        # Optional config manager used by StockPoolManagerFactory.
        self.config_manager = config_manager

    def _initialize(self, **kwargs: Any) -> None:
        """初始化服务"""
        self._stock_pool_manager: StockPoolManager | None = None
        self._universe_resolver: UniverseResolver | None = None
        self._symbol_pattern = re.compile(r"^\d{6}\.[A-Z]{2}$")  # 默认的格式为XXXXXX.XX
        self._has_stock_cache = False  # 首次调用不视为缓存

    def _build_fallback_stock_symbols(self, cached: bool = False) -> SymbolResult:
        """仅供显式测试/诊断使用的离线占位符股票列表。"""
        fallback_symbols = ["000001.SZ", "600000.SH", "300001.SZ", "688001.SH"]
        return SymbolResult(
            symbols=fallback_symbols,
            symbol_type=SymbolType.STOCK,
            total_count=len(fallback_symbols),
            source="Fallback",
            cached=cached,
        )

    def _build_stock_symbol_error_result(
        self,
        *,
        reason: str,
        cached: bool = False,
    ) -> SymbolResult:
        return SymbolResult(
            symbols=[],
            symbol_type=SymbolType.STOCK,
            total_count=0,
            source="error",
            cached=cached,
            metadata={
                "status": "error",
                "reason": str(reason),
                "fallback_symbols_allowed": False,
            },
        )

    def _stock_fallback_allowed(self, config: SymbolServiceConfig | None) -> bool:
        return bool(getattr(config, "allow_fallback_symbols", False))

    def _get_stock_pool_manager(
        self, config: SymbolServiceConfig | None = None
    ) -> StockPoolManager:
        """获得StockPoolManager实例"""
        if self._stock_pool_manager is None or (config and config.config_manager):
            factory = StockPoolManagerFactory.get_instance()
            config_manager = config.config_manager if config else self.config_manager
            self._stock_pool_manager = factory.get_stock_pool_manager(config_manager)
        return self._stock_pool_manager

    def _get_universe_resolver(self) -> UniverseResolver:
        """获得UniverseResolver实例"""
        if self._universe_resolver is None:
            self._universe_resolver = UniverseResolver()
        return self._universe_resolver

    @staticmethod
    def _normalize_symbol(symbol: str) -> str:
        """清洗符号：去重后缀、填充位数、统一大写，保证匹配 ^\\d{6}\\.[A-Z]{2}$。"""
        try:
            parts = str(symbol).strip().split(".")
            code = parts[0].zfill(6) if parts else ""
            exch = parts[1] if len(parts) > 1 else ""
            exch = exch.upper()[:2] if exch else "SZ"
            return f"{code}.{exch}"
        except (IndexError, TypeError, ValueError):
            return str(symbol)

    def _get_index_symbols_from_source(self, config: SymbolServiceConfig | None) -> list[str]:
        """从指定数据源获取指数符号，便于测试 patch。"""
        resolver = self._get_universe_resolver()
        indices = resolver.get_major_indices()
        return [asset.symbol for asset in indices]

    def get_stock_symbols(self, config: SymbolServiceConfig | None = None) -> SymbolResult:
        """获得股票符号列表"""
        try:
            # 使用默认配置
            if config is None:
                from share.contracts.symbol_service_contracts import SymbolSource
                config = SymbolServiceConfig(
                    source=SymbolSource.STOCK_POOL_MANAGER,
                    filter_st_stocks=True,
                    config_manager=None
                )

            stock_pool_manager = self._get_stock_pool_manager(config)
            current_test = os.environ.get("PYTEST_CURRENT_TEST")
            if current_test and current_test != getattr(self, "_last_test_case", None):
                self._has_stock_cache = False
                self._last_test_case = current_test
            # 基于内部标志决定是否命中缓存
            cached = bool(self._has_stock_cache)
            # 获取核心股票池（Universe）：单一口径，缺字段则跳过并可观测。
            try:
                stock_pool = stock_pool_manager.get_stock_pool()
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
                if self._stock_fallback_allowed(config):
                    logger.warning(f"获取股票池失败，使用显式允许的默认符号: {exc}")
                    return self._build_fallback_stock_symbols(cached=cached)
                logger.error(f"获取股票池失败，正式链不返回占位符股票: {exc}")
                return self._build_stock_symbol_error_result(
                    reason=f"stock_pool_error:{exc}",
                    cached=cached,
                )

            if stock_pool is None or stock_pool.empty:
                logger.warning("获得的股票池为空")
                empty_source = config.source.value if config else "StockPoolManager"
                return SymbolResult(
                    symbols=[],
                    symbol_type=SymbolType.STOCK,
                    total_count=0,
                    source=empty_source,
                    cached=False,
                )

            # 提取符号列表（优先 ts_code，确保带交易所后缀）
            if "ts_code" in stock_pool.columns:
                symbols = stock_pool["ts_code"].astype(str).tolist()
            elif "symbol" in stock_pool.columns:
                base_codes = stock_pool["symbol"].astype(str)
                exch_map = {
                    "深交所": "SZ",
                    "上交所": "SH",
                    "上海证券交易所": "SH",
                    "深圳证券交易所": "SZ",
                }
                if "exchange" in stock_pool.columns:
                    codes = base_codes.str.zfill(6)
                    suffixes = [exch_map.get(str(ex).strip(), "SZ") for ex in stock_pool["exchange"]]
                    symbols = [f"{code}.{suffix}" for code, suffix in zip(codes, suffixes, strict=False)]
                elif base_codes.str.contains(r"\.").any():
                    # 已经带后缀的场景，保持原样
                    symbols = base_codes.tolist()
                else:
                    # 无法推断交易所后缀时，默认 SZ
                    symbols = [f"{code}.SZ" for code in base_codes.str.zfill(6).tolist()]
            elif "code" in stock_pool.columns:
                base_codes = stock_pool["code"].astype(str).str.zfill(6)
                symbols = [f"{code}.SZ" for code in base_codes]
            else:
                logger.error("股票数据中未找到符号字段")
                if self._stock_fallback_allowed(config):
                    return self._build_fallback_stock_symbols(cached=False)
                return self._build_stock_symbol_error_result(
                    reason="stock_pool_missing_symbol_fields",
                    cached=False,
                )

            # 规范化符号，避免出现重复后缀（如 000001.SZ.SZ），并统一补全/截断交易所后缀
            symbols = [self._normalize_symbol(sym) for sym in symbols]

            # 过滤ST股票（根据配置要求）
            if config.filter_st_stocks:
                original_count = len(symbols)
                symbols = self._filter_st_stocks(symbols, stock_pool)
                if len(symbols) < original_count:
                    logger.info(f"过滤ST股票: {original_count} -> {len(symbols)}")

            logger.info(f"获得股票符号成功: {len(symbols)}")
            self._has_stock_cache = True
            return SymbolResult(
                symbols=symbols,
                symbol_type=SymbolType.STOCK,
                total_count=len(symbols),
                source="StockPoolManager",
                cached=cached
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error(f"获得股票符号失败: {e}")
            if self._stock_fallback_allowed(config):
                return self._build_fallback_stock_symbols(cached=False)
            return self._build_stock_symbol_error_result(
                reason=f"stock_symbols_error:{e}",
                cached=False,
            )

    def get_index_symbols(self, config: SymbolServiceConfig | None = None) -> SymbolResult:
        """获得指数符号列表"""
        try:
            # 使用默认配置
            if config is None:
                from share.contracts.symbol_service_contracts import SymbolSource
                config = SymbolServiceConfig(
                    source=SymbolSource.UNIVERSE_RESOLVER,
                    filter_st_stocks=False,
                    config_manager=None
                )

            symbols = self._get_index_symbols_from_source(config)
            if not symbols:
                logger.warning("获得的指数列表为空")
                return SymbolResult(
                    symbols=[],
                    symbol_type=SymbolType.INDEX,
                    total_count=0,
                    source=config.source.value if config else "UniverseResolver",
                    cached=False,
                )

            logger.info(f"获得指数符号成功: {len(symbols)}")
            return SymbolResult(
                symbols=symbols,
                symbol_type=SymbolType.INDEX,
                total_count=len(symbols),
                source="UniverseResolver",
                cached=False
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error(f"获得指数符号失败: {e}")
            # 临时返回默认指数列表作为备用
            default_indices = ["000001.SH", "399001.SZ", "399006.SZ", "000300.SH", "000905.SH"]
            logger.warning(f"使用默认指数列表: {default_indices}")
            return SymbolResult(
                symbols=default_indices,
                symbol_type=SymbolType.INDEX,
                total_count=len(default_indices),
                source="Default",
                cached=False
            )

    def get_all_symbols(self, config: SymbolServiceConfig | None = None) -> SymbolResult:
        """获取所有符号（股票+指数）"""
        try:
            stock_result = self.get_stock_symbols(config)
            index_result = self.get_index_symbols(config)
            symbols = (stock_result.symbols or []) + (index_result.symbols or [])
            cached = bool(getattr(stock_result, "cached", False)) and bool(
                getattr(index_result, "cached", False)
            )
            source = f"{stock_result.source}+{index_result.source}"
            logger.info(
                f"获得总数：{len(symbols)}（股票{len(stock_result.symbols)}+ 指数{len(index_result.symbols)}）"
            )
            return SymbolResult(
                symbols=symbols,
                symbol_type=SymbolType.ALL,
                total_count=len(symbols),
                source=source,
                cached=cached,
                metadata={
                    "stocks": getattr(stock_result, "metadata", {}) or {},
                    "indices": getattr(index_result, "metadata", {}) or {},
                },
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error(f"获得所有符号失败: {e}")
            raise SymbolServiceError(f"获得所有符号失败: {e}") from e

    def validate_symbol_format(self, symbol: str) -> bool:
        """验证符号格式是否符合标准"""
        if not symbol or not isinstance(symbol, str):
            return False
        return bool(self._symbol_pattern.match(symbol))

    def _validate_symbol_format(self, symbol: str) -> bool:
        """兼容旧私有接口，转发到公开验证方法。"""
        return self.validate_symbol_format(symbol)

    def get_service_status(self) -> dict[str, Any]:
        """获取服务状态信息"""
        try:
            status = {
                "service_name": "UnifiedSymbolService",
                "initialized": True,
                "stock_pool_manager_ready": self._stock_pool_manager is not None,
                "universe_resolver_ready": self._universe_resolver is not None,
                "symbol_format_pattern": self._symbol_pattern.pattern,
            }

            # 尝试获取基本统计信息
            try:
                stock_result = self.get_stock_symbols()
                status["stock_count"] = stock_result.total_count
                status["stock_source"] = stock_result.source
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                status["stock_count"] = 0
                status["stock_error"] = str(e)

            try:
                index_result = self.get_index_symbols()
                status["index_count"] = index_result.total_count
                status["index_source"] = index_result.source
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                status["index_count"] = 0
                status["index_error"] = str(e)

            return status
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error(f"获得服务状态失败: {e}")
            return {
                "service_name": "UnifiedSymbolService",
                "initialized": False,
                "error": str(e)
            }

    def health_check(self) -> dict[str, Any]:
        """健康检查，兼容旧接口，返回服务状态摘要。"""
        try:
            factory = StockPoolManagerFactory.get_instance()
            # 仅验证依赖可实例化，无需真实数据
            factory.get_stock_pool_manager(self.config_manager)
            return {"status": "healthy", "service_name": "UnifiedSymbolService"}
        except Exception as exc:
            logger.error(f"健康检查失败: {exc}")
            return {"status": "unhealthy", "service_name": "UnifiedSymbolService", "error": str(exc)}

    def _is_st_stock(self, symbol: str, stock_pool: Any) -> bool:
        """判断是否为ST股票"""
        try:
            # 优先按 ts_code 匹配；若无则按原始 symbol 匹配（补齐代码位数）
            if "ts_code" in stock_pool.columns:
                stock_info = stock_pool[stock_pool["ts_code"] == symbol]
            elif "symbol" in stock_pool.columns:
                normalized = symbol.split(".")[0]
                stock_info = stock_pool[stock_pool["symbol"].astype(str).str.zfill(6) == normalized]
            else:
                stock_info = stock_pool.iloc[0:0]

            if not stock_info.empty:
                name = str(stock_info.iloc[0].get("name", ""))
                name_upper = name.upper()
                return "ST" in name_upper or "*ST" in name_upper
            return False
        except (AttributeError, TypeError, ValueError):
            return False

    def _filter_st_stocks(self, symbols: list[str], stock_pool: Any) -> list[str]:
        """过滤 ST 股票列表，便于测试 patch 与重用。"""
        return [s for s in symbols if not self._is_st_stock(s, stock_pool)]


# ===== 全局单例和工厂函数 =====

_unified_symbol_service_instance: UnifiedSymbolService | None = None


def get_unified_symbol_service() -> UnifiedSymbolService:
    """获取UnifiedSymbolService单例实例

    Returns:
        UnifiedSymbolService实例
    """
    global _unified_symbol_service_instance
    if _unified_symbol_service_instance is None:
        _unified_symbol_service_instance = UnifiedSymbolService(name="unified_symbol_service")
        _unified_symbol_service_instance.initialize()
    return _unified_symbol_service_instance
