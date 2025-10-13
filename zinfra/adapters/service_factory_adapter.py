#!/usr/bin/env python3
"""
服务工厂适配�?
实现share层的服务工厂抽象接口，解耦zinfra.di.service_factory对zservices的直接依赖�?通过适配器模式，将具体的服务创建逻辑委托给服务提供者�?
设计原则�?1. 适配器模�?- 适配现有服务工厂到抽象接�?2. 依赖注入 - 通过构造函数注入依�?3. 延迟加载 - 按需加载服务实现
4. 异常处理 - 统一的异常处理机�?
Author: AI Assistant
Date: 2024-12-19
"""

import logging
from typing import Any

from share.interfaces import (
    IServiceCreator,
    IServiceFactoryAdapter,
    IServiceRegistry,
)


class ServiceFactoryAdapter(IServiceFactoryAdapter):
    """服务工厂适配�?    
    适配现有的服务工厂实现到抽象接口�?    """
    
    def __init__(self, container=None):
        """初始化适配�?        
        Args:
            container: 服务容器实例
        """
        self.logger = logging.getLogger(__name__)
        self._container = container
        self._service_creators: dict[str, IServiceCreator] = {}
        self._service_registry: IServiceRegistry | None = None
        
        # 延迟初始化容�?        if self._container is None:
            self._container = self._get_container()
    
    def _get_container(self):
        """获取服务容器"""
        try:
            from zinfra.di.service_container import get_container
            return get_container()
        except ImportError as e:
            self.logger.warning(f"无法导入服务容器: {e}")
            return None
    
    def create_service(self, service_type: str, **kwargs) -> Any | None:
        """创建服务实例（通用方法�?        
        Args:
            service_type: 服务类型标识
            **kwargs: 创建参数
            
        Returns:
            服务实例或None
        """
        try:
            # 根据服务类型分发到具体的创建方法
            if service_type == 'UnifiedDataDownloader':
                return self.create_data_downloader(**kwargs)
            elif service_type == 'GapAnalysisService':
                return self.create_gap_analysis_service(**kwargs)
            elif service_type == 'IDataCatalogService':
                return self.get_data_catalog_service()
            else:
                self.logger.warning(f"不支持的服务类型: {service_type}")
                return None
                
        except Exception as e:
            self.logger.error(f"创建服务失败 {service_type}: {e}")
            return None

    def create_data_downloader(self, **kwargs) -> Any | None:
        """创建UnifiedDataDownloader实例（占位符实现�?""
        # 返回None，让具体的服务层来注册实�?        self.logger.info("UnifiedDataDownloader创建请求已接收，由服务层提供实现")
        return None

    def create_gap_analysis_service(self, **kwargs) -> Any | None:
        """创建GapAnalysisService实例（占位符实现�?""
        # 返回None，让具体的服务层来注册实�?        self.logger.info("GapAnalysisService创建请求已接收，由服务层提供实现")
        return None

    def get_data_catalog_service(self, **kwargs):
        """获取数据目录服务实例"""
        try:
            from zinfra.interfaces.data_catalog_service import IDataCatalogService
            
            if self._container:
                return self._container.get(IDataCatalogService)
            
            self.logger.warning("服务容器未初始化")
            return None
            
        except ImportError as e:
            self.logger.warning(f"无法导入IDataCatalogService: {e}")
            return None
    
    def _get_service_name(self, service_type: type | str) -> str:
        """获取服务名称"""
        if isinstance(service_type, str):
            return service_type
        elif hasattr(service_type, '__name__'):
            return service_type.__name__
        else:
            return str(service_type)
    
    def _create_builtin_service(self, service_name: str, **kwargs) -> Any | None:
        """创建内置服务
        
        Args:
            service_name: 服务名称
            **kwargs: 创建参数
            
        Returns:
            服务实例或None
        """
        # 映射服务名称到创建方�?        service_creators = {
            'UnifiedDataDownloader': self._create_unified_data_downloader,
            'GapAnalysisService': self._create_gap_analysis_service,
            'IDataCatalogService': self._get_data_catalog_service
        }
        
        creator_func = service_creators.get(service_name)
        if creator_func:
            return creator_func(**kwargs)
        
        self.logger.warning(f"未知的服务类�? {service_name}")
        return None
    
    def _create_unified_data_downloader(self, catalog_service=None, **kwargs):
        """创建UnifiedDataDownloader实例（占位符实现�?""
        # 返回None，让具体的服务层来注册实�?        self.logger.info("UnifiedDataDownloader创建请求已接收，由服务层提供实现")
        return None
    
    def _create_gap_analysis_service(self, catalog_service=None, **kwargs):
        """创建GapAnalysisService实例（占位符实现�?""
        # 返回None，让具体的服务层来注册实�?        self.logger.info("GapAnalysisService创建请求已接收，由服务层提供实现")
        return None
    
    def _get_data_catalog_service(self, **kwargs):
        """获取数据目录服务实例"""
        try:
            from zinfra.interfaces.data_catalog_service import IDataCatalogService
            
            if self._container:
                return self._container.get(IDataCatalogService)
            
            self.logger.warning("服务容器未初始化")
            return None
            
        except ImportError as e:
            self.logger.warning(f"无法导入IDataCatalogService: {e}")
            return None
    
    def register_service_creator(self, service_type: type | str, creator: IServiceCreator) -> bool:
        """注册服务创建�?        
        Args:
            service_type: 服务类型或名�?            creator: 服务创建�?            
        Returns:
            是否注册成功
        """
        try:
            service_name = self._get_service_name(service_type)
            self._service_creators[service_name] = creator
            self.logger.info(f"注册服务创建器成�? {service_name}")
            return True
            
        except Exception as e:
            self.logger.error(f"注册服务创建器失�? {service_type}, 错误: {e}")
            return False
    
    def unregister_service_creator(self, service_type: type | str) -> bool:
        """注销服务创建�?        
        Args:
            service_type: 服务类型或名�?            
        Returns:
            是否注销成功
        """
        try:
            service_name = self._get_service_name(service_type)
            if service_name in self._service_creators:
                del self._service_creators[service_name]
                self.logger.info(f"注销服务创建器成�? {service_name}")
                return True
            
            self.logger.warning(f"服务创建器不存在: {service_name}")
            return False
            
        except Exception as e:
            self.logger.error(f"注销服务创建器失�? {service_type}, 错误: {e}")
            return False
    
    def get_registered_services(self) -> list[str]:
        """获取已注册的服务列表
        
        Returns:
            服务名称列表
        """
        builtin_services = [
            'UnifiedDataDownloader',
            'GapAnalysisService', 
            'IDataCatalogService'
        ]
        
        registered_services = list(self._service_creators.keys())
        
        return builtin_services + registered_services
    
    def has_service(self, service_type: type | str) -> bool:
        """检查是否支持指定服�?        
        Args:
            service_type: 服务类型或名�?            
        Returns:
            是否支持
        """
        service_name = self._get_service_name(service_type)
        
        # 检查内置服�?        builtin_services = {
            'UnifiedDataDownloader',
            'GapAnalysisService',
            'IDataCatalogService'
        }
        
        if service_name in builtin_services:
            return True
        
        # 检查注册的服务创建�?        return service_name in self._service_creators
    
    def set_service_registry(self, registry: IServiceRegistry) -> None:
        """设置服务注册�?        
        Args:
            registry: 服务注册�?        """
        self._service_registry = registry
        self.logger.info("设置服务注册表成�?)
    
    def get_service_registry(self) -> IServiceRegistry | None:
        """获取服务注册�?        
        Returns:
            服务注册表或None
        """
        return self._service_registry


# 全局适配器实�?_adapter: ServiceFactoryAdapter | None = None


def get_service_factory_adapter() -> ServiceFactoryAdapter:
    """获取全局服务工厂适配�?""
    global _adapter
    if _adapter is None:
        _adapter = ServiceFactoryAdapter()
    return _adapter


def create_service(service_type: type | str, **kwargs) -> Any | None:
    """便捷函数，创建服务实�?""
    adapter = get_service_factory_adapter()
    return adapter.create_service(service_type, **kwargs)


def has_service(service_type: type | str) -> bool:
    """便捷函数，检查是否支持指定服�?""
    adapter = get_service_factory_adapter()
    return adapter.has_service(service_type)
