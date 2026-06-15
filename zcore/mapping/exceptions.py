"""映射模块异常定义

定义映射过程中可能出现的各种异常类型
"""


class MappingError(Exception):
    """映射过程中的基础异常类"""

    def __init__(self, message: str, source: str | None = None, target: str | None = None) -> None:
        self.message = message
        self.source = source
        self.target = target
        super().__init__(self.message)

    def __str__(self) -> str:
        if self.source and self.target:
            return f"映射错误 [{self.source} -> {self.target}]: {self.message}"
        return f"映射错误: {self.message}"


class ConfigurationError(MappingError):
    """配置相关异常"""

    def __init__(self, message: str, config_path: str | None = None) -> None:
        self.config_path = config_path
        super().__init__(message)

    def __str__(self) -> str:
        if self.config_path:
            return f"配置错误 [{self.config_path}]: {self.message}"
        return f"配置错误: {self.message}"


class UnsupportedSourceError(MappingError):
    """不支持的数据异常"""

    def __init__(self, source: str, supported_sources: list[str] | None = None) -> None:
        self.supported_sources = supported_sources or []
        message = f"不支持的数据: {source}"
        if self.supported_sources:
            message += f", 支持的数据: {', '.join(self.supported_sources)}"
        super().__init__(message, source=source)


class MappingNotFoundError(MappingError):
    """映射规则未找到异常"""

    def __init__(self, field: str, source: str | None = None) -> None:
        message = f"未找到字段 '{field}' 的映射规则"
        super().__init__(message, source=source, target=field)
