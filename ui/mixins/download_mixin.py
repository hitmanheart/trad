#!/usr/bin/env python3
"""
下载功能混入类

提供统一的下载相关校验、状态判断和刷新逻辑，
供UI层各页面复用，避免重复代码。

符合fix-2.md阶段二：逻辑统一 - 统一下载入口逻辑的要求。
"""

import logging
from typing import Any, Protocol, runtime_checkable

import streamlit as st


@runtime_checkable
class DownloadValidationResult(Protocol):
    """下载校验结果协议"""
    
    success: bool
    message: str
    can_proceed: bool


class DownloadMixin:
    """下载功能混入类
    
    提供统一的下载相关功能：
    1. 适配器校验逻辑
    2. 任务状态判断逻辑  
    3. 缓存刷新逻辑
    
    使用方式：
        class MyPage(DownloadMixin):
            def __init__(self):
                self.data_adapter = SomeAdapter()
                # ... 其他初始化
    """
    
    def __init__(self):
        self.logger = logging.getLogger(self.__class__.__name__)
    
    def _validate_download_adapter(self) -> DownloadValidationResult:
        """统一的适配器校验逻辑
        
        检查data_adapter是否已初始化且可用。
        
        Returns:
            DownloadValidationResult: 校验结果
        """
        try:
            # 检查适配器是否存在且已初始化
            if not hasattr(self, "data_adapter") or not self.data_adapter:
                return type('Result', (), {
                    'success': False,
                    'message': "数据下载适配器未初始化",
                    'can_proceed': False
                })()
            
            return type('Result', (), {
                'success': True,
                'message': "适配器校验通过",
                'can_proceed': True
            })()
            
        except Exception as e:
            self.logger.error(f"适配器校验失败: {e}")
            return type('Result', (), {
                'success': False,
                'message': f"适配器校验异常: {str(e)}",
                'can_proceed': False
            })()
    
    def _is_any_download_running(self) -> bool:
        """统一的任务状态判断逻辑
        
        检查是否有下载任务正在运行。
        
        Returns:
            bool: True表示有任务运行，False表示无任务运行
        """
        try:
            # 使用统一状态查询服务
            from ui.services.unified_status_query_service import unified_status_service
            return unified_status_service.is_any_download_running()
            
        except Exception as e:
            self.logger.error(f"任务状态检查失败: {e}")
            return False
    
    def _refresh_download_caches(self) -> dict[str, Any]:
        """统一的缓存刷新逻辑
        
        刷新下载相关的所有缓存。
        
        Returns:
            dict[str, Any]: 刷新结果统计
        """
        refresh_results = {
            'success_count': 0,
            'error_count': 0,
            'errors': []
        }
        
        try:
            # 刷新统一数据状态服务缓存
            from services.unified_data_status_service import unified_data_status_service
            unified_data_status_service.clear_cache()
            refresh_results['success_count'] += 1
            
        except Exception as e:
            error_msg = f"刷新统一数据状态服务缓存失败: {str(e)}"
            self.logger.error(error_msg)
            refresh_results['error_count'] += 1
            refresh_results['errors'].append(error_msg)
        
        try:
            # 刷新统一状态查询服务缓存
            from ui.services.unified_status_query_service import unified_status_service
            unified_status_service.invalidate_cache()
            refresh_results['success_count'] += 1
            
        except Exception as e:
            error_msg = f"刷新统一状态查询服务缓存失败: {str(e)}"
            self.logger.error(error_msg)
            refresh_results['error_count'] += 1
            refresh_results['errors'].append(error_msg)
        
        try:
            # 刷新其他下载相关缓存
            if hasattr(self, "data_status_checker"):
                self.data_status_checker.clear_cache()
                refresh_results['success_count'] += 1
                
        except Exception as e:
            error_msg = f"刷新数据状态检查器缓存失败: {str(e)}"
            self.logger.error(error_msg)
            refresh_results['error_count'] += 1
            refresh_results['errors'].append(error_msg)
        
        return refresh_results
    
    def _prepare_download(self, operation_name: str = "下载") -> DownloadValidationResult:
        """统一的下载准备逻辑
        
        执行下载前的所有必要检查：
        1. 适配器校验
        2. 任务状态检查
        
        Args:
            operation_name: 操作名称，用于错误提示
            
        Returns:
            DownloadValidationResult: 准备结果
        """
        # 1. 适配器校验
        adapter_result = self._validate_download_adapter()
        if not adapter_result.success:
            if hasattr(st, 'error'):  # 确保在Streamlit环境中
                st.error(adapter_result.message)
            return adapter_result
        
        # 2. 任务状态检查
        if self._is_any_download_running():
            message = f"已有{operation_name}任务正在运行，请等待完成后再试"
            if hasattr(st, 'warning'):  # 确保在Streamlit环境中
                st.warning(message)
            return type('Result', (), {
                'success': False,
                'message': message,
                'can_proceed': False
            })()
        
        # 所有检查通过
        return type('Result', (), {
            'success': True,
            'message': f"{operation_name}准备就绪",
            'can_proceed': True
        })()