"""数据统计子组件，替代DataManagementPage的render_data_statistics方法
已迁移到统一UI组件架构，支持依赖注入和上下文渲染
"""

from contextlib import AbstractContextManager, nullcontext
from typing import cast

import pandas as pd
import streamlit as st

from share.types.ui_types import ComponentMetadata, RenderContext
from zui.base.ui_base import BaseUIComponent
from zui.services.catalog_cache import get_catalog_ui_model

JsonDict = dict[str, object]
JsonList = list[object]


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _list_or_empty(value: object) -> JsonList:
    return list(value) if isinstance(value, list) else []


def _number_or_zero(value: object) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value))
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _metric_text(value: object, *, default: str = "0") -> str:
    text = str(value or "").strip()
    return text or default


class DataStatisticsComponent(BaseUIComponent):
    """数据统计组件 - 显示详细的数据统计信息"""

    def __init__(self, metadata: ComponentMetadata | None = None) -> None:
        # 创建默认元数据
        if metadata is None:
            metadata = ComponentMetadata(
                name="data_statistics",
                display_name="数据统计",
                description="显示详细的数据统计信息，包括数据覆盖、类型分布等",
                version="1.0.0",
                dependencies=["catalog_ui_service"],
            )

        super().__init__(metadata=metadata)

        # 使用父类的logger属性，不需要重新赋值

    def _safe_tabs(self, count: int) -> list[AbstractContextManager[object]]:
        """在打桩环境下提供可迭代的标签占位，避免解包错误。"""
        tabs_raw = st.tabs(
            [
                "📊 数据覆盖统计",
                "📋 数据类型分布",
                "🏢 基金类型统计",
                "📅 时间范围分析",
            ]
        )
        tabs_list: list[object] = (
            list(tabs_raw)
            if isinstance(tabs_raw, (list, tuple))
            else list(tabs_raw)
            if hasattr(tabs_raw, "__iter__")
            else []
        )
        if len(tabs_list) < count:
            tabs_list.extend([nullcontext()] * (count - len(tabs_list)))
        # 确保每个 tab 都可用作上下文管理器
        normalized: list[AbstractContextManager[object]] = []
        for idx in range(count):
            tab = tabs_list[idx] if idx < len(tabs_list) else nullcontext()
            if hasattr(tab, "__enter__") and hasattr(tab, "__exit__"):
                normalized.append(cast(AbstractContextManager[object], tab))
            else:
                normalized.append(nullcontext())
        return normalized

    def _get_default_config(self) -> dict[str, str]:
        """获取默认配置"""
        return {
            "component_name": "data_statistics",
            "display_name": "数据统计",
            "description": "显示详细的数据统计信息，包括数据覆盖、类型分布等",
            "version": "1.0.0",
        }

    def _initialize(self, **kwargs: object) -> None:
        """执行子类特定的初始化"""

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现"""

    def _on_config_updated(self, config_updates: JsonDict) -> None:
        """配置更新回调"""

    def _perform_health_check(self) -> dict[str, str]:
        """执行子类特定的健康检查"""
        return {"component_health": "ok"}

    def validate_dependencies(self) -> bool:
        """验证组件依赖是否满足"""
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
            page_name = getattr(context, "page_name", None) or getattr(context, "get", lambda *a, **k: None)("page_name", None) or "unknown"
            self.logger.info("使用上下文渲染数据统计组件: %s", page_name)
            self._render_data_statistics()
            return {"status": "success", "component": "data_statistics"}
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("上下文渲染失败: %s", e)
            st.error(f"数据统计组件渲染失败: {e}")
            return {"status": "error", "error": str(e)}

    def _render_legacy(self) -> dict[str, str]:
        """传统渲染方法（向后兼容）"""
        try:
            self._render_data_statistics()
            return {"status": "success", "component": "data_statistics"}
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("传统渲染失败: %s", e)
            st.error(f"数据统计组件渲染失败: {e}")
            return {"status": "error", "error": str(e)}

    def _render_data_statistics(self) -> None:
        """渲染数据统计页面"""
        st.subheader("📈 数据统计分析")

        # 获取数据模型（优先使用注入服务，避免依赖容器）
        data_model: JsonDict | None = None
        try:
            catalog_service = self.get_service("catalog_ui_service")
            if hasattr(catalog_service, "get_ui_data_model"):
                raw_model = catalog_service.get_ui_data_model(include_detailed_coverage=True)
                data_model = _dict_or_empty(raw_model) if isinstance(raw_model, dict) else None
            elif hasattr(catalog_service, "get_catalog_data"):
                raw_model = catalog_service.get_catalog_data()
                data_model = _dict_or_empty(raw_model) if isinstance(raw_model, dict) else None
        except (KeyError, RuntimeError, TypeError, ValueError, AttributeError):
            data_model = None

        if data_model is None:
            raw_model = get_catalog_ui_model(include_detailed=True)
            data_model = _dict_or_empty(raw_model) if isinstance(raw_model, dict) else None

        if not data_model:
            st.warning("暂无数据统计信息")
            return

        # 创建标签页
        tab1, tab2, tab3, tab4 = self._safe_tabs(4)

        with tab1:
            self._render_data_coverage_stats(data_model)

        with tab2:
            self._render_data_type_distribution(data_model)

        with tab3:
            self._render_fund_type_statistics(data_model)

        with tab4:
            self._render_time_range_analysis(data_model)

    def _render_data_coverage_stats(self, data_model: JsonDict) -> None:
        """渲染数据覆盖统计"""
        st.subheader("数据覆盖情况")

        try:
            coverage_info = _dict_or_empty(data_model.get("data_coverage"))

            if not coverage_info:
                st.info("暂无数据覆盖信息")
                return

            # 显示覆盖率指标
            col1, col2, col3, col4 = st.columns(4)

            with col1:
                total_funds = coverage_info.get("total_funds", 0)
                st.metric("基金总数", _metric_text(total_funds))

            with col2:
                covered_funds = coverage_info.get("covered_funds", 0)
                st.metric("已覆盖基金", _metric_text(covered_funds))

            with col3:
                coverage_rate = _number_or_zero(coverage_info.get("coverage_rate"))
                st.metric("覆盖率", f"{coverage_rate:.2%}")

            with col4:
                last_update = coverage_info.get("last_update", "未知")
                st.metric("最后更新", _metric_text(last_update, default="未知"))

            # 显示详细覆盖信息
            if "details" in coverage_info:
                st.subheader("详细覆盖信息")
                details_df = pd.DataFrame(_list_or_empty(coverage_info.get("details")))
                st.dataframe(details_df, use_container_width=True)

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            st.error(f"渲染数据覆盖统计失败: {e}")

    def _render_data_type_distribution(self, data_model: JsonDict) -> None:
        """渲染数据类型分布"""
        st.subheader("数据类型分布")

        try:
            type_stats = _dict_or_empty(data_model.get("data_type_stats"))

            if not type_stats:
                st.info("暂无数据类型统计信息")
                return

            # 创建分布图表
            if "distribution" in type_stats:
                distribution_data = _dict_or_empty(type_stats.get("distribution"))
                total = sum(_number_or_zero(v) for v in distribution_data.values())

                # 转换为DataFrame用于显示
                df = pd.DataFrame(
                    [
                        {
                            "数据类型": k,
                            "数量": v,
                            "占比": f"{(_number_or_zero(v) / total) if total else 0.0:.2%}",
                        }
                        for k, v in distribution_data.items()
                    ]
                )

                col1, col2 = st.columns([1, 1])

                with col1:
                    st.subheader("类型分布表")
                    st.dataframe(df, use_container_width=True)

                with col2:
                    st.subheader("类型分布图")
                    st.bar_chart(df.set_index("数据类型")["数量"])

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError, ZeroDivisionError) as e:
            st.error(f"渲染数据类型分布失败: {e}")

    def _render_fund_type_statistics(self, data_model: JsonDict) -> None:
        """渲染基金类型统计"""
        st.subheader("基金类型统计")

        try:
            fund_type_stats = _dict_or_empty(data_model.get("fund_type_stats"))

            if not fund_type_stats:
                st.info("暂无基金类型统计信息")
                return

            # 显示基金类型分布
            if "by_type" in fund_type_stats:
                type_data = _dict_or_empty(fund_type_stats.get("by_type"))

                # 转换为DataFrame
                df = pd.DataFrame(
                    [
                        {
                            "基金类型": k,
                            "数量": _dict_or_empty(v).get("count", 0),
                            "占比": f"{_number_or_zero(_dict_or_empty(v).get('percentage')):.2%}",
                            "平均规模": _dict_or_empty(v).get("avg_size", "N/A"),
                        }
                        for k, v in type_data.items()
                    ]
                )

                st.dataframe(df, use_container_width=True)

                # 显示图表
                st.bar_chart(df.set_index("基金类型")["数量"])

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            st.error(f"渲染基金类型统计失败: {e}")

    def _render_time_range_analysis(self, data_model: JsonDict) -> None:
        """渲染时间范围分析"""
        st.subheader("时间范围分析")

        try:
            time_range_info = _dict_or_empty(data_model.get("time_range"))

            if not time_range_info:
                st.info("暂无时间范围信息")
                return

            # 显示时间范围指标
            col1, col2, col3 = st.columns(3)

            with col1:
                start_date = time_range_info.get("start_date", "未知")
                st.metric("数据开始时间", _metric_text(start_date, default="未知"))

            with col2:
                end_date = time_range_info.get("end_date", "未知")
                st.metric("数据结束时间", _metric_text(end_date, default="未知"))

            with col3:
                total_days = time_range_info.get("total_days", 0)
                st.metric("总天数", _metric_text(total_days))

            # 显示数据完整性分析
            if "completeness" in time_range_info:
                st.subheader("数据完整性分析")
                completeness_data = _dict_or_empty(time_range_info.get("completeness"))

                completeness_df = pd.DataFrame(
                    [
                        {
                            "时间段": k,
                            "完整性": f"{_number_or_zero(_dict_or_empty(v).get('completeness')):.2%}",
                            "缺失天数": _dict_or_empty(v).get("missing_days", 0),
                            "总天数": _dict_or_empty(v).get("total_days", 0),
                        }
                        for k, v in completeness_data.items()
                    ]
                )

                st.dataframe(completeness_df, use_container_width=True)

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            st.error(f"渲染时间范围分析失败: {e}")
