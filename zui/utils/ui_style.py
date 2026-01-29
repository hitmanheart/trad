"""
文件路径：zui/utils/ui_style.py
文件名：ui_style.py
主要功能/职责：Web UI 全局样式注入（仅影响展示，不改变业务语义）。
"""

from __future__ import annotations

import streamlit as st


def apply_global_ui_style(*, force: bool = False) -> None:
    """Apply lightweight global CSS overrides to improve readability.

    Design:
    - Keep it conservative (avoid breaking Streamlit layout).
    - Apply once per session by default.
    """
    key = "_global_ui_style_applied_v1"
    if not force and bool(st.session_state.get(key)):
        return
    st.session_state[key] = True

    st.markdown(
        """
<style>
/* Base font */
html, body {
  font-size: 16px;
}

/* Make captions less tiny (user feedback: small texts are hard to read) */
.stCaption, .stCaption p, .stCaption span, small {
  font-size: 0.92rem !important;
}

/* Code blocks: slightly larger */
code, pre, kbd, samp {
  font-size: 0.95rem !important;
}

/* Metric label/value tuning (keep moderate) */
div[data-testid="stMetricLabel"] > div {
  font-size: 0.95rem;
}
div[data-testid="stMetricValue"] > div {
  font-size: 1.55rem;
}
</style>
        """,
        unsafe_allow_html=True,
    )


__all__ = ["apply_global_ui_style"]
