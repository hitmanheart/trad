import logging

from typing import Dict, List, Union

import pandas as pd


class StandardDataFormat:
"""标准数据格式定义，字段来源于 StandardFieldsPool"""
    pass

    @staticmethod
    def get_stock_fields_mapping():
"""获取股票数据字段映射（原始字段集合）"""
from trad_data.standard_fields import StandardFieldsPool

return StandardFieldsPool.get_stock_data_fields()

        @staticmethod
        def get_index_fields_mapping():
"""获取指数数据字段映射（原始字段集合）"""
from trad_data.standard_fields import StandardFieldsPool

return StandardFieldsPool.get_index_data_fields()

            @staticmethod
            def get_financial_fields_mapping():
"""获取财务数据字段映射"""
from trad_data.standard_fields import StandardFieldsPool

return StandardFieldsPool.get_financial_data_fields()

                @staticmethod
                def standardize_data(df: pd.DataFrame, field_spec: Union[Dict[str, str], List[str]]) -> pd.DataFrame:
"""标准化数据格式

Args:
df: 原始数据DataFrame
field_spec: 字段规格，可以是 字段映射字典(raw->standard) 或 标准字段列表

Returns:
标准化后的DataFrame，date作为普通列而非索引
"""
                            # 根据传入类型处理：映射 -> 重命名；列表 -> 仅筛列
                            if isinstance(field_spec, dict):
                                    try:
                                        if not pd.api.types.is_datetime64_any_dtype(standardized_df["date"]):
                                            standardized_df["date"] = pd.to_datetime(standardized_df["date"], errors="coerce")
                                            except Exception as e:
logging.warning(f"Failed to convert date column to datetime: {e}")
                                                try:
                                                    if not pd.api.types.is_datetime64_any_dtype(standardized_df["report_date"]):
                                                        standardized_df["report_date"] = pd.to_datetime(standardized_df["report_date"], errors="coerce")
                                                        except Exception as e:
logging.warning(f"Failed to convert report_date column to datetime: {e}")
return standardized_df

                                                            @staticmethod
"""轻量级的 schema 校验器

Args:
df: 要校验的 DataFrame
kind: 数据类型，'stock'/'index'/'financial'

Returns:
是否通过校验
"""
                                                                        if df.empty:
return False

from trad_data.standard_fields import StandardFieldsPool

                                                                            # 检查字段集合是否是标准字段的子集
                                                                            if kind == "stock":
                                                                            else:
return False

return False

                                                                                    # 检查关键列的数据类型
                                                                                    if "date" in df.columns and not pd.api.types.is_datetime64_any_dtype(df["date"]):
return False

                                                                                        if "symbol" in df.columns and df["symbol"].dtype != "object":
return False

                                                                                            # 检查主键去重
                                                                                            if kind in ["stock", "index"] and "symbol" in df.columns and "date" in df.columns and df.duplicated(subset=["symbol", "date"]).any():
return False
                                                                                            elif (
and "symbol" not in df.columns
                                                                                                and df.duplicated(subset=["date"]).any()
) or (
and "symbol" in df.columns
and "report_date" in df.columns
                                                                                                    and df.duplicated(subset=["symbol", "report_date"]).any()
):
return False

                                                                                                        # 检查排序（按 date 升序）
