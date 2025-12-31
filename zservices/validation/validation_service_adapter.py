"""统一数据验证服务适配器
提供对底层验证服务的适配封装，统一对外接口并处理各种数据类型的验证请求
确保验证逻辑的一致性和易用性
"""

import logging
from pathlib import Path

# 修复导入错误，使用正确的模块路径
from share.interfaces import IUnifiedDataValidationService
from share.interfaces.i_validation_framework import ValidationLevel

# ValidationResult应该从zcore.kernel.contracts导入，与data_validation_service_impl.py保持一致
from zcore.kernel.contracts import ValidationResult


class ValidationServiceAdapter:
    """统一数据验证服务适配器
    特性：
    1. 适配底层验证服务接口
    2. 提供统一的验证入口
    3. 支持多种数据类型验证
    4. 处理验证结果的统一格式
    """

    def __init__(self, validation_service: IUnifiedDataValidationService | None = None):
        self.logger = logging.getLogger(__name__)
        if validation_service:
            self._validation_service = validation_service
        else:
            # 延迟导入避免循环依赖
            from zservices.validation.validation_service_factory import validation_service_factory

            self._validation_service = validation_service_factory.create_validation_service()

    def validate(
        self,
        data: str | Path,
        data_type: str = "generic",
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        **kwargs,
    ) -> ValidationResult:
        """统一数据验证入口适配所有validate方法

        Args:
            data: 要验证的数据，可以是文件路径或目录路径
            data_type: 数据类型标识
            validation_level: 验证级别
            **kwargs: 其他验证参数

        Returns:
            验证结果

        """
        try:
            # 注意：这里移除了对pandas的直接依赖，因为这个文件中没有使用pandas
            # 如果需要验证DataFrame，应该使用validate_dataframe方法
            path = Path(data)
            if path.is_file():
                report = self._validation_service.validate_file(
                    str(path),
                    data_type,
                    validation_level,
                    **kwargs,
                )
                # 将ValidationReport转换为ValidationResult
                return self._convert_validation_report(report)
            if path.is_dir():
                report = self._validation_service.validate_directory(
                    str(path),
                    data_type,
                    validation_level,
                    **kwargs,
                )
                # 将ValidationReport转换为ValidationResult
                return self._convert_validation_report(report)
            return ValidationResult.create_invalid(
                errors=[f"路径不存在 {path}"],
                context={"data_type": data_type},
            )

        except Exception as e:
            self.logger.error(f"数据验证失败: {e}")
            return ValidationResult.create_invalid(
                errors=[f"验证过程异常: {e!s}"],
                context={"data_type": data_type, "exception": str(e)},
            )

    def validate_data_format(
        self,
        data: str | Path,
        required_columns: list[str] | None = None,
        data_type: str = "generic",
        **kwargs,
    ) -> ValidationResult:
        """数据格式验证适配所有validate_data_format方法
        Args:
            data: 要验证的文件路径
            required_columns: 必需列名称列表
            data_type: 数据类型标识
            **kwargs: 其他验证参数

        Returns:
            验证结果

        """
        try:
            report = self._validation_service.validate_file(
                str(data),
                data_type,
                ValidationLevel.NORMAL,
                **kwargs,
            )
            # 将ValidationReport转换为ValidationResult
            return self._convert_validation_report(report)

        except Exception as e:
            self.logger.error(f"数据格式验证失败: {e}")
            return ValidationResult.create_invalid(
                errors=[f"格式验证过程异常: {e!s}"],
                context={"data_type": data_type, "exception": str(e)},
            )

    def validate_data_quality(
        self,
        data: str | Path,
        data_type: str = "generic",
        quality_thresholds: dict[str, float] | None = None,
        **kwargs,
    ) -> ValidationResult:
        """数据质量验证适配所有validate_data_quality方法
        Args:
            data: 要验证的文件路径
            data_type: 数据类型标识
            quality_thresholds: 质量阈值配置
            **kwargs: 其他验证参数

        Returns:
            验证结果

        """
        try:
            # 使用现有的验证服务进行验证
            report = self._validation_service.validate_file(
                str(data),
                data_type,
                ValidationLevel.NORMAL,
                **kwargs,
            )

            # 将ValidationReport转换为ValidationResult
            return self._convert_validation_report(report)

        except Exception as e:
            self.logger.error(f"数据质量验证失败: {e}")
            return ValidationResult.create_invalid(
                errors=[f"质量验证过程异常: {e!s}"],
                context={"data_type": data_type, "exception": str(e)},
            )

    def validate_stock_data(self, data: str | Path, **kwargs) -> ValidationResult:
        """股票数据验证适配所有股票验证方法
        Args:
            data: 股票数据文件路径
            **kwargs: 其他验证参数

        Returns:
            验证结果

        """
        report = self._validation_service.validate_file(
            str(data), "stock", ValidationLevel.NORMAL, **kwargs
        )
        return self._convert_validation_report(report)

    def validate_fund_data(self, data: str | Path, **kwargs) -> ValidationResult:
        """基金数据验证适配所有基金验证方法
        Args:
            data: 基金数据文件路径
            **kwargs: 其他验证参数

        Returns:
            验证结果

        """
        report = self._validation_service.validate_file(
            str(data), "fund", ValidationLevel.NORMAL, **kwargs
        )
        return self._convert_validation_report(report)

    def validate_index_data(self, data: str | Path, **kwargs) -> ValidationResult:
        """指数数据验证适配所有指数验证方法
        Args:
            data: 指数数据文件路径
            **kwargs: 其他验证参数

        Returns:
            验证结果

        """
        report = self._validation_service.validate_file(
            str(data), "index", ValidationLevel.NORMAL, **kwargs
        )
        return self._convert_validation_report(report)

    def validate_file(
        self,
        file_path: str | Path,
        data_type: str = "generic",
        **kwargs,
    ) -> ValidationResult:
        """文件验证适配所有文件验证方法
        Args:
            file_path: 文件路径
            data_type: 数据类型标识
            **kwargs: 其他验证参数

        Returns:
            验证结果

        """
        report = self._validation_service.validate_file(
            str(file_path), data_type, ValidationLevel.NORMAL, **kwargs
        )
        return self._convert_validation_report(report)

    def validate_directory(
        self,
        directory_path: str | Path,
        data_type: str = "generic",
        **kwargs,
    ) -> ValidationResult:
        """目录结构验证适配所有目录验证方法
        Args:
            directory_path: 目录路径
            data_type: 数据类型标识
            **kwargs: 其他验证参数

        Returns:
            验证结果

        """
        report = self._validation_service.validate_directory(
            str(directory_path), data_type, ValidationLevel.NORMAL, **kwargs
        )
        return self._convert_validation_report(report)

    def get_validation_service(self) -> IUnifiedDataValidationService:
        """获取底层验证服务实例"""
        return self._validation_service

    def set_validation_service(self, service: IUnifiedDataValidationService) -> None:
        """设置验证服务实例"""
        self._validation_service = service
        self.logger.info("验证服务实例已更新")

    def _convert_validation_report(self, report) -> ValidationResult:
        """将ValidationReport转换为ValidationResult
        Args:
            report: ValidationReport对象

        Returns:
            ValidationResult对象

        """
        # 简单转换：如果报告中没有错误，则认为验证通过
        if hasattr(report, "error_files") and report.error_files > 0:
            errors = [f"验证失败，发现 {report.error_files} 个错误文件"]
            if hasattr(report, "issues"):
                error_messages = [
                    issue.message
                    for issue in report.issues
                    if hasattr(issue.level, "name") and issue.level.name == "ERROR"
                ]
                errors.extend(error_messages)
            return ValidationResult.create_invalid(
                errors=errors,
                context={"validation_report": str(report)},
            )
        return ValidationResult.create_valid(
            context={"validation_report": str(report)},
        )


# 全局验证服务适配器实例
validation_adapter = ValidationServiceAdapter()
