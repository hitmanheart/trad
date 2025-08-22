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
        # 仅当配置中未提供 tushare_token 键时，才回退到环境变量；
        # 若显式提供为空字符串，则视为禁用，不回退（符合单测期望）。
        cfg = config or {}
        if config is not None and ("tushare_token" in cfg):
            token = cfg.get("tushare_token")
        else:
            token = os.environ.get("TUSHARE_TOKEN", "")
        minute_enabled = (minute_cfg or {}).get("minute_data_settings", {}).get("enabled", False)
        supported = (minute_cfg or {}).get("minute_data_settings", {}).get(
            "supported_frequencies", ["30min"]
        )
        default_freq = (minute_cfg or {}).get("minute_data_settings", {}).get("default_frequency", "30min")
        return TushareConfig(token=token, minute_enabled=minute_enabled, supported_frequencies=supported, default_frequency=default_freq)

    @staticmethod
    def from_unified_config(config: dict) -> "TushareConfig":
        tushare_conf = config.get("tushare", {})
        
        # 优先从tushare配置节获取token，其次是环境变量
        if "token" in tushare_conf:
            token = tushare_conf.get("token")
        else:
            token = os.environ.get("TUSHARE_TOKEN", "")

        minute_settings = config.get("minute_data_settings", {})
        minute_enabled = minute_settings.get("enabled", False)
        supported = minute_settings.get("supported_frequencies", ["30min"])
        default_freq = minute_settings.get("default_frequency", "30min")
        
        return TushareConfig(
            token=token, 
            minute_enabled=minute_enabled, 
            supported_frequencies=supported, 
            default_frequency=default_freq
        )
