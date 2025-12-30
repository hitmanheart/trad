"""数据字段映射器模块：提供不同数据源的字段映射功能，将各数据源的字段名称统一为标准格式。支持AKShare、Tushare、BaoStock等主要数据源的字段映射。
核心组件：
- DataFieldMapper: 数据字段映射器
- 支持批量映射和单个映射
- 提供向后兼容的接口
"""

import logging
from typing import Any

import pandas as pd

from .mapping_config_manager import MappingConfigManager

logger = logging.getLogger(__name__)


# 类型转换规则 - 统一定义标准字段的数据类型
TYPE_CONVERSION_RULES = {
    "date": "datetime64",  # 交易日期转datetime64
    "report_date": "datetime64",  # 报告日期转datetime64
    "list_date": "datetime64",  # 上市日期转datetime64
    "volume": "float64",  # 成交量转float64
    "amount": "float64",  # 成交额转float64
    "open": "float64",  # 开盘价转float64
    "high": "float64",  # 最高价转float64
    "low": "float64",  # 最低价转float64
    "close": "float64",  # 收盘价转float64
    "pre_close": "float64",  # 昨收价转float64
}


class DataFieldMapper:
    """数据字段映射器

    负责：
    1. 字段名称映射（如trade_date → date）
    2. 数据类型转换（如字符串日期 → datetime64）
    """

    def __init__(self, config_manager: MappingConfigManager | None = None):
        """初始化数据字段映射器

        创建数据字段映射器实例，用于将不同数据源的字段名称统一为标准格式。

        Args:
            config_manager: 配置管理器实例，如果为None则创建新实例

        """
        self.config_manager = config_manager or MappingConfigManager()
        logger.info("数据字段映射器初始化完成")

    def map_fields(
        self,
        df: pd.DataFrame,
        source: str,
        mapping_type: str = "default",
    ) -> pd.DataFrame:
        """映射数据字段
        Args:
            df: 原始数据DataFrame
            source: 数据源名称
              mapping_type: 映射类型
        Returns:
            映射后的DataFrame
        """
        if df.empty:
            logger.warning(f"接收到空DataFrame，数据源: {source}")
            return df.copy()

        try:
            # 获取映射配置
            mapping_config = self.config_manager.get_data_source_mapping(source)
            if not mapping_config:
                logger.warning(f"未找到数据源'{source}'的映射配置，返回原始数据")
                return df.copy()

            # 执行字段映射
            mapped_df = df.copy()

            # 根据映射类型选择不同的映射策略
            if mapping_type == "strict":
                # 严格模式：只映射配置中存在的字段
                mapped_df = self._strict_mapping(mapped_df, mapping_config)
            else:
                # 默认模式：映射配置中的字段，保留其他字段
                mapped_df = self._default_mapping(mapped_df, mapping_config)

            # 应用类型转换
            mapped_df = self._apply_type_conversions(mapped_df)

            logger.debug(f"字段映射完成，数据源: {source}，映射类型: {mapping_type}")
            return mapped_df
        except Exception as e:
            logger.error(f"字段映射失败，数据源: {source}，错误: {e!s}")
            return df.copy()

    def _default_mapping(self, df: pd.DataFrame, mapping_config: dict[str, str]) -> pd.DataFrame:
        """默认映射模式：映射已知字段，保留未知字段"""
        result_df = df.copy()

        # 执行字段重命名
        columns_to_rename = {}
        for original_col, standard_col in mapping_config.items():
            if original_col in result_df.columns:
                columns_to_rename[original_col] = standard_col

        if columns_to_rename:
            result_df = result_df.rename(columns=columns_to_rename)
            logger.debug(f"映射字段: {columns_to_rename}")

        return result_df

    def _strict_mapping(self, df: pd.DataFrame, mapping_config: dict[str, str]) -> pd.DataFrame:
        """严格映射模式：只保留映射配置中的字段"""
        result_columns = []
        result_data = {}

        for original_col, standard_col in mapping_config.items():
            if original_col in df.columns:
                result_data[standard_col] = df[original_col]
                result_columns.append(standard_col)

        if result_data:
            result_df = pd.DataFrame(result_data)
            logger.debug(f"严格映射完成，保留字段: {result_columns}")
            return result_df
        logger.warning("严格映射模式下没有找到匹配的字段")
        return pd.DataFrame()

    def _apply_type_conversions(self, df: pd.DataFrame) -> pd.DataFrame:
        """应用类型转换规则

        根据TYPE_CONVERSION_RULES将字段转换为标准类型

        Args:
            df: 已完成字段名映射的DataFrame

        Returns:
            类型转换后的DataFrame
        """
        if df.empty:
            return df

        result_df = df.copy()
        converted_fields = []

        for col, target_type in TYPE_CONVERSION_RULES.items():
            if col not in result_df.columns:
                continue

            try:
                if target_type == "datetime64":
                    # 转换日期类型
                    result_df[col] = pd.to_datetime(result_df[col], errors="coerce")
                    converted_fields.append(f"{col}→datetime64")
                elif target_type.startswith("float"):
                    # 转换数值类型
                    result_df[col] = pd.to_numeric(result_df[col], errors="coerce")
                    converted_fields.append(f"{col}→{target_type}")
                elif target_type.startswith("int"):
                    # 转换整数类型
                    result_df[col] = pd.to_numeric(result_df[col], errors="coerce").astype("Int64")
                    converted_fields.append(f"{col}→{target_type}")
            except Exception as e:
                logger.warning(f"字段'{col}'类型转换失败: {e}")
                continue

        if converted_fields:
            logger.debug(f"类型转换完成: {', '.join(converted_fields)}")

        return result_df

    # ==================== 数据源特定映射方法 ====================
    def map_akshare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射AKShare字段
        Args:
            df: AKShare数据DataFrame
        Returns:
            映射后的DataFrame
        """
        return self.map_fields(df, "akshare")

    def map_tushare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare字段
        Args:
            df: Tushare数据DataFrame
        Returns:
            映射后的DataFrame
        """
        return self.map_fields(df, "tushare")

    def map_baostock_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射BaoStock字段
        Args:
            df: BaoStock数据DataFrame
        Returns:
            映射后的DataFrame
        """
        return self.map_fields(df, "baostock")

    def map_tushare_minute_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare分钟级数据字段
        Args:
            df: Tushare分钟级数据DataFrame
        Returns:
            映射后的DataFrame
        """
        return self.map_fields(df, "tushare_minute")

    def map_tushare_financial_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare财务数据字段
        Args:
            df: Tushare财务数据DataFrame
        Returns:
            映射后的DataFrame
        """
        return self.map_fields(df, "tushare_financial")

    # ==================== 批量映射方法 ====================
    def batch_map_fields(
        self,
        data_list: list[tuple[pd.DataFrame, str]],
        mapping_type: str = "default",
    ) -> list[pd.DataFrame]:
        """批量映射字段
        Args:
            data_list: 数据列表，每个元素为(DataFrame，数据源名称)的元组
            mapping_type: 映射类型
        Returns:
            映射后的DataFrame列表
        """
        results = []
        for df, source in data_list:
            mapped_df = self.map_fields(df, source, mapping_type)
            results.append(mapped_df)

        logger.info(f"批量映射完成，处理了{len(data_list)}个数据项")
        return results

    def batch_map_dict(
        self,
        data_dict: dict[str, pd.DataFrame],
        source: str,
        mapping_type: str = "default",
    ) -> dict[str, pd.DataFrame]:
        """批量映射字典格式的数据
        Args:
            data_dict: 数据字典，键为标识符，值为DataFrame
            source: 数据源名称            mapping_type: 映射类型
        Returns:
            映射后的数据字典
        """
        results = {}
        for key, df in data_dict.items():
            mapped_df = self.map_fields(df, source, mapping_type)
            results[key] = mapped_df

        logger.info(f"批量字典映射完成，处理了{len(data_dict)}个数据项")
        return results

    # ==================== 配置管理方法 ====================
    def get_data_source_mapping(self, source: str) -> dict[str, str]:
        """获取数据源映射配置
        Args:
            source: 数据源名称
        Returns:
            映射配置字典
        """
        return self.config_manager.get_data_source_mapping(source)

    def update_data_source_mapping(self, source: str, mapping: dict[str, str]) -> None:
        """更新数据源映射配置
        Args:
            source: 数据源名称
            mapping: 新的映射配置
        """
        logger.info(f"尝试更新数据源'{source}'的映射配置，但当前配置管理器不支持动态更新")
        logger.info(f"建议的映射配置: {mapping}")

    def get_supported_sources(self) -> list[str]:
        """获取支持的数据源列表
        Returns:
            支持的数据源名称列表
        """
        return self.config_manager.get_supported_sources()

    # ==================== 验证方法 ====================
    def validate_mapping(self, df: pd.DataFrame, source: str) -> dict[str, Any]:
        """验证数据映射结果
        Args:
            df: 原始DataFrame
            source: 数据源名称
        Returns:
            验证结果字典
        """
        mapping_config = self.get_data_source_mapping(source)
        if not mapping_config:
            return {"valid": False, "error": f"未找到数据源'{source}'的映射配置"}

        # 检查原始数据中的字段
        available_fields = set(df.columns)
        expected_fields = set(mapping_config.keys())

        # 计算匹配情况
        matched_fields = available_fields.intersection(expected_fields)
        missing_fields = expected_fields - available_fields
        extra_fields = available_fields - expected_fields

        return {
            "valid": len(matched_fields) > 0,
            "source": source,
            "total_fields": len(available_fields),
            "expected_fields": len(expected_fields),
            "matched_fields": len(matched_fields),
            "missing_fields": list(missing_fields),
            "extra_fields": list(extra_fields),
            "match_rate": len(matched_fields) / len(expected_fields) if expected_fields else 0,
        }

    def get_mapping_stats(self) -> dict[str, Any]:
        """获取映射统计信息
        Returns:
            映射统计信息字典
        """
        supported_sources = self.get_supported_sources()
        mappings: dict[str, dict[str, int]] = {}
        stats: dict[str, Any] = {
            "supported_sources": len(supported_sources),
            "sources": supported_sources,
            "mappings": mappings,
        }

        for source in supported_sources:
            mapping = self.get_data_source_mapping(source)
            mappings[source] = {"field_count": len(mapping)}

        return stats


# 导出接口
__all__ = ["DataFieldMapper"]
