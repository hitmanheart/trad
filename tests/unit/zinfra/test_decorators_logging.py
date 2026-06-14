"""
文件路径：tests/unit/zinfra/test_decorators_logging.py
文件名：test_decorators_logging.py
文件职责：覆盖 zinfra.utils.decorators 本轮 G004/T201 治理后的关键日志与 stdout 合同，确保装饰器行为不回退。
"""

from __future__ import annotations

import logging

import pytest

import zinfra.utils.decorators as decorators
from zinfra.utils.decorators import DecoratorUtils, RetryError


def test_retry_logs_warning_before_success(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.WARNING)
    monkeypatch.setattr(decorators.time, "sleep", lambda _: None)
    utils = DecoratorUtils()
    state = {"attempts": 0}

    @utils.retry(max_attempts=2, delay=0.1, exceptions=ValueError)
    def flaky() -> str:
        state["attempts"] += 1
        if state["attempts"] == 1:
            raise ValueError("boom")
        return "ok"

    assert flaky() == "ok"
    assert state["attempts"] == 2
    assert "函数 flaky 第 1 次尝试失败，0.1 秒后重试: boom" in caplog.text


def test_retry_logs_error_on_terminal_failure(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.ERROR)
    monkeypatch.setattr(decorators.time, "sleep", lambda _: None)
    utils = DecoratorUtils()

    @utils.retry(max_attempts=2, delay=0.1, exceptions=ValueError)
    def always_fail() -> None:
        raise ValueError("still boom")

    with pytest.raises(RetryError):
        always_fail()

    assert "函数 always_fail 重试 2 次后失败: still boom" in caplog.text


def test_cache_result_logs_add_and_hit(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    utils = DecoratorUtils()
    state = {"calls": 0}

    @utils.cache_result(max_size=10)
    def cached(value: int) -> int:
        state["calls"] += 1
        return value * 2

    assert cached(3) == 6
    assert cached(3) == 6
    assert state["calls"] == 1
    assert "缓存添加: cached ->" in caplog.text
    assert "缓存命中: cached ->" in caplog.text


def test_timeit_keeps_stdout_contract_and_logs_execution_time(
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.DEBUG)

    @decorators.timeit
    def timed() -> str:
        return "done"

    assert timed() == "done"
    out = capsys.readouterr().out
    assert "timed 执行时间:" in out
    assert "函数 timed 执行时间:" in caplog.text


def test_log_call_logs_result_and_failure(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    utils = DecoratorUtils()

    @utils.log_call(log_result=True)
    def ok_func() -> str:
        return "ok"

    @utils.log_call()
    def fail_func() -> None:
        raise ValueError("bad")

    assert ok_func() == "ok"
    with pytest.raises(ValueError):
        fail_func()

    assert "调用函数: ok_func" in caplog.text
    assert "函数 ok_func 返回结果: ok" in caplog.text
    assert "函数 fail_func 执行失败: bad" in caplog.text
