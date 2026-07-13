# 文件路径：config/unified_env_override.py
# 文件名：unified_env_override.py
# 文件职责：承接统一配置的环境变量覆盖与标量转换，不持有配置状态、不读写配置文件。

from __future__ import annotations

import os

from share.exceptions.core_exceptions import ConfigurationError

JsonDict = dict[str, object]

_LEGACY_ENV_KEYS = (
    "MONGO_HOST",
    "MONGO_PORT",
    "MONGO_DATABASE",
    "MONGO_DB",
    "MONGO_USERNAME",
    "MONGO_PASSWORD",
    "REDIS_HOST",
    "REDIS_PORT",
    "REDIS_DB",
    "REDIS_PASSWORD",
    "TRAD_DB_HOST",
)
_ENV_MAPPINGS = {
    "TUSHARE_RATE_LIMIT": "data_sources.tushare.rate_limit",
    "TRAD_REDIS_HOST": "redis.host",
    "TRAD_REDIS_PORT": "redis.port",
    "TRAD_REDIS_DB": "redis.db",
    "LOG_LEVEL": "system.log_level",
    "TZ": "system.timezone",
    "PYTHONUNBUFFERED": "system.python_unbuffered",
    "TRAINING_EPOCHS": "training.epochs",
    "BATCH_SIZE": "training.batch_size",
    "LEARNING_RATE": "training.learning_rate",
    "MODEL_SAVE_PATH": "model_save_path",
    "DATA_CACHE_PATH": "data_cache_path",
}
_REQUIRED_NONEMPTY_ENV_KEYS = {"TRAD_REDIS_HOST", "TRAD_REDIS_PORT", "TRAD_REDIS_DB"}


def apply_env_overrides(config_data: JsonDict) -> None:
    """Apply the existing formal environment-variable contract in place."""
    legacy_present = [key for key in _LEGACY_ENV_KEYS if os.getenv(key) is not None]
    if legacy_present:
        legacy_sorted = ", ".join(sorted(legacy_present))
        raise ConfigurationError(
            "Legacy env vars are no longer supported in this repo. "
            f"Found: {legacy_sorted}. "
            "Please migrate to: TRAD_MONGO_URI, TRAD_MONGO_DB_NAME, "
            "TRAD_REDIS_HOST, TRAD_REDIS_PORT, TRAD_REDIS_DB."
        )

    for env_key, config_path in _ENV_MAPPINGS.items():
        env_value = os.getenv(env_key)
        if env_value is None:
            continue
        if env_key in _REQUIRED_NONEMPTY_ENV_KEYS and env_value.strip() == "":
            raise ValueError(f"{env_key} must not be empty")
        set_nested_value(config_data, config_path, convert_env_value(env_value))


def set_nested_value(data: JsonDict, path: str, value: object) -> None:
    """Set a dot-separated path on a JSON-like mapping in place."""
    keys = path.split(".")
    current = data
    for key in keys[:-1]:
        child = current.get(key)
        if not isinstance(child, dict):
            child = {}
            current[key] = child
        current = child
    current[keys[-1]] = value


def convert_env_value(value: str) -> str | int | float | bool:
    """Preserve the historical environment scalar conversion order."""
    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        pass
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    return value


__all__ = ["apply_env_overrides", "convert_env_value", "set_nested_value"]
