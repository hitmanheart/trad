"""
文件路径：tests/tools/test_max_position_size_compare_helpers.py
文件名：test_max_position_size_compare_helpers.py
文件职责：验证单票仓位上限对比工具的 offline_eval cache helper，确保同输入复用、不同仓位档位不串缓存。

我们想做什么（目标）：
- 不跑真实长回测，也能验证多档 `max_position_size` 对比脚本在相同输入下会复用 offline_eval 结果。

为什么要做（贴近炒股赚钱）：
- 如果每次 last52 复验都重复做同一份离线评估，会浪费大量时间，拖慢真正有价值的参数决策。

做完如何判断有没有用（验收）：
- 相同 cache key 第二次调用不再重复触发 offline_eval；不同仓位档位会落到不同缓存文件。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest

import zservices.trading.max_position_size_offline_compare_service as tool


def test_load_or_build_offline_eval_report_reuses_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(tool.OFF_EVAL_CACHE_ROOT_ENV, raising=False)
    calls: list[dict[str, object]] = []

    def _fake_report(**kwargs: Any) -> dict[str, object]:
        calls.append(dict(kwargs))
        return {"results": {}, "notes": ["source=fake"]}

    monkeypatch.setattr(tool, "generate_trading_plan_offline_evaluation_report", _fake_report)

    cache_key = {
        "schema_version": 1,
        "compare_inputs_sha1_12": "abc123def456",
        "position_size": "0.15",
        "plan_root": "reports/max_position_size_compare/cap_0p15",
        "position_sizing_mode_requested": "auto",
        "apply_mode": "enforce",
        "evidence_mode": "backfill",
        "eval_horizon_trading_days": 60,
    }

    rep1 = tool._load_or_build_offline_eval_report(
        cache_key=dict(cache_key),
        plan_root=Path("reports/max_position_size_compare/cap_0p15"),
        window_end="2026-03-02",
        hz=60,
    )
    rep2 = tool._load_or_build_offline_eval_report(
        cache_key=dict(cache_key),
        plan_root=Path("reports/max_position_size_compare/cap_0p15"),
        window_end="2026-03-02",
        hz=60,
    )

    assert len(calls) == 1
    assert rep1 == rep2

    cache_path = (
        tmp_path
        / "runtime_data/max_position_size_offline_compare_off_eval_cache"
        / f"2026-03-02_{tool._sha1_12(cache_key)}_trading_plan_offline_eval.json"
    )
    assert cache_path.exists()
    obj = json.loads(cache_path.read_text(encoding="utf-8"))
    assert isinstance(obj, dict)
    notes = cast(list[object], obj.get("notes") or [])
    assert any("off-eval cache" in str(note) for note in notes)


def test_load_or_build_offline_eval_report_separates_position_size_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(tool.OFF_EVAL_CACHE_ROOT_ENV, raising=False)
    calls: list[dict[str, object]] = []

    def _fake_report(**kwargs: Any) -> dict[str, object]:
        calls.append(dict(kwargs))
        return {"results": {}, "notes": [f"plan_root={kwargs.get('plan_root')}"]}

    monkeypatch.setattr(tool, "generate_trading_plan_offline_evaluation_report", _fake_report)

    key_a = {
        "schema_version": 1,
        "compare_inputs_sha1_12": "samefp123456",
        "position_size": "0.10",
        "plan_root": "reports/max_position_size_compare/cap_0p1",
        "position_sizing_mode_requested": "auto",
        "apply_mode": "enforce",
        "evidence_mode": "backfill",
        "eval_horizon_trading_days": 60,
    }
    key_b = {
        "schema_version": 1,
        "compare_inputs_sha1_12": "samefp123456",
        "position_size": "0.30",
        "plan_root": "reports/max_position_size_compare/cap_0p3",
        "position_sizing_mode_requested": "auto",
        "apply_mode": "enforce",
        "evidence_mode": "backfill",
        "eval_horizon_trading_days": 60,
    }

    tool._load_or_build_offline_eval_report(
        cache_key=dict(key_a),
        plan_root=Path("reports/max_position_size_compare/cap_0p1"),
        window_end="2026-03-02",
        hz=60,
    )
    tool._load_or_build_offline_eval_report(
        cache_key=dict(key_b),
        plan_root=Path("reports/max_position_size_compare/cap_0p3"),
        window_end="2026-03-02",
        hz=60,
    )

    assert len(calls) == 2
    cache_dir = tmp_path / "runtime_data/max_position_size_offline_compare_off_eval_cache"
    path_a = cache_dir / f"2026-03-02_{tool._sha1_12(key_a)}_trading_plan_offline_eval.json"
    path_b = cache_dir / f"2026-03-02_{tool._sha1_12(key_b)}_trading_plan_offline_eval.json"
    assert path_a.exists()
    assert path_b.exists()
    assert path_a != path_b


def test_load_or_build_offline_eval_report_prefers_env_cache_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    override_root = tmp_path / "fast_off_eval_cache"
    monkeypatch.setenv(tool.OFF_EVAL_CACHE_ROOT_ENV, str(override_root))

    def _fake_report(**kwargs: Any) -> dict[str, object]:
        return {"results": {}, "notes": [f"plan_root={kwargs.get('plan_root')}"]}

    monkeypatch.setattr(tool, "generate_trading_plan_offline_evaluation_report", _fake_report)

    cache_key = {
        "schema_version": 1,
        "compare_inputs_sha1_12": "envroot123456",
        "position_size": "0.15",
        "plan_root": "reports/max_position_size_compare/cap_0p15",
        "position_sizing_mode_requested": "auto",
        "apply_mode": "enforce",
        "evidence_mode": "backfill",
        "eval_horizon_trading_days": 60,
    }

    tool._load_or_build_offline_eval_report(
        cache_key=dict(cache_key),
        plan_root=Path("reports/max_position_size_compare/cap_0p15"),
        window_end="2026-03-02",
        hz=60,
    )

    cache_path = override_root / f"2026-03-02_{tool._sha1_12(cache_key)}_trading_plan_offline_eval.json"
    assert cache_path.exists()
