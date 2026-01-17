"""数据配置辅助工具

提供统一的数据配置获取和管理功能，
避免在各个模块中硬编码数据设置。
"""

import logging
import os

from config.unified_config_v2 import get_data_source_config
from zinfra.utils.legacy_fallback_evidence import write_legacy_fallback_evidence

logger = logging.getLogger(__name__)

_FALLBACK_COUNTERS: dict[str, int] = {}


def _is_strict_enabled(strict: bool | None) -> bool:
    """是否启用 fail-fast（不改变默认行为；仅当调用方显式打开或通过 env 打开）。"""

    if strict is not None:
        return bool(strict)
    v = str(os.getenv("ZINFRA_STRICT_DATA_SOURCE_CONFIG", "")).strip().lower()
    return v in {"1", "true", "yes", "on"}


def _record_fallback(counter_name: str) -> int:
    """记录一次降级/异常路径使用次数，并 best-effort 落盘证据。"""

    count = _FALLBACK_COUNTERS.get(counter_name, 0) + 1
    _FALLBACK_COUNTERS[counter_name] = count

    # 降低写入频率：仅在 count 为 2 的幂时写入（1/2/4/8/...），避免异常风暴下频繁 I/O。
    if count & (count - 1) == 0:
        write_legacy_fallback_evidence(
            module_key="zinfra.config.data_source_helper",
            counters=_FALLBACK_COUNTERS,
        )

    return count


class DataSourceHelper:
    """数据源配置辅助类"""

    @staticmethod
    def get_preferred_data_source(
        data_type: str = "stock_basic",
        fallback: str = "tushare",
        *,
        strict: bool | None = None,
    ) -> str:
        """获取指定数据类型的首选数据源

        Args:
            data_type: 数据类型，如 'stock_basic', 'daily_price'等
            fallback: 降级数据源，默认为 'tushare'

        Returns:
            首选数据源名称
        """
        try:
            # 从统一配置中获取数据设置
            data_source_config = get_data_source_config()
            source_priority = data_source_config.source_priority

            # 获取指定数据类型的数据优先级
            sources = source_priority.get(data_type, [fallback])

            # 使用优先级最高的数据源
            preferred_source = sources[0] if sources else fallback

            logger.debug(f"数据类型 {data_type} 使用数据源: {preferred_source}, 优先级: {sources}")

            return preferred_source

        except Exception as e:
            count = _record_fallback("get_preferred_data_source_exception")
            if _is_strict_enabled(strict):
                raise
            logger.warning(
                "从配置获取数据源失败，使用降级数据源 %s（count=%d）: %s",
                fallback,
                count,
                e,
            )
            return fallback

    @staticmethod
    def get_data_source_priority(
        data_type: str = "stock_basic",
        *,
        strict: bool | None = None,
    ) -> list[str]:
        """获取指定数据类型的数据源优先级列表

        Args:
            data_type: 数据类型

        Returns:
            数据源优先级列表
        """
        try:
            data_source_config = get_data_source_config()
            default_sources = ["tushare", "akshare", "baostock"]
            return data_source_config.source_priority.get(data_type, default_sources)
        except Exception as e:
            count = _record_fallback("get_data_source_priority_exception")
            if _is_strict_enabled(strict):
                raise
            logger.warning("获取数据源优先级失败（count=%d）: %s", count, e)
            return ["tushare", "akshare", "baostock"]

    @staticmethod
    def validate_data_source_config(*, strict: bool | None = None) -> bool:
        """验证数据配置是否有效

        Returns:
            配置是否有效
        """
        try:
            data_source_config = get_data_source_config()

            # 检查必要的配置项
            if not hasattr(data_source_config, "source_priority"):
                logger.error("数据配置缺少source_priority字段")
                return False

            if not isinstance(data_source_config.source_priority, dict):
                logger.error("source_priority必须是字典类型")
                return False

            # 检查股票基础信息的配置
            stock_basic_sources = data_source_config.source_priority.get("stock_basic", [])
            if not stock_basic_sources:
                logger.warning("未配置stock_basic数据源，将使用默认值")

            logger.info("数据配置验证通过")
            return True

        except Exception as e:
            count = _record_fallback("validate_data_source_config_exception")
            if _is_strict_enabled(strict):
                raise
            logger.error("数据配置验证失败（count=%d）: %s", count, e)
            return False

    @staticmethod
    def get_all_data_types(*, strict: bool | None = None) -> list[str]:
        """获取所有支持的数据类型

        Returns:
            数据类型列表
        """
        try:
            data_source_config = get_data_source_config()
            return list(data_source_config.source_priority.keys())
        except Exception as e:
            count = _record_fallback("get_all_data_types_exception")
            if _is_strict_enabled(strict):
                raise
            logger.warning("获取数据类型列表失败（count=%d）: %s", count, e)
            return ["stock_basic", "daily_price", "index_data", "financial_data"]

    @staticmethod
    def is_data_source_available(
        data_source: str,
        data_type: str,
        *,
        strict: bool | None = None,
    ) -> bool:
        """检查数据源是否可用于指定数据类型

        Args:
            data_source: 数据源名称
            data_type: 数据类型

        Returns:
            是否可用
        """
        try:
            data_source_config = get_data_source_config()
            sources = data_source_config.source_priority.get(data_type, [])
            return data_source in sources
        except Exception as e:
            count = _record_fallback("is_data_source_available_exception")
            if _is_strict_enabled(strict):
                raise
            logger.warning("检查数据源可用性失败（count=%d）: %s", count, e)
            return False

    @staticmethod
    def get_fallback_data_source(
        data_type: str,
        *,
        strict: bool | None = None,
    ) -> str | None:
        """获取指定数据类型的降级数据源

        Args:
            data_type: 数据类型

        Returns:
            降级数据源名称，如果无可用降级则返回None
        """
        try:
            data_source_config = get_data_source_config()
            sources = data_source_config.source_priority.get(data_type, [])

            if len(sources) > 1:
                return sources[1]  # 返回优先级第二的数据源
            elif len(sources) == 1:
                return sources[0]  # 只有唯一数据源时返回它
            else:
                return None
        except Exception as e:
            count = _record_fallback("get_fallback_data_source_exception")
            if _is_strict_enabled(strict):
                raise
            logger.warning("获取降级数据源失败（count=%d）: %s", count, e)
            return None


