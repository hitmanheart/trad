import pandas as pd

from .base import BaseIndicator


class BB(BaseIndicator):
    def __init__(
        self,
        window: int = 20,
        num_std: float = 2.0,
        *,
        period: int | None = None,
        std_dev: float | None = None,
        **kwargs: object,
    ) -> None:
        super().__init__(**kwargs)
        self.window = int(period) if period is not None else int(window)
        self.num_std = float(std_dev) if std_dev is not None else float(num_std)

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """Calculates Bollinger Bands.

        Args:
            data (pd.DataFrame): DataFrame with price data.

        Returns:
            pd.DataFrame: DataFrame with BB columns added.

        """
        if "close" not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        rolling_mean = data["close"].rolling(window=self.window).mean()
        rolling_std = data["close"].rolling(window=self.window).std()

        num_std_label = f"{float(self.num_std):.1f}"
        multiplier = float(self.num_std)

        data[f"bb_upper_{self.window}_{num_std_label}"] = rolling_mean + (rolling_std * multiplier)
        data[f"bb_middle_{self.window}_{num_std_label}"] = rolling_mean
        data[f"bb_lower_{self.window}_{num_std_label}"] = rolling_mean - (rolling_std * multiplier)

        return data
