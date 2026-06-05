# 文件路径：tests/unit/zservices/data/test_data_download_web_service_focus_alerts.py
# 文件名：test_data_download_web_service_focus_alerts.py
# 文件职责：验证下载监控重点提醒的连续缺失交易日读法，避免 margin / index_minute_30m 再被埋进主任务成功状态。

from zservices.data.data_download_web_service import _build_focus_delay_alert


def test_build_focus_delay_alert_marks_margin_two_day_gap_as_error() -> None:
    out = _build_focus_delay_alert(
        data_type="margin",
        title="margin 融资融券",
        expected_day="20260604",
        latest_day="20260602",
        recent_open_days=["20260529", "20260601", "20260602", "20260603", "20260604"],
        readonly=False,
    )

    assert out is not None
    assert out["level"] == "error"
    assert out["consecutive_missing_open_days"] == 2
    assert out["missing_open_days"] == ["20260603", "20260604"]


def test_build_focus_delay_alert_marks_index_minute_readonly_warning() -> None:
    out = _build_focus_delay_alert(
        data_type="index_minute_30m",
        title="index_minute_30m 指数30分钟",
        expected_day="20260604",
        latest_day="2026-06-03 15:00:00",
        recent_open_days=["20260602", "20260603", "20260604"],
        readonly=True,
    )

    assert out is not None
    assert out["level"] == "warning"
    assert out["consecutive_missing_open_days"] == 1
    assert out["readonly"] is True
    assert "只读提醒" in out["message"]
