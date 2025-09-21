#!/usr/bin/env python3
"""
数据验证框架接口

定义数据验证框架的标准接口, 支持多种验证级别和自定义验证规则"""

from abc import ABC, abstractmethod

from core.kernel.types import ValidationLevel, ValidationReport


class IDataValidationFramework(ABC):
    """数据验证框架接口"""

    @abstractmethod
    def validate_data(
        self,
        data_path: str,
        data_type: str = "stock",
        symbols: list[str] | None = None,
        **kwargs,
    ) -> ValidationReport:
        """验证数据

        Args:
            data_path: 数据路径
            data_type: 数据类型
            symbols: 股票代码列表（可选）
            **kwargs: 其他参数

        Returns:
            验证报告
        """
        pass

    @abstractmethod
    def validate_file(self, file_path: str, data_type: str = "stock", **kwargs) -> ValidationReport:
        """验证单个文件

        Args:
            file_path: 文件路径
            data_type: 数据类型
            **kwargs: 其他参数

        Returns:
            验证报告
        """
        pass

    @abstractmethod
    def get_validation_level(self) -> ValidationLevel:
        """获取验证级别

        Returns:
            当前验证级别
        """
        pass

    @abstractmethod
    def set_validation_level(self, level: ValidationLevel) -> None:
        """设置验证级别

        Args:
            level: 验证级别
        """
        pass
