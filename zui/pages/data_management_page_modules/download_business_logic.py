"""
文件路径：zui/pages/data_management_page_modules/download_business_logic.py
文件名：download_business_logic.py
文件职责：封装数据管理页面的数据下载业务逻辑，供 data_management_page.py 调用。

此模块包含数据下载的核心业务逻辑，被 data_management_page.py 主脚本调用。
采用纯函数设计，无类定义。
"""

from __future__ import annotations

import traceback
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Protocol

import pandas as pd
import streamlit as st

from zinfra.logging import get_logger

if TYPE_CHECKING:
    from trad_data.stock_pool_factory import StockPoolManagerFactoryLike

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _dict_rows_or_empty(value: object) -> JsonRows:
    return [_dict_or_empty(item) for item in _list_or_empty(value) if isinstance(item, dict)]


def _int_or_zero(value: object) -> int:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return 0
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


class _StockPoolManager(Protocol):
    is_initialized: bool
    data_loader: object

    def initialize(self) -> None: ...
    def get_stock_pool(self) -> object: ...


class _ResolveStockPoolManagerFactoryFn(Protocol):
    def __call__(self) -> StockPoolManagerFactoryLike: ...


try:
    from trad_data.stock_pool_factory import resolve_stock_pool_manager_factory
except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
    _RESOLVE_STOCK_POOL_MANAGER_FACTORY: _ResolveStockPoolManagerFactoryFn | None = None
else:
    _RESOLVE_STOCK_POOL_MANAGER_FACTORY = resolve_stock_pool_manager_factory

_module_logger = get_logger(__name__)
DOWNLOAD_BUSINESS_UI_RECOVERABLE_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def get_stock_symbols_for_download() -> list[str]:
    """获取用于下载的股票代码列表

    Returns:
        股票代码列表
    """
    try:
        if _RESOLVE_STOCK_POOL_MANAGER_FACTORY is None:
            raise ImportError("trad_data.stock_pool_factory unavailable")

        _module_logger.info("🔍 开始获取股票代码...")
        factory = _RESOLVE_STOCK_POOL_MANAGER_FACTORY()
        get_status = getattr(factory, "get_status", None)
        if callable(get_status):
            _module_logger.info("✅ 工厂状态 = %s", get_status())

        spm = factory.get_stock_pool_manager(config_manager=None)
        _module_logger.info("✅ StockPoolManager已获取，is_initialized = %s", spm.is_initialized)

        # 确保StockPoolManager已初始化
        if not spm.is_initialized:
            _module_logger.info("⏳ StockPoolManager未初始化，正在初始化...")
            spm.initialize()
            _module_logger.info("✅ 初始化完成，data_loader = %s", spm.data_loader)

        stock_pool_obj = spm.get_stock_pool()
        stock_pool = stock_pool_obj if isinstance(stock_pool_obj, pd.DataFrame) else None
        _module_logger.info(
            "✅ 获取股票池，行数 = %s",
            len(stock_pool) if stock_pool is not None else 0,
        )

        if stock_pool is not None and not stock_pool.empty:
            symbols = stock_pool["symbol"].tolist()
            if symbols:
                _module_logger.info("✅ 成功获取%s只股票", len(symbols))
                return symbols

        _module_logger.warning("⚠️ 股票池为空，返回空列表")
        return []

    except DOWNLOAD_BUSINESS_UI_RECOVERABLE_EXCEPTIONS as e:
        _module_logger.error("❌ 获取股票池失败: %s", e, exc_info=True)
        # ✅ 在Streamlit界面显示详细错误
        error_detail = traceback.format_exc()
        st.error(f"获取股票池失败: {str(e)}")
        with st.expander("查看详细错误"):
            st.code(error_detail)
        return []


