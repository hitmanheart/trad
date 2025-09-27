"""
数据统计子组件
迁移自DataManagementPage的_render_data_statistics方法
"""

import json
import os
from datetime import datetime
from typing import Any

import streamlit as st

from contracts.ui_components import ComponentMetadata, RenderContext, SubPageComponent


class DataStatisticsComponent(SubPageComponent):
    """数据统计组件 - 包含数据统计、完整性验证和质量检查功能"""
    
    def __init__(self, context: RenderContext = None):
        metadata = ComponentMetadata(
            name="data_statistics",
            display_name="数据统计",
            description="数据统计分析，包含文件统计、完整性验证和质量检查功能",
            version="1.0.0",
            dependencies=["config_manager", "logger"]
        )
        super().__init__(metadata)
        
        # 从上下文注入服务
        if context and context.session_data:
            for service_name in ["config_manager", "logger"]:
                if service_name in context.session_data:
                    self.inject_service(service_name, context.session_data[service_name])
    
    def validate_dependencies(self) -> bool:
        """验证组件依赖是否满足"""
        try:
            # 检查必需的服务是否可用
            required_services = ["config_manager"]
            for service_name in required_services:
                if service_name not in self._services:
                    return False
            return True
        except Exception:
            return False
    
    def render(self, context: RenderContext) -> None:
        """渲染数据统计组件"""
        try:
            self._render_data_statistics()
        except Exception as e:
            st.error(f"数据统计组件渲染失败: {e}")
    
    def _render_data_statistics(self):
        """渲染数据统计"""
        st.subheader("📊 数据统计")

        # 基本统计信息
        col1, col2 = st.columns(2)

        with col1:
            # 统计各类数据文件数量
            data_dir = getattr(self, "data_dir", "/app/data")
            
            stock_count = self._count_files_in_subdirs(os.path.join(data_dir, "stock"))
            news_count = self._count_files_in_subdirs(os.path.join(data_dir, "news"))
            
            st.metric("股票数据文件", stock_count)
            st.metric("新闻数据文件", news_count)

        with col2:
            policy_count = self._count_files_in_subdirs(os.path.join(data_dir, "policy"))
            fund_count = self._count_files_in_subdirs(os.path.join(data_dir, "fund"))
            
            st.metric("政策数据文件", policy_count)
            st.metric("基金数据文件", fund_count)

        # 刷新统计按钮
        if st.button("刷新统计", key="refresh_statistics"):
            st.success("统计信息已刷新")
            st.experimental_rerun()

        # 数据验证功能区域
        st.divider()
        
        # 创建标签页
        tab1, tab2 = st.tabs(["🔍 数据完整性验证", "📈 数据质量检查"])
        
        with tab1:
            self._render_data_integrity_validation()
        
        with tab2:
            self._render_data_quality_check()

    def _render_data_integrity_validation(self):
        """渲染数据完整性验证"""
        st.subheader("📊 数据完整性验证")

        # 创建两列布局
        col1, col2 = st.columns([2, 1])

        with col1:
            # 股票代码输入
            symbols_input = st.text_area(
                "股票代码 (每行一个或用逗号分隔)",
                placeholder="例如：000001.SZ\n000002.SZ\n或 000001.SZ,000002.SZ",
                height=100,
            )

            # 解析股票代码
            symbols = []
            if symbols_input.strip():
                # 支持换行符和逗号分隔
                raw_symbols = symbols_input.replace("\n", ",").split(",")
                symbols = [s.strip().upper() for s in raw_symbols if s.strip()]

        with col2:
            # 验证级别选择
            integrity_level = st.selectbox(
                "验证级别",
                options=["BASIC", "STANDARD", "COMPREHENSIVE"],
                index=1,
                help="BASIC: 基础检查\nSTANDARD: 标准检查\nCOMPREHENSIVE: 全面检查",
            )

            # 数据类型选择
            try:
                from core.config.unified_data_type_manager import unified_data_type_manager
                from trad_data.data_type_definitions import DataType

                # 获取可用的数据类型选项
                available_types = [DataType.STOCK, DataType.FUND_DATA]
                type_options = {
                    dt: unified_data_type_manager.get_display_name(dt) for dt in available_types
                }

                selected_data_type = st.selectbox(
                    "数据类型",
                    options=list(type_options.keys()),
                    format_func=lambda x: type_options[x],
                    index=0,
                )

                # 转换为catalog字符串格式（用于后续处理）
                data_type = unified_data_type_manager.get_catalog_string(selected_data_type)
            except ImportError:
                st.warning("数据类型管理器不可用，使用默认设置")
                data_type = "stock"

            # 验证按钮
            validate_btn = st.button("🔍 开始验证", type="primary", disabled=len(symbols) == 0)

        # 显示解析的股票代码
        if symbols:
            st.info(
                f"将验证 {len(symbols)} 只股票: "
                f"{', '.join(symbols[:5])}{'...' if len(symbols) > 5 else ''}"
            )

        # 执行验证
        if validate_btn and symbols:
            self._execute_integrity_validation(symbols, integrity_level, data_type)

    def _execute_integrity_validation(
        self, 
        symbols: list[str], 
        integrity_level: str, 
        data_type: str
    ):
        """执行完整性验证"""
        try:
            # 导入数据完整性服务
            from infra.int_data.i_data_integrity_service import (
                IntegrityCheckLevel as IntegrityLevel,
            )
            from infra.persistence.data_integrity_service import DataIntegrityService

            # 创建完整性服务实例
            config_manager = self.get_service("config_manager")
            integrity_service = DataIntegrityService(config_manager)

            # 转换验证级别
            level_map = {
                "BASIC": IntegrityLevel.BASIC,
                "STANDARD": IntegrityLevel.STANDARD,
                "COMPREHENSIVE": IntegrityLevel.STRICT,  # 使用STRICT替代COMPREHENSIVE
            }
            level = level_map[integrity_level]

            # 显示进度
            progress_bar = st.progress(0)
            status_text = st.empty()

            status_text.text(f"正在验证 {len(symbols)} 只股票的数据完整性...")
            progress_bar.progress(0.1)

            # 执行完整性检查
            report = integrity_service.check_data_integrity(
                symbols=symbols, level=level, data_type=data_type
            )

            progress_bar.progress(1.0)
            status_text.text("验证完成")

            # 显示验证结果
            self._display_integrity_results(report, integrity_level, data_type)

        except Exception as e:
            st.error(f"数据完整性验证失败: {str(e)}")
            logger = self.get_service("logger")
            if logger:
                logger.error(f"数据完整性验证失败: {e}", exc_info=True)

    def _display_integrity_results(self, report, integrity_level: str, data_type: str):
        """显示完整性验证结果"""
        st.success("✅ 数据完整性验证完成")

        # 创建结果展示区域
        result_col1, result_col2 = st.columns([1, 1])

        with result_col1:
            # 总体统计
            st.metric("验证股票数", report.total_symbols)
            st.metric("通过验证", report.passed_symbols, delta=None)
            st.metric(
                "验证失败",
                report.failed_symbols,
                delta=None if report.failed_symbols == 0 else -report.failed_symbols,
            )

        with result_col2:
            # 问题统计
            if report.summary:
                st.metric("发现问题", report.summary.get("total_issues", 0))
                st.metric("严重错误", report.summary.get("error_count", 0))
                st.metric("警告信息", report.summary.get("warning_count", 0))

        # 详细问题列表
        if report.issues:
            st.subheader("🔍 发现的问题")

            # 按严重程度分组显示
            error_issues = [i for i in report.issues if i.level == "error"]
            warning_issues = [i for i in report.issues if i.level == "warning"]
            info_issues = [i for i in report.issues if i.level == "info"]

            if error_issues:
                st.error(f"❌ 严重错误 ({len(error_issues)}个)")
                for issue in error_issues:
                    st.write(f"• **{issue.symbol}**: {issue.message}")

            if warning_issues:
                st.warning(f"⚠️ 警告信息 ({len(warning_issues)}个)")
                for issue in warning_issues:
                    st.write(f"• **{issue.symbol}**: {issue.message}")

            if info_issues:
                st.info(f"ℹ️ 提示信息 ({len(info_issues)}个)")
                for issue in info_issues:
                    st.write(f"• **{issue.symbol}**: {issue.message}")
        else:
            st.success("🎉 所有数据都通过了完整性验证！")

        # 修复建议
        if report.recommendations:
            st.subheader("💡 修复建议")
            for i, recommendation in enumerate(report.recommendations, 1):
                st.write(f"{i}. {recommendation}")

        # 详细报告下载
        if st.button("📥 下载详细报告"):
            self._generate_integrity_report(report, integrity_level, data_type)

    def _generate_integrity_report(self, report, integrity_level: str, data_type: str):
        """生成完整性验证报告"""
        # 生成报告数据
        report_data = {
            "timestamp": datetime.now().isoformat(),
            "validation_level": integrity_level,
            "data_type": data_type,
            "total_symbols": report.total_symbols,
            "passed_symbols": report.passed_symbols,
            "failed_symbols": report.failed_symbols,
            "summary": report.summary,
            "issues": [
                {
                    "level": issue.level,
                    "category": issue.category,
                    "symbol": issue.symbol,
                    "message": issue.message,
                }
                for issue in report.issues
            ],
            "recommendations": report.recommendations,
        }

        # 提供下载
        st.download_button(
            label="下载JSON报告",
            data=json.dumps(report_data, ensure_ascii=False, indent=2),
            file_name=f"data_integrity_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
            mime="application/json",
        )

    def _render_data_quality_check(self):
        """渲染数据质量检查"""
        st.subheader("📈 数据质量检查")

        # 创建两列布局
        col1, col2 = st.columns([2, 1])

        with col1:
            # 股票代码输入
            symbols_input = st.text_area(
                "股票代码 (每行一个或用逗号分隔)",
                placeholder="例如：000001.SZ\n000002.SZ\n或 000001.SZ,000002.SZ",
                height=80,
            )

            # 解析股票代码
            symbols = []
            if symbols_input.strip():
                raw_symbols = symbols_input.replace("\n", ",").split(",")
                symbols = [s.strip().upper() for s in raw_symbols if s.strip()]

        with col2:
            # 质量检查选项
            check_missing_data = st.checkbox("检查缺失数据", value=True)
            check_outliers = st.checkbox("检查异常值", value=True)
            check_duplicates = st.checkbox("检查重复数据", value=True)

            # 检查按钮
            check_btn = st.button("🔍 开始检查", type="primary", disabled=len(symbols) == 0)

        # 显示解析的股票代码
        if symbols:
            st.info(
                f"将检查 {len(symbols)} 只股票的数据质量: "
                f"{', '.join(symbols[:5])}{'...' if len(symbols) > 5 else ''}"
            )

        # 执行质量检查
        if check_btn and symbols:
            self._execute_quality_check(
                symbols, 
                check_missing_data, 
                check_outliers, 
                check_duplicates
            )

    def _execute_quality_check(
        self, 
        symbols: list[str], 
        check_missing: bool, 
        check_outliers: bool, 
        check_duplicates: bool
    ):
        """执行数据质量检查"""
        try:
            # 导入数据验证框架
            from infra.persistence.data_validation_framework import DataValidationFramework

            # 创建验证框架实例
            config_manager = self.get_service("config_manager")
            validation_framework = DataValidationFramework(config_manager)

            # 显示进度
            progress_bar = st.progress(0)
            status_text = st.empty()

            quality_results = []

            for i, symbol in enumerate(symbols):
                status_text.text(f"正在检查 {symbol} 的数据质量...")
                progress_bar.progress((i + 1) / len(symbols))

                try:
                    # 执行数据质量检查
                    result = validation_framework.validate_data_quality(
                        symbol=symbol,
                        check_missing=check_missing,
                        check_outliers=check_outliers,
                        check_duplicates=check_duplicates,
                    )

                    quality_results.append(
                        {"symbol": symbol, "status": "success", "result": result}
                    )

                except Exception as e:
                    quality_results.append(
                        {"symbol": symbol, "status": "error", "error": str(e)}
                    )

            status_text.text("质量检查完成")

            # 显示检查结果
            self._display_quality_results(quality_results)

        except Exception as e:
            st.error(f"数据质量检查失败: {str(e)}")
            logger = self.get_service("logger")
            if logger:
                logger.error(f"数据质量检查失败: {e}", exc_info=True)

    def _display_quality_results(self, quality_results: list[dict[str, Any]]):
        """显示质量检查结果"""
        st.success("✅ 数据质量检查完成")

        # 统计结果
        success_count = len([r for r in quality_results if r["status"] == "success"])
        error_count = len([r for r in quality_results if r["status"] == "error"])

        col1, col2 = st.columns(2)
        with col1:
            st.metric("检查成功", success_count)
        with col2:
            st.metric("检查失败", error_count)

        # 显示详细结果
        for result in quality_results:
            if result["status"] == "success":
                with st.expander(f"✅ {result['symbol']} - 质量检查结果"):
                    quality_data = result["result"]
                    
                    # 显示质量评分
                    if "quality_score" in quality_data:
                        score = quality_data["quality_score"]
                        if score >= 0.8:
                            st.success(f"质量评分: {score:.2f} (优秀)")
                        elif score >= 0.6:
                            st.warning(f"质量评分: {score:.2f} (良好)")
                        else:
                            st.error(f"质量评分: {score:.2f} (需改善)")
                    
                    # 显示具体问题
                    if "issues" in quality_data and quality_data["issues"]:
                        st.write("发现的问题:")
                        for issue in quality_data["issues"]:
                            st.write(f"• {issue}")
                    else:
                        st.success("未发现数据质量问题")
            
            elif result["status"] == "error":
                with st.expander(f"❌ {result['symbol']} - 检查失败"):
                    st.error(f"错误: {result['error']}")

    def _count_files_in_subdirs(self, directory: str) -> int:
        """统计子目录中的文件数量"""
        try:
            count = 0
            if os.path.exists(directory):
                for _root, _dirs, files in os.walk(directory):
                    count += len(files)
            return count
        except Exception:
            return 0