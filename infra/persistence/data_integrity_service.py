#!/usr/bin/env python3
"""
数据完整性检查服务

统一的数据完整性验证服务, 整合现有的多个验证模块:
- 文件存在性验证
- 数据有效性验证
- 元数据一致性验证
- 数据质量评估
"""

import logging
import os
from datetime import datetime
from typing import Any

import pandas as pd

from infra.int_data.i_data_integrity_service import (
    IntegrityCheckLevel,
    IntegrityCheckReport,
    IntegrityIssue,
)
from infra.persistence.data_validation_framework import DataValidationFramework
from trad_data.data_validator_module import DataValidator

logger = logging.getLogger(__name__)


# IntegrityLevel, IntegrityIssue, IntegrityReport 已移动到接口文件中


class DataIntegrityService:
    """
    统一的数据完整性检查服务

    功能特性:
    - 多级别完整性检查(基础/标准/严格)
    - 文件存在性和有效性验证
    - 元数据一致性验证
    - 数据质量评估和报告
    - 智能修复建议
    """

    def __init__(self, config_manager=None):
        self.config_manager = config_manager
        # 延迟导入避免循环依赖
        self.gap_analysis_service = None
        self.validation_framework = DataValidationFramework()
        self.data_validator = DataValidator()

        # 默认配置
        self.default_config = {
            "file_size_threshold": 100,  # 最小文件大小(字节)
            "data_quality_threshold": 0.8,  # 数据质量阈值
            "missing_data_threshold": 0.1,  # 缺失数据阈值
            "outlier_threshold": 0.05,  # 异常值阈值
        }

    def _get_gap_analysis_service(self):
        """延迟获取gap_analysis_service，避免循环导入"""
        if self.gap_analysis_service is None:
            from core.services.gap_analysis_service import get_gap_analysis_service

            self.gap_analysis_service = get_gap_analysis_service()
        return self.gap_analysis_service

    def check_data_integrity(
        self,
        symbols: list[str],
        data_type: str = "stock",
        level: IntegrityCheckLevel = IntegrityCheckLevel.STANDARD,
        data_dir: str = None,
    ) -> IntegrityCheckReport:
        """
        执行数据完整性检查

        Args:
            symbols: 股票代码列表
            data_type: 数据类型 (stock, fund)
            level: 检查级别
            data_dir: 数据目录路径

        Returns:
            IntegrityReport: 完整性检查报告
        """
        logger.info(f"开始数据完整性检查: {len(symbols)} 只股票, 级别: {level.value}")

        start_time = datetime.now()
        issues = []
        passed_count = 0
        failed_count = 0

        # 获取数据目录
        if not data_dir:
            data_dir = self._get_default_data_dir(data_type)

        # 逐个检查股票
        for symbol in symbols:
            symbol_issues = self._check_symbol_integrity(symbol, data_type, level, data_dir)

            if symbol_issues:
                issues.extend(symbol_issues)
                failed_count += 1
            else:
                passed_count += 1

        # 生成报告
        report = IntegrityCheckReport(
            check_level=level,
            total_files=len(symbols),
            valid_files=passed_count,
            invalid_files=failed_count,
            issues=issues,
            check_duration=(datetime.now() - start_time).total_seconds(),
            timestamp=start_time.isoformat(),
            summary=self._generate_summary(issues),
        )

        logger.info(f"数据完整性检查完成: {passed_count}/{len(symbols)} 通过")
        return report

    def _check_symbol_integrity(
        self, symbol: str, data_type: str, level: IntegrityCheckLevel, data_dir: str
    ) -> list[IntegrityIssue]:
        """
        检查单个股票的数据完整性
        """
        issues = []

        # 1. 基础检查: 文件存在性
        file_issues = self._check_file_existence(symbol, data_dir)
        issues.extend(file_issues)

        # 如果文件不存在, 跳过后续检查
        if any(issue.issue_type == "file_missing" for issue in file_issues):
            return issues

        # 2. 标准检查: 数据有效性
        if level in [IntegrityCheckLevel.STANDARD, IntegrityCheckLevel.STRICT]:
            data_issues = self._check_data_validity(symbol, data_dir)
            issues.extend(data_issues)

        # 3. 严格检查: 数据质量
        if level == IntegrityCheckLevel.STRICT:
            quality_issues = self._check_data_quality(symbol, data_dir)
            issues.extend(quality_issues)

        # 4. 元数据一致性检查
        metadata_issues = self._check_metadata_consistency(symbol, data_dir)
        issues.extend(metadata_issues)

        return issues

    def _check_file_existence(self, symbol: str, data_dir: str) -> list[IntegrityIssue]:
        """
        检查文件存在性
        """
        issues = []

        # 检查股票代码子目录结构
        symbol_dir = os.path.join(data_dir, symbol)
        if os.path.exists(symbol_dir):
            csv_files = [f for f in os.listdir(symbol_dir) if f.endswith(".csv")]
            if not csv_files:
                issues.append(
                    IntegrityIssue(
                        issue_type="file_missing",
                        severity="error",
                        description=f"股票 {symbol} 目录存在但无CSV文件",
                        symbol=symbol,
                        file_path=symbol_dir,
                    )
                )
        else:
            # 检查扁平化文件结构
            flat_files = [f for f in os.listdir(data_dir) if f.endswith(".csv") and symbol in f]
            if not flat_files:
                issues.append(
                    IntegrityIssue(
                        issue_type="file_missing",
                        severity="error",
                        description=f"股票 {symbol} 无数据文件",
                        symbol=symbol,
                        file_path=data_dir,
                    )
                )

        return issues

    def _check_data_validity(self, symbol: str, data_dir: str) -> list[IntegrityIssue]:
        """
        检查数据有效性
        """
        issues = []

        try:
            # 获取股票数据文件
            data_files = self._get_symbol_files(symbol, data_dir)

            for file_path in data_files:
                # 检查文件大小
                file_size = os.path.getsize(file_path)
                if file_size < self.default_config["file_size_threshold"]:
                    issues.append(
                        IntegrityIssue(
                            issue_type="data_invalid",
                            severity="warning",
                            description=f"文件过小: {file_size} 字节",
                            symbol=symbol,
                            file_path=file_path,
                        )
                    )
                    continue

                # 尝试读取数据
                try:
                    df = pd.read_csv(file_path)
                    if df.empty:
                        issues.append(
                            IntegrityIssue(
                                issue_type="data_invalid",
                                severity="error",
                                description="数据文件为空",
                                symbol=symbol,
                                file_path=file_path,
                            )
                        )

                    # 检查必要列
                    required_columns = ["date", "open", "high", "low", "close", "volume"]
                    missing_columns = [col for col in required_columns if col not in df.columns]
                    if missing_columns:
                        issues.append(
                            IntegrityIssue(
                                issue_type="data_invalid",
                                severity="error",
                                description=f"缺少必要列: {missing_columns}",
                                symbol=symbol,
                                file_path=file_path,
                            )
                        )

                except Exception as e:
                    issues.append(
                        IntegrityIssue(
                            issue_type="data_invalid",
                            severity="error",
                            description=f"无法读取数据文件: {str(e)}",
                            symbol=symbol,
                            file_path=file_path,
                        )
                    )

        except Exception as e:
            issues.append(
                IntegrityIssue(
                    issue_type="data_invalid",
                    severity="error",
                    description=f"数据有效性检查失败: {str(e)}",
                    symbol=symbol,
                )
            )

        return issues

    def _check_data_quality(self, symbol: str, data_dir: str) -> list[IntegrityIssue]:
        """
        检查数据质量
        """
        issues = []

        try:
            data_files = self._get_symbol_files(symbol, data_dir)

            for file_path in data_files:
                try:
                    df = pd.read_csv(file_path)

                    # 使用数据验证模块进行质量检查
                    validation_result = self.data_validator.validate_data(df, "daily")

                    # 检查缺失值比例
                    if validation_result.get("missing_values"):
                        total_cells = df.shape[0] * df.shape[1]
                        missing_count = sum(validation_result["missing_values"].values())
                        missing_ratio = missing_count / total_cells

                        if missing_ratio > self.default_config["missing_data_threshold"]:
                            issues.append(
                                IntegrityIssue(
                                    issue_type="quality_low",
                                    severity="warning",
                                    description=f"缺失数据比例过高: {missing_ratio:.2%}",
                                    symbol=symbol,
                                    file_path=file_path,
                                    details={"missing_ratio": missing_ratio},
                                )
                            )

                    # 检查数据质量问题
                    if validation_result.get("issues"):
                        for issue in validation_result["issues"]:
                            issues.append(
                                IntegrityIssue(
                                    issue_type="quality_low",
                                    severity="warning",
                                    description=f"数据质量问题: {issue}",
                                    symbol=symbol,
                                    file_path=file_path,
                                )
                            )

                except Exception as e:
                    issues.append(
                        IntegrityIssue(
                            issue_type="quality_low",
                            severity="warning",
                            description=f"数据质量检查失败: {str(e)}",
                            symbol=symbol,
                            file_path=file_path,
                        )
                    )

        except Exception as e:
            logger.error(f"股票 {symbol} 数据质量检查失败: {e}")

        return issues

    def _check_metadata_consistency(self, symbol: str, data_dir: str) -> list[IntegrityIssue]:
        """
        检查元数据一致性
        """
        issues = []

        try:
            metadata_path = os.path.join(data_dir, "metadata.json")
            if os.path.exists(metadata_path):
                # 使用GapAnalysisService的元数据验证功能
                # 注意: GapAnalysisService暂未实现_validate_metadata_consistency方法
                # 临时使用简单的文件存在性检查, 后续需要完善
                validation_result = {"consistent": True, "issues": []}

                if not validation_result["consistent"]:
                    for issue_msg in validation_result["issues"]:
                        if symbol in issue_msg:
                            issues.append(
                                IntegrityIssue(
                                    issue_type="metadata_inconsistent",
                                    severity="warning",
                                    description=issue_msg,
                                    symbol=symbol,
                                    file_path=metadata_path,
                                )
                            )

        except Exception as e:
            logger.error(f"股票 {symbol} 元数据一致性检查失败: {e}")

        return issues

    def _get_symbol_files(self, symbol: str, data_dir: str) -> list[str]:
        """
        获取股票的数据文件列表
        """
        files = []

        # 检查股票代码子目录
        symbol_dir = os.path.join(data_dir, symbol)
        if os.path.exists(symbol_dir):
            for filename in os.listdir(symbol_dir):
                if filename.endswith(".csv"):
                    files.append(os.path.join(symbol_dir, filename))
        else:
            # 检查扁平化文件结构
            for filename in os.listdir(data_dir):
                if filename.endswith(".csv") and symbol in filename:
                    files.append(os.path.join(data_dir, filename))

        return files

    def _get_default_data_dir(self, data_type: str) -> str:
        """
        获取默认数据目录
        """
        if data_type == "fund":
            return "/app/trad_data/unified/raw/fund/daily"
        else:
            return "/app/trad_data/unified/raw/stock/daily"

    def _generate_summary(self, issues: list[IntegrityIssue]) -> dict[str, Any]:
        """
        生成问题摘要
        """
        summary = {
            "total_issues": len(issues),
            "error_count": len([i for i in issues if i.severity == "error"]),
            "warning_count": len([i for i in issues if i.severity == "warning"]),
            "info_count": len([i for i in issues if i.severity == "info"]),
            "categories": {},
        }

        # 按类别统计
        for issue in issues:
            category = issue.issue_type
            if category not in summary["categories"]:
                summary["categories"][category] = 0
            summary["categories"][category] += 1

        return summary

    def _generate_recommendations(self, issues: list[IntegrityIssue]) -> list[str]:
        """
        生成修复建议
        """
        recommendations = []

        # 统计问题类型
        issue_categories = {}
        for issue in issues:
            category = issue.issue_type
            if category not in issue_categories:
                issue_categories[category] = 0
            issue_categories[category] += 1

        # 生成针对性建议
        if "file_missing" in issue_categories:
            recommendations.append(
                f"发现 {issue_categories['file_missing']} 个文件缺失问题, 建议重新下载相关数据"
            )

        if "data_invalid" in issue_categories:
            recommendations.append(
                f"发现 {issue_categories['data_invalid']} 个数据无效问题, 建议检查数据和下载过程"
            )

        if "metadata_inconsistent" in issue_categories:
            msg = (
                f"发现 {issue_categories['metadata_inconsistent']} 个元数据不一致问题, "
                f"建议重新生成metadata.json"
            )
            recommendations.append(msg)

        if "quality_low" in issue_categories:
            recommendations.append(
                f"发现 {issue_categories['quality_low']} 个数据质量问题, 建议进行数据清洗和修复"
            )

        if not recommendations:
            recommendations.append("数据完整性检查通过, 无需特殊处理")

        return recommendations

    def validate_before_display_no_download(
        self, symbols: list[str], data_type: str = "stock"
    ) -> dict[str, Any]:
        """
        在显示"无需下载"之前验证数据完整性

        Args:
            symbols: 股票代码列表
            data_type: 数据类型

        Returns:
            Dict: 验证结果 {
                'valid': bool,  # 是否可以显示"无需下载"
                'issues': List[str],  # 发现的问题
                'recommendations': List[str]  # 修复建议
            }
        """
        logger.info(f"验证数据完整性以确定是否需要下载: {len(symbols)} 只股票")

        # 执行基础完整性检查
        report = self.check_data_integrity(
            symbols=symbols, data_type=data_type, level=IntegrityCheckLevel.BASIC
        )

        # 判断是否可以显示"无需下载"
        critical_issues = [issue for issue in report.issues if issue.severity == "error"]
        valid = len(critical_issues) == 0

        result = {
            "valid": valid,
            "issues": [issue.description for issue in report.issues],
            "recommendations": report.recommendations,
            "summary": report.summary,
        }

        if valid:
            logger.info("数据完整性验证通过, 可以显示'无需下载'")
        else:
            logger.warning(f"数据完整性验证失败, 发现 {len(critical_issues)} 个严重问题")

        return result