def get_index_symbols_for_download() -> list[str]:
    """获取用于下载的指数代码列表

    Returns:
        指数代码列表
    """
    try:
        from zui.services.data_management_operations import get_unified_symbol_service

        symbol_service = get_unified_symbol_service()
        result = symbol_service.get_index_symbols()

        if result and result.symbols:
            _module_logger.info("成功获取%s个指数", len(result.symbols))
            return result.symbols

        _module_logger.warning("指数服务返回空，使用默认列表")
        return ["000001.SH", "399001.SZ", "399006.SZ", "000300.SH", "000905.SH", "000852.SH"]
    except (ImportError, AttributeError, RuntimeError, ValueError) as e:
        _module_logger.warning("获取指数列表失败，使用默认列表: %s", e)
        return ["000001.SH", "399001.SZ", "399006.SZ", "000300.SH", "000905.SH", "000852.SH"]


def execute_initial_data_download_3years(years: float = 3.0) -> None:
    """执行初始数据下载（近N年，不计算缺口，直接下载）

    此方法实现用户需求1：
    - 不进行缺口分析（不扫描元数据）
    - 直接下载指定年份的所有交易日数据
    - 覆盖已有文件或新建
    - 使用 data_download_web_service.py::download_initial_data()

    Args:
        years: 下载年份数（默认3年）
    """
    try:
        from zui.services.data_download_operations import DataDownloadWebService

        _module_logger.info("=== 开始初始数据下载（近%s年）===", years)

        # 创建 WEB 服务实例
        web_service = DataDownloadWebService()

        # 显示下载说明
        st.info(
            f"📥 **初始数据下载（近{years}年）**\n\n"
            f"- 下载10种数据类型的近{years}年历史数据\n"
            f"- 不进行缺口分析，直接下载所有交易日\n"
            f"- 覆盖已有文件或创建新文件\n"
            f"- 适用于首次下载或重建数据"
        )

        # 创建进度容器
        progress_placeholder = st.empty()
        status_placeholder = st.empty()

        # 定义进度回调函数
        def progress_callback(current: int, total: int, current_date: str):
            """更新进度显示"""
            progress = int((current / total) * 100)
            with progress_placeholder:
                st.progress(progress, text=f"正在下载: {current_date} ({current}/{total})")
            with status_placeholder:
                st.caption(f"已完成: {current}/{total} 天 ({progress}%)")

        # 开始下载
        with st.spinner(f"🔄 正在下载近{years}年数据..."):
            result = web_service.download_initial_data(
                years=years, progress_callback=progress_callback
            )

        # 清除进度显示
        progress_placeholder.empty()
        status_placeholder.empty()

        # 显示下载结果
        if result.get("status") == "success":
            st.success(
                f"✅ **初始数据下载完成！**\n\n"
                f"下载天数: {result.get('downloaded_days', 0)} 天\n"
                f"成功天数: {result.get('success_days', 0)} 天\n"
                f"失败天数: {result.get('failed_days', 0)} 天\n"
                f"总耗时: {result.get('total_duration_minutes', 0):.1f} 分钟"
            )

            # 显示各数据类型下载详情
            data_type_summary = _dict_or_empty(result.get("data_type_summary"))
            if data_type_summary:
                with st.expander("📊 各数据类型下载详情", expanded=False):
                    for data_type, summary_raw in data_type_summary.items():
                        summary = _dict_or_empty(summary_raw)
                        success_count = _int_or_zero(summary.get("success"))
                        failed_count = _int_or_zero(summary.get("failed"))
                        total_count = success_count + failed_count

                        if failed_count == 0:
                            st.success(f"✅ {data_type}: 全部成功 ({success_count}/{total_count})")
                        else:
                            st.warning(
                                f"⚠️ {data_type}: 成功 {success_count}, "
                                f"失败 {failed_count} ({success_count}/{total_count})"
                            )

            st.info("💡 数据已保存到 trad_data/unified/ 目录")

        else:
            error_msg = result.get("error", "未知错误")
            st.error(f"❌ **初始数据下载失败**\n\n{error_msg}")
            _module_logger.error("初始数据下载失败: %s", error_msg)

    except DOWNLOAD_BUSINESS_UI_RECOVERABLE_EXCEPTIONS as e:
        _module_logger.error("初始数据下载失败: %s", e, exc_info=True)
        st.error(f"❌ **初始数据下载失败**\n\n{str(e)}")
        with st.expander("查看详细错误"):
            st.code(traceback.format_exc())


