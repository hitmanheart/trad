import os
from typing import Any


def get_market_env_config() -> dict[str, Any]:
    """获取市场环境配置，支持环境变量覆盖。"""
    env = os.getenv("MARKET_ENV", "")
    region = os.getenv("MARKET_ENV_REGION", "")
    market = os.getenv("MARKET_ENV_MARKET", "")
    profile = os.getenv("MARKET_ENV_PROFILE", "")
    version = os.getenv("MARKET_ENV_VERSION", "")
    schema_version = os.getenv("MARKET_ENV_SCHEMA_VERSION", "")

    config = {
        "env": env,
        "region": region,
        "market": market,
        "profile": profile,
        "version": version,
        "schema_version": schema_version,
    }

    # 过滤空值
    return {k: v for k, v in config.items() if v}
