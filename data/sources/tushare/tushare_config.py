import os

from dataclasses import dataclass
from typing import List


@dataclass
class TushareConfig:
    token: str
    minute_enabled: bool = True
    supported_frequencies: List[str] = None
    default_frequency: str = "30min"

    def __post_init__(self):
        if self.supported_frequencies is None:
            self.supported_frequencies = ["5min", "15min", "30min", "60min"]

    @staticmethod
    def from_env_and_file(config: dict | None, minute_cfg: dict | None) -> "TushareConfig":
        token = (config or {}).get("tushare_token") or os.environ.get("TUSHARE_TOKEN", "")
        minute_enabled = (minute_cfg or {}).get("minute_data_settings", {}).get("enabled", False)
        supported = (minute_cfg or {}).get("minute_data_settings", {}).get(
            "supported_frequencies", ["30min"]
        )
        default_freq = (minute_cfg or {}).get("minute_data_settings", {}).get("default_frequency", "30min")
        return TushareConfig(token=token, minute_enabled=minute_enabled, supported_frequencies=supported, default_frequency=default_freq)