def execute_unified_data_download(data_adapter: object | None = None) -> None:
    """执行统一数据下载（近3年，9种数据类型）

    Args:
        data_adapter: 数据适配器实例（来自主脚本）
    """
    symbols = get_stock_symbols_for_download()
    if not symbols:
        st.error("🚨 股票基础信息获取失败，无法进行数据分析")
        st.warning("请检查数据源配置或网络连接，确保能够获取股票基础信息")
        return

    index_symbols = get_index_symbols_for_download()
    if not index_symbols:
        st.warning("未找到指数配置，使用默认指数列表")
        index_symbols = ["000001.SH", "399001.SZ", "399006.SZ", "000300.SH", "000905.SH"]

    try:
        # ✅ 【关键修复】强制清除旧的session_state缓存
        _module_logger.info("=== 开始缺口分析流程 ===")

        # 检查并清除旧缓存
        if "gap_analysis_result" in st.session_state:
            old_result = st.session_state.gap_analysis_result
            old_gaps = old_result.get("summary", {}).get("total_gaps", "未知")
            _module_logger.warning("检测到旧缓存数据（缺口数: %s），正在清除...", old_gaps)
            del st.session_state.gap_analysis_result
            _module_logger.info("✅ 已清除旧缓存")

        # 添加清除缓存按钮
        col1, col2 = st.columns([4, 1])
        with col1:
            st.info("💡 **已强制刷新分析**: 每次点击都会重新计算缺口")
        with col2:
            if st.button(
                "🔄 强制刷新", key="force_refresh_gap_analysis", help="清除所有缓存并重新分析"
            ):
                # 清除所有可能的缓存
                for key in ["gap_analysis_result", "show_download_confirmation", "analyzing_gaps"]:
                    if key in st.session_state:
                        del st.session_state[key]
                st.success("✅ 缓存已清除")
                st.rerun()

        # ✅ 强制每次都重新分析（不检查缓存）
        _module_logger.info("开始新的缺口分析...")
        with st.spinner("🔍 正在分析9种数据类型的缺口..."):
            from zui.services.data_management_operations import DataOperationService

            # ✅ 计算近3年日期范围（从今日往前推3年）
            end_date = datetime.now()
            start_date = end_date - timedelta(days=3 * 365)  # 3年
            start_date_str = start_date.strftime("%Y-%m-%d")
            end_date_str = end_date.strftime("%Y-%m-%d")

            data_operation_service = DataOperationService(manager_name="ui_data_operation")

            orchestration_result = data_operation_service.orchestrate_multi_type_data_download(
                stock_symbols=symbols,
                index_symbols=index_symbols,
                data_types=None,
                enable_integrity_check=True,
                use_cache=False,
                start_date=start_date_str,  # ✅ 添加开始日期
                end_date=end_date_str,  # ✅ 添加结束日期
            )

            if not orchestration_result.get("success", False):
                st.error(f"❌ 缺口分析失败: {orchestration_result.get('error', '未知错误')}")
                return

            # 保存到 session_state
            st.session_state.gap_analysis_result = orchestration_result

            # ✅ 添加调试信息
            new_summary = _dict_or_empty(orchestration_result.get("summary"))
            _module_logger.info("✅ 新分析完成: 缺口数=%s", new_summary.get("total_gaps", "N/A"))

        st.success("✅ 缺口分析完成！")

        # ✅ 显示调试信息（临时）
        st.info(f"🔍 **调试**: 本次分析时间 {datetime.now().strftime('%H:%M:%S')}")

        # 从 session_state 读取分析结果
        orchestration_result = st.session_state.gap_analysis_result
        summary = orchestration_result["summary"]
        gate_summary = orchestration_result["gate_summary"]
        analysis_results = orchestration_result["analysis_results"]
        recommendations = orchestration_result.get("recommendations", [])

        # 🔍 临时调试日志 - 在WEB展示前打印汇总信息
        _module_logger.info("=" * 80)
        _module_logger.info("🔍 [DEBUG-WEB] 即将在WEB展示的缺口分析结果:")
        _module_logger.info("   总缺口数: %s", summary["total_gaps"])
        _module_logger.info("   预估时间: %.1f 分钟", summary["total_estimated_time_minutes"])
        _module_logger.info("   预估数据量: %s MB", summary["total_estimated_volume_mb"])
        _module_logger.info("   数据类型数: %s", summary["data_types_count"])
        _module_logger.info(
            "   Gate状态: PASS=%s, WARN=%s, BLOCK=%s",
            gate_summary["pass_count"],
            gate_summary["warn_count"],
            gate_summary["block_count"],
        )

        # 打印每种数据类型的缺口数
        _module_logger.info("   各数据类型缺口分布:")
        for data_type, result in analysis_results.items():
            if isinstance(result, dict):
                if result.get("error"):
                    _module_logger.info("      %s: 错误 - %s", data_type, result.get("error"))
                else:
                    total_gaps = result.get("total_gaps", 0)
                    _module_logger.info("      %s: %s 个缺口", data_type, total_gaps)
            else:
                _module_logger.info("      %s: %s 个缺口", data_type, result.total_gaps)
        _module_logger.info("=" * 80)

        # 汇总统计
        st.subheader("📊 数据缺口分析汇总")
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("总缺口数", summary["total_gaps"])
        with col2:
            st.metric("预估时间", f"{summary['total_estimated_time_minutes']:.1f} 分钟")
        with col3:
            st.metric("预估数据量", f"{summary['total_estimated_volume_mb']} MB")
        with col4:
            st.metric("数据类型", f"{summary['data_types_count']} 种")

        # Gate决策汇总
        st.divider()
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("✅ PASS", gate_summary["pass_count"])
        with col2:
            st.metric("⚠️ WARN", gate_summary["warn_count"])
        with col3:
            st.metric("🚫 BLOCK", gate_summary["block_count"])

        st.divider()

        # ===== 提前显示下载按钮（在智能建议之前）=====
        if summary["total_gaps"] == 0:
            st.success("🎉 所有数据都是完整的，无需下载！")
            return

        if gate_summary["block_count"] > 0:
            st.error(
                f"⚠️ 有 {gate_summary['block_count']} 种数据类型被Gate阻塞，请检查后再决定是否下载。"
            )

        st.warning(
            f"⚠️ 即将下载 {summary['total_gaps']} 个缺口，"
            f"预估时间 {summary['total_estimated_time_minutes']:.1f} 分钟，"
            f"数据量约 {summary['total_estimated_volume_mb']} MB"
        )

        # 显示下载提示
        st.info(
            "💡 **后台下载说明**\n"
            "- 点击下载后，任务将在后台执行（不会阻塞页面）\n"
            "- 您可以关闭浏览器，下载会继续进行\n"
            "- 任务执行最多延迟10秒（定时任务检查间隔）\n"
            "- 下载进度将在下方【下载任务状态】区域显示"
        )

        # 下载按钮
        if st.button(
            "✅ 确认开始下载",
            type="primary",
            use_container_width=True,
            key="confirm_multi_type_download",
        ):
            # 创建MongoDB任务（后台异步执行）
            _create_background_download_task(summary)

        # ✅ Phase 3.3: 显示智能建议（在按钮之后）
        if recommendations:
            st.divider()
            st.subheader("💡 智能建议")
            for recommendation in recommendations:
                # 根据建议内容选择合适的展示方式
                if "🚫" in recommendation or "强烈建议" in recommendation:
                    st.error(recommendation)
                elif "⚠️" in recommendation or "建议" in recommendation:
                    st.warning(recommendation)
                elif "🎉" in recommendation or "完整" in recommendation:
                    st.success(recommendation)
                else:
                    st.info(recommendation)

        # 各数据类型的缺口详情（折叠显示，不展示示例）
        st.divider()
        with st.expander("📋 查看各数据类型缺口详情", expanded=False):
            for data_type, result in analysis_results.items():
                if isinstance(result, dict) and result.get("error"):
                    st.error(f"❌ {data_type}: 分析失败 - {result['error']}")
                    continue

                if result.total_gaps == 0:
                    st.success(f"✅ {data_type}: 数据完整，无需下载")
                    continue

                gate_icon = (
                    "✅"
                    if result.gate_decision.value == "pass"
                    else "⚠️"
                    if result.gate_decision.value == "warn"
                    else "🚫"
                )

                # 简化显示，不展示缺口示例
                st.write(
                    f"{gate_icon} **{data_type}**: {result.total_gaps}个缺口, "
                    f"预估{result.estimated_time_minutes:.1f}分钟, "
                    f"{result.estimated_volume_mb}MB"
                )
                st.caption(f"Gate决策: {result.gate_message} | 总标的数: {result.total_symbols}")

    except DOWNLOAD_BUSINESS_UI_RECOVERABLE_EXCEPTIONS as e:
        _module_logger.error("智能下载失败: %s", e, exc_info=True)
        st.error(f"❌ 智能下载失败: {str(e)}")
        with st.expander("查看详细错误信息"):
            st.code(traceback.format_exc())


