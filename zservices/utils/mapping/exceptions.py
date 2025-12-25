"""映射模块异常定义"""

"""定义映射过程中可能出现的各种异常类型"""


class MappingError(Exception):
    """映射过程中的基础异常"""

    def __init__(self, message: str, source: str | None = None, target: str | None = None):
        self.message = message
        self.source = source
        self.target = target
        super().__init__(self.message)

    def __str__(self):
        if self.source and self.target:
            return f"映射错误 [{self.source} -> {self.target}]: {self.message}"
        if self.source:
            return f"映射错误 [{self.source}]: {self.message}"
        return f"映射错误: {self.message}"


class MappingConfigurationError(MappingError):
    """映射配置错误"""


class UnsupportedSourceError(MappingError):
    """不支持的数据源异常"""

    def __init__(self, source: str, supported_sources: list | None = None):
        self.supported_sources = supported_sources or []
        message = f"不支持的数据源: {source}"
        if self.supported_sources:
            message += f", 支持数据源: {', '.join(self.supported_sources)}"
        super().__init__(message, source=source)


class MappingNotFoundError(MappingError):
    """映射规则未找到异常"""

    def __init__(self, field: str, source: str | None = None):
        message = f"未找到字段'{field}' 的映射规则"
        super().__init__(message, source=source, target=field)


# 导出接口
__all__ = [
    "MappingConfigurationError",
    "MappingError",
    "MappingNotFoundError",
    "UnsupportedSourceError",
]
