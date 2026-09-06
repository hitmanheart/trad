"""历史回放编排器的纯函数契约测试。"""
from tools.run_ai_trading_decision_historical_replay_orchestrator import (
    _request_id_from_prepare,
)


def test_prepare_request_id_is_read_from_nested_outbox() -> None:
    output = '{"status":"prepared","outbox":{"request_id":"atd_nested123"}}\n'
    assert _request_id_from_prepare(output) == "atd_nested123"


def test_prepare_request_id_ignores_top_level_or_unrelated_json() -> None:
    output = (
        '{"status":"ok","request_id":"atd_wrong"}\n'
        '{"status":"prepared","outbox":{"path":"x"}}\n'
    )
    assert _request_id_from_prepare(output) is None
