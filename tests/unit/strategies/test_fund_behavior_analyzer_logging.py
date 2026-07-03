"""
文件路径：tests/unit/strategies/test_fund_behavior_analyzer_logging.py
文件名：test_fund_behavior_analyzer_logging.py
文件职责：验证 FundBehaviorAnalyzer 在本轮日志治理后的关键路径日志与既有行为保持稳定。
"""

from __future__ import annotations

import logging
import sys
import types
from collections.abc import Callable
from types import SimpleNamespace
from typing import Protocol, cast

import pandas as pd
import pytest

import config.time_window_config as time_window_config
import strategies.fund_behavior_analyzer as analyzer_module
from share.contracts.fund_behavior_analysis_contract import FundBehaviorAnalysisOutput
from strategies.fund_behavior_analyzer import FundBehaviorAnalyzer


class _DataManagerStub:
    def __init__(self, payload: object = None, exc: Exception | None = None) -> None:
        self._payload = payload
        self._exc = exc

    def get_fund_data(self, **kwargs: object) -> object:
        if self._exc is not None:
            raise self._exc
        return self._payload


class _PyMongoModuleLike(Protocol):
    ASCENDING: int
    DESCENDING: int
    MongoClient: type


class _PyMongoErrorsModuleLike(Protocol):
    PyMongoError: type[Exception]


class _MongoSettingsModuleLike(Protocol):
    DEFAULT_MONGO_URI_SLASH: str
    resolve_mongo_uri: Callable[[str | None], str]


def _install_fake_mongo(
    monkeypatch: pytest.MonkeyPatch,
    *,
    update_result: object | None = None,
    create_index_error: Exception | None = None,
    update_error: Exception | None = None,
    update_pymongo_error_message: str | None = None,
    find_one_result: dict | None = None,
    find_error: Exception | None = None,
):
    pymongo_mod = cast(_PyMongoModuleLike, types.ModuleType("pymongo"))
    pymongo_errors_mod = cast(_PyMongoErrorsModuleLike, types.ModuleType("pymongo.errors"))
    mongo_settings_mod = cast(_MongoSettingsModuleLike, types.ModuleType("zinfra.config.mongo_settings"))

    class _PyMongoError(Exception):
        pass

    class _Collection:
        def create_index(self, *args, **kwargs):
            if create_index_error is not None:
                raise create_index_error

        def update_one(self, *args, **kwargs):
            if update_pymongo_error_message is not None:
                raise _PyMongoError(update_pymongo_error_message)
            if update_error is not None:
                raise update_error
            return update_result or SimpleNamespace(upserted_id=None, modified_count=0)

        def find_one(self, *args, **kwargs):
            if find_error is not None:
                raise find_error
            return find_one_result

    collection = _Collection()

    class _Database:
        def __getitem__(self, name: str) -> _Collection:
            return collection

    class _MongoClient:
        def __init__(self, uri: str) -> None:
            self.uri = uri

        def __getitem__(self, name: str) -> _Database:
            return _Database()

    def _resolve_mongo_uri(default: str | None = None) -> str:
        return default or "mongodb://fake/"

    pymongo_mod.ASCENDING = 1
    pymongo_mod.DESCENDING = -1
    pymongo_mod.MongoClient = _MongoClient
    pymongo_errors_mod.PyMongoError = _PyMongoError
    mongo_settings_mod.DEFAULT_MONGO_URI_SLASH = "mongodb://fake/"
    mongo_settings_mod.resolve_mongo_uri = _resolve_mongo_uri

    monkeypatch.setitem(sys.modules, "pymongo", pymongo_mod)
    monkeypatch.setitem(sys.modules, "pymongo.errors", pymongo_errors_mod)
    monkeypatch.setitem(sys.modules, "zinfra.config.mongo_settings", mongo_settings_mod)
    return _PyMongoError


def test_helper_methods_log_warnings_on_bad_input(
    caplog: pytest.LogCaptureFixture,
) -> None:
    analyzer = FundBehaviorAnalyzer(data_manager=_DataManagerStub())
    caplog.set_level(logging.WARNING)

    assert analyzer._analyze_margin_data(None)["error"] == "数据分析失败"  # type: ignore[arg-type]
    assert analyzer._analyze_block_trade_data(None)["error"] == "数据分析失败"  # type: ignore[arg-type]
    assert analyzer._analyze_hsgt_data(None)["error"] == "数据分析失败"  # type: ignore[arg-type]
    assert "融资融券数据分析失败:" in caplog.text
    assert "大宗交易数据分析失败:" in caplog.text
    assert "沪深港通数据分析失败:" in caplog.text


