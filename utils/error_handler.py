"""
统一错误处理装饰器
- 捕获并记录异常到审计系统（core.audit.audit_logger）
- 在Streamlit环境中友好提示错误信息，带trace_id
- 非Streamlit环境下降级为标准日志输出
"""

from __future__ import annotations

import functools
import traceback

from typing import Any, Callable, TypeVar, cast

from core.audit import audit_logger, generate_trace_id

F = TypeVar("F", bound=Callable[..., Any])


def error_handler(func: F) -> F:
    """通用错误处理装饰器

    1) 捕获所有异常，生成 trace_id
    2) 写入审计日志（stage=ui_error），包含函数名、异常信息和堆栈
    3) 若在Streamlit环境中则用 st.error 进行用户提示；否则打印到标准输出
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        trace_id = generate_trace_id()
        try:
            return func(*args, **kwargs)
        except Exception as e:
            # 记录到审计（使用正确签名：stage, data, trace_id）
            audit_logger.log(
                "ui_error",
                data={
                    "trace_id": trace_id,
                    "function": getattr(func, "__name__", str(func)),
                    "error": str(e),
                    "stack": traceback.format_exc(),
                },
                trace_id=trace_id,
            )

            # Streamlit友好提示（如果可用）
            try:
                import streamlit as st  # 延迟导入，避免非UI环境依赖

                st.error(f"发生错误：{e} (trace_id: {trace_id})")
            except Exception:
                # 非Streamlit环境或提示失败，降级到打印
                print(f"[UI-ERROR] trace_id={trace_id} func={getattr(func, '__name__', str(func))} error={e}")
            return None

    return cast(F, wrapper)