# 保持向后兼容的函数接口
def get_preferred_data_source(
    data_type: str = "stock_basic",
    fallback: str = "tushare",
    *,
    strict: bool | None = None,
) -> str:
    """获取指定数据类型的首选数据源（向后兼容接口）"""
    return DataSourceHelper.get_preferred_data_source(data_type, fallback, strict=strict)


def get_data_source_priority(data_type: str = "stock_basic", *, strict: bool | None = None) -> list[str]:
    """获取指定数据类型的数据源优先级列表（向后兼容接口）"""
    return DataSourceHelper.get_data_source_priority(data_type, strict=strict)


def validate_data_source_config(*, strict: bool | None = None) -> bool:
    """验证数据配置是否有效（向后兼容接口）"""
    return DataSourceHelper.validate_data_source_config(strict=strict)


def get_all_data_types(*, strict: bool | None = None) -> list[str]:
    """获取所有支持的数据类型（向后兼容接口）"""
    return DataSourceHelper.get_all_data_types(strict=strict)


def is_data_source_available(
    data_source: str,
    data_type: str,
    *,
    strict: bool | None = None,
) -> bool:
    """检查数据源是否可用于指定数据类型（向后兼容接口）"""
    return DataSourceHelper.is_data_source_available(data_source, data_type, strict=strict)


def get_fallback_data_source(data_type: str, *, strict: bool | None = None) -> str | None:
    """获取指定数据类型的降级数据源（向后兼容接口）"""
    return DataSourceHelper.get_fallback_data_source(data_type, strict=strict)
