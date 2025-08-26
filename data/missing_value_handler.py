from typing import Any, Dict

import pandas as pd


class MissingValueHandler:
    """
    A class to handle missing values in a DataFrame based on a given configuration.
    """

    def __init__(self, config: Dict[str, Any]):
        """
        Initializes the MissingValueHandler with a configuration.

        :param config: A dictionary containing the missing value handling strategies.
                       Example: {
                           'default_strategy': 'mean',
                           'per_field_strategy': {
                               'column_a': 'median',
                               'column_b': {'method': 'constant', 'value': 0}
                           }
                       }
        """
        self.config = config

    def handle(self, df: pd.DataFrame) -> (pd.DataFrame, Dict[str, int]):
        """
        Handles missing values in the DataFrame based on the configuration.

        :param df: The input DataFrame.
        :return: A tuple containing the DataFrame with missing values handled and a dictionary with missing value counts.
        """
        df_clean = df.copy()
        strategy = self.config.get("strategy", "mean")
        missing_info = {}

        for col in df_clean.columns:
            if df_clean[col].isnull().any():
                missing_count = df_clean[col].isnull().sum()
                missing_info[col] = int(missing_count)

                if strategy == "mean":
                    if pd.api.types.is_numeric_dtype(df_clean[col]):
                        fill_value = df_clean[col].mean()
                        df_clean[col].fillna(fill_value, inplace=True)
                elif strategy == "median":
                    if pd.api.types.is_numeric_dtype(df_clean[col]):
                        fill_value = df_clean[col].median()
                        df_clean[col].fillna(fill_value, inplace=True)
                elif strategy == "mode":
                    if not df_clean[col].mode().empty:
                        fill_value = df_clean[col].mode().iloc[0]
                        df_clean[col].fillna(fill_value, inplace=True)
                elif strategy == "fill_forward":
                    df_clean[col].fillna(method="ffill", inplace=True)
                    # 如果第一个值是 NaN，使用后向填充
                    if df_clean[col].isnull().any():
                        df_clean[col].fillna(method="bfill", inplace=True)
                elif strategy == "constant":
                    fill_value = self.config.get("value", 0)
                    df_clean[col].fillna(fill_value, inplace=True)

        return df_clean, missing_info
