"""zservices层服务注册模块
将原本在zinfra.di.service_bootstrap中的zservices适配器注册逻辑移到这里，避免zinfra层对zservices层的依赖，解决循环依赖问题。"""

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