def _create_background_download_task(summary: dict) -> None:
    """创建后台下载任务（MongoDB持久化）

    Args:
        summary: 缺口分析汇总信息
    """
    try:
        from zui.services.data_management_operations import get_task_queue_manager

        # 创建任务记录
        task_manager = get_task_queue_manager()
        task_id = task_manager.create_task(
            task_type="data_download",
            metadata={
                "total_gaps": summary["total_gaps"],
                "estimated_time_minutes": summary["total_estimated_time_minutes"],
                "estimated_volume_mb": summary["total_estimated_volume_mb"],
                "data_types_count": summary["data_types_count"],
                "trigger_source": "web_ui",
            },
        )

        _module_logger.info("创建后台下载任务成功: %s", task_id)

        # 显示成功消息
        st.success(f"✅ **下载任务已创建！**\n\n任务ID: `{task_id}`")

        st.info(
            f"📊 **任务信息**\n\n"
            f"- 总缺口数: {summary['total_gaps']}\n"
            f"- 预估时间: {summary['total_estimated_time_minutes']:.1f} 分钟\n"
            f"- 预估数据量: {summary['total_estimated_volume_mb']} MB\n"
            f"- 数据类型: {summary['data_types_count']} 种\n\n"
            f"💡 **提示**:\n"
            f"- 任务将在后台自动执行（最多延迟10秒）\n"
            f"- 您可以关闭浏览器，任务会继续运行\n"
            f"- 请在下方【下载任务状态】区域查看进度"
        )

        # 清除分析结果缓存和确认标志
        if "gap_analysis_result" in st.session_state:
            del st.session_state.gap_analysis_result
        if "show_download_confirmation" in st.session_state:
            del st.session_state.show_download_confirmation
        if "analyzing_gaps" in st.session_state:
            del st.session_state.analyzing_gaps

        # 自动刷新以显示任务状态
        st.rerun()

    except DOWNLOAD_BUSINESS_UI_RECOVERABLE_EXCEPTIONS as e:
        _module_logger.error("创建后台下载任务失败: %s", e, exc_info=True)
        st.error(f"❌ **创建下载任务失败**\n\n{str(e)}")
        with st.expander("查看详细错误"):
            st.code(traceback.format_exc())


