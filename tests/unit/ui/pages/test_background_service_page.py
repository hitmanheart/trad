"""Focused tests for BackgroundServicePage helpers."""

from unittest.mock import MagicMock

import pandas as pd
import pytest

from ui.pages.background_service_page import BackgroundServicePage


class DummyExpander:
    def __init__(self, recorder):
        self.recorder = recorder

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def write(self, message):
        self.recorder.append(message)


@pytest.mark.parametrize(
    "results, expected_call",
    [
        ({"svc1": True, "svc2": True}, "success"),
        ({"svc1": True, "svc2": False}, "warning"),
        ({"svc1": False}, "error"),
    ],
)
def test_show_batch_operation_results(monkeypatch, results, expected_call):
    page = BackgroundServicePage.__new__(BackgroundServicePage)

    success = MagicMock()
    warning = MagicMock()
    error = MagicMock()
    writes: list[str] = []

    monkeypatch.setattr("ui.pages.background_service_page.st.success", success)
    monkeypatch.setattr("ui.pages.background_service_page.st.warning", warning)
    monkeypatch.setattr("ui.pages.background_service_page.st.error", error)
    monkeypatch.setattr(
        "ui.pages.background_service_page.st.expander",
        lambda *args, **kwargs: DummyExpander(writes),
    )
    monkeypatch.setattr(
        "ui.pages.background_service_page.st.write",
        lambda message: writes.append(message),
    )

    page._show_batch_operation_results("maintenance", results)

    called = {
        "success": success.called,
        "warning": warning.called,
        "error": error.called,
    }
    assert called[expected_call] is True
    assert sum(called.values()) == 1
    assert len(writes) == len(results)


def test_format_uptime_formats_ranges():
    page = BackgroundServicePage.__new__(BackgroundServicePage)

    assert page._format_uptime(45) == "45\u79d2"
    assert page._format_uptime(125) == "2\u52065\u79d2"
    assert page._format_uptime(4500) == "1\u5c0f\u65f615\u5206\u949f"
    assert page._format_uptime(200000) == "2\u59297\u5c0f\u65f6"


def test_generate_sample_logs(monkeypatch):
    page = BackgroundServicePage.__new__(BackgroundServicePage)

    # Make randomness deterministic for the test
    monkeypatch.setattr("random.choice", lambda seq: seq[0])

    logs = page._generate_sample_logs(3)

    assert len(logs) == 3
    assert logs[0].startswith("[") and "]" in logs[0]


def test_generate_performance_chart_data_shapes():
    page = BackgroundServicePage.__new__(BackgroundServicePage)

    data = page._generate_performance_chart_data()

    assert set(data.keys()) == {"cpu_usage", "memory_usage"}

    for frame in data.values():
        assert isinstance(frame, pd.DataFrame)
        assert frame.shape[0] == 24
        assert frame.index.tolist() == list(range(24))
        assert ((frame.values >= 0) & (frame.values <= 100)).all()
