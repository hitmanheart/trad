"""
文件路径：tests/tools/test_exit_policy_compare_helpers.py
文件名：test_exit_policy_compare_helpers.py
文件职责：验证 ExitPolicy 对比 service 的 offline_eval cache helper，确保相同输入复用、不同基线不串缓存。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import zservices.trading.exit_policy_offline_compare_service as tool


def test_load_or_build_off_eval_report_reuses_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(tool.OFF_EVAL_CACHE_ROOT_ENV, raising=False)
    calls: list[dict[str, object]] = []

    def _fake_report(**kwargs: Any) -> dict[str, object]:
        calls.append(dict(kwargs))
        return {'results': {}, 'notes': ['source=fake']}

    monkeypatch.setattr(tool, 'generate_trading_plan_offline_evaluation_report', _fake_report)

    cache_key = {
        'baseline_off_sha1_12': 'abc123def456',
        'eval_horizon_trading_days': 60,
        'plan_root_off': 'reports/exit_policy_compare/plans_off',
    }

    rep1 = tool._load_or_build_off_eval_report(
        cache_key=dict(cache_key),
        plan_root=Path('reports/exit_policy_compare/plans_off'),
        window_end='2026-03-02',
        hz=60,
    )
    rep2 = tool._load_or_build_off_eval_report(
        cache_key=dict(cache_key),
        plan_root=Path('reports/exit_policy_compare/plans_off'),
        window_end='2026-03-02',
        hz=60,
    )

    assert len(calls) == 1
    assert rep1 == rep2
    cache_path = (
        tmp_path
        / 'runtime_data/exit_policy_offline_compare_off_eval_cache'
        / f"2026-03-02_{tool._sha1_12(cache_key)}_trading_plan_offline_eval.json"
    )
    assert cache_path.exists()
    obj = json.loads(cache_path.read_text(encoding='utf-8'))
    assert any('off-branch cache' in str(x) for x in (obj.get('notes') or []))


def test_load_or_build_off_eval_report_prefers_env_cache_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    override_root = tmp_path / "fast_off_eval_cache"
    monkeypatch.setenv(tool.OFF_EVAL_CACHE_ROOT_ENV, str(override_root))

    def _fake_report(**kwargs: Any) -> dict[str, object]:
        return {"results": {}, "notes": [f"plan_root={kwargs.get('plan_root')}"]}

    monkeypatch.setattr(tool, 'generate_trading_plan_offline_evaluation_report', _fake_report)

    cache_key = {
        'baseline_off_sha1_12': 'envroot123456',
        'eval_horizon_trading_days': 60,
        'plan_root_off': 'reports/exit_policy_compare/plans_off',
    }

    tool._load_or_build_off_eval_report(
        cache_key=dict(cache_key),
        plan_root=Path('reports/exit_policy_compare/plans_off'),
        window_end='2026-03-02',
        hz=60,
    )

    cache_path = override_root / f"2026-03-02_{tool._sha1_12(cache_key)}_trading_plan_offline_eval.json"
    assert cache_path.exists()
