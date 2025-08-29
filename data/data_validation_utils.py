from logging import Logger
from typing import Dict, Optional

import numpy as np
import pandas as pd


def postprocess_and_validate(df: pd.DataFrame, config, logger: Logger, data_type: str, symbol: str) -> pd.DataFrame:
    """
    对加载的数据进行后处理和校验
    :param df: 待处理的数据
    :param config: 配置对象
    :param logger: 日志记录器
    :param data_type: 数据类型 (e.g., 'stock_daily', 'index_daily')
    :param symbol: 股票或指数代码
    :return: 处理后的数据
    """
    if df.empty:
        logger.warning(f"No data returned for {symbol} ({data_type}), skipping postprocessing.")
        return pd.DataFrame()

    # 实现具体的后处理和校验逻辑
    # ...

    return df


def validate_and_resolve_conflicts(
    data_sources: Dict[str, pd.DataFrame], logger: Logger, source_weights: Optional[Dict[str, float]] = None
) -> pd.DataFrame:
    """
    验证并解决不同数据源之间的数据冲突
    :param data_sources: 数据源数据字典, 格式为 {source_name: data_df}
    :param logger: 日志记录器
    :param source_weights: 数据源权重字典, 格式为 {source_name: weight}
    :return: 经过冲突解决后的一致数据集
    """
    if not data_sources:
        return pd.DataFrame()

    # 默认权重
    if source_weights is None:
        source_weights = dict.fromkeys(data_sources.keys(), 1.0)
        # 归一化权重
        total_weight = sum(source_weights.values())
        source_weights = {source: weight / total_weight for source, weight in source_weights.items()}

    # 获取所有日期的并集
    all_dates = pd.DatetimeIndex([])
    for df in data_sources.values():
        all_dates = all_dates.union(df.index)
    all_dates = all_dates.sort_values()

    # 创建结果DataFrame
    result_df = pd.DataFrame(index=all_dates)

    # 对每个指标进行处理
    for col in ["open", "high", "low", "close", "volume", "amount"]:
        # 检查所有数据源是否都有该列
        has_col = {source: col in df.columns for source, df in data_sources.items()}
        valid_sources = [source for source, has in has_col.items() if has]

        if not valid_sources:
            continue  # 没有数据源包含该列

        # 对每个日期计算加权平均值
        weighted_values = []
        for date in all_dates:
            values = []
            weights = []
            for source in valid_sources:
                if date in data_sources[source].index:
                    values.append(data_sources[source].loc[date, col])
                    weights.append(source_weights[source])

            if values:
                # 计算加权平均
                weighted_avg = np.average(values, weights=weights)
                weighted_values.append(weighted_avg)
            else:
                weighted_values.append(np.nan)

        result_df[col] = weighted_values

    # 填充缺失值（使用前向填充）
    result_df = result_df.ffill()

    # 记录数据冲突信息
    for date in all_dates:
        for col in ["open", "high", "low", "close"]:
            values = []
            for _source, df in data_sources.items():
                if date in df.index and col in df.columns:
                    values.append(df.loc[date, col])

            if len(values) > 1:
                # 计算最大值和最小值的差异百分比
                max_val = max(values)
                min_val = min(values)
                if max_val > 0:
                    diff_percent = (max_val - min_val) / max_val * 100
                    if diff_percent > 1.0:  # 差异超过1%视为冲突
                        logger.warning(
                            f"Data conflict on {date} for {col}: values={values}, sources={[s for s in data_sources if date in data_sources[s].index]}"
                        )

    return result_df
