"""已弃用的 zservices 注册兼容入口（deprecated/retained）。

正式启动由 bootstrap_app_services.register_zservices_adapters 统一注册。
本模块保留旧导入路径，调用时转发到同一个组合根。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from zinfra.di.container import Container


class ZServicesRegistration:
    """旧 zservices 注册入口的 compatibility shim。"""

    def __init__(self, container: Container) -> None:
        self.container = container

    def register_zservices_adapters(self) -> None:
        """委托唯一跨层组合根；保留旧 import surface。"""
        from bootstrap_app_services import register_zservices_adapters

        register_zservices_adapters(self.container)
