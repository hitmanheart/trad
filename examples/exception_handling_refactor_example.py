#!/usr/bin/env python3
"""异常处理重构示例
展示如何使用异常处理装饰器重构原有的try-except模式
"""

from typing import Any

import pandas as pd

from zinfra.exception_handlers import (
    ExceptionHandlingStrategy,
    data_exception_handler,
    exception_context,
    strategy_exception_handler,
)
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class DataMapperRefactorExample:
    """数据映射器重构示例"""

    def __init__(self):
        self.akshare_mapping = {
            "日期": "date",
            "开盘价": "open",
            "收盘价": "close",
            "最高价": "high",
            "最低价": "low",
            "成交量": "volume",
        }

    # 原始重复异常处理推断
    def map_akshare_fields_old(self, df: pd.DataFrame) -> pd.DataFrame:
        """原始的异常处理方式 - 存在重复推断"""
        try:
            df = df.rename(columns=self.akshare_mapping)
            logger.info(f"Mapped akshare fields. Columns after mapping: {list(df.columns)}")

            if "date" not in df.columns:
                logger.error("'date' column not found after initial mapping")
                date_columns = [
                    col
                    for col in df.columns
                    if any(
                        keyword in col.lower() for keyword in ["date", "日期", "time", "datetime"]
                    )
                ]
                for col in date_columns:
                    logger.info(f"Found potential date column: {col}")
                    try:
                        pd.to_datetime(df[col])
                        df = df.rename(columns={col: "date"})
                        logger.info(f"Successfully renamed '{col}' to 'date'")
                        break
                    except Exception as e:
                        logger.warning(
                            f"Column {col} cannot be converted to datetime, skipping: {e}",
                        )
                else:
                    logger.error("No potential date column found in akshare data")
                    if not df.empty:
                        logger.warning("Creating date column from index")
                        df["date"] = df.index
                        try:
                            df["date"] = pd.to_datetime(df["date"])
                            logger.info("Successfully converted index to 'date' column")
                        except Exception as e:
                            logger.error(f"Failed to convert index to 'date' column: {e}")

            if "date" in df.columns:
                try:
                    df["date"] = pd.to_datetime(df["date"])
                except Exception:
                    pass  # éé»å½ç¥è½¬æ¢å¤±è´¥
            return df
        except Exception as e:
            logger.error(f"Error mapping akshare fields: {e}")
            return df

    # 使用新异常处理机制重构后的版本
    @data_exception_handler(
        "map_akshare_fields",
        strategy=ExceptionHandlingStrategy.FALLBACK,
        fallback_value=None,
    )
    def map_akshare_fields_new(self, df: pd.DataFrame) -> pd.DataFrame:
        """使用新异常处理机制的版本 - 消除重复推断"""
        # 主要映射逻辑
        df = df.rename(columns=self.akshare_mapping)
        logger.info(f"Mapped akshare fields. Columns after mapping: {list(df.columns)}")

        # 处理日期列
        if "date" not in df.columns:
            df = self._handle_missing_date_column(df)

        # è½¬æ¢æ¥ææ ¼å¼
        if "date" in df.columns:
            df = self._convert_date_column(df)

        return df

    @data_exception_handler(
        "handle_missing_date_column",
        strategy=ExceptionHandlingStrategy.FALLBACK,
        fallback_value=None,
    )
    def _handle_missing_date_column(self, df: pd.DataFrame) -> pd.DataFrame:
        """处理缺失的日期列"""
        logger.error("'date' column not found after initial mapping")

        # 查找潜在的日期列
        date_columns = [
            col
            for col in df.columns
            if any(keyword in col.lower() for keyword in ["date", "日期", "time", "datetime"])
        ]

        for col in date_columns:
            logger.info(f"Found potential date column: {col}")
            if self._try_convert_to_date(df, col):
                df = df.rename(columns={col: "date"})
                logger.info(f"Successfully renamed '{col}' to 'date'")
                return df

        # 如果没找到合适的日期列，尝试使用索引
        logger.error("No potential date column found in akshare data")
        if not df.empty:
            logger.warning("Creating date column from index")
            df["date"] = df.index
            self._convert_date_column(df)

        return df

    def _try_convert_to_date(self, df: pd.DataFrame, col: str) -> bool:
        """尝试将列转换为日期格式"""
        with exception_context("convert_date_column", "data_mapper", "data") as ctx:
            ctx.add_context("column", col)
            ctx.add_context("sample_value", str(df[col].iloc[0]) if not df.empty else "N/A")

            pd.to_datetime(df[col])  # 如果转换失败会抛出异常
            return True
        # exception_context会自动处理异常并记录日志
        return False

    @data_exception_handler(
        "convert_date_column",
        strategy=ExceptionHandlingStrategy.SILENT,
        fallback_value=None,
    )
    def _convert_date_column(self, df: pd.DataFrame) -> pd.DataFrame:
        """转换日期列格式"""
        df["date"] = pd.to_datetime(df["date"])
        return df


class StrategyManagerRefactorExample:
    """策略管理器重构示例"""

    # 原始重复异常处理推断
    def initialize_strategy_old(self, adapter: Any, strategy_name: str) -> Any:
        """原始的异常处理方式 - 存在重复推断"""
        try:
            adapter.initialize()
            logger.info(f"RL策略 {strategy_name} 加载并实例化成功。")
            return adapter
        except Exception as e:
            logger.warning(f"RL策略 {strategy_name} 初始化失败: {e}")
            return adapter

    # 使用新异常处理机制重构后的版本
    @strategy_exception_handler("initialize_strategy", strategy=ExceptionHandlingStrategy.FALLBACK)
    def initialize_strategy_new(self, adapter: Any, strategy_name: str) -> Any:
        """使用新异常处理机制的版本 - 消除重复推理"""
        adapter.initialize()
        logger.info(f"RL策略 {strategy_name} 加载并实例化成功。")
        return adapter


# ä½ç¨ç¤ºä¾
if __name__ == "__main__":
    # åå»º测试æ°æ®
    test_df = pd.DataFrame(
        {
            "日期": ["2023-01-01", "2023-01-02", "2023-01-03"],
            "开盘价": [100.0, 101.0, 102.0],
            "收盘价": [101.0, 102.0, 103.0],
        },
    )

    # 测试数据映射器
    mapper = DataMapperRefactorExample()

    print("=== 原始异常处理方式 ===")
    result_old = mapper.map_akshare_fields_old(test_df.copy())
    print(f"结果列: {list(result_old.columns)}")

    print("\n=== 新异常处理机制 ===")
    result_new = mapper.map_akshare_fields_new(test_df.copy())
    print(f"结果列: {list(result_new.columns)}")

    # 测试策略管理器
    class MockAdapter:
        def initialize(self):
            pass

    strategy_manager = StrategyManagerRefactorExample()
    adapter = MockAdapter()

    print("\n=== 策略初始化测试 ===")
    result = strategy_manager.initialize_strategy_new(adapter, "test_strategy")
    print(f"策略初始化结果: {result is not None}")
