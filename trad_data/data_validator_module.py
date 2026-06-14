import pandas as pd

from zinfra.logging.log_config import get_logger


class DataValidator:
    """负责数据的验证，确保其质量符合要求。
    对外契约：
    - validate_data(df: pd.DataFrame, data_type: str) -> dict
    - validate_data_quality(df: pd.DataFrame) -> dict
    返回值结构稳定且可向后兼容。
    """

    def __init__(self) -> None:
        self.logger = get_logger(__name__)

    # -------------------- 对外主方法：按数据类型的综合校验 --------------------
    def validate_data(self, df: pd.DataFrame, data_type: str) -> dict:
        """针对特定 data_type 的综合校验（空值、数值范围、极值、时序完整性）。
        Args:
            df: 待验证的数据
            data_type: 数据类型（例如 'daily', '15min', 'index_daily' 等）
        Returns:
            dict: 验证报告，结构包含
                - data_type
                - total_rows
                - total_columns
                - missing_values: {col: count}
                - outliers: 保留字段，暂不详细填充
                - issues: List[str]
                - is_valid: bool
        """
        report: dict = {
            "data_type": data_type,
            "total_rows": len(df) if df is not None else 0,
            "total_columns": len(df.columns) if df is not None else 0,
            "missing_values": {},
            "outliers": {},
            "issues": [],
        }

        # 基础防御：空表直接返回，并给出提示但不判定为失败（兼容旧逻辑）
        if df is None or df.empty:
            self.logger.warning("DataValidator: 输入数据为空 data_type=%s", data_type)
            report["is_valid"] = True
            return report

        # 1) 空值分布
        null_counts = df.isna().sum()
        for col, cnt in null_counts.items():
            if int(cnt) > 0:
                report["missing_values"][str(col)] = int(cnt)

        high_null_cols: list[str] = (
            (null_counts / max(1, len(df))).loc[lambda s: s > 0.5].index.tolist()
        )
        if high_null_cols:
            self.logger.warning("DataValidator[%s]: 高空值率列 %s", data_type, high_null_cols)
            report["issues"].append(f"高空值率列: {high_null_cols}")

        # 2) 数值范围检查（对价格型数据）
        if data_type in {"daily", "15min"}:
            price_cols = [c for c in ["open", "high", "low", "close"] if c in df.columns]
            for col in price_cols:
                series = df[col]
                non_positive = int((series <= 0).sum())
                if non_positive > 0:
                    self.logger.warning(
                        "DataValidator[%s]: %s 存在 %s 个非正值",
                        data_type,
                        col,
                        non_positive,
                    )
                    report["issues"].append(f"{col} 列存在 {non_positive} 个非正值")

                # 极值粗检：> 99分位的3倍
                if not series.empty and series.notna().any():
                    q99 = float(series.quantile(0.99))
                    extreme_count = int((series > 3 * q99).sum()) if q99 > 0 else 0
                    if extreme_count > 0:
                        self.logger.warning(
                            "DataValidator[%s]: %s 存在 %s 个极值",
                            data_type,
                            col,
                            extreme_count,
                        )
                        report["issues"].append(f"{col} 列存在 {extreme_count} 个极值")

        # 3) 时间序列单调性（若存在 trade_date 列）
        if "trade_date" in df.columns:
            # 允许字符串日期或 datetime，直接使用 is_monotonic_increasing 判断
            if not df["trade_date"].is_monotonic_increasing:
                self.logger.warning("DataValidator[%s]: 时间序列非单调递增", data_type)
                report["issues"].append("时间序列非单调递增")

        report["is_valid"] = len(report["issues"]) == 0
        return report

    # -------------------- 对外方法：通用质量指标 --------------------
    def validate_data_quality(self, df: pd.DataFrame) -> dict:
        """通用质量验证：
        - high_null_columns: 空值率 > 0.5 的列名列表
        - negative_values: 数值列中<=0的计数
        - extreme_values: 数值列中 > 99分位3倍 的计数
        - time_series_issues: 日期/时间列非单调递增的列清单
        """
        result: dict = {
            "high_null_columns": [],
            "negative_values": {},
            "extreme_values": {},
            "time_series_issues": [],
        }

        if df is None or df.empty:
            return result

        # 空值率
        null_ratio = df.isna().sum() / max(1, len(df))
        result["high_null_columns"] = null_ratio[null_ratio > 0.5].index.astype(str).tolist()

        # 数值列分布
        numeric_cols = df.select_dtypes(include=["number"]).columns
        for col in numeric_cols:
            series = df[col]
            neg_cnt = int((series <= 0).sum())
            if neg_cnt > 0:
                result["negative_values"][str(col)] = neg_cnt

            if series.notna().any():
                q99 = float(series.quantile(0.99))
                extreme_cnt = int((series > 3 * q99).sum()) if q99 > 0 else 0
                if extreme_cnt > 0:
                    result["extreme_values"][str(col)] = extreme_cnt

        # 识别可能的日期/时间列并检查单调性
        date_like_cols = [
            c
            for c in df.columns
            if isinstance(c, str) and ("date" in c.lower() or "time" in c.lower())
        ]
        for col in date_like_cols:
            try:
                if not df[col].is_monotonic_increasing:
                    result["time_series_issues"].append(str(col))
            except (TypeError, ValueError, KeyError, AttributeError) as e:
                # 非可比较序列，跳过
                self.logger.debug("Could not check monotonicity for column %s: %s", col, e)
                continue

        return result
