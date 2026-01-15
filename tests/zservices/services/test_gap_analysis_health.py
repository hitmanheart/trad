# mypy: ignore-errors
#!/usr/bin/env python3
"""Targeted health checks for GapAnalysisService dependencies."""

import sys
import types
from datetime import timedelta

if "dotenv" not in sys.modules:
    dotenv_stub = types.SimpleNamespace(load_dotenv=lambda *_, **__: None)
    sys.modules["dotenv"] = dotenv_stub

if "sklearn" not in sys.modules:
    sklearn_module = types.ModuleType("sklearn")
    preprocessing_module = types.ModuleType("sklearn.preprocessing")
    feature_extraction_module = types.ModuleType("sklearn.feature_extraction")
    text_feature_module = types.ModuleType("sklearn.feature_extraction.text")

    class _IdentityScaler:
        def __init__(self, *args, **kwargs):
            pass

        def fit(self, *args, **kwargs):
            return self

        def transform(self, data):
            return data

        def fit_transform(self, data, *args, **kwargs):
            return self.transform(data)

    class _DummyVectorizer:
        def __init__(self, *args, **kwargs):
            pass

        def fit(self, *args, **kwargs):
            return self

        def transform(self, data):
            return data

        def fit_transform(self, data, *args, **kwargs):
            return data

    preprocessing_module.MinMaxScaler = _IdentityScaler
    preprocessing_module.StandardScaler = _IdentityScaler

    text_feature_module.TfidfVectorizer = _DummyVectorizer
    feature_extraction_module.text = text_feature_module

    sklearn_module.preprocessing = preprocessing_module
    sklearn_module.feature_extraction = feature_extraction_module

    sys.modules["sklearn"] = sklearn_module
    sys.modules["sklearn.preprocessing"] = preprocessing_module
    sys.modules["sklearn.feature_extraction"] = feature_extraction_module
    sys.modules["sklearn.feature_extraction.text"] = text_feature_module

if "psutil" not in sys.modules:
    psutil_stub = types.SimpleNamespace(
        cpu_percent=lambda *_, **__: 0.0,
        virtual_memory=lambda: types.SimpleNamespace(percent=0.0),
    )
    sys.modules["psutil"] = psutil_stub

if "jieba" not in sys.modules:
    jieba_stub = types.SimpleNamespace(
        cut=lambda text, *_, **__: text.split(),
        lcut=lambda text, *_, **__: text.split(),
    )
    sys.modules["jieba"] = jieba_stub

if "akshare" not in sys.modules:
    sys.modules["akshare"] = types.SimpleNamespace()

if "vaderSentiment" not in sys.modules:
    vader_module = types.ModuleType("vaderSentiment")
    sentiment_module = types.ModuleType("vaderSentiment.vaderSentiment")

    class _DummySentimentIntensityAnalyzer:
        def __init__(self, *args, **kwargs):
            pass

        def polarity_scores(self, text):
            return {"neg": 0.0, "neu": 1.0, "pos": 0.0, "compound": 0.0}

    sentiment_module.SentimentIntensityAnalyzer = _DummySentimentIntensityAnalyzer
    vader_module.vaderSentiment = sentiment_module

    sys.modules["vaderSentiment"] = vader_module
    sys.modules["vaderSentiment.vaderSentiment"] = sentiment_module

if "feedparser" not in sys.modules:
    feedparser_stub = types.SimpleNamespace(parse=lambda *_, **__: {"entries": []})
    sys.modules["feedparser"] = feedparser_stub

if "requests" not in sys.modules:
    requests_stub = types.SimpleNamespace(
        get=lambda *_, **__: types.SimpleNamespace(status_code=200, json=dict),
        post=lambda *_, **__: types.SimpleNamespace(status_code=200, json=dict),
    )
    sys.modules["requests"] = requests_stub

if "bs4" not in sys.modules:

    class _DummyBeautifulSoup:
        def __init__(self, *args, **kwargs):
            pass

        def find_all(self, *args, **kwargs):
            return []

        def select(self, *args, **kwargs):
            return []

    bs4_module = types.SimpleNamespace(BeautifulSoup=_DummyBeautifulSoup)
    sys.modules["bs4"] = bs4_module

if "joblib" not in sys.modules:
    joblib_stub = types.SimpleNamespace(dump=lambda *_, **__: None, load=lambda *_, **__: None)
    sys.modules["joblib"] = joblib_stub

