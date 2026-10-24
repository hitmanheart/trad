"""
文件路径：tests/tools/test_position_sizing_compare_helpers.py
文件名：test_position_sizing_compare_helpers.py
文件职责：验证 PositionSizing 对比工具的 offline_eval cache helper，确保同输入复用、A/B 分支不串缓存。

我们想做什么（目标）：
- 不跑真实长回测，也能验证 PositionSizing 对比脚本在相同输入下会复用 offline_eval 结果。

为什么要做（贴近炒股赚钱）：
- 如果每次 last52 复验都重复做同一份离线评估，会浪费大量时间，拖慢真正有价值的训练和业务验收。

做完如何判断有没有用（验收）：
- 相同 cache key 第二次调用不再重复触发 offline_eval；不同 branch 的 key 会落到不同缓存文件。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from unittest.mock import Mock

import zservices.trading.position_sizing_mode_offline_compare_service as tool


def test_load_or_build_offline_eval_report_reuses_cache(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(tool.OFF_EVAL_CACHE_ROOT_ENV, raising=False)
    calls: list[dict[str, object]] = []

    def _fake_report(**kwargs):
        calls.append(dict(kwargs))
        return {"results": {}, "notes": ["source=fake"]}

    monkeypatch.setattr(tool, "generate_trading_plan_offline_evaluation_report", _fake_report)

    cache_key = {
        "schema_version": 1,
        "compare_inputs_sha1_12": "abc123def456",
        "branch": "a",
        "plan_root": "reports/position_sizing_mode_compare/plans_a",
        "mode": "kelly_cap_only",
        "apply_mode": "enforce",
        "evidence_mode": "backfill",
        "eval_horizon_trading_days": 60,
    }

    rep1 = tool._load_or_build_offline_eval_report(
        cache_key=dict(cache_key),
        plan_root=Path("reports/position_sizing_mode_compare/plans_a"),
        window_end="2026-03-02",
        hz=60,
    )
    rep2 = tool._load_or_build_offline_eval_report(
        cache_key=dict(cache_key),
        plan_root=Path("reports/position_sizing_mode_compare/plans_a"),
        window_end="2026-03-02",
        hz=60,
    )

    assert len(calls) == 1
    assert rep1 == rep2

    cache_path = tmp_path / "runtime_data/position_sizing_mode_offline_compare_off_eval_cache" / f"2026-03-02_{tool._sha1_12(cache_key)}_trading_plan_offline_eval.json"
    assert cache_path.exists()
    obj = json.loads(cache_path.read_text(encoding="utf-8"))
    assert any("off-eval cache" in str(x) for x in (obj.get("notes") or []))


def test_load_or_build_offline_eval_report_separates_branch_cache(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(tool.OFF_EVAL_CACHE_ROOT_ENV, raising=False)
    calls: list[dict[str, object]] = []

    def _fake_report(**kwargs):
        calls.append(dict(kwargs))
        return {"results": {}, "notes": [f"plan_root={kwargs.get('plan_root')}"]}

    monkeypatch.setattr(tool, "generate_trading_plan_offline_evaluation_report", _fake_report)

    key_a = {
        "schema_version": 1,
        "compare_inputs_sha1_12": "samefp123456",
        "branch": "a",
        "plan_root": "reports/position_sizing_mode_compare/plans_a",
        "mode": "kelly_cap_only",
        "apply_mode": "enforce",
        "evidence_mode": "backfill",
        "eval_horizon_trading_days": 60,
    }
    key_b = {
        "schema_version": 1,
        "compare_inputs_sha1_12": "samefp123456",
        "branch": "b",
        "plan_root": "reports/position_sizing_mode_compare/plans_b",
        "mode": "bayes_kelly",
        "apply_mode": "enforce",
        "evidence_mode": "backfill",
        "eval_horizon_trading_days": 60,
    }

    tool._load_or_build_offline_eval_report(
        cache_key=dict(key_a),
        plan_root=Path("reports/position_sizing_mode_compare/plans_a"),
        window_end="2026-03-02",
        hz=60,
    )
    tool._load_or_build_offline_eval_report(
        cache_key=dict(key_b),
        plan_root=Path("reports/position_sizing_mode_compare/plans_b"),
        window_end="2026-03-02",
        hz=60,
    )

    assert len(calls) == 2
    cache_dir = tmp_path / "runtime_data/position_sizing_mode_offline_compare_off_eval_cache"
    path_a = cache_dir / f"2026-03-02_{tool._sha1_12(key_a)}_trading_plan_offline_eval.json"
    path_b = cache_dir / f"2026-03-02_{tool._sha1_12(key_b)}_trading_plan_offline_eval.json"
    assert path_a.exists()
    assert path_b.exists()
    assert path_a != path_b


def test_load_or_build_offline_eval_report_prefers_env_cache_root(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    override_root = tmp_path / "fast_off_eval_cache"
    monkeypatch.setenv(tool.OFF_EVAL_CACHE_ROOT_ENV, str(override_root))

    def _fake_report(**kwargs):
        return {"results": {}, "notes": [f"plan_root={kwargs.get('plan_root')}"]}

    monkeypatch.setattr(tool, "generate_trading_plan_offline_evaluation_report", _fake_report)

    cache_key = {
        "schema_version": 1,
        "compare_inputs_sha1_12": "envroot123456",
        "branch": "a",
        "plan_root": "reports/position_sizing_mode_compare/plans_a",
        "mode": "kelly_cap_only",
        "apply_mode": "enforce",
        "evidence_mode": "backfill",
        "eval_horizon_trading_days": 60,
    }

    tool._load_or_build_offline_eval_report(
        cache_key=dict(cache_key),
        plan_root=Path("reports/position_sizing_mode_compare/plans_a"),
        window_end="2026-03-02",
        hz=60,
    )

    cache_path = override_root / f"2026-03-02_{tool._sha1_12(cache_key)}_trading_plan_offline_eval.json"
    assert cache_path.exists()


def test_run_one_reuses_cache_only_for_unchanged_plan_bytes(tmp_path, monkeypatch) -> None:
    """Real run_one wiring binds each arm's evaluation to its persisted plan bytes."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(tool.OFF_EVAL_CACHE_ROOT_ENV, raising=False)
    calls: list[dict[str, object]] = []

    def _fake_report(**kwargs):
        calls.append(dict(kwargs))
        return {"results": {"call": len(calls)}, "notes": []}

    monkeypatch.setattr(tool, "generate_trading_plan_offline_evaluation_report", _fake_report)
    monkeypatch.setattr(tool, "resolve_calibration_for_window", lambda **_kwargs: {})
    monkeypatch.setattr(tool, "resolve_posterior_for_window", lambda **_kwargs: {})
    monkeypatch.setattr(tool, "_preflight_evidence", lambda **_kwargs: {})
    monkeypatch.setattr(tool, "calibration_evidence_for_offline_compare", lambda _path: None)
    monkeypatch.setattr(tool, "posterior_evidence_for_offline_compare", lambda _path: None)
    monkeypatch.setattr(tool, "try_build_compare_account_config", lambda **_kwargs: {})
    monkeypatch.setattr(tool, "OUT_HIST_DIR", tmp_path / "history")
    monkeypatch.setattr(tool, "OUT_LAST", tmp_path / "last.json")

    day = "2026-03-02"
    plan_root_a = tmp_path / "plans_a"
    plan_root_b = tmp_path / "plans_b"
    source_path = tool._plan_path_for(plan_root_a, day=day)
    target_path = tool._plan_path_for(plan_root_b, day=day)
    source_path.parent.mkdir(parents=True, exist_ok=True)
    source_path.write_text(
        json.dumps({"plan_metadata": {"as_of_date": day}, "signals": []}) + "\n",
        encoding="utf-8",
    )
    cfg = tool.TradingPlanGenerationConfig()
    tool.write_fair_replay_position_sizing_plan(
        source_plan_path=source_path,
        target_plan_path=target_path,
        mode="kelly_cap_only",
        apply_mode="enforce",
        cfg=cfg,
        overwrite=False,
        account_config={},
    )
    args = argparse.Namespace(
        eval_horizon_trading_days=1,
        mode_a="kelly_cap_only",
        mode_b="kelly_cap_only",
        apply_mode="enforce",
        overwrite_plans=False,
        max_trade_fraction_per_day=0.5,
        snapshot_root=str(tmp_path / "snapshots"),
        plan_root_a=str(plan_root_a),
        plan_root_b=str(plan_root_b),
        require_evidence=False,
        resume=False,
    )

    def _run():
        return tool.run_one(
            args=args,
            window_end=day,
            fp_sha12="samefp123456",
            fp_obj={"plan_root_a": str(plan_root_a), "plan_root_b": str(plan_root_b)},
            cal_svc=Mock(spec=tool.TradingCalendarService),
            plan_cfg=cfg,
            preflight={},
            window_days_override=[day],
            skip_plan_generation=True,
            off_eval_cache_key_a=tool._build_off_eval_cache_key(
                plan_root=str(plan_root_a),
                mode=args.mode_a,
                apply_mode=args.apply_mode,
                eval_horizon_trading_days=1,
                max_trade_fraction_per_day=0.5,
            ),
            off_eval_cache_key_b=tool._build_off_eval_cache_key(
                plan_root=str(plan_root_b),
                mode=args.mode_b,
                apply_mode=args.apply_mode,
                eval_horizon_trading_days=1,
                max_trade_fraction_per_day=0.5,
            ),
        )

    first = _run()
    second = _run()
    assert len(calls) == 2
    assert first["artifacts"]["plan_content_sha256_a"] == second["artifacts"]["plan_content_sha256_a"]
    # Preserve JSON semantics and the B source identity; only actual A file bytes differ.
    source_path.write_bytes(source_path.read_bytes() + b"\n")
    third = _run()
    assert len(calls) == 3
    assert calls[-1]["plan_root"] == plan_root_a.as_posix()
    assert third["artifacts"]["plan_content_sha256_a"] != first["artifacts"]["plan_content_sha256_a"]
    assert third["artifacts"]["plan_content_sha256_b"] == first["artifacts"]["plan_content_sha256_b"]
    assert all(call["write"] is False for call in calls)