def _start_background_download(summary: dict, analysis_results: dict) -> None:
    """启动后台下载任务（已废弃，保留用于兼容）

    Args:
        summary: 缺口分析汇总信息
        analysis_results: 各数据类型的分析结果
    """
    # 直接调用新的创建任务函数
    _create_background_download_task(summary)


def _start_sync_download() -> None:
    """启动同步下载任务（阻塞式，带进度显示）"""
    try:
        from zui.services.data_management_operations import execute_daily_data_update

        # 创建进度容器
        progress_container = st.empty()

        with progress_container:
            st.info("🔄 **正在下载数据，请稍候...**")
            st.progress(0)

        try:
            # 调用统一的下载任务
            download_result = execute_daily_data_update(
                data_types=None,  # 下载所有9种数据类型
                force_refresh=False,
                trace_id=None,
            )

            # 清除进度条
            progress_container.empty()

            if download_result["success"]:
                # 显示成功信息
                st.success(
                    f"✅ **数据下载完成！**\n\n耗时：{download_result['duration_minutes']:.1f} 分钟"
                )

                # 显示下载详情
                download_payload = _dict_or_empty(download_result.get("download"))
                download_summary = _dict_or_empty(download_payload.get("summary"))
                if download_summary:
                    col1, col2 = st.columns(2)
                    with col1:
                        st.metric("下载成功", _int_or_zero(download_summary.get("total_downloaded")))
                    with col2:
                        st.metric("下载失败", _int_or_zero(download_summary.get("total_failed")))

                # 显示各数据类型的下载详情
                download_details = _dict_or_empty(download_payload.get("details"))
                if download_details:
                    with st.expander("📊 各数据类型下载详情", expanded=False):
                        for data_type, detail_raw in download_details.items():
                            detail = _dict_or_empty(detail_raw)
                            if detail.get("skipped"):
                                reason = (
                                    "分析失败"
                                    if detail.get("reason") == "analysis_failed"
                                    else "无缺口"
                                )
                                st.info(f"⏭️ {data_type}: 跳过 ({reason})")
                            elif detail.get("success"):
                                st.success(
                                    f"✅ {data_type}: "
                                    f"成功 {detail.get('completed', 0)}, "
                                    f"失败 {detail.get('failed', 0)}, "
                                    f"耗时 {detail.get('duration_seconds', 0):.1f}秒"
                                )
                            else:
                                error = detail.get("error", "未知错误")
                                st.error(f"❌ {data_type}: {error}")

                st.info("💡 数据已保存到 trad_data/unified/ 目录")
            else:
                error_msg = download_result.get("error", "未知错误")
                st.error(f"❌ **数据下载失败**\n\n{error_msg}")
                _module_logger.error("数据下载失败: %s", error_msg)

        except DOWNLOAD_BUSINESS_UI_RECOVERABLE_EXCEPTIONS as e:
            progress_container.empty()
            _module_logger.error("调用下载任务失败: %s", e, exc_info=True)
            st.error(f"❌ **调用下载任务失败**\n\n{str(e)}")
            with st.expander("查看详细错误"):
                st.code(traceback.format_exc())

    except DOWNLOAD_BUSINESS_UI_RECOVERABLE_EXCEPTIONS as e:
        _module_logger.error("同步下载失败: %s", e, exc_info=True)
        st.error(f"❌ **同步下载失败**\n\n{str(e)}")