if "apscheduler" not in sys.modules:
    apscheduler_module = types.ModuleType("apscheduler")
    schedulers_module = types.ModuleType("apscheduler.schedulers")
    background_module = types.ModuleType("apscheduler.schedulers.background")

    class _DummyScheduler:
        def __init__(self, *args, **kwargs):
            pass

        def add_job(self, *args, **kwargs):
            return None

        def start(self):
            return None

        def shutdown(self, *args, **kwargs):
            return None

    background_module.BackgroundScheduler = _DummyScheduler

    triggers_module = types.ModuleType("apscheduler.triggers")
    interval_module = types.ModuleType("apscheduler.triggers.interval")
    cron_module = types.ModuleType("apscheduler.triggers.cron")

    class _DummyTrigger:
        def __init__(self, *args, **kwargs):
            pass

    interval_module.IntervalTrigger = _DummyTrigger

    class _DummyCronTrigger:
        def __init__(self, *args, **kwargs):
            pass

    cron_module.CronTrigger = _DummyCronTrigger

    apscheduler_module.schedulers = schedulers_module
    schedulers_module.background = background_module
    apscheduler_module.triggers = triggers_module
    triggers_module.interval = interval_module
    triggers_module.cron = cron_module

    sys.modules["apscheduler"] = apscheduler_module
    sys.modules["apscheduler.schedulers"] = schedulers_module
    sys.modules["apscheduler.schedulers.background"] = background_module
    sys.modules["apscheduler.triggers"] = triggers_module
    sys.modules["apscheduler.triggers.interval"] = interval_module
    sys.modules["apscheduler.triggers.cron"] = cron_module

if "torch" not in sys.modules:

    class _DummyTensor:
        def __init__(self, *args, **kwargs):
            self.data = args[0] if args else None

        def to(self, *args, **kwargs):
            return self

    torch_stub = types.SimpleNamespace(tensor=lambda *args, **kwargs: _DummyTensor(*args, **kwargs))
    torch_stub.nn = types.SimpleNamespace(Module=object)
    sys.modules["torch"] = torch_stub

from unittest.mock import Mock

import pytest

import zservices.data.gap_analysis_service as gap_module
from zinfra.exceptions import BusinessLogicError
from zservices.data.gap_analysis_service import GapAnalysisService
from zservices.trading.calendar_service import CalendarSource


def _make_service_for_health_checks() -> GapAnalysisService:
    service = GapAnalysisService.__new__(GapAnalysisService)
    service.logger = Mock()
    service._last_dependency_health_check = None
    service._dependency_health_interval = timedelta(minutes=5)
    return service


def test_dependency_health_failure_reports_and_raises(monkeypatch) -> None:
    service = _make_service_for_health_checks()

    baseline_mock = Mock()
    baseline_mock.check_health.side_effect = RuntimeError("baseline down")
    service.data_baseline_service = baseline_mock

    calendar_mock = Mock()
    calendar_mock.check_health.return_value = None
    monkeypatch.setattr("zservices.data.gap_analysis.mixins.init_config_mixin.get_calendar_service", lambda: calendar_mock)

    audit_log_mock = Mock()
    monkeypatch.setattr(gap_module.audit_logger, "log", audit_log_mock)

    with pytest.raises(BusinessLogicError):
        service._ensure_dependency_health("trace", force_refresh=True)

    audit_log_mock.assert_called_once()
    baseline_mock.check_health.assert_called_once()
    calendar_mock.check_health.assert_not_called()


def test_get_trading_days_detects_calendar_fallback(monkeypatch) -> None:
    service = _make_service_for_health_checks()

    fallback_calendar = Mock()
    fallback_calendar.get_trading_days.return_value = Mock(
        trading_days=[],
        source=CalendarSource.WORKDAY_FALLBACK,
        cache_hit=False,
        error_message=None,
    )
    # 关键：_get_trading_days 从 init_config_mixin 引用 get_calendar_service
    monkeypatch.setattr(
        "zservices.data.gap_analysis.mixins.init_config_mixin.get_calendar_service",
        lambda: fallback_calendar,
    )

    audit_log_mock = Mock()
    monkeypatch.setattr(gap_module.audit_logger, "log", audit_log_mock)

    with pytest.raises(BusinessLogicError):
        service._get_trading_days("2024-01-01", "2024-01-07")

    audit_log_mock.assert_called_once()
    fallback_calendar.get_trading_days.assert_called_once()
