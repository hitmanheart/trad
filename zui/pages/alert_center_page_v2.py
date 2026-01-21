"""Alert Center Page (facts-only).

Notes:
- This page must NOT show demo/mock alerts.
- It aggregates existing SSOT/artifacts for now (Plan A). A future Plan B will
  migrate to a unified alert SSOT and remove aggregation glue.
"""

from __future__ import annotations

from typing import Any

import streamlit as st

from zinfra.logging import get_logger
from zui.base.base_page import BasePage
from zui.services.alert_ssot_data_service import load_alert_facts

logger = get_logger(__name__)


class AlertCenterPageV2(BasePage):
    def __init__(self, metadata: dict[str, Any] | None = None) -> None:
        super().__init__(page_name="alert_center", title="\u544a\u8b66\u4e2d\u5fc3")
        self.metadata = metadata or {}

    def _get_default_config(self) -> dict[str, Any]:
        return {
            "page_name": "alert_center",
            "page_title": "\u544a\u8b66\u4e2d\u5fc3",
            "description": "\u7cfb\u7edf\u544a\u8b66\u76d1\u63a7\u4e0e\u5b9a\u4f4d\uff08facts-only\uff09",
            "version": "2.0.0",
        }

    def _initialize(self, **kwargs: Any) -> None:  # noqa: ARG002
        return

    def _validate_config_impl(self) -> None:
        return

    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:  # noqa: ARG002
        return

    def _perform_health_check(self) -> dict[str, Any]:
        return {"page_health": "ok"}

    # UnifiedBaseManager abstract methods
    def _initialize_impl(self) -> None:
        return

    def _start_impl(self) -> None:
        return

    def _stop_impl(self) -> None:
        return

    def _post_stop(self) -> None:
        return

    def render_content(self) -> None:
        st.title(self.title)
        st.caption(
            "\u53ea\u8bfb\u5c55\u793a\uff1a\u805a\u5408\u73b0\u6709\u4e8b\u5b9e\u6765\u6e90\uff08\u540e\u53f0\u670d\u52a1/\u4efb\u52a1\u5386\u53f2/\u4e0b\u8f7d\u72b6\u6001\uff09\u3002\u7f3a\u5931\u5219\u7a7a\u6001\uff0c\u7981\u6b62\u6f14\u793a/\u6a21\u62df\u6570\u636e\u3002"
        )

        col1, col2 = st.columns([1, 2])
        with col1:
            window_hours = int(
                st.selectbox(
                    "\u65f6\u95f4\u7a97\u53e3\uff08\u5c0f\u65f6\uff09",
                    options=[24, 72, 168],
                    index=1,
                    help="\u53ea\u7528\u4e8e\u7b5b\u9009\u201c\u8fd1\u671f\u7a97\u53e3\u5185\u7684\u5931\u8d25/\u5f02\u5e38\u8bb0\u5f55\u201d\uff0c\u907f\u514d\u5386\u53f2\u566a\u58f0\u5237\u5c4f\u3002",
                )
            )
        with col2:
            if st.button("\ud83d\udd04 \u5237\u65b0", use_container_width=True):
                st.rerun()

        try:
            snap = load_alert_facts(window_hours=window_hours)
        except Exception as e:  # noqa: BLE001
            st.error(f"\u274c \u544a\u8b66\u5feb\u7167\u751f\u6210\u5931\u8d25\uff1a{e!s}")
            logger.exception("alert_center_snapshot_failed")
            return

        meta = snap.get("meta") if isinstance(snap, dict) else None
        if isinstance(meta, dict):
            st.caption(
                f"\u5feb\u7167\u751f\u6210\u65f6\u95f4\uff1a{meta.get('generated_at')} \uff1b\u7a97\u53e3\uff1a{meta.get('window_hours')}h"
            )

        alerts = snap.get("alerts") if isinstance(snap, dict) else None
        if not isinstance(alerts, list):
            st.warning("\u26a0\ufe0f \u5feb\u7167\u7ed3\u6784\u5f02\u5e38\uff1aalerts \u4e0d\u53ef\u7528")
            return

        counts = {"error": 0, "warning": 0, "info": 0}
        for a in alerts:
            if not isinstance(a, dict):
                continue
            lv = str(a.get("level") or "").lower()
            if lv in counts:
                counts[lv] += 1

        c1, c2, c3 = st.columns(3)
        c1.metric("\u274c \u9519\u8bef", counts["error"])
        c2.metric("\u26a0\ufe0f \u8b66\u544a", counts["warning"])
        c3.metric("\u2139\ufe0f \u4fe1\u606f", counts["info"])

        st.markdown("---")

        if alerts:
            st.subheader("\ud83d\udd14 \u5173\u952e\u544a\u8b66\uff08facts-only\uff09")
            for a in alerts[:50]:
                if not isinstance(a, dict):
                    continue
                level = str(a.get("level") or "info").lower()
                title = str(a.get("title") or "")
                msg = str(a.get("message") or "")
                src = str(a.get("source") or "")
                ts = a.get("event_time")

                header = f"[{level.upper()}] {title}"
                if level == "error":
                    st.error(header)
                elif level == "warning":
                    st.warning(header)
                else:
                    st.info(header)

                st.write(msg)
                st.caption(f"source={src}" + (f" | event_time={ts}" if ts else ""))
                ev = a.get("evidence")
                if isinstance(ev, dict) and ev:
                    with st.expander("\u67e5\u770b\u8bc1\u636e\uff08evidence\uff09", expanded=False):
                        st.json(ev)
                st.markdown("---")
        else:
            st.success("\u2705 \u5f53\u524d\u7a97\u53e3\u5185\u672a\u53d1\u73b0\u5931\u8d25/\u5f02\u5e38\u8bb0\u5f55\uff08\u4ee5\u73b0\u6709\u4e8b\u5b9e\u6765\u6e90\u4e3a\u51c6\uff09\u3002")

        st.subheader("\ud83d\udccc \u539f\u59cb\u4e8b\u5b9e\uff08SSOT \u6587\u4ef6\uff09")
        st.caption("\u8be5\u9875\u4ec5\u4ece runtime_data/alerts \u8bfb\u53d6\u4e8b\u5b9e\u6587\u4ef6\uff0c\u4e0d\u76f4\u63a5\u805a\u5408\u5176\u4ed6\u76ee\u5f55\u6216\u63a2\u6d3b\u3002")
        if alerts:
            rows = []
            for a in alerts[:100]:
                if not isinstance(a, dict):
                    continue
                rows.append(
                    {
                        "level": a.get("level"),
                        "source": a.get("source"),
                        "event_time_utc": a.get("event_time_utc"),
                        "title": a.get("title"),
                        "_ssot_path": a.get("_ssot_path"),
                    }
                )
            if rows:
                st.dataframe(rows, use_container_width=True)
        else:
            st.info("\u5f53\u524d\u7a97\u53e3\u5185 SSOT \u4e2d\u6ca1\u6709\u544a\u8b66\u6587\u4ef6\u3002")


def render_alert_center_v2() -> None:
    page = AlertCenterPageV2()
    page.render_content()


__all__ = ["AlertCenterPageV2", "render_alert_center_v2"]
