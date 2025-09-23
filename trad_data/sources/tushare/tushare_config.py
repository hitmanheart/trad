from dataclasses import dataclass, field


@dataclass
class TushareConfig:
    """
    Tushare API的配置类。
    """
    token: str = ""
    supported_frequencies: list[str] | None = field(default=None)
    default_frequency: str = "30min"

    def __post_init__(self):
        if self.supported_frequencies is None:
            self.supported_frequencies = ["5min", "15min", "30min", "60min"]

    def get(self, key: str, default=None):
        """提供字典式访问接口，兼容BaseDataLoader的get_config_value方法"""
        return getattr(self, key, default)

    @staticmethod
    def from_env_and_file(config: dict | None, minute_cfg: dict | None) -> "TushareConfig":
        """
        （此方法似乎未被使用或实现不完整，暂时保留结构）
        仅当配置中未提供 tushare_token 键时，才回退到环境变量；
        若显式提供为空字符串，则视为禁用，不回退（符合单测期望）。
        """
        return TushareConfig()

    @staticmethod
    def from_unified_config(config: dict) -> "TushareConfig":
        """
        从统一配置字典中创建TushareConfig实例。
        """
        import os
        tushare_section = config.get("tushare", {})
        # 优先从tushare配置节获取token，其次是环境变量
        token = tushare_section.get("token") or os.getenv("TUSHARE_TOKEN", "")
        return TushareConfig(
            token=token,
            supported_frequencies=tushare_section.get("supported_frequencies"),
            default_frequency=tushare_section.get("default_frequency", "30min"),
        )
