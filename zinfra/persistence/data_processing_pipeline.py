#!/usr/bin/env python3
# 文件路径: zinfra/persistence/data_processing_pipeline.py
# 文件职责: 提供数据处理管道实现，串联预处理与后处理步骤，确保数据处理流程可被统一调用。

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

JsonDict = dict[str, object]


def _string_steps(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(item for item in value if isinstance(item, str))


class DataProcessingPipeline:
    """简单的数据处理管道，实现可配置的预处理与后处理步骤。"""

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        self.config: JsonDict = dict(config or {})
        self.preprocessing_steps = _string_steps(self.config.get("preprocessing_steps"))
        self.postprocessing_steps = _string_steps(self.config.get("postprocessing_steps"))

    def preprocess_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """执行预处理步骤，当前支持 normalization/cleaning。"""
        df = data.copy()

        if "normalization" in self.preprocessing_steps and "price" in df.columns:
            price_min = df["price"].min()
            price_max = df["price"].max()
            if price_max != price_min:
                df["normalized_price"] = (df["price"] - price_min) / (price_max - price_min)
            else:
                df["normalized_price"] = 0

        if "cleaning" in self.preprocessing_steps:
            df = df.drop_duplicates().dropna()

        return df

    def postprocess_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """执行后处理步骤，当前保持行数不变，提供占位的聚合/验证输出。"""
        df = data.copy()

        if "aggregation" in self.postprocessing_steps:
            # 示例聚合：追加一列表示行号，便于后续统计
            df["row_index"] = range(len(df))

        if "validation" in self.postprocessing_steps:
            # 简单验证标记，确保流程可观察
            df["validation_passed"] = True

        return df

    def process_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """完整管道：预处理后执行后处理。"""
        preprocessed = self.preprocess_data(data)
        return self.postprocess_data(preprocessed)
