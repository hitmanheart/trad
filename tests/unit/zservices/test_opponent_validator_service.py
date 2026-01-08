"""Regression test: OpponentValidatorService is monitoring-only and must not block.

This test ensures missing/unavailable MongoDB results in a skipped status instead
of raising exceptions that could break daily_workflow.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace


def test_opponent_validator_service_skipped_when_mongo_unavailable(monkeypatch) -> None:
    class _FakeAdmin:
        def command(self, *_args, **_kwargs):
            raise RuntimeError("mongo not available")

    class _FakeClient:
        def __init__(self, *_args, **_kwargs):
            self.admin = _FakeAdmin()

        def close(self) -> None:
            return None

    fake_pymongo = SimpleNamespace(MongoClient=_FakeClient)
    monkeypatch.setitem(sys.modules, "pymongo", fake_pymongo)

    from zservices.jobs.opponent_validator_service import OpponentValidatorService

    svc = OpponentValidatorService()
    res = svc.run_weekly_validation(trace_id="test-trace")
    assert isinstance(res, dict)
    assert res.get("status") == "skipped"
    assert res.get("reason") == "mongo_unavailable"