def _display_download_progress() -> None:
    """显示下载进度"""
    if "download_status" not in st.session_state:
        return

    status = st.session_state.download_status

    if status["is_running"]:
        # 正在运行
        elapsed = (datetime.now() - status["start_time"]).seconds // 60
        st.progress(status["progress"] / 100 if status["progress"] > 0 else 0)
        st.write(f"⏱️ 已运行: {elapsed} 分钟")
        st.write(f"📝 当前任务: {status['current_task']}")
        st.info("💡 下载任务正在后台运行，请等待完成或刷新页面查看进度")

        # 添加刷新按钮
        if st.button("🔄 刷新进度", key="refresh_progress"):
            st.rerun()

    elif status.get("progress") == 100:
        # 已完成
        st.success("✅ 下载任务已完成！")
        col1, col2 = st.columns(2)
        with col1:
            st.metric("下载成功", status["total_downloaded"])
        with col2:
            st.metric("下载失败", status["total_failed"])
        st.info("💡 数据已保存到 trad_data/unified/ 目录")

        # 清除状态按钮
        if st.button("清除状态", key="clear_status"):
            del st.session_state.download_status
            st.rerun()

    elif "失败" in status["current_task"] or "异常" in status["current_task"]:
        # 失败
        st.error(f"❌ {status['current_task']}")
        if st.button("清除状态", key="clear_error_status"):
            del st.session_state.download_status
            st.rerun()


