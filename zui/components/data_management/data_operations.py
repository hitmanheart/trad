"""数据操作子组件，替代DataManagementPage的render_data_operations方法
支持统一架构（qianyi-2迁移）
"""

from collections.abc import Mapping
from contextlib import nullcontext
from datetime import date
from typing import Protocol, cast

import streamlit as st

from share.types.ui_types import ComponentMetadata, RenderContext
from zui.base.ui_base import BaseUIComponent


class _StockDataQueryAdapter(Protocol):
    def query_stock_data(self, symbol: str) -> object: ...


class _RefreshDataManager(Protocol):
    def refresh_data(self, symbol: str) -> object: ...


class DataOperationsComponent(BaseUIComponent):
    """数据操作组件 - 提供数据管理相关的操作功能"""

    def __init__(self, metadata: ComponentMetadata | None = None) -> None:
        # 创建默认元数据（如果未提供）
        if metadata is None:
            metadata = ComponentMetadata(
                name="data_operations",
                display_name="数据操作",
                description="提供数据管理相关的操作功能，包括数据导入、导出、清理等",
                dependencies=["data_adapter", "refresh_manager"],
                version="1.0.0",
            )

        super().__init__(
            component_name="data_operations",
            metadata=metadata,
        )

        # 使用父类的logger属性，不需要重新赋值

    def _safe_columns(self, count: int) -> list[object]:
        """在非 Streamlit 环境下提供可迭代的列占位，避免打桩时解包异常。"""
        cols_raw = st.columns(count)
        cols_list: list[object] = (
            list(cols_raw)
            if isinstance(cols_raw, (list, tuple))
            else list(cols_raw)
            if hasattr(cols_raw, "__iter__")
            else []
        )
        if len(cols_list) < count:
            cols_list.extend([nullcontext()] * (count - len(cols_list)))
        return cols_list[:count]

    def _get_default_config(self) -> dict:
        """获取默认配置"""
        return {
            "component_name": "data_operations",
            "display_name": "数据操作",
            "description": "提供数据管理相关的操作功能，包括数据导入、导出、清理等",
            "version": "1.0.0",
        }

    def _initialize(self, **kwargs) -> None:
        """执行子类特定的初始化"""

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现"""

    def _on_config_updated(self, config_updates: dict) -> None:
        """配置更新回调"""

    def _perform_health_check(self) -> dict:
        """执行子类特定的健康检查"""
        return {"component_health": "ok"}

    def validate_dependencies(self) -> bool:
        """验证组件依赖"""
        try:
            # 使用统一架构的依赖验证
            return super().validate_dependencies()
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("依赖验证失败: %s", e)
            return False

    def render(self, context: RenderContext | None = None) -> dict[str, str]:
        """统一渲染接口"""
        if context is not None:
            return self._render_with_context(context)
        return self._render_legacy()

    def _render_with_context(self, context: RenderContext) -> dict[str, str]:
        """使用上下文渲染（统一架构）"""
        try:
            # 可以根据上下文信息调整渲染行为
            # RenderContext 可能被测试用例用 Mock 替代，这里做宽容取值，避免期望字符串却拿到 Mock 时报错
            page_name = None
            if hasattr(context, "page_name"):
                page_name = context.page_name
            elif isinstance(context, Mapping):
                page_name = context.get("page_name", None)
            page_name = page_name if isinstance(page_name, str) else "unknown"
            self.logger.info("使用上下文渲染数据操作组件: %s", page_name)
            self._render_data_operations()
            return {"status": "success", "component": "data_operations"}
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("上下文渲染失败: %s", e)
            st.error(f"数据操作组件渲染失败: {e}")
            return {"status": "error", "error": str(e)}

    def _render_legacy(self) -> dict[str, str]:
        """传统渲染方法（向后兼容）"""
        try:
            self._render_data_operations()
            return {"status": "success", "component": "data_operations"}
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("传统渲染失败: %s", e)
            st.error(f"数据操作组件渲染失败: {e}")
            return {"status": "error", "error": str(e)}

    def _render_data_operations(self):
        """渲染数据操作页面。"""
        st.subheader("🔧 数据操作管理")
        st.info("导入、导出、清理、批量操作当前未接入正式后端，已退出正式 UI。")
        st.markdown(
            "\n".join(
                [
                    "- 正式下载 / 回填：请走后台调度或对应工具脚本。",
                    "- 生产对齐验证：请走 `生产对齐回放` 页面或 `tools/run_production_aligned_replay.py`。",
                    "- 提醒：`生产对齐回放` 是研究/诊断入口，不会修改正式账户账本；正式账户重置请走 `交易计划` 页。",
                    "- 工具索引：请看 `工具总览` 页面或 `tools/readme-tools.md`。",
                ]
            )
        )
        st.caption("这样处理是为了避免页面出现‘点了也不会真正执行’的假按钮。")

    def _render_data_import(self):
        """渲染数据导入功能"""
        st.subheader("数据导入")

        # 导入类型选择
        import_type = st.selectbox(
            "选择导入类型",
            options=["股票数据", "基金数据", "指数数据", "新闻数据", "政策数据"],
            index=0,
        )

        # 文件上传
        uploaded_file = st.file_uploader(
            "选择要导入的文件",
            type=["csv", "xlsx", "json"],
            help="支持CSV、Excel和JSON格式",
        )

        if uploaded_file is not None:
            # 显示文件信息
            st.info(f"文件名: {uploaded_file.name}")
            st.info(f"文件大小: {uploaded_file.size} bytes")

            # 导入选项
            col1, col2 = self._safe_columns(2)

            with col1:
                overwrite_existing = st.checkbox("覆盖已存在的数据", value=False)
                validate_data = st.checkbox("导入前验证数据", value=True)

            with col2:
                batch_size = st.number_input(
                    "批处理大小",
                    min_value=100,
                    max_value=10000,
                    value=1000,
                )
                skip_errors = st.checkbox("跳过错误记录", value=True)

            # 导入按钮
            if st.button("开始导入", type="primary"):
                self._execute_data_import(
                    uploaded_file,
                    import_type,
                    overwrite_existing,
                    validate_data,
                    batch_size,
                    skip_errors,
                )
    def _execute_data_import(
            self,
            file: object,
            import_type: str,
            overwrite: bool,
            validate: bool,
            batch_size: int,
            skip_errors: bool,
        ) -> None:
            """执行数据导入（已移除演示/模拟实现）"""
            _ = (file, overwrite, validate, batch_size, skip_errors)
            st.error(
                f"数据导入未接入真实实现（已移除演示/模拟数据）。类型={import_type}。"
            )
            st.info("建议：通过 CLI/服务层实现真实导入后再启用此按钮。")
            return



    def _render_data_export(self):
        """渲染数据导出功能"""
        st.subheader("数据导出")

        # 导出类型选择
        export_type = st.selectbox(
            "选择导出类型",
            options=["股票数据", "基金数据", "指数数据", "新闻数据", "政策数据"],
            index=0,
        )

        # 时间范围选择
        col1, col2 = self._safe_columns(2)

        with col1:
            start_date = st.date_input("开始日期")

        with col2:
            end_date = st.date_input("结束日期")

        # 导出格式选择
        export_format = st.selectbox(
            "导出格式",
            options=["CSV", "Excel", "JSON", "Parquet"],
            index=0,
        )

        # 导出选项
        include_metadata = st.checkbox("包含元数据", value=True)
        compress_output = st.checkbox("压缩输出文件", value=False)

        # 导出按钮
        if st.button("开始导出", type="primary"):
            self._execute_data_export(
                export_type,
                start_date,
                end_date,
                export_format,
                include_metadata,
                compress_output,
            )
    def _execute_data_export(
            self,
            export_type: str,
            start_date: date,
            end_date: date,
            format_type: str,
            include_metadata: bool,
            compress: bool,
        ) -> None:
            """执行数据导出（已移除演示/模拟实现）"""
            _ = (start_date, end_date, format_type, include_metadata, compress)
            st.error(
                f"数据导出未接入真实实现（已移除演示/模拟数据）。类型={export_type}。"
            )
            st.info("建议：通过服务层导出接口/任务队列实现真实导出后再启用。")
            return



    def _render_data_cleanup(self):
        """渲染数据清理功能"""
        st.subheader("数据清理")

        # 清理类型选择
        cleanup_options = st.multiselect(
            "选择清理操作",
            options=[
                "删除重复数据",
                "清理异常值",
                "填充缺失值",
                "标准化格式",
                "删除过期数据",
            ],
            default=["删除重复数据"],
        )

        # 数据类型选择
        data_types = st.multiselect(
            "选择要清理的数据类型",
            options=["股票数据", "基金数据", "指数数据", "新闻数据", "政策数据"],
            default=["股票数据"],
        )

        # 清理参数
        if "删除过期数据" in cleanup_options:
            _ = st.number_input(
                "数据保留天数",
                min_value=1,
                max_value=3650,
                value=365,
            )

        if "填充缺失值" in cleanup_options:
            _ = st.selectbox(
                "缺失值填充方法",
                options=["前向填充", "后向填充", "均值填充", "中位数填充"],
                index=0,
            )

        # 预览模式
        preview_mode = st.checkbox("预览模式（不实际执行）", value=True)

        # 清理按钮
        if st.button("开始清理", type="primary"):
            self._execute_data_cleanup(
                cleanup_options=cleanup_options,
                data_types=data_types,
                preview_mode=preview_mode,
            )

    def _execute_data_cleanup(
        self,
        cleanup_options: list[str] | tuple[str, ...] | str | None = None,
        data_types: list[str] | tuple[str, ...] | str | None = None,
        preview_mode: bool = True,
        *,
        clean_temp_files: bool | None = None,
        reset_cache: bool | None = None,
        cleanup_logs: bool | None = None,
        archive_old_data: bool | None = None,
    ):
        """执行数据清理（当前为占位实现，避免 UI/测试抛异常）。

        业务语义未落地，保留占位提示，避免误导为已实现。
        """
        _ = (
            cleanup_options,
            data_types,
            preview_mode,
            clean_temp_files,
            reset_cache,
            cleanup_logs,
            archive_old_data,
        )
        st.warning("数据清理功能尚未接入生产实现（当前仅占位）。")
        st.info("建议：由后台任务/服务层提供真实清理能力后再启用 UI。")
        return



    def _render_batch_operations(self):
        """渲染批量操作功能"""
        st.subheader("批量操作")

        # 操作类型选择
        operation_type = st.selectbox(
            "选择批量操作类型",
            options=[
                "批量更新数据",
                "批量删除数据",
                "批量转换格式",
                "批量验证数据",
                "批量备份数据",
            ],
            index=0,
        )

        # 目标选择
        if operation_type in ["批量更新数据", "批量删除数据"]:
            # 股票代码输入
            symbols_input = st.text_area(
                "股票代码列表（每行一个或逗号分隔）",
                placeholder="例如：000001.SZ\n000002.SZ\n或者：000001.SZ,000002.SZ",
                height=100,
            )

            # 解析股票代码
            symbols = []
            if symbols_input.strip():
                raw_symbols = symbols_input.replace("\n", ",").split(",")
                symbols = [s.strip().upper() for s in raw_symbols if s.strip()]

            if symbols:
                st.info(f"将处理 {len(symbols)} 只股票")

        # 操作参数
        if operation_type == "批量转换格式":
            source_format = st.selectbox("源格式", ["CSV", "Excel", "JSON"])
            target_format = st.selectbox("目标格式", ["CSV", "Excel", "JSON", "Parquet"])

        # 安全选项
        create_backup = st.checkbox("操作前创建备份", value=True)
        confirm_operation = st.checkbox("我确认要执行此批量操作", value=False)

        # 执行按钮
        if st.button("执行批量操作", type="primary", disabled=not confirm_operation):
            self._execute_batch_operation(operation_type, symbols if "symbols" in locals() else [])
    def _execute_batch_operation(self, operation_type: str, symbols: list[str]):
            """执行批量操作（已移除演示/模拟实现）"""
            _ = symbols
            st.error(
                f"批量操作未接入真实实现（已移除演示/模拟数据）。操作={operation_type}。"
            )
            st.info("建议：通过统一下载/更新队列触发真实任务后再启用。")
            return



    def _query_single_stock(self, symbol: str) -> None:
        """查询单只股票的基础信息（用于 E2E/统一契约）"""
        try:
            data_adapter = self.get_service("data_adapter")
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            st.error(f"未找到数据适配器: {e}")
            return

        try:
            with st.spinner(f"正在查询 {symbol} ..."):
                if not callable(getattr(data_adapter, "query_stock_data", None)):
                    st.error("数据适配器未提供 query_stock_data 接口")
                    return
                query_adapter = cast(_StockDataQueryAdapter, data_adapter)
                result = query_adapter.query_stock_data(symbol)

            if result:
                st.success(f"查询成功: {symbol}")
                st.json(result)
                # 可选刷新通知
                refresh_mgr = self._services.get("refresh_manager")
                if refresh_mgr and callable(getattr(refresh_mgr, "refresh_data", None)):
                    refresh_data_manager = cast(_RefreshDataManager, refresh_mgr)
                    try:
                        refresh_data_manager.refresh_data(symbol)
                    except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
                        pass
            else:
                st.info(f"未找到 {symbol} 的数据")
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            st.error(f"查询失败: {e}")
