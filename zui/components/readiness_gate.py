"""
文件路径：zui/components/readiness_gate.py
文件名：readiness_gate.py
主要功能：Web UI 轻量就绪检查（Readiness Gate Lite）

设计目标：
- 不引入复杂框架；仅提供统一的“就绪检查清单”展示与 fail-fast/空态控制。
- 不生成任何演示/模拟/硬编码业务数据。
"""

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st


@dataclass(frozen=True)
class ReadinessCheck:
    name: str
    ok: bool
    hint: str = ""


def render_readiness_gate(
    checks: list[ReadinessCheck],
    *,
    title: str = "就绪检查",
    expanded: bool = True,
    block_on_fail: bool = True,
) -> bool:
    """渲染就绪检查清单。

    返回值：
    - True: 全部通过
    - False: 有未通过项
    """
    failed = [c for c in checks if not c.ok]
    passed = [c for c in checks if c.ok]

    with st.expander(title, expanded=expanded):
        for c in passed:
            st.write(f"✅ {c.name}")
        for c in failed:
            msg = f"❌ {c.name}"
            if c.hint:
                msg = f"{msg}（{c.hint}）"
            st.write(msg)

    if failed and block_on_fail:
        st.warning("当前页面依赖未就绪：已进入只读/空态模式，避免展示误导信息。")
        return False

    return not failed
