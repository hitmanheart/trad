#!/usr/bin/env python3
"""验证服务模块

提供统一的数据验证和质量检查服务功能
"""

# 修复导入错误，只导入存在的类
from .data_validation_service_impl import DataValidationServiceImpl

__all__ = ["DataValidationServiceImpl"]
