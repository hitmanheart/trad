from zui.pages.data_management_page_modules.simplified_download_tab import (
    _compute_initial_download_submit_state,
    _filter_retired_download_detail_rows,
    _filter_retired_download_summary,
)


def test_initial_download_submit_state_locks_when_active_download_exists() -> None:
    result = _compute_initial_download_submit_state(
        {"has_active_download": True, "task_count": 1},
        pending_submit=False,
        receipt=None,
        now_ts=100.0,
    )

    assert result["disabled"] is True
    assert result["state"] == "active_download"


def test_initial_download_submit_state_locks_while_waiting_receipt() -> None:
    result = _compute_initial_download_submit_state(
        {"has_active_download": False},
        pending_submit=True,
        receipt=None,
        now_ts=100.0,
    )

    assert result["disabled"] is True
    assert result["state"] == "waiting_receipt"


def test_initial_download_submit_state_locks_after_accept_before_running() -> None:
    result = _compute_initial_download_submit_state(
        {"has_active_download": False},
        pending_submit=True,
        receipt={"status": "accepted"},
        now_ts=100.0,
    )

    assert result["disabled"] is True
    assert result["state"] == "accepted_waiting_start"


def test_initial_download_submit_state_unlocks_after_skipped_receipt() -> None:
    result = _compute_initial_download_submit_state(
        {"has_active_download": False},
        pending_submit=True,
        receipt={"status": "skipped"},
        now_ts=100.0,
    )

    assert result["disabled"] is False
    assert result["state"] == "skipped"


def test_initial_download_submit_state_keeps_submit_cooldown_after_click() -> None:
    result = _compute_initial_download_submit_state(
        {"has_active_download": False},
        pending_submit=True,
        receipt=None,
        now_ts=100.0,
        disable_until_ts=120.0,
    )

    assert result["disabled"] is True
    assert result["state"] == "submit_cooldown"


def test_filter_retired_download_detail_rows_hides_index_minute_30m() -> None:
    rows = _filter_retired_download_detail_rows(
        [
            {"type": "stock", "status": "success"},
            {"type": "index_minute_30m", "status": "failed"},
            {"data_type": "margin", "status": "success"},
        ]
    )

    assert rows == [
        {"type": "stock", "status": "success"},
        {"data_type": "margin", "status": "success"},
    ]


def test_filter_retired_download_summary_hides_index_minute_30m_counts() -> None:
    summary = _filter_retired_download_summary(
        {
            "total_rows": 3,
            "failed_rows": 1,
            "data_types": ["stock", "index_minute_30m", "margin"],
            "by_type": {
                "stock": {"success": 1, "failed": 0, "partial": 0, "total": 1},
                "index_minute_30m": {"success": 0, "failed": 1, "partial": 0, "total": 1},
                "margin": {"success": 1, "failed": 0, "partial": 0, "total": 1},
            },
        }
    )

    assert summary["data_types"] == ["stock", "margin"]
    assert summary["total_rows"] == 2
    assert summary["failed_rows"] == 0
    assert "index_minute_30m" not in summary["by_type"]