def execute_today_data_update() -> None:
    """执行当日数据更新

    实现用户需求2：当日数据下载按钮
    - 下载今日10种数据类型
    - 增量合并到现有文件
    - 显示完成状态和时间戳
    - 如果已完成则禁用按钮
    """
    try:
        from zui.services.data_download_operations import get_web_service

        _module_logger.info("=== 开始当日数据更新 ===")

        web_service = get_web_service()

        # 检查今日是否已下载
        today_status = web_service.get_today_status()
        today = datetime.now().strftime("%Y-%m-%d")

        if today_status.get("is_completed"):
            st.success(
                f"✅ **今日数据已完成下载！**\n\n"
                f"完成时间: {today_status.get('completed_at', '未知')}\n"
                f"下载数据类型: {today_status.get('data_types_count', 0)} 种"
            )
            return

        # 检查今天是否为交易日
        from zui.services.data_management_operations import get_calendar_service

        calendar = get_calendar_service()

        if not calendar.is_trading_day(today):
            st.info(f"📅 **今日（{today}）非交易日，无需下载数据**")
            return

        # 显示下载说明
        st.info(
            f"📥 **当日数据更新（{today}）**\n\n"
            f"- 下载10种数据类型的今日最新数据\n"
            f"- 增量合并到现有文件（symbol_based模式）\n"
            f"- 创建新文件（date_based模式）\n"
            f"- 适用于每日例行更新"
        )

        # 开始下载
        with st.spinner("🔄 正在下载今日数据..."):
            result = web_service.trigger_daily_update()

        # 显示下载结果
        if result.get("status") == "success":
            st.success(
                f"✅ **今日数据下载完成！**\n\n"
                f"日期: {result.get('date')}\n"
                f"成功: {result.get('success', 0)} 种\n"
                f"失败: {result.get('failed', 0)} 种\n"
                f"总计: {result.get('total', 0)} 种"
            )

            # 显示详细结果
            details = _dict_rows_or_empty(result.get("details"))
            if details:
                with st.expander("📊 各数据类型下载详情", expanded=False):
                    for detail in details:
                        data_type = detail.get("data_type", "未知")
                        status = detail.get("status", "unknown")

                        if status == "success":
                            st.success(f"✅ {data_type}: 下载成功")
                        else:
                            error = detail.get("error", "未知错误")
                            st.error(f"❌ {data_type}: {error}")

            st.info("💡 数据已保存到 trad_data/unified/ 目录")

        else:
            error_msg = result.get("error", "未知错误")
            st.error(f"❌ **今日数据下载失败**\n\n{error_msg}")
            _module_logger.error("今日数据下载失败: %s", error_msg)

    except DOWNLOAD_BUSINESS_UI_RECOVERABLE_EXCEPTIONS as e:
        _module_logger.error("今日数据更新失败: %s", e, exc_info=True)
        st.error(f"❌ **今日数据更新失败**\n\n{str(e)}")
        with st.expander("查看详细错误"):
            st.code(traceback.format_exc())


# NOTE: "补充缺失数据（<=10天）"入口已删除（避免引入第二套缺口计算/补齐语义导致复杂度上升）。
# 缺口补齐建议统一使用「初始数据下载」选择很小时间范围进行补齐。
