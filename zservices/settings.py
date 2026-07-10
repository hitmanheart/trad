import threading
from typing import cast

from zinfra.logging import get_logger

try:
    # 优先使用 Pydantic v1 API, 便于兼容与稳定
    from pydantic import BaseModel, Field, ValidationError
except ImportError as e:
    raise RuntimeError(
        "pydantic 未安装或版本不兼容! 请先在项目虚拟环境中安装依赖: "
        "pip install 'pydantic>=1.10,<2.0'",
    ) from e

from config.unified_config_v2 import config_manager as unified_config_manager

JsonDict = dict[str, object]
_SETTINGS_KEY = "zservices.settings.UnifiedSettings"
_SETTINGS_LOCK = threading.RLock()


class UnifiedSettings(BaseModel):
    """统一配置模型（轻量 typed 包装层）
    - 以现有 ConfigManager.get_config() 的字典结果为输入
    - 提供更友好的类型校验与字段存在性提示
    - 采用"宽进严出"的策略, 未声明字段允许存在（extra="allow"）以保持向后兼容
    """

    # 常用一级配置块（保持与现有结构一致）
    log_level: str = Field("INFO", description="日志级别")
    data_sources: JsonDict = Field(default_factory=dict, description="数据配置")
    mongodb: JsonDict = Field(default_factory=dict, description="MongoDB 配置")
    redis: JsonDict = Field(default_factory=dict, description="Redis 配置")
    backtest: JsonDict = Field(default_factory=dict, description="回测配置")
    training: JsonDict = Field(default_factory=dict, description="训练配置")
    risk_management: JsonDict = Field(default_factory=dict, description="风险管理配置")
    system: JsonDict = Field(default_factory=dict, description="系统配置")
    cache: JsonDict = Field(default_factory=dict, description="缓存配置")

    class Config:
        extra = "allow"
        validate_assignment = True

    def as_dict(self) -> JsonDict:
        return _config_dict_or_empty(self.dict())


_logger = get_logger(__name__)


def _config_dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _load_settings() -> UnifiedSettings:
    """从 ConfigManager 加载并校验配置, 返回 UnifiedSettings 实例.
    - 保持当前单一事实来源（SSOT）为 ConfigManager
    - 如果校验失败, 记录错误并回退到透传字典（尽量避免中断运行）
    """
    raw_config = unified_config_manager.get_config()
    cfg_dict = _config_dict_or_empty(raw_config)

    # 处理cfg_dict为None的情况
    if raw_config is None:
        _logger.warning("配置加载失败, 使用默认配置")
        cfg_dict = {
            "log_level": "INFO",
            "data_sources": {},
            "mongodb": {},
            "redis": {},
            "backtest": {},
            "training": {},
            "risk_management": {},
            "system": {},
            "cache": {},
        }

    try:
        return UnifiedSettings.parse_obj(cfg_dict)
    except (ValidationError, TypeError) as e:
        _logger.warning("配置校验失败, 将使用回退机制: %s", e)
        # 兜底: 将关键字段补齐后再尝试一次, 最大限度保证运行不中断
        fallback_data: JsonDict = {
            "log_level": cfg_dict.get("log_level", "INFO") if cfg_dict else "INFO",
            "data_sources": cfg_dict.get("data_sources", {}) if cfg_dict else {},
            "mongodb": cfg_dict.get("mongodb", {}) if cfg_dict else {},
            "redis": cfg_dict.get("redis", {}) if cfg_dict else {},
            "backtest": cfg_dict.get("backtest", {}) if cfg_dict else {},
            "training": cfg_dict.get("training", {}) if cfg_dict else {},
            "risk_management": (cfg_dict.get("risk_management", {}) if cfg_dict else {}),
            "system": cfg_dict.get("system", {}) if cfg_dict else {},
            "cache": cfg_dict.get("cache", {}) if cfg_dict else {},
        }
        if cfg_dict:
            fallback_data.update(cfg_dict)
        return UnifiedSettings.parse_obj(fallback_data)


def _reload_settings() -> None:
    """重新从 ConfigManager 加载设置（不改变 ConfigManager 的 SSOT 角色）"""
    _logger.info("正在重新加载配置...")
    from zinfra.di.bootstrap import get_container

    with _SETTINGS_LOCK:
        get_container().register_instance(
            _SETTINGS_KEY,
            _load_settings(),
            allow_override=True,
        )
    _logger.info("配置重新加载完成.")


def get_settings() -> UnifiedSettings:
    """获取统一配置对象（主 DI 容器中的懒加载 singleton）"""
    from zinfra.di.bootstrap import get_container
    from zinfra.di.container import LifecycleScope

    container = get_container()
    resolved = container.try_resolve(_SETTINGS_KEY)
    if isinstance(resolved, UnifiedSettings):
        return resolved

    def _factory(_container: object) -> UnifiedSettings:
        return _load_settings()

    with _SETTINGS_LOCK:
        resolved = container.try_resolve(_SETTINGS_KEY)
        if isinstance(resolved, UnifiedSettings):
            return resolved

        _logger.info("首次加载配置...")
        container.register_factory(
            _SETTINGS_KEY,
            _factory,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )
        loaded = cast(UnifiedSettings, container.resolve(_SETTINGS_KEY))
        _logger.info("配置加载完成.")
        return loaded


class _SettingsProxy:
    """Backward-compatible lazy proxy for `from zservices.settings import settings`."""

    def _resolve(self) -> UnifiedSettings:
        return get_settings()

    def as_dict(self) -> JsonDict:
        return self._resolve().as_dict()

    def __getattr__(self, name: str) -> object:
        return getattr(self._resolve(), name)


# 惰性代理: 保留 from zservices.settings import settings 兼容面, 但避免模块导入即加载配置.
settings = _SettingsProxy()


# 向后兼容辅助: 提供与旧接口类似的获取字典功能
# 说明:
# - 现有代码大量调用 get_config()（来自 config.unified_config_v2）, 本模块不强行替换;
# - 新代码可直接使用 `from zservices.settings import settings` 获取强类型配置;
# - 若确需字典形式, 可使用 `settings.as_dict()`.
def get_config() -> JsonDict:
    """获取配置字典的兼容性函数"""
    return get_settings().as_dict()