def test_maybe_resume_skip_requires_fingerprint_and_current_plan_content(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(tool, "OUT_HIST_DIR", tmp_path / "history")
    plan_root_a = tmp_path / "plans_a"
    plan_root_b = tmp_path / "plans_b"
    day = "2026-03-02"
    for root, value in ((plan_root_a, 1), (plan_root_b, 2)):
        path = tool._plan_path_for(root, day=day)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"value": value}) + "\n", encoding="utf-8")

    fp_sha12 = "samefp123456"
    fp_obj = {"plan_root_a": str(plan_root_a), "plan_root_b": str(plan_root_b)}
    content_a = tool._plan_root_content_sha256(plan_root=plan_root_a, days=[day])
    content_b = tool._plan_root_content_sha256(plan_root=plan_root_b, days=[day])
    history_path = tool.OUT_HIST_DIR / f"{day}_resume_position_sizing_mode_offline_compare.json"
    history_path.parent.mkdir(parents=True, exist_ok=True)

    def _write_history(inputs_fingerprint: object, artifacts: dict[str, object]) -> None:
        history_path.write_text(
            json.dumps(
                {
                    "status": "ok",
                    "inputs_fingerprint": inputs_fingerprint,
                    "artifacts": artifacts,
                }
            )
            + "\n",
            encoding="utf-8",
        )

    artifacts = {
        "window_days": [day],
        "plan_content_sha256_a": content_a,
        "plan_content_sha256_b": content_b,
    }
    _write_history({}, artifacts)
    assert tool._maybe_resume_skip(window_end=day, fp_sha12=fp_sha12, fp_obj=fp_obj) is None

    _write_history({"sha1_12": "oldfp1234567"}, artifacts)
    assert tool._maybe_resume_skip(window_end=day, fp_sha12=fp_sha12, fp_obj=fp_obj) is None

    _write_history(
        {"sha1_12": fp_sha12},
        {**artifacts, "plan_content_sha256_b": "stale-content"},
    )
    assert tool._maybe_resume_skip(window_end=day, fp_sha12=fp_sha12, fp_obj=fp_obj) is None

    _write_history({"sha1_12": fp_sha12}, artifacts)
    resumed = tool._maybe_resume_skip(window_end=day, fp_sha12=fp_sha12, fp_obj=fp_obj)
    assert resumed is not None
    assert any("resume_hit:" in str(note) for note in resumed["notes"])
    plan_path_b = tool._plan_path_for(plan_root_b, day=day)
    plan_path_b.write_bytes(plan_path_b.read_bytes() + b"\n")
    assert tool._maybe_resume_skip(window_end=day, fp_sha12=fp_sha12, fp_obj=fp_obj) is None


def test_position_sizing_off_eval_cache_key_is_single_arm_reusable() -> None:
    key1 = tool._build_off_eval_cache_key(  # noqa: SLF001
        plan_root="reports/position_sizing_mode_compare/plans_b",
        mode="bayes_kelly",
        apply_mode="enforce",
        eval_horizon_trading_days=60,
        max_trade_fraction_per_day=0.5,
    )
    key2 = tool._build_off_eval_cache_key(  # noqa: SLF001
        plan_root="reports/position_sizing_mode_compare/plans_b",
        mode="bayes_kelly",
        apply_mode="enforce",
        eval_horizon_trading_days=60,
        max_trade_fraction_per_day=0.5,
    )
    key3 = tool._build_off_eval_cache_key(  # noqa: SLF001
        plan_root="reports/position_sizing_mode_compare/overlay/plans_a",
        mode="bayes_kelly",
        apply_mode="enforce",
        eval_horizon_trading_days=60,
        max_trade_fraction_per_day=0.5,
    )

    assert key1 == key2
    assert key1["cache_scope"] == "position_sizing_mode_single_arm_offline_eval_v5"
    assert "compare_inputs_sha1_12" not in key1
    assert "branch" not in key1
    assert key1 != key3
