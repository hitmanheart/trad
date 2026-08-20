from logging import Logger

import numpy as np
import pandas as pd

_INDEX_DAILY_OHLC_COLUMNS = ("open", "high", "low", "close")


def filter_valid_index_daily_ohlcv_rows(frame: pd.DataFrame) -> pd.DataFrame:
    """Drop unusable index OHLCV rows before callers deduplicate by date."""
    if frame.empty:
        return frame
    if not all(col in frame.columns for col in _INDEX_DAILY_OHLC_COLUMNS):
        return frame.iloc[0:0].copy()

    numeric = frame[list(_INDEX_DAILY_OHLC_COLUMNS)].apply(pd.to_numeric, errors="coerce")
    valid = numeric.notna().all(axis=1) & np.isfinite(numeric.to_numpy()).all(axis=1)
    valid &= (numeric > 0.0).all(axis=1)
    valid &= numeric["high"] >= numeric["low"]
    if "volume" in frame.columns:
        volume = pd.to_numeric(frame["volume"], errors="coerce")
        valid &= volume.notna() & np.isfinite(volume.to_numpy()) & (volume >= 0.0)
    return frame.loc[valid].copy()


def sanitize_index_daily_ohlcv_frame(
    frame: pd.DataFrame,
    *,
    date_column: str = "date",
) -> pd.DataFrame:
    """Normalize a local index frame with bad-row filtering before date deduplication."""
    work = frame.copy()
    if date_column not in work.columns:
        raise ValueError(f"index daily csv missing {date_column} column")
    raw_dates = work[date_column].astype(str).str.strip()
    parsed_dates = pd.to_datetime(raw_dates, errors="coerce")
    if parsed_dates.isna().any():
        parsed_dates = parsed_dates.fillna(
            pd.to_datetime(raw_dates.str.slice(0, 10), errors="coerce")
        )
    work[date_column] = parsed_dates.dt.normalize()
    work = filter_valid_index_daily_ohlcv_rows(work)
    work = work.dropna(subset=[date_column]).drop_duplicates(subset=[date_column], keep="last")
    numeric_cols = [col for col in (*_INDEX_DAILY_OHLC_COLUMNS, "volume") if col in work.columns]
    for col in numeric_cols:
        work[col] = pd.to_numeric(work[col], errors="coerce")
    return work.sort_values(date_column).reset_index(drop=True)


def postprocess_and_validate(
    df: pd.DataFrame,
    config: object,
    logger: Logger,
    data_type: str,
    symbol: str,
) -> pd.DataFrame:
    """对加载的数据进行后处理和校验
    :param df: 待处理的数据
    :param config: 配置对象
    :param logger: 日志记录器
    :param data_type: 数据类型 (e.g., 'stock_daily', 'index_daily')
    :param symbol: 股票或指数代码
    :return: 处理后的数据
    """
    if df is None or df.empty:
        logger.warning(
            "No data returned for %s (%s), skipping postprocessing.",
            symbol,
            data_type,
        )
        return pd.DataFrame()

    # 在这里实现具体的后处理和校验逻辑
    # 例如：排序、类型转换、简单校验等
    df = df.sort_index()

    return df


def validate_and_resolve_conflicts(
    data_sources: dict[str, pd.DataFrame],
    logger: Logger,
    source_weights: dict[str, int] | None = None,
) -> pd.DataFrame:
    """验证并解决不同数据源之间的数据冲突
    :param data_sources: 数据源数据字典, 格式为 {source_name: data_df}
    :param logger: 日志记录器
    :param source_weights: 数据源权重字典, 格式为 {source_name: weight}
    :return: 经过冲突解决后的一致数据集
    """
    if not data_sources:
        return pd.DataFrame()

    # 默认权重
    if source_weights is None:
        source_weights = dict.fromkeys(data_sources.keys(), 1)

    # 获取所有日期的并集
    all_dates = sorted(
        list(set.union(*[set(df.index) for df in data_sources.values() if not df.empty])),
    )
    all_columns = sorted(
        list(set.union(*[set(df.columns) for df in data_sources.values() if not df.empty])),
    )

    result_df = pd.DataFrame(index=all_dates, columns=all_columns)

    for date in all_dates:
        for col in all_columns:
            values = []
            weights = []

            # 检查所有数据源是否都有该列
            if not any(col in df.columns for df in data_sources.values()):
                continue

            # 对每个日期计算加权平均值
            for source, df in data_sources.items():
                if date in df.index and col in df.columns and pd.notna(df.loc[date, col]):
                    values.append(df.loc[date, col])
                    weights.append(source_weights.get(source, 1))

            if values:
                # 如果是数值类型，计算加权平均
                if all(isinstance(v, int | float) for v in values):
                    weighted_avg = np.average(values, weights=weights)
                    result_df.loc[date, col] = weighted_avg
                else:  # 非数值类型，使用权重最高的源的值
                    result_df.loc[date, col] = values[np.argmax(weights)]
            else:
                result_df.loc[date, col] = np.nan

    # 填充缺失值（使用前向填充）
    result_df.ffill(inplace=True)

    # 冲突检测
    for date in all_dates:
        for col in ["open", "high", "low", "close"]:
            if col not in all_columns:
                continue

            values = []
            sources_with_data = []
            for source, df in data_sources.items():
                if date in df.index and col in df.columns and pd.notna(df.loc[date, col]):
                    values.append(df.loc[date, col])
                    sources_with_data.append(source)

            if len(values) > 1:
                # 计算最大值和最小值的差异百分比
                max_val, min_val = max(values), min(values)
                if min_val != 0 and (max_val - min_val) / min_val > 0.05:  # 5% 阈值
                    logger.warning(
                        "Data conflict on %s for %s: values=%s, sources=%s",
                        date,
                        col,
                        values,
                        sources_with_data,
                    )

    return result_df
