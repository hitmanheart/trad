"""文件路径: zcore/domain/kernel/exceptions.py
文件名: exceptions.py
主要功能: 迁移期异常定义与旧导入路径兼容（zcore.domain.kernel.exceptions）。
"""


class InsufficientPositionError(Exception):
    """持仓不足异常（迁移期兼容）。"""


class KernelConfigurationError(Exception):
    """内核/启动配置异常（迁移期兼容）。"""


__all__ = ["InsufficientPositionError", "KernelConfigurationError"]