def test_get_fund_data_and_analyze_logs_config_warning_no_data_success_and_error(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(time_window_config, "calculate_date_range", lambda **kwargs: (_ for _ in ()).throw(ValueError("cfg fail")))
    analyzer = FundBehaviorAnalyzer(data_manager=_DataManagerStub(payload={}))

    caplog.set_level(logging.INFO)
    no_data = analyzer.get_fund_data_and_analyze("000001.SZ", "2026-01-10")
    assert no_data["data_status"] == "no_data"
    assert "时间窗口配置加载失败，使用默认值: cfg fail" in caplog.text
    assert "开始获取000001.SZ的资金数据" in caplog.text
    assert "未获取到000001.SZ的资金数据" in caplog.text

    caplog.clear()
    success_payload = {
        "transaction": pd.DataFrame({"in_flow": [1], "out_flow": [0], "amount": [1], "market_cap": [1]}),
        "margin": pd.DataFrame({"rzye": [1, 2], "rqye": [1, 2]}),
    }
    analyzer_ok = FundBehaviorAnalyzer(data_manager=_DataManagerStub(payload=success_payload))
    success = analyzer_ok.get_fund_data_and_analyze("000002.SZ", "2026-01-10")
    assert success["data_status"] == "success"
    assert "成功获取000002.SZ的资金数据，共3条记录" in caplog.text

    caplog.clear()
    analyzer_bad = FundBehaviorAnalyzer(data_manager=_DataManagerStub(exc=ValueError("boom")))
    error = analyzer_bad.get_fund_data_and_analyze("000003.SZ", "2026-01-10")
    assert error["data_status"] == "error"
    assert "获取资金数据并分析失败: boom" in caplog.text


def test_detect_behavior_pattern_and_lhb_paths_log_messages(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    analyzer = FundBehaviorAnalyzer(data_manager=_DataManagerStub())
    moneyflow_data = pd.DataFrame({"trade_date": pd.date_range("2026-01-01", periods=5), "net_mf_amount": [1, 2, 3, 4, 5]})
    price_data = pd.DataFrame({"close": [10.0, 10.1, 10.2, 10.3, 10.4]})

    caplog.set_level(logging.INFO)
    out = analyzer.detect_behavior_pattern("000001.SZ", moneyflow_data, price_data=price_data, analysis_days=5)
    assert out["pattern"] in {"accumulation", "markup", "washout", "distribution"}
    assert "[000001.SZ] 检测到行为模式：" in caplog.text

    caplog.clear()
    monkeypatch.setattr(analyzer, "_detect_accumulation_pattern", lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("boom")))
    failed = analyzer.detect_behavior_pattern("000001.SZ", moneyflow_data, price_data=price_data, analysis_days=5)
    assert failed["pattern"] == "unknown"
    assert "检测资金流行为模式失败: boom" in caplog.text

    caplog.clear()
    assert analyzer._analyze_lhb_pattern(None)["lhb_error"] == "'NoneType' object has no attribute 'columns'"  # type: ignore[arg-type]
    assert "分析龙虎榜数据失败:" in caplog.text


def test_analyze_and_store_logs_validation_and_runtime_failures(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    analyzer = FundBehaviorAnalyzer(data_manager=_DataManagerStub())
    caplog.set_level(logging.ERROR)

    monkeypatch.setattr(analyzer, "get_fund_data_and_analyze", lambda symbol, trigger_date=None: {"symbol": symbol, "analysis_date": trigger_date or "2026-01-10", "data_status": "success"})
    monkeypatch.setattr(analyzer_module, "validate_output", lambda output: (False, "bad schema"))
    out = analyzer.analyze_and_store("000001.SZ", "2026-01-10", store_to_db=False)
    assert out["data_status"] == "error"
    assert "输出格式验证失败: bad schema" in caplog.text
    assert "分析并存储失败: 输出格式不符合契约: bad schema" in caplog.text

    caplog.clear()
    monkeypatch.setattr(analyzer, "get_fund_data_and_analyze", lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("boom")))
    out2 = analyzer.analyze_and_store("000001.SZ", "2026-01-10", store_to_db=False)
    assert out2["data_status"] == "error"
    assert "分析并存储失败: boom" in caplog.text


def test_mongodb_paths_log_insert_update_lookup_and_failures(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    analyzer = FundBehaviorAnalyzer(data_manager=_DataManagerStub())
    output: FundBehaviorAnalysisOutput = {
        "symbol": "000001.SZ",
        "analysis_date": "2026-01-10",
        "data_status": "success",
        "capital_flow": None,
        "behavior_pattern": None,
        "lhb_signals": None,
        "northbound_flow": None,
        "data_range": None,
        "error": None,
        "message": None,
        "created_at": "2026-01-10T00:00:00",
    }

    caplog.set_level(logging.INFO)
    _install_fake_mongo(
        monkeypatch,
        update_result=SimpleNamespace(upserted_id="abc", modified_count=0),
        create_index_error=OSError("idx fail"),
    )
    assert analyzer._store_to_mongodb(output) is True
    assert "创建MongoDB索引失败（可能已存在）: idx fail" in caplog.text
    assert "[000001.SZ] 资金行为分析结果已插入MongoDB（ID: abc）" in caplog.text

    caplog.clear()
    _install_fake_mongo(
        monkeypatch,
        update_result=SimpleNamespace(upserted_id=None, modified_count=1),
        find_one_result={"_id": "1", "symbol": "000001.SZ", "analysis_date": "2026-01-10"},
    )
    assert analyzer._store_to_mongodb(output) is True
    latest = analyzer.get_latest_analysis("000001.SZ")
    assert latest is not None
    assert latest["analysis_date"] == "2026-01-10"
    assert "[000001.SZ] 资金行为分析结果已更新MongoDB" in caplog.text
    assert "[000001.SZ] 从MongoDB获取最新分析结果: 2026-01-10" in caplog.text

    caplog.clear()
    _install_fake_mongo(monkeypatch, find_one_result=None)
    assert analyzer.get_latest_analysis("000001.SZ") is None
    assert "[000001.SZ] MongoDB中未找到分析结果" in caplog.text

    caplog.clear()
    _install_fake_mongo(monkeypatch, update_pymongo_error_message="db down")
    assert analyzer._store_to_mongodb(output) is False
    assert "MongoDB存储失败: db down" in caplog.text

    caplog.clear()
    _install_fake_mongo(monkeypatch, update_error=OSError("disk fail"))
    assert analyzer._store_to_mongodb(output) is False
    assert "存储到MongoDB时发生未知错误: disk fail" in caplog.text

    caplog.clear()
    _install_fake_mongo(monkeypatch, find_error=OSError("lookup fail"))
    assert analyzer.get_latest_analysis("000001.SZ") is None
    assert "从MongoDB获取分析结果失败: lookup fail" in caplog.text
