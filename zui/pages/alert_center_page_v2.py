"""\
文件路径：zui/pages/alert_center_page_v2.py
文件名：alert_center_page_v2.py
文件职责：告警中心页面，只读展示已有告警事实与证据，不生成演示数据。
"""

from __future__ import annotations

import streamlit as st

from zinfra.logging import get_logger
from zui.base.base_page import BasePage
from zui.services.alert_ssot_data_service import load_alert_facts

logger = get_logger(__name__)

_ALERT_LEVEL_LABELS: dict[str, str] = {
    "error": "错误",
    "warning": "警告",
    "info": "提示",
}
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _json_rows(value: object) -> JsonRows:
    if not isinstance(value, list):
        return []
    return [_dict_or_empty(item) for item in value if isinstance(item, dict)]


def _humanize_alert_level(level: object) -> str:
    text = str(level or "").strip().lower()
    return _ALERT_LEVEL_LABELS.get(text, text or "未知")


def _text_or_dash(value: object) -> str:
    text = str(value or "").strip()
    return text or "-"


class AlertCenterPageV2(BasePage):
    def __init__(self, metadata: JsonDict | None = None) -> None:
        super().__init__(page_name="alert_center", title="\u544a\u8b66\u4e2d\u5fc3")
        self.metadata = metadata or {}

    def _get_default_config(self) -> JsonDict:
        return {
            "page_name": "alert_center",
            "page_title": "\u544a\u8b66\u4e2d\u5fc3",
            "description": "\u7cfb\u7edf\u544a\u8b66\u76d1\u63a7\u4e0e\u5b9a\u4f4d\uff08\u53ea\u8bfb\u4e8b\u5b9e\uff09",
            "version": "2.0.0",
        }

    def _initialize(self, **kwargs: object) -> None:  # noqa: ARG002
        return

    def _validate_config_impl(self) -> None:
        return

    def _on_config_updated(self, config_updates: JsonDict) -> None:  # noqa: ARG002
        return

    def _perform_health_check(self) -> JsonDict:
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
        st.info(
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
            # 避免使用 surrogate 形式的 emoji（在部分环境会触发 UnicodeEncodeError）。
            if st.button("刷新", use_container_width=True):
                st.rerun()

        try:
            snap = load_alert_facts(window_hours=window_hours)
        except (OSError, UnicodeError, TypeError, ValueError) as e:
            st.error(f"\u274c \u544a\u8b66\u5feb\u7167\u751f\u6210\u5931\u8d25\uff1a{e!s}")
            logger.exception("alert_center_snapshot_failed")
            return

        snap_payload = _dict_or_empty(snap)
        meta = _dict_or_empty(snap_payload.get("meta"))
        if meta:
            st.caption(
                f"快照生成时间：{_text_or_dash(meta.get('generated_at'))}；回看窗口：{_text_or_dash(meta.get('window_hours'))} 小时"
            )

        alerts = _json_rows(snap_payload.get("alerts"))
        if not alerts and not isinstance(snap_payload.get("alerts"), list):
            st.warning("\u26a0\ufe0f \u5feb\u7167\u7ed3\u6784\u5f02\u5e38\uff1aalerts \u4e0d\u53ef\u7528")
            return

        counts = {"error": 0, "warning": 0, "info": 0}
        for a in alerts:
            lv = str(a.get("level") or "").lower()
            if lv in counts:
                counts[lv] += 1

        c1, c2, c3 = st.columns(3)
        c1.metric("\u274c \u9519\u8bef", counts["error"])
        c2.metric("\u26a0\ufe0f \u8b66\u544a", counts["warning"])
        c3.metric("\u2139\ufe0f \u4fe1\u606f", counts["info"])

        st.markdown("---")

        if alerts:
            st.subheader("关键告警（只读事实）")
            for a in alerts[:50]:
                level = str(a.get("level") or "info").lower()
                title = str(a.get("title") or "")
                msg = str(a.get("message") or "")
                src = str(a.get("source") or "")
                ts = a.get("event_time")

                header = f"{_humanize_alert_level(level)}｜{title or '未命名告警'}"
                if level == "error":
                    st.error(header)
                elif level == "warning":
                    st.warning(header)
                else:
                    st.info(header)

                st.write(msg)
                st.caption(
                    f"来源模块：{_text_or_dash(src)}"
                    + (f"｜事件时间：{_text_or_dash(ts)}" if ts else "")
                )
                ev = a.get("evidence")
                if isinstance(ev, dict) and ev:
                    with st.expander("查看证据详情（只读）", expanded=False):
                        st.json(ev)
                st.markdown("---")
        else:
            st.success("\u2705 \u5f53\u524d\u7a97\u53e3\u5185\u672a\u53d1\u73b0\u5931\u8d25/\u5f02\u5e38\u8bb0\u5f55\uff08\u4ee5\u73b0\u6709\u4e8b\u5b9e\u6765\u6e90\u4e3a\u51c6\uff09\u3002")

        st.subheader("原始事实（SSOT 文件）")
        st.caption("这里仅展示 `runtime_data/alerts` 里的落盘事实，便于核对来源文件与事件时间。")
        if alerts:
            rows: JsonRows = []
            for a in alerts[:100]:
                rows.append(
                    {
                        "告警级别": _humanize_alert_level(a.get("level")),
                        "来源模块": _text_or_dash(a.get("source")),
                        "事件时间（UTC）": _text_or_dash(a.get("event_time_utc")),
                        "标题": _text_or_dash(a.get("title")),
                        "来源文件": _text_or_dash(a.get("_ssot_path")),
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
