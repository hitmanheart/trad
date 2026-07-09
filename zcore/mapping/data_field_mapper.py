"""数据字段映射器

统一处理所有数据的字段映射逻辑
替代原有的DataSourceMapper、TushareMapper等重复实现
"""

import contextlib
import logging
from collections.abc import Mapping
from typing import TypedDict

import pandas as pd

from .config_manager import MappingConfigManager
from .exceptions import MappingError, UnsupportedSourceError

logger = logging.getLogger(__name__)


class MappedField(TypedDict):
    source_field: str
    target_field: str


class MappingValidationResult(TypedDict):
    source: str
    total_fields: int
    mapped_count: int
    unmapped_count: int
    mapped_fields: list[MappedField]
    unmapped_fields: list[str]
    mapping_coverage: float


def _string_mapping(value: object, *, config_name: str) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise MappingError(f"字段映射配置 '{config_name}' 必须是字典")
    return {str(key): str(item) for key, item in value.items()}


class DataFieldMapper:
    """数据字段映射器"""

    def __init__(self, config_manager: MappingConfigManager | None = None) -> None:
        """初始化数据字段映射器

        Args:
            config_manager: 配置管理器实例, 如果为None则创建新实例

        """
        self.config_manager = config_manager or MappingConfigManager()
        self._supported_sources = self.config_manager.get_supported_sources()
        logger.info("数据字段映射器初始化完成, 支持数据: %s", ", ".join(self._supported_sources))

    def map_fields(
        self,
        df: pd.DataFrame,
        source: str,
        mapping_type: str = "default",
    ) -> pd.DataFrame:
        """映射DataFrame字段到标准格式

        Args:
            df: 原始DataFrame
            source: 数据名称 (akshare/tushare/baostock)
            mapping_type: 映射类型 (default/minute/financial)

        Returns:
            映射后的DataFrame

        Raises:
            UnsupportedSourceError: 不支持的数据
            MappingError: 映射过程中的错误

        """
        if source not in self._supported_sources:
            raise UnsupportedSourceError(source, self._supported_sources)

        try:
            # 获取映射规则
            mapping_dict = self._get_mapping_dict(source, mapping_type)

            # 执行字段映射
            mapped_df = df.rename(columns=mapping_dict)

            # 后处理: 标准化日期字段
            mapped_df = self._standardize_date_fields(mapped_df, source)

            logger.info(
                "成功映射 %s 字段, 映射类型: %s, 原始列数: %s, 映射后列数: %s",
                source,
                mapping_type,
                len(df.columns),
                len(mapped_df.columns),
            )

            return mapped_df

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("映射 %s 字段失败: %s", source, e)
            raise MappingError(f"映射 {source} 字段失败: {e}", source=source) from e

    def _get_mapping_dict(self, source: str, mapping_type: str) -> dict[str, str]:
        """获取映射字典

        Args:
            source: 数据名称
            mapping_type: 映射类型

        Returns:
            映射字典

        """
        # 获取基础映射
        base_mapping = self.config_manager.get_data_source_mapping(source)

        # 处理特殊映射类型
        if source == "tushare" and mapping_type != "default":
            special_config = self.config_manager.get_config("tushare_special")

            if mapping_type == "minute":
                # 合并基础映射和分钟级映射
                minute_mapping = _string_mapping(
                    special_config["minute_extra"],
                    config_name="tushare_special.minute_extra",
                )
                return {**base_mapping, **minute_mapping}

            if mapping_type == "financial":
                # 使用财务数据映射
                return _string_mapping(
                    special_config["financial"],
                    config_name="tushare_special.financial",
                )

        return base_mapping

    def _standardize_date_fields(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        """标准化日期字段

        Args:
            df: DataFrame
            source: 数据名称

        Returns:
            处理后的DataFrame

        """
        try:
            # 处理日期列
            if "date" in df.columns:
                with contextlib.suppress(AttributeError, TypeError, ValueError):
                    # 尝试转换日期格式
                    if source == "tushare":
                        # Tushare日期格式: YYYYMMDD -> YYYY-MM-DD
                        df["date"] = pd.to_datetime(df["date"], format="%Y%m%d", errors="coerce")
                    elif source == "akshare":
                        # AKShare日期格式多样, 尝试自动解析
                        df["date"] = pd.to_datetime(df["date"], errors="coerce")
                    elif source == "baostock":
                        # BaoStock日期格式: YYYY-MM-DD
                        df["date"] = pd.to_datetime(df["date"], errors="coerce")

            # 处理其他可能的日期字段
            date_columns = [col for col in df.columns if "date" in col.lower()]
            for col in date_columns:
                if col != "date":
                    with contextlib.suppress(AttributeError, TypeError, ValueError):
                        df[col] = pd.to_datetime(df[col], errors="coerce")

            return df

        except (AttributeError, KeyError, TypeError, ValueError) as e:
            logger.warning("标准化日期字段时出现警告: %s", e)
            return df

    def map_akshare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射AKShare字段（向后兼容接口）

        Args:
            df: AKShare返回的DataFrame

        Returns:
            映射后的DataFrame

        """
        return self.map_fields(df, "akshare")

    def map_tushare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare字段（向后兼容接口）

        Args:
            df: Tushare返回的DataFrame

        Returns:
            映射后的DataFrame

        """
        return self.map_fields(df, "tushare")

    def map_baostock_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射BaoStock字段（向后兼容接口）

        Args:
            df: BaoStock返回的DataFrame

        Returns:
            映射后的DataFrame

        """
        return self.map_fields(df, "baostock")

    def map_tushare_minute_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare分钟级数据字段（向后兼容接口）

        Args:
            df: Tushare分钟级数据DataFrame

        Returns:
            映射后的DataFrame

        """
        return self.map_fields(df, "tushare", "minute")

    def map_tushare_financial_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare财务数据字段（向后兼容接口）

        Args:
            df: Tushare财务数据DataFrame

        Returns:
            映射后的DataFrame

        """
        return self.map_fields(df, "tushare", "financial")

    def map_akshare_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射AKShare指数字段（向后兼容接口）

        Args:
            df: AKShare指数数据DataFrame

        Returns:
            映射后的DataFrame

        """
        return self.map_fields(df, "akshare")

    def map_tushare_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare指数字段（向后兼容接口）

        Args:
            df: Tushare指数数据DataFrame

        Returns:
            映射后的DataFrame

        """
        return self.map_fields(df, "tushare")

    def map_baostock_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射BaoStock指数字段（向后兼容接口）

        Args:
            df: BaoStock指数数据DataFrame

        Returns:
            映射后的DataFrame

        """
        return self.map_fields(df, "baostock")

    def map_general_fields(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        """通用字段映射（向后兼容接口）

        Args:
            df: 原始DataFrame
            source: 数据名称

        Returns:
            映射后的DataFrame

        """
        return self.map_fields(df, source)

    def get_supported_sources(self) -> list[str]:
        """获取支持的数据列表

        Returns:
            支持的数据列表

        """
        return self._supported_sources.copy()

    def validate_mapping(self, source: str, fields: list[str]) -> MappingValidationResult:
        """验证字段映射

        Args:
            source: 数据名称
            fields: 待验证的字段列表

        Returns:
            验证结果字典

        """
        if source not in self._supported_sources:
            raise UnsupportedSourceError(source, self._supported_sources)

        mapping_dict = self.config_manager.get_data_source_mapping(source)

        mapped_fields: list[MappedField] = []
        unmapped_fields: list[str] = []

        for field in fields:
            if field in mapping_dict:
                mapped_fields.append({"source_field": field, "target_field": mapping_dict[field]})
            else:
                unmapped_fields.append(field)

        return {
            "source": source,
            "total_fields": len(fields),
            "mapped_count": len(mapped_fields),
            "unmapped_count": len(unmapped_fields),
            "mapped_fields": mapped_fields,
            "unmapped_fields": unmapped_fields,
            "mapping_coverage": len(mapped_fields) / len(fields) if fields else 0,
        }
