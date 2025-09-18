#!/usr/bin/env python3
"""
依赖注入异常类定义

定义依赖注入框架中使用的各种异常类型。
"""


class DependencyResolutionError(Exception):
    """依赖解析错误

    当无法解析服务依赖时抛出此异常。
    """

    pass


class CircularDependencyError(DependencyResolutionError):
    """循环依赖错误

    当检测到循环依赖时抛出此异常。
    """

    pass


class ServiceNotFoundException(DependencyResolutionError):
    """服务未找到错误

    当请求的服务未注册时抛出此异常。
    """

    pass
