from typing import Any, Dict, Optional

try:
    # 优先使用 Pydantic v1 API，便于兼容与稳定
    from pydantic import BaseModel, Field, ValidationError
except Exception as e:  # pragma: no cover
    raise RuntimeError(
        "pydantic 未安装或版本不兼容，请先在项目虚拟环境中安装依赖：pip install 'pydantic>=1.10,<2.0'"
    ) from e

from config.config_manager import ConfigManager
from utils.logger import Logger

logger = Logger("settings")


class UnifiedSettings(BaseModel):
    """
    统一配置模型（轻量 typed 包装）
    - 以现有 ConfigManager.get_config() 的字典结果为输入源
    - 提供更友好的类型校验与字段存在性提示
    - 采用“宽进严出”的策略：未声明字段允许存在（extra="allow"）以保持向后兼容
    """

    class Config:
        extra = "allow"  # 允许未声明字段，确保兼容现有配置结构

    # 常用一级配置块（保持与现有结构一致）
    log_level: str = "INFO"
    data_sources: Dict[str, Any] = Field(default_factory=dict)
    mongodb: Dict[str, Any] = Field(default_factory=dict)
    redis: Dict[str, Any] = Field(default_factory=dict)
    backtest: Dict[str, Any] = Field(default_factory=dict)
    training: Dict[str, Any] = Field(default_factory=dict)
    risk_management: Dict[str, Any] = Field(default_factory=dict)
    system: Dict[str, Any] = Field(default_factory=dict)
    cache: Dict[str, Any] = Field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return self.dict()


_settings: Optional[UnifiedSettings] = None


def _load_settings() -> UnifiedSettings:
    """
    从 ConfigManager 加载并校验配置，返回 UnifiedSettings 实例。
    - 保持当前单一事实来源（SSOT）为 ConfigManager
    - 如果校验失败，记录错误并回退到透传字典（尽量避免中断运行）
    """
    cfg_dict = ConfigManager().get_config()
    try:
        settings = UnifiedSettings(**cfg_dict)
        return settings
    except ValidationError as e:  # 理论上由于extra=allow，不会频繁出现
        logger.error(f"配置校验失败，使用原始配置透传。错误: {e}")
        # 兜底：将关键字段补齐后再尝试一次，最大限度保证运行不中断
        safe = {
            "log_level": cfg_dict.get("log_level", "INFO"),
            "data_sources": cfg_dict.get("data_sources", {}),
            "mongodb": cfg_dict.get("mongodb", {}),
            "redis": cfg_dict.get("redis", {}),
            "backtest": cfg_dict.get("backtest", {}),
            "training": cfg_dict.get("training", {}),
            "risk_management": cfg_dict.get("risk_management", {}),
            "system": cfg_dict.get("system", {}),
            "cache": cfg_dict.get("cache", {}),
            **cfg_dict,
        }
        return UnifiedSettings(**safe)


def get_settings() -> UnifiedSettings:
    """获取全局统一配置对象（懒加载单例）"""
    global _settings
    if _settings is None:
        _reload_settings()
    return _settings  # type: ignore[return-value]


def _reload_settings() -> None:
    """重新从 ConfigManager 加载设置（不改变 ConfigManager 的 SSOT 角色）"""
    global _settings
    _settings = _load_settings()
    logger.info("UnifiedSettings 加载完成")


# 模块导入即准备好一个可用实例，便于 from utils.settings import settings
_reload_settings()
settings: UnifiedSettings = _settings  # type: ignore[assignment]


# 向后兼容辅助：提供与旧接口类似的获取字典能力
# 说明：
# - 现有代码大量调用 get_config()（来自 config.config_manager），本模块不强行替换；
# - 新代码可直接使用 `from utils.settings import settings` 获取强类型配置；
# - 若确需字典形式，可使用 `settings.as_dict()`。
