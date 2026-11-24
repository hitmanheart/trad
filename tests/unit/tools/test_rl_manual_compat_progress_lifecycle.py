"""
文件路径：tests/unit/tools/test_rl_manual_compat_progress_lifecycle.py
文件名：test_rl_manual_compat_progress_lifecycle.py
文件职责：验证手工 RL 训练的进度、信号与生命周期处理。
"""

import argparse
import json
import os
import signal
import sys
from pathlib import Path

import pytest

import tools.run_rl_manual_compat_training as manual_tool_mod
import tools.show_rl_training_batch_summary as show_batch_summary_mod
import tools.write_rl_training_handoff as write_handoff_mod
from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools import rl_manual_compat_runtime_helpers as manual_runtime_helpers
from tools.rl_manual_compat_runtime_helpers import (
    _build_high_budget_batch_finished_event_detail,
    _build_high_budget_child_progress_update,
    _build_high_budget_pass_completed_event_detail,
    _build_high_budget_pass_started_event_detail,
    _build_high_budget_preflight_passed_event_detail,
    _build_high_budget_runtime_exception_event_detail,
    _build_high_budget_terminal_summary_payload,
    _build_high_budget_termination_event_detail,
    _build_progress_payload,
    _build_registry_write_gate_summary_line,
    _estimate_high_budget_eta_from_child_task,
)
from tools.show_rl_training_batch_summary import (
    _build_fundamental_runtime_summary as build_batch_fundamental_runtime_summary,
    _build_market_env_summary as build_batch_market_env_summary,
    _build_registry_write_gate_summary as build_batch_registry_write_gate_summary,
    _build_sector_env_summary as build_batch_sector_env_summary,
)
from tools.write_rl_training_handoff import (
    _build_fundamental_runtime_summary as build_handoff_fundamental_runtime_summary,
    _build_market_env_summary as build_handoff_market_env_summary,
    _build_registry_write_gate_summary as build_handoff_registry_write_gate_summary,
    _build_sector_env_summary as build_handoff_sector_env_summary,
)


def json_dumps(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


def test_build_initial_high_budget_progress_context_uses_runtime_helper_and_preserves_payload() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_initial_high_budget_progress_context is (
        manual_runtime_helpers._build_initial_high_budget_progress_context
    )

    out = manual_tool._build_initial_high_budget_progress_context(
        traders=["stable", "trend"],
        sequential_passes=3,
    )

    assert out == {
        "total_units": 6,
        "progress_state": {
            "completed_units": 0,
            "completed_traders": [],
            "active_traders": [],
            "current_pass_index": None,
            "last_completed_trader": "",
            "last_event": "initialized",
            "last_event_detail": {},
        },
    }
    assert manual_tool._build_initial_high_budget_progress_context(
        traders=[],
        sequential_passes=0,
    )["total_units"] == 1


def test_build_high_budget_pass_event_details_use_runtime_helpers_and_preserve_payload() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_high_budget_batch_finished_event_detail is (
        manual_runtime_helpers._build_high_budget_batch_finished_event_detail
    )
    assert manual_tool._build_high_budget_termination_event_detail is (
        manual_runtime_helpers._build_high_budget_termination_event_detail
    )
    assert manual_tool._build_high_budget_runtime_exception_event_detail is (
        manual_runtime_helpers._build_high_budget_runtime_exception_event_detail
    )
    assert manual_tool._build_high_budget_preflight_passed_event_detail is (
        manual_runtime_helpers._build_high_budget_preflight_passed_event_detail
    )
    assert manual_tool._build_high_budget_pass_started_event_detail is (
        manual_runtime_helpers._build_high_budget_pass_started_event_detail
    )
    assert manual_tool._build_high_budget_pass_completed_event_detail is (
        manual_runtime_helpers._build_high_budget_pass_completed_event_detail
    )
    assert _build_high_budget_pass_started_event_detail is (
        manual_runtime_helpers._build_high_budget_pass_started_event_detail
    )
    assert _build_high_budget_pass_completed_event_detail is (
        manual_runtime_helpers._build_high_budget_pass_completed_event_detail
    )

    batch_finished = _build_high_budget_batch_finished_event_detail(
        report={"acceptance_summary": {"status": "accepted", "completed_traders": ["stable"]}}
    )
    termination = _build_high_budget_termination_event_detail(message="received_SIGTERM")
    runtime_exception = _build_high_budget_runtime_exception_event_detail(exc=ValueError("bad input"))
    preflight_passed = _build_high_budget_preflight_passed_event_detail(
        generated_schedule_path=Path("runtime_data/tmp/pass1.json"),
        total_units=8,
    )
    started = _build_high_budget_pass_started_event_detail(
        pass_index=2,
        pass_seed=49,
        generated_schedule_path=Path("runtime_data/tmp/pass2.json"),
        continue_overrides={
            "trend": {"force_continue_artifact_id": "artifact_t"},
            "stable": {"force_continue_artifact_id": "artifact_s"},
        },
    )
    completed = _build_high_budget_pass_completed_event_detail(
        pass_index=2,
        pass_seed=49,
        non_continue_traders=["explorer"],
        pass_report={"execution": {"wall_seconds": 12.5}},
    )

    assert batch_finished == {
        "acceptance_summary": {"status": "accepted", "completed_traders": ["stable"]},
    }
    assert _build_high_budget_batch_finished_event_detail(report={}) == {"acceptance_summary": {}}
    assert termination == {"message": "received_SIGTERM"}
    assert _build_high_budget_termination_event_detail(message="") == {"message": "terminated"}
    assert runtime_exception == {
        "error_type": "ValueError",
        "error_message": "bad input",
    }
    assert preflight_passed == {
        "generated_schedule_path": "runtime_data/tmp/pass1.json",
        "total_units": 8,
    }
    assert started == {
        "pass_index": 2,
        "pass_seed": 49,
        "generated_schedule_path": "runtime_data/tmp/pass2.json",
        "continue_override_traders": ["stable", "trend"],
        "continue_override_source": "best_so_far_pass",
        "continue_override_artifacts": {
            "stable": "artifact_s",
            "trend": "artifact_t",
        },
    }
    assert completed == {
        "pass_index": 2,
        "all_self_bootstrap_continue": False,
        "non_continue_traders": ["explorer"],
        "pass_seed": 49,
        "pass_wall_seconds": 12.5,
    }
    assert _build_high_budget_pass_completed_event_detail(
        pass_index=3,
        pass_seed=56,
        non_continue_traders=[],
        pass_report={},
    )["all_self_bootstrap_continue"] is True


def test_build_high_budget_signal_interrupt_message_preserves_signal_names() -> None:
    assert manual_runtime_helpers._build_high_budget_signal_interrupt_message(
        signum=int(signal.SIGTERM),
        signal_name_exceptions=(ValueError,),
    ) == "received_SIGTERM"
    assert manual_runtime_helpers._build_high_budget_signal_interrupt_message(
        signum=-999,
        signal_name_exceptions=(ValueError,),
    ) == "received_signal_-999"


def test_high_budget_signal_handler_raises_interrupt_message() -> None:
    handler = manual_runtime_helpers._build_high_budget_signal_interrupt_handler(
        signal_name_exceptions=(ValueError,),
    )

    try:
        handler(int(signal.SIGTERM), None)
    except KeyboardInterrupt as exc:
        assert str(exc) == "received_SIGTERM"
    else:
        raise AssertionError("expected KeyboardInterrupt")


def test_high_budget_signal_install_and_restore_preserves_previous_handlers() -> None:
    class FakeSignalModule:
        SIGINT = "SIGINT"
        SIGTERM = "SIGTERM"

        def __init__(self) -> None:
            self.handlers: dict[str, object] = {"SIGINT": "old_int", "SIGTERM": "old_term"}
            self.events: list[tuple[str, object]] = []

        def getsignal(self, signum: str) -> object:
            return self.handlers[signum]

        def signal(self, signum: str, handler: object) -> None:
            self.events.append((signum, handler))
            self.handlers[signum] = handler

    fake_signal = FakeSignalModule()

    previous = manual_runtime_helpers._install_high_budget_signal_handlers(
        signal_module=fake_signal,
        signal_handler="new_handler",
        signal_exceptions=(RuntimeError,),
    )
    manual_runtime_helpers._restore_high_budget_signal_handlers(
        signal_module=fake_signal,
        previous_signal_handlers=previous,
        signal_exceptions=(RuntimeError,),
    )

    assert previous == [("SIGINT", "old_int"), ("SIGTERM", "old_term")]
    assert fake_signal.events == [
        ("SIGINT", "new_handler"),
        ("SIGTERM", "new_handler"),
        ("SIGTERM", "old_term"),
        ("SIGINT", "old_int"),
    ]
    assert fake_signal.handlers == {"SIGINT": "old_int", "SIGTERM": "old_term"}


def test_build_high_budget_terminal_summary_payload_uses_runtime_helper_and_preserves_payload() -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._build_high_budget_terminal_summary_payload is (
        manual_runtime_helpers._build_high_budget_terminal_summary_payload
    )
    assert _build_high_budget_terminal_summary_payload is manual_runtime_helpers._build_high_budget_terminal_summary_payload

    assert manual_tool._build_high_budget_terminal_summary_payload(
        status="success",
        batch_id="batch_1",
        report_path="runtime_data/tmp/report.json",
    ) == {
        "status": "success",
        "batch_id": "batch_1",
        "report_path": "runtime_data/tmp/report.json",
    }
    assert manual_tool._build_high_budget_terminal_summary_payload(
        status="terminated",
        batch_id="batch_2",
        reason="terminated_by_signal_or_keyboard_interrupt",
    ) == {
        "status": "terminated",
        "batch_id": "batch_2",
        "reason": "terminated_by_signal_or_keyboard_interrupt",
    }
    assert manual_tool._build_high_budget_terminal_summary_payload(
        status="failed",
        reason="screening_batch_command_failed",
        report_path="runtime_data/tmp/report.json",
    ) == {
        "status": "failed",
        "reason": "screening_batch_command_failed",
        "report_path": "runtime_data/tmp/report.json",
    }


def test_build_progress_payload_reports_pct_and_eta() -> None:
    out = _build_progress_payload(
        batch_id="b1",
        status="running",
        traders=["stable", "trend"],
        sequential_passes=3,
        started_at_utc="2026-03-20T00:00:00Z",
        current_pass_index=2,
        completed_units=4,
        total_units=6,
        active_traders=["stable"],
        completed_traders=["stable", "trend"],
        last_completed_trader="trend",
        last_event="trader_completed",
        last_event_detail={"wave_index": 1},
        elapsed_seconds=120.0,
        estimated_remaining_seconds=60.0,
        max_parallel_traders=2,
        disable_shadow_reset=True,
        require_continue_source=True,
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        report_path="runtime_data/tmp/rl_manual_compat_training_last.json",
    )

    assert out["batch_id"] == "b1"
    assert out["progress_pct"] == 66.67
    assert out["eta_seconds"] == 60.0
    assert out["current_pass_index"] == 2
    assert out["active_traders"] == ["stable"]


def test_resolve_progress_units_clamps_bounds_and_pct() -> None:
    assert manual_runtime_helpers._resolve_progress_units(completed_units=-2, total_units=0) == (0, 1, 0.0)
    assert manual_runtime_helpers._resolve_progress_units(completed_units=8, total_units=6) == (6, 6, 100.0)
    assert manual_runtime_helpers._resolve_progress_units(completed_units=1, total_units=3) == (1, 3, 33.33)


def test_high_budget_progress_wrappers_use_runtime_helper_active_task_wrappers(monkeypatch) -> None:
    import tools.run_rl_manual_compat_training as manual_tool

    calls: list[tuple[str, dict[str, object]]] = []

    def fake_publish(*args, active_task_runtime, **kwargs):
        calls.append(("publish", dict(active_task_runtime)))
        return {"status": "publish_called", "args": list(args), "kwargs": dict(kwargs)}

    def fake_finalize(*args, active_task_runtime, **kwargs):
        calls.append(("finalize", dict(active_task_runtime)))
        return {"status": "finalize_called", "args": list(args), "kwargs": dict(kwargs)}

    monkeypatch.setattr(
        manual_runtime_helpers,
        "_publish_high_budget_progress_update_with_active_task_runtime",
        fake_publish,
    )
    monkeypatch.setattr(
        manual_runtime_helpers,
        "_finalize_stale_high_budget_progress_with_active_task_runtime",
        fake_finalize,
    )

    published = manual_tool._publish_high_budget_progress_update(bid="b1")
    finalized = manual_tool._finalize_stale_high_budget_progress(bid="b1")
    runtime = manual_runtime_helpers._build_high_budget_active_task_runtime(
        remove_active_training_task_func=manual_tool.remove_active_training_task,
        upsert_active_training_task_func=manual_tool.upsert_active_training_task,
    )

    assert published["status"] == "publish_called"
    assert finalized["status"] == "finalize_called"
    assert runtime == {
        "remove_active_training_task": manual_tool.remove_active_training_task,
        "upsert_active_training_task": manual_tool.upsert_active_training_task,
    }
    assert calls == [
        (
            "publish",
            runtime,
        ),
        (
            "finalize",
            runtime,
        ),
    ]


def test_high_budget_active_task_hook_wrappers_build_runtime_and_preserve_payload(monkeypatch) -> None:
    calls: list[tuple[str, dict[str, object]]] = []

    def fake_remove_active_training_task() -> None:
        return None

    def fake_upsert_active_training_task() -> None:
        return None

    def fake_publish(*args, active_task_runtime, **kwargs):
        calls.append(("publish", dict(active_task_runtime)))
        return {"status": "publish_called", "args": list(args), "kwargs": dict(kwargs)}

    def fake_finalize(*args, active_task_runtime, **kwargs):
        calls.append(("finalize", dict(active_task_runtime)))
        return {"status": "finalize_called", "args": list(args), "kwargs": dict(kwargs)}

    monkeypatch.setattr(
        manual_runtime_helpers,
        "_publish_high_budget_progress_update_with_active_task_runtime",
        fake_publish,
    )
    monkeypatch.setattr(
        manual_runtime_helpers,
        "_finalize_stale_high_budget_progress_with_active_task_runtime",
        fake_finalize,
    )

    published = manual_runtime_helpers._publish_high_budget_progress_update_with_active_task_hooks(
        "arg1",
        bid="b1",
        remove_active_training_task_func=fake_remove_active_training_task,
        upsert_active_training_task_func=fake_upsert_active_training_task,
    )
    finalized = manual_runtime_helpers._finalize_stale_high_budget_progress_with_active_task_hooks(
        "arg2",
        bid="b2",
        remove_active_training_task_func=fake_remove_active_training_task,
        upsert_active_training_task_func=fake_upsert_active_training_task,
    )

    runtime = {
        "remove_active_training_task": fake_remove_active_training_task,
        "upsert_active_training_task": fake_upsert_active_training_task,
    }
    assert published == {"status": "publish_called", "args": ["arg1"], "kwargs": {"bid": "b1"}}
    assert finalized == {"status": "finalize_called", "args": ["arg2"], "kwargs": {"bid": "b2"}}
    assert calls == [("publish", runtime), ("finalize", runtime)]


def test_publish_high_budget_progress_update_from_context_forwards_runtime_fields() -> None:
    args = argparse.Namespace(
        sequential_passes=2,
        max_parallel_traders=3,
        disable_shadow_reset=True,
        require_continue_source=False,
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    )
    progress_state = {
        "completed_units": 1,
        "completed_traders": ["stable"],
        "active_traders": [],
        "current_pass_index": 1,
    }
    calls: list[dict[str, object]] = []

    def fake_publish(**kwargs):
        calls.append(dict(kwargs))
        return {"status": "ok", "bid": kwargs["bid"]}

    out = manual_runtime_helpers._publish_high_budget_progress_update_from_context(
        publish_progress_update=fake_publish,
        progress_context={
            "bid": "bid123",
            "traders": ["stable", "trend"],
            "args": args,
            "progress_state": progress_state,
            "run_started_at": manual_runtime_helpers._utc_now(),
            "run_started_at_utc": "2026-06-20T00:00:00Z",
            "total_units": 4,
        },
        status="running",
        current_pass_index=2,
        active_traders=["trend"],
        last_event="pass_started",
        last_event_detail={"pass_index": 2},
        completed_units_override=2,
        eta_seconds_override=60.0,
        effective_max_parallel_traders_override=2,
        report_path="runtime_data/tmp/report.json",
    )

    assert out == {"status": "ok", "bid": "bid123"}
    assert calls[0]["bid"] == "bid123"
    assert calls[0]["traders"] == ["stable", "trend"]
    assert calls[0]["args"] is args
    assert calls[0]["progress_state"] is progress_state
    assert calls[0]["current_pass_index"] == 2
    assert calls[0]["active_traders"] == ["trend"]
    assert calls[0]["last_event_detail"] == {"pass_index": 2}
    assert calls[0]["completed_units_override"] == 2
    assert calls[0]["eta_seconds_override"] == 60.0
    assert calls[0]["effective_max_parallel_traders_override"] == 2
    assert calls[0]["report_path"] == "runtime_data/tmp/report.json"


def test_build_high_budget_progress_updater_forwards_context_and_call_fields() -> None:
    args = argparse.Namespace(
        sequential_passes=2,
        max_parallel_traders=3,
        disable_shadow_reset=False,
        require_continue_source=True,
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    )
    progress_state = {
        "completed_units": 0,
        "completed_traders": [],
        "active_traders": [],
        "current_pass_index": None,
    }
    calls: list[dict[str, object]] = []

    def fake_publish(**kwargs):
        calls.append(dict(kwargs))
        return {"status": "ok", "last_event": kwargs["last_event"]}

    updater = manual_runtime_helpers._build_high_budget_progress_updater(
        publish_progress_update=fake_publish,
        progress_context={
            "bid": "b2",
            "traders": ["stable", "trend"],
            "args": args,
            "progress_state": progress_state,
            "run_started_at": "started",
            "run_started_at_utc": "2026-01-01T00:00:00Z",
            "total_units": 4,
        },
    )

    out = updater(
        status="running",
        current_pass_index=1,
        active_traders=["stable"],
        last_event="pass_started",
        last_event_detail={"pass_index": 1},
        completed_units_override=1,
        report_path="runtime_data/tmp/report.json",
    )

    assert out == {"status": "ok", "last_event": "pass_started"}
    assert calls[0]["bid"] == "b2"
    assert calls[0]["traders"] == ["stable", "trend"]
    assert calls[0]["args"] is args
    assert calls[0]["progress_state"] is progress_state
    assert calls[0]["current_pass_index"] == 1
    assert calls[0]["active_traders"] == ["stable"]
    assert calls[0]["last_event_detail"] == {"pass_index": 1}
    assert calls[0]["completed_units_override"] == 1
    assert calls[0]["report_path"] == "runtime_data/tmp/report.json"


def test_build_high_budget_progress_update_context_preserves_mutable_state() -> None:
    args = argparse.Namespace(sequential_passes=2)
    progress_state = {"completed_units": 0, "completed_traders": []}
    run_started_at = manual_runtime_helpers._utc_now()

    out = manual_runtime_helpers._build_high_budget_progress_update_context(
        bid="bid123",
        traders=["stable", "trend"],
        args=args,
        progress_state=progress_state,
        run_started_at=run_started_at,
        run_started_at_utc="2026-06-20T00:00:00Z",
        total_units=4,
    )

    assert out["bid"] == "bid123"
    assert out["traders"] == ["stable", "trend"]
    assert out["args"] is args
    assert out["progress_state"] is progress_state
    assert out["run_started_at"] is run_started_at
    assert out["run_started_at_utc"] == "2026-06-20T00:00:00Z"
    assert out["total_units"] == 4


def test_finalize_stale_high_budget_progress_writes_terminal_status(monkeypatch, tmp_path: Path) -> None:
    mod = manual_tool_mod

    monkeypatch.chdir(tmp_path)
    args = type(
        "Args",
        (),
        {
            "sequential_passes": 1,
            "max_parallel_traders": 4,
            "disable_shadow_reset": True,
            "require_continue_source": False,
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        },
    )()
    removed: list[tuple[str, str]] = []
    upserted: list[tuple[str, str]] = []
    original_runtime_remove = manual_runtime_helpers.remove_active_training_task
    original_runtime_upsert = manual_runtime_helpers.upsert_active_training_task
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        lambda **kwargs: removed.append((str(kwargs.get("job_key") or ""), str(kwargs.get("task_id") or ""))),
    )
    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        lambda **kwargs: upserted.append((str(kwargs.get("job_key") or ""), str(kwargs.get("task_id") or ""))),
    )
    run_started_at = mod._utc_now()

    out = mod._finalize_stale_high_budget_progress(
        bid="bid123",
        traders=["stable", "trend"],
        args=args,
        progress_state={
            "completed_units": 1,
            "completed_traders": ["stable"],
            "active_traders": ["trend"],
            "current_pass_index": 1,
            "last_completed_trader": "stable",
            "last_event": "pass_started",
            "last_event_detail": {"pass_index": 1},
        },
        run_started_at=run_started_at,
        run_started_at_utc="2026-05-27T00:00:00Z",
        total_units=2,
        status="terminated",
        last_event="termination_requested",
        reason="terminated_by_signal_or_keyboard_interrupt",
        last_event_detail={"message": "received_SIGTERM"},
    )

    progress_obj = json.loads((tmp_path / "runtime_data" / "tmp" / "rl_manual_compat_training_progress_last.json").read_text(encoding="utf-8"))
    assert out["status"] == "terminated"
    assert progress_obj["status"] == "terminated"
    assert progress_obj["reason"] == "terminated_by_signal_or_keyboard_interrupt"
    assert progress_obj["finished_at_utc"]
    assert progress_obj["active_traders"] == []
    assert progress_obj["last_event"] == "termination_requested"
    assert upserted == [("rl_manual_compat_training", "bid123")]
    assert removed == [("rl_manual_compat_training", "bid123")]
    assert manual_runtime_helpers.remove_active_training_task is original_runtime_remove
    assert manual_runtime_helpers.upsert_active_training_task is original_runtime_upsert


def test_estimate_high_budget_eta_from_child_task_adds_future_pass_units() -> None:
    out = _estimate_high_budget_eta_from_child_task(
        child_task={
            "completed_units": 1,
            "eta_seconds": 120.0,
        },
        completed_before_pass=0,
        traders_per_pass=2,
        total_units=4,
    )

    assert _estimate_high_budget_eta_from_child_task is manual_runtime_helpers._estimate_high_budget_eta_from_child_task
    assert out == 360.0


def test_build_high_budget_child_progress_update_uses_runtime_helper() -> None:
    out = _build_high_budget_child_progress_update(
        child_task={
            "task_id": "child_1",
            "completed_units": 1,
            "eta_seconds": 120.0,
            "active_traders": ["stable"],
            "last_event": "trader_finished",
            "last_event_detail": {"trader": "stable"},
            "effective_max_parallel_traders": 2,
        },
        pass_index=2,
        completed_before_pass=2,
        traders_per_pass=2,
        total_units=6,
        fallback_max_parallel_traders=4,
    )

    assert _build_high_budget_child_progress_update is manual_runtime_helpers._build_high_budget_child_progress_update
    assert out["active_traders"] == ["stable"]
    assert out["completed_units_override"] == 3
    assert out["eta_seconds_override"] == 360.0
    assert out["effective_max_parallel_traders_override"] == 2
    assert out["last_event_detail"]["pass_index"] == 2
    assert out["last_event_detail"]["child_batch_id"] == "child_1"


def test_build_registry_write_gate_summary_line_reports_compare_not_ready() -> None:
    out = _build_registry_write_gate_summary_line(
        registry_write_gate={
            "allowed": False,
            "reason": "compare_summary_not_ready",
            "compare_summary_status": "degraded",
        },
        promotion_reason="challenger_compare_summary_not_ready",
    )

    assert "正式上岗门禁=阻断" in str(out or "")
    assert "训练对比摘要未就绪" in str(out or "")


def test_build_registry_write_gate_summary_line_reports_stale_baseline_window() -> None:
    out = _build_registry_write_gate_summary_line(
        registry_write_gate={
            "allowed": False,
            "reason": "compare_baseline_as_of_date_mismatch",
            "compare_baseline_as_of_date": "2026-06-05",
            "current_as_of_date": "2026-06-16",
        },
        promotion_reason="model_gate_passed",
    )

    assert "正式上岗门禁=阻断" in str(out or "")
    assert "冠军对照窗口不是当前交易日" in str(out or "")
    assert "baseline=2026-06-05" in str(out or "")
    assert "current=2026-06-16" in str(out or "")


def test_build_registry_write_gate_summary_line_reports_missing_baseline_window() -> None:
    out = _build_registry_write_gate_summary_line(
        registry_write_gate={
            "allowed": False,
            "reason": "compare_baseline_as_of_date_missing",
            "current_as_of_date": "2026-06-16",
        },
        promotion_reason="model_gate_passed",
    )

    assert "正式上岗门禁=阻断" in str(out or "")
    assert "冠军对照窗口日期缺失" in str(out or "")
    assert "current=2026-06-16" in str(out or "")


def test_build_batch_registry_write_gate_summary_reports_block_reason() -> None:
    out = build_batch_registry_write_gate_summary(
        {
            "registry_write_gate": {
                "allowed": False,
                "reason": "compare_summary_not_ready",
                "compare_summary_status": "degraded",
            }
        }
    )

    assert str(out) == "registry_gate=block(compare=degraded,reason=训练对比摘要未就绪)"


def test_build_handoff_registry_write_gate_summary_reports_block_reason() -> None:
    out = build_handoff_registry_write_gate_summary(
        {
            "registry_write_gate": {
                "allowed": False,
                "reason": "compare_summary_not_ready",
                "compare_summary_status": "degraded",
            }
        }
    )

    assert "正式上岗门禁=阻断" in str(out)
    assert "训练对比摘要未就绪" in str(out)


def test_show_rl_training_batch_summary_prints_cross_seed_and_stage_fit(monkeypatch, tmp_path: Path, capsys) -> None:
    manifest_path = tmp_path / "stable_manifest.json"
    manifest_path.write_text(
        json_dumps(
            {
                "metadata": {
                    "optimization_summary_line": "优化类型=基线续训｜优化包=baseline__stable__2026-03-17",
                    "selection_reuse_summary_line": "选股池=复用",
                    "candidate_snapshot_path": " runtime_data/candidate_history/2026-03-22_candidate_symbols_by_trader.json ",
                    "role_contract_version": "stable_income_v1",
                    "role_identity": "稳健质量持有",
                    "role_source": "docs/architecture/RL_TRAINING_GOVERNANCE.md",
                    "role_profit_style_summary_line": "赚稳健质量持有的钱｜禁高频乱切和大回撤硬扛｜节奏=慢出手耐心拿",
                    "registry_write_gate": {
                        "allowed": False,
                        "reason": "compare_summary_not_ready",
                        "compare_summary_status": "degraded",
                    },
                    "research_divergence_gate": {
                        "status": "restricted_independent_alpha_claim",
                    },
                    "style_divergence_report": {
                        "own_metrics": {
                            "behavior_profile_summary_line": "低换手｜耐心持有｜回撤先收缩"
                        }
                    },
                    "reward_knob_influence_audit": {
                        "status": "ready",
                        "summary_line": "anchor=|profitability_mean| turnover~0.120x invalid~0.030x holding_last~0.010x risk_last~0.005x ent=0.0040",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    batch_path = tmp_path / "rl_training_batch_last.json"
    batch_path.write_text(
        json_dumps(
            {
                "batch_id": "batch_p4_summary_001",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-03-22",
                "trader_types": ["stable"],
                "results_by_trader_type": {
                    "stable": {
                        "repeat_summary": {
                            "primary_repeat_index": 1,
                            "primary_run_id": "rl_stable_seed42",
                            "primary_repeat_selection_mode": "same_pool",
                            "latest_repeat_index": 2,
                            "latest_run_id": "rl_stable_seed43",
                            "latest_repeat_selection_mode": "same_pool",
                            "best_repeat_index": 2,
                            "best_repeat_run_id": "rl_stable_seed43",
                            "best_repeat_net5": 0.034567,
                        },
                        "result": {
                            "run_id": "rl_stable_seed42",
                            "manifest_path": str(manifest_path),
                            "metrics": {
                                "eval": {
                                    "profitability_mean": 0.12,
                                    "evaluation_semantics": {
                                        "evaluation_mode": "task_aligned_dynamic_single_trajectory_v1",
                                        "authority": "diagnostic_only",
                                        "in_sample_task_aligned": True,
                                        "is_oos": False,
                                        "promotion_eligible": False,
                                    },
                                    "profitability_after_fee_estimate": {
                                        "rate_only_min0": 0.09,
                                        "realistic_with_min_commission": 0.07,
                                    },
                                }
                            },
                        },
                        "repeat_search_reuse_diagnostics": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        show_batch_summary_mod,
        "build_rl_evaluation_p1_facts",
        lambda **kwargs: {
            "baseline_delta": {"summary_line": "当前20日跑赢等权 +3.00pct"},
            "multi_window_consistency": {"summary_line": "最近3窗 2 窗跑赢等权"},
            "cross_seed_consistency": {"summary_line": "跨seed稳定｜sample_runs=2"},
            "market_stage_fit": {"summary_line": "当前阶段顺风｜跨seed=stable"},
        },
    )
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py", "--batch", str(batch_path)])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out

    assert "evalp1.stable " in out
    assert "cross_seed=跨seed稳定｜sample_runs=2" in out
    assert "stage_fit=当前阶段顺风｜跨seed=stable" in out
    assert "behavior.stable role=stable_income_v1" in out
    assert "role_note=稳健质量持有" in out
    assert "style_card=赚稳健质量持有的钱" in out
    assert "source=docs/architecture/RL_TRAINING_GOVERNANCE.md" in out
    assert "gate=限制独立腿宣称" in out
    assert "behavior=低换手｜耐心持有｜回撤先收缩" in out
    assert "context.stable opt=优化类型=基线续训｜优化包=baseline__stable__2026-03-17" in out
    assert "train_pool=runtime_data/candidate_history/2026-03-22_candidate_symbols_by_trader.json" in out
    assert "train_pool=runtime_data/candidate_symbols_by_trader.json" not in out
    assert "prod_pool=" not in out
    assert "selection=选股池=复用" in out
    assert "registry=registry_gate=block(compare=degraded,reason=训练对比摘要未就绪)" in out
    assert "reward.stable reward_audit=ready" in out
    assert "turnover~0.120x" in out
    assert (
        "eval_semantics.stable "
        "mode=task_aligned_dynamic_single_trajectory_v1 "
        "authority=diagnostic_only in_sample=true is_oos=false "
        "promotion_eligible=false"
    ) in out


def test_show_rl_training_batch_summary_prints_reward_candidate_identity(monkeypatch, tmp_path: Path, capsys) -> None:
    manifest_path = tmp_path / "trend_manifest.json"
    manifest_path.write_text(
        json_dumps(
            {
                "metadata": {
                    "optimization_summary_line": "优化类型=奖励候选｜优化包=trend_reward_candidate_v1｜对照基线=rl_trend_baseline_001",
                    "selection_reuse_summary_line": "选股池=复用",
                    "role_contract_version": "trend_follow_v1",
                    "role_identity": "趋势跟随",
                    "role_source": "docs/architecture/RL_TRAINING_GOVERNANCE.md",
                    "role_profit_style_summary_line": "赚趋势延续的钱｜禁逆势抢反弹和过早卖飞｜节奏=顺势拿住失效快撤",
                    "style_divergence_report": {
                        "own_metrics": {
                            "behavior_profile_summary_line": "顺势加仓｜弱势快撤"
                        }
                    },
                    "role_observation_fit_audit": {
                        "status": "fit",
                        "summary_line": "当前输入已基本覆盖趋势延续腿；近期更应先修止损果断性而不是 observation。",
                    },
                    "execution_friction_summary": {
                        "status": "friction_visible",
                        "summary_line": "执行摩擦可见：blocked=2｜partial_fill_mean=1.00",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    batch_path = tmp_path / "rl_training_batch_last.json"
    batch_path.write_text(
        json_dumps(
            {
                "batch_id": "batch_p5_reward_candidate_001",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-03-22",
                "trader_types": ["trend"],
                "results_by_trader_type": {
                    "trend": {
                        "result": {
                            "run_id": "rl_trend_seed42",
                            "manifest_path": str(manifest_path),
                            "metrics": {
                                "eval": {
                                    "profitability_mean": 0.05,
                                    "profitability_after_fee_estimate": {
                                        "rate_only_min0": 0.03,
                                        "realistic_with_min_commission": 0.01,
                                    },
                                }
                            },
                        },
                        "repeat_summary": {},
                        "repeat_search_reuse_diagnostics": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        show_batch_summary_mod,
        "build_rl_evaluation_p1_facts",
        lambda **kwargs: {
            "baseline_delta": {"summary_line": "当前20日跑赢等权 +1.00pct"},
            "multi_window_consistency": {"summary_line": "最近3窗 1 窗跑赢等权"},
            "cross_seed_consistency": {"summary_line": "跨seed证据不足"},
            "market_stage_fit": {"summary_line": "当前阶段承压｜跨seed=insufficient_runs"},
        },
    )
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py", "--batch", str(batch_path)])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out

    assert "context.trend opt=优化类型=奖励候选｜优化包=trend_reward_candidate_v1｜对照基线=rl_trend_baseline_001" in out
    assert "behavior.trend role=trend_follow_v1" in out
    assert "role_note=趋势跟随" in out
    assert "style_card=赚趋势延续的钱" in out
    assert "research.trend obs_fit=fit 当前输入已基本覆盖趋势延续腿" in out
    assert "exec=friction_visible 执行摩擦可见：blocked=2" in out


@pytest.mark.parametrize(
    "candidate_metadata",
    [{}, {"candidate_snapshot_path": ""}, {"candidate_snapshot_path": "   "}, {"candidate_snapshot_path": None}, {"candidate_snapshot_path": {"path": "invalid"}}],
    ids=["missing", "empty", "whitespace", "null", "malformed"],
)
def test_show_rl_training_batch_summary_prints_new_standard_precheck_context(
    monkeypatch, tmp_path: Path, capsys, candidate_metadata: dict[str, object]
) -> None:
    manifest_path = tmp_path / "explorer_manifest.json"
    manifest_path.write_text(
        json_dumps(
            {
                "metadata": {
                    "optimization_summary_line": "优化类型=基线续训｜优化包=baseline__explorer__2026-03-22",
                    **candidate_metadata,
                    "selection_reuse_summary_line": "选股池=独立采样",
                    "role_contract_version": "explorer_repair_v1",
                    "role_identity": "修复探索型",
                    "role_source": "docs/architecture/RL_TRAINING_GOVERNANCE.md",
                    "role_profit_style_summary_line": "赚结构修复确认的钱｜禁宽撒网乱试和追远端趋势｜节奏=等修复确认再做",
                    "style_divergence_report": {
                        "own_metrics": {
                            "behavior_profile_summary_line": "修复确认后出手｜假修复快放弃"
                        }
                    },
                    "role_observation_fit_audit": {
                        "status": "fit_with_limits",
                        "summary_line": "当前输入可支撑结构修复确认腿；若要更强错杀修复语义，后续仍需 observation 候选。",
                    },
                    "new_standard_precheck": True,
                    "new_standard_precheck_summary_line": "新统一标准预检：只验证角色语义/读板链路/最小训练行为是否装反，不作为正式赚钱结论",
                    "new_standard_precheck_source": "docs/architecture/RL_TRAINING_GOVERNANCE.md#6-3-1-new-standard-precheck",
                    "execution_friction_summary": {
                        "status": "friction_visible",
                        "summary_line": "执行摩擦可见：blocked=1｜partial_fill_mean=0.50",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    batch_path = tmp_path / "rl_training_batch_last.json"
    batch_path.write_text(
        json_dumps(
            {
                "batch_id": "batch_new_standard_precheck_001",
                "mode": "smoke",
                "status": "finished",
                "as_of_date": "2026-03-22",
                "trader_types": ["explorer"],
                "results_by_trader_type": {
                    "explorer": {
                        "result": {
                            "run_id": "rl_explorer_smoke_precheck",
                            "manifest_path": str(manifest_path),
                            "metrics": {
                                "eval": {
                                    "profitability_mean": 0.01,
                                    "profitability_after_fee_estimate": {
                                        "rate_only_min0": 0.008,
                                        "realistic_with_min_commission": 0.005,
                                    },
                                }
                            },
                        },
                        "repeat_summary": {},
                        "repeat_search_reuse_diagnostics": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        show_batch_summary_mod,
        "build_rl_evaluation_p1_facts",
        lambda **kwargs: {
            "baseline_delta": {"summary_line": "当前20日跑赢等权 +0.50pct"},
            "multi_window_consistency": {"summary_line": "最近3窗 1 窗跑赢等权"},
            "cross_seed_consistency": {"summary_line": "缺少 training_runs 历史，暂时无法判断跨 seed 稳定性。"},
            "market_stage_fit": {"summary_line": "当前阶段待更多样本确认｜跨seed=insufficient_runs"},
        },
    )
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py", "--batch", str(batch_path)])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out

    assert "research.explorer obs_fit=fit_with_limits" in out
    assert "new_standard_precheck=on" in out
    assert "不作为正式赚钱结论" in out
    assert "train_pool=unavailable" in out
    assert "prod_pool=" not in out


def test_write_rl_training_handoff_prints_stage_fit_table(monkeypatch, tmp_path: Path, capsys) -> None:
    manifest_path = tmp_path / "stable_manifest.json"
    manifest_path.write_text(
        json_dumps(
            {
                "metadata": {
                    "role_contract_version": "stable_income_v1",
                    "role_identity": "稳健质量持有",
                    "role_source": "docs/architecture/RL_TRAINING_GOVERNANCE.md",
                    "role_profit_style_summary_line": "赚稳健质量持有的钱｜禁高频乱切和大回撤硬扛｜节奏=慢出手耐心拿",
                    "registry_write_gate": {
                        "allowed": False,
                        "reason": "compare_summary_not_ready",
                        "compare_summary_status": "degraded",
                    },
                    "style_divergence_report": {
                        "own_metrics": {
                            "behavior_profile_summary_line": "低换手｜耐心持有｜回撤先收缩"
                        }
                    },
                    "observation_builder_id": "obs_builder_v9",
                    "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                    "feature_set_id": "d1_observation_v9__tech23__fund0__sector13__cyq4__portfolio5",
                    "latest_complete_trade_date": "2026-03-21",
                    "observation_preflight": {
                        "latest_date_based_complete_trade_date": "2026-03-22",
                        "latest_complete_trade_date_resolution_status": "exact_date_based_with_suspend_exemption",
                        "cyq_suspend_exempt_symbol_count": 2,
                        "cyq_suspend_exempt_symbols_sample": ["000001.SZ", "000002.SZ"],
                    },
                    "reward_knob_influence_audit": {
                        "status": "ready",
                        "summary_line": "anchor=|profitability_mean| turnover~0.120x invalid~0.030x holding_last~0.010x risk_last~0.005x ent=0.0040",
                    },
                    "role_observation_fit_audit": {
                        "status": "fit",
                        "summary_line": "当前输入已覆盖稳健质量持有腿的主要维度；更大的短板不在 observation。",
                    },
                    "new_standard_precheck": True,
                    "new_standard_precheck_summary_line": "新统一标准预检：只验证角色语义/读板链路/最小训练行为是否装反，不作为正式赚钱结论",
                    "new_standard_precheck_source": "docs/architecture/RL_TRAINING_GOVERNANCE.md#6-3-1-new-standard-precheck",
                    "execution_friction_summary": {
                        "status": "friction_visible",
                        "summary_line": "执行摩擦可见：blocked=1｜partial_fill_mean=0.50｜top_reasons=buy:insufficient_cash=1",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    batch_path = tmp_path / "rl_training_batch_last.json"
    out_dir = tmp_path / "handoff"
    latest_batch_pointer = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    latest_batch_pointer.parent.mkdir(parents=True, exist_ok=True)
    batch_path.write_text(
        json_dumps(
            {
                "batch_id": "batch_p4_handoff_001",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-03-22",
                "trader_types": ["stable"],
                "results_by_trader_type": {
                    "stable": {
                        "repeat_summary": {
                            "primary_repeat_index": 1,
                            "primary_run_id": "rl_stable_seed42",
                            "primary_repeat_selection_mode": "same_pool",
                            "latest_repeat_index": 2,
                            "latest_run_id": "rl_stable_seed43",
                            "latest_repeat_selection_mode": "same_pool",
                            "best_repeat_index": 2,
                            "best_repeat_run_id": "rl_stable_seed43",
                            "best_repeat_net5": 0.034567,
                        },
                        "result": {
                            "run_id": "rl_stable_seed42",
                            "manifest_path": str(manifest_path),
                            "evidence_gate": {"passed": True},
                            "metrics": {
                                "eval": {
                                    "profitability_mean": 0.12,
                                    "risk_adjusted_return_mean": 0.55,
                                    "max_drawdown_mean": -0.08,
                                    "profitability_after_fee_estimate": {
                                        "rate_only_min0": 0.09,
                                        "realistic_with_min_commission": 0.07,
                                    },
                                    "cost_diagnostics": {
                                        "estimated_fees_ratio_of_notional": {
                                            "rate_only_min0": 0.0012,
                                            "realistic_with_min_commission": 0.0023,
                                        },
                                        "env_cost_proxy": {
                                            "turnover_penalty_coef": 0.15,
                                            "invalid_action_penalty": 0.30,
                                            "slippage_model": "none",
                                        },
                                    },
                                }
                            },
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    latest_batch_pointer.write_text(
        json_dumps(
            {
                "batch_id": "batch_p4_handoff_001",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-03-22",
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        write_handoff_mod,
        "build_rl_evaluation_p1_facts",
        lambda **kwargs: {
            "market_stage_fit": {"summary_line": "当前阶段顺风｜跨seed=stable"},
        },
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "write_rl_training_handoff.py",
            "--batch",
            str(batch_path),
            "--out-dir",
            str(out_dir),
        ],
    )

    assert write_handoff_mod.main() == 0
    payload = capsys.readouterr().out
    assert '"status": "ok"' in payload

    handoff_text = (out_dir / "rl_training_handoff_last.md").read_text(encoding="utf-8")
    assert "该 handoff 与 `rl_training_batch_last` 一致，可视为当前 formal 主线 latest 读板" in handoff_text
    assert "| trader | evidence_gate | eval_schema | epm_n | profitability_mean | sharpe_like | mdd_mean | hold/buy/sell | executed_buy/sell | fee_ratio(min0/min5) | env_cost_proxy(turnover/invalid/slippage) | formal_registry_gate | repeat_digest | run_id | manifest |" in handoff_text
    assert "正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary=degraded" in handoff_text
    assert "`primary#1/same_pool latest#2/same_pool best#2/net5=0.034567`" in handoff_text
    assert "0.150000/0.300000/none" in handoff_text
    assert "| trader | observation_builder_id | observation_summary |" in handoff_text
    assert "`obs_builder_v9`" in handoff_text
    assert f"输入配方={RL_OBSERVATION_SCHEMA_VERSION_FORMAL}（d1_observation_v9 / 板块13 / 筹码4 / 仓位5）｜齐日=2026-03-21" in handoff_text
    assert "日期快照齐日=2026-03-22；筹码对齐后回退到=2026-03-21" in handoff_text
    assert "停牌豁免=2只（样本=000001.SZ,000002.SZ）" in handoff_text
    assert "## 奖惩旋钮影响快照（近似）" in handoff_text
    assert "status=ready｜anchor=|profitability_mean| turnover~0.120x" in handoff_text
    assert "## Observation 适配审计（当前输入够不够支撑该 trader）" in handoff_text
    assert "当前输入已覆盖稳健质量持有腿的主要维度" in handoff_text
    assert "## 新统一标准预检（是否只是小烟雾预检，不是正式赚钱结论）" in handoff_text
    assert "status=on｜新统一标准预检：只验证角色语义/读板链路/最小训练行为是否装反，不作为正式赚钱结论" in handoff_text
    assert "## 执行摩擦摘要（训练动作为什么落地会被打折）" in handoff_text
    assert "执行摩擦可见：blocked=1｜partial_fill_mean=0.50" in handoff_text
    assert "| trader | role_contract | role_identity | style_card | role_source | behavior_profile |" in handoff_text
    assert "| stable | stable_income_v1 | 稳健质量持有 | 赚稳健质量持有的钱｜禁高频乱切和大回撤硬扛｜节奏=慢出手耐心拿 | docs/architecture/RL_TRAINING_GOVERNANCE.md | 低换手｜耐心持有｜回撤先收缩 |" in handoff_text
    assert "| trader | behavior_profile | stage_fit |" in handoff_text
    assert "| stable | 低换手｜耐心持有｜回撤先收缩 | 当前阶段顺风｜跨seed=stable |" in handoff_text


def test_write_rl_training_handoff_auto_mode_formal_prefers_mainline_over_same_pool_diagnostic(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    out_dir = tmp_path / "handoff"
    latest_batch_pointer = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    batch_dir.mkdir(parents=True, exist_ok=True)

    older_mainline = batch_dir / "42d727b375c4.json"
    newer_evidence = batch_dir / "88f02c0b8e99.json"
    newer_diag = batch_dir / "b1e5c03570cf.json"
    older_mainline.write_text(
        json_dumps(
            {
                "batch_id": "42d727b375c4",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-06-17",
                "trader_types": ["stable"],
                "results_by_trader_type": {
                    "stable": {
                        "planned": {
                            "meta": {
                                "request_purpose": "periodic_scratch_challenger",
                            }
                        },
                        "result": {
                            "run_id": "mainline_run",
                            "manifest_path": str(tmp_path / "mainline_manifest.json"),
                            "evidence_gate": {"passed": True},
                            "metrics": {"eval": {}},
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    newer_diag.write_text(
        json_dumps(
            {
                "batch_id": "b1e5c03570cf",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-06-20",
                "trader_types": ["explorer"],
                "results_by_trader_type": {
                    "explorer": {
                        "planned": {
                            "meta": {
                                "request_purpose": "same_pool_paired_control",
                            }
                        },
                        "result": {
                            "run_id": "diag_run",
                            "manifest_path": str(tmp_path / "diag_manifest.json"),
                            "evidence_gate": {"passed": True},
                            "metrics": {"eval": {}},
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    newer_evidence.write_text(
        json_dumps(
            {
                "batch_id": "88f02c0b8e99",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-06-20",
                "trader_types": ["explorer"],
                "results_by_trader_type": {
                    "explorer": {
                        "planned": {
                            "meta": {
                                "request_purpose": "explorer_same_day_current_formal_baseline_evidence",
                            }
                        },
                        "result": {
                            "run_id": "evidence_run",
                            "manifest_path": str(tmp_path / "evidence_manifest.json"),
                            "evidence_gate": {"passed": True},
                            "metrics": {"eval": {}},
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    mainline_manifest = tmp_path / "mainline_manifest.json"
    mainline_manifest.write_text(json_dumps({"metadata": {}}), encoding="utf-8")
    diag_manifest = tmp_path / "diag_manifest.json"
    diag_manifest.write_text(json_dumps({"metadata": {}}), encoding="utf-8")
    evidence_manifest = tmp_path / "evidence_manifest.json"
    evidence_manifest.write_text(json_dumps({"metadata": {}}), encoding="utf-8")

    older_mtime = older_mainline.stat().st_mtime
    newer_mtime = older_mtime + 60
    evidence_mtime = older_mtime + 30
    os.utime(newer_evidence, (evidence_mtime, evidence_mtime))
    os.utime(newer_diag, (newer_mtime, newer_mtime))
    latest_batch_pointer.write_text(
        json_dumps(
            {
                "batch_id": "42d727b375c4",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-06-17",
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        write_handoff_mod,
        "build_rl_evaluation_p1_facts",
        lambda **kwargs: {"market_stage_fit": {"summary_line": "-"}},
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "write_rl_training_handoff.py",
            "--auto-mode",
            "formal",
            "--out-dir",
            str(out_dir),
        ],
    )

    assert write_handoff_mod.main() == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["batch_id"] == "42d727b375c4"
    handoff_text = (out_dir / "rl_training_handoff_last.md").read_text(encoding="utf-8")
    assert "- batch_id：`42d727b375c4`" in handoff_text
    assert "该 handoff 与 `rl_training_batch_last` 一致，可视为当前 formal 主线 latest 读板" in handoff_text


def test_registry_manifest_metadata_helpers_use_registry_helper_and_preserve_payload(tmp_path: Path) -> None:
    import tools.rl_manual_compat_registry_helpers as registry_helpers
    import tools.run_rl_manual_compat_training as manual_tool

    assert manual_tool._load_manifest_metadata is registry_helpers._load_manifest_metadata
    assert manual_tool._extract_registry_incumbent_artifact_id is (
        registry_helpers._extract_registry_incumbent_artifact_id
    )
    assert manual_tool._extract_bootstrap_incumbent_artifact_id is (
        registry_helpers._extract_bootstrap_incumbent_artifact_id
    )

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json_dumps({"metadata": {"model_compatibility_signature": {"schema": "v9"}}}),
        encoding="utf-8",
    )
    registry = {
        "incumbents": {
            "stable": {
                "artifact_id": "artifact_stable",
                "manifest_path": manifest_path.as_posix(),
            }
        }
    }

    assert manual_tool._load_manifest_metadata(manifest_path.as_posix()) == {
        "model_compatibility_signature": {"schema": "v9"}
    }
    assert manual_tool._load_manifest_metadata("") == {}
    assert manual_tool._extract_registry_incumbent_artifact_id(registry, "stable") == "artifact_stable"
    assert manual_tool._extract_bootstrap_incumbent_artifact_id(registry, "missing") == ""


def test_batch_env_summary_surfaces_ready_versions() -> None:
    meta = {
        "market_env_model_version_id": "market_env_v2",
        "market_env_daily_facts_trade_date_max": "2026-03-22",
        "market_env_feature_profile": "index_core_v2",
        "market_env_feature_count": 12,
        "market_env_features": {
            "enabled_effective": True,
            "preflight": {"ready": True},
        },
        "sector_env_calibration_ready": True,
        "sector_env_model_version_id": "sector_env_v3",
        "sector_env_calibration_source": "runtime_data/sector_env_model_last.json",
        "sector_features": {"enabled_effective": True},
    }

    market = build_batch_market_env_summary(meta)
    sector = build_batch_sector_env_summary(meta)

    assert "market=ready" in market
    assert "v=market_env_v2" in market
    assert "profile=index_core_v2/12" in market
    assert "sector=ready" in sector
    assert "v=sector_env_v3" in sector


def test_handoff_env_summary_surfaces_degraded_market_cache() -> None:
    meta = {
        "market_env_model_version_id": "market_env_v2",
        "market_env_feature_profile": "index_core_v2",
        "market_env_feature_count": 12,
        "market_env_features": {
            "enabled_effective": True,
            "preflight": {
                "ready": False,
                "status": "range_not_covered_end",
                "effective_source": "recomputed_runtime",
            },
        },
        "sector_features": {"enabled_effective": False},
    }

    market = build_handoff_market_env_summary(meta)
    sector = build_handoff_sector_env_summary(meta)

    assert "degraded" in market
    assert "src=recomputed_runtime" in market
    assert sector == "未启用"


def test_runtime_fundamental_summary_surfaces_optional_historical_boundary() -> None:
    meta: dict[str, object] = {
        "fundamental": {
            "enabled_requested": True,
            "enabled_effective": False,
            "mode": "legacy_runtime_auto_init_disabled",
            "compatibility_boundary": "historical_optional_only",
            "formal_mainline_dependency": "not_required",
            "analyzer_source": "historical_runtime_auto_init_disabled",
        }
    }

    batch_summary = build_batch_fundamental_runtime_summary(meta)
    handoff_summary = build_handoff_fundamental_runtime_summary(meta)

    assert "mode=legacy_runtime_auto_init_disabled" in batch_summary
    assert "boundary=historical_optional_only" in batch_summary
    assert "dep=not_required" in batch_summary
    assert "src=historical_runtime_auto_init_disabled" in batch_summary
    assert "req=1" in handoff_summary
    assert "eff=0" in handoff_summary
    assert "mode=legacy_runtime_auto_init_disabled" in handoff_summary


def test_show_rl_training_batch_summary_default_prefers_mainline_batch_over_evidence_latest(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    runtime_tmp = tmp_path / "runtime_data" / "tmp"
    batch_dir = runtime_tmp / "rl_training_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    (runtime_tmp / "rl_training_batch_last.json").write_text(
        json_dumps(
            {
                "status": "finished",
                "batch_id": "evidence-batch",
                "mode": "formal",
                "trader_types": ["explorer"],
                "results_by_trader_type": {
                    "explorer": {
                        "status": "done",
                        "planned": {
                            "meta": {
                                "request_purpose": "explorer_same_day_current_formal_baseline_evidence",
                            }
                        },
                        "result": {"run_id": "evidence-run", "metrics": {"eval": {}}, "evidence_gate": {"passed": True}},
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    (batch_dir / "mainline-batch.json").write_text(
        json_dumps(
            {
                "status": "finished",
                "batch_id": "mainline-batch",
                "mode": "formal",
                "trader_types": ["stable"],
                "results_by_trader_type": {
                    "stable": {
                        "status": "done",
                        "planned": {
                            "meta": {
                                "request_purpose": "periodic_scratch_challenger",
                            }
                        },
                        "result": {"run_id": "mainline-run", "metrics": {"eval": {}}, "evidence_gate": {"passed": True}},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py"])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out
    assert "mainline-batch" in out
    assert "evidence-batch" not in out


def test_show_rl_training_batch_summary_default_ignores_explicit_smoke_latest(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    runtime_tmp = tmp_path / "runtime_data" / "tmp"
    batch_dir = runtime_tmp / "rl_training_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    (runtime_tmp / "rl_training_batch_last.json").write_text(
        json_dumps({"status": "finished", "batch_id": "smoke-latest", "mode": "smoke"}),
        encoding="utf-8",
    )
    (batch_dir / "formal.json").write_text(
        json_dumps(
            {
                "status": "finished",
                "batch_id": "formal-batch",
                "mode": "formal",
                "trader_types": ["stable"],
                "results_by_trader_type": {
                    "stable": {
                        "status": "done",
                        "planned": {"meta": {"request_purpose": "periodic_scratch_challenger"}},
                        "result": {"run_id": "formal-run", "metrics": {"eval": {}}},
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py"])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out
    assert "formal-batch" in out
    assert "smoke-latest" not in out


def test_write_rl_training_handoff_default_ignores_explicit_smoke_latest(
    monkeypatch, tmp_path: Path
) -> None:
    runtime_tmp = tmp_path / "runtime_data" / "tmp"
    batch_dir = runtime_tmp / "rl_training_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    (runtime_tmp / "rl_training_batch_last.json").write_text(
        json_dumps({"status": "finished", "batch_id": "smoke-latest", "mode": "smoke"}),
        encoding="utf-8",
    )
    (batch_dir / "formal.json").write_text(
        json_dumps({"status": "finished", "batch_id": "formal-batch", "mode": "formal"}),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    resolved = write_handoff_mod._resolve_default_formal_batch_path(
        Path("runtime_data/tmp/rl_training_batch_last.json")
    )

    assert resolved.as_posix().endswith("runtime_data/tmp/rl_training_batch/formal.json")


def test_show_rl_training_batch_summary_marks_incomplete_formal_trader_set(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    (batch_dir / "single-seat.json").write_text(
        json_dumps(
            {
                "status": "finished",
                "batch_id": "single-seat",
                "mode": "formal",
                "as_of_date": "2026-09-18",
                "trader_types": ["opportunistic"],
                "results_by_trader_type": {"opportunistic": {"status": "done"}},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py", "--auto-mode", "formal"])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out
    assert "batch_readiness=incomplete_trader_set" in out
    assert "formal_four_trader_conclusion=unavailable" in out
    assert "missing=stable,trend,explorer" in out


@pytest.mark.parametrize("pair_state", ["failed", "historical_summary_only", "historical_sidecar", "bound_pair"])
def test_show_rl_training_batch_summary_reads_pair_from_its_bound_result(
    monkeypatch, tmp_path: Path, capsys, pair_state: str
) -> None:
    compare = {
        "failed": {
            "status": "error",
            "reason": "formal_reference_replay_not_ready",
            "replay_report_reason": "rebuild_all_plan_generation_errors",
        },
        "historical_summary_only": {},
        "historical_sidecar": {},
        "bound_pair": {
            "status": "ready",
            "evaluation_target_source": "policy_raw_seat_local",
            "promotion_metric_scope": "overlap_diagnostic",
            "compare_window_start": "2026-05-22",
            "compare_window_end": "2026-06-26",
            "challenger": {"profitability_after_fee": 0.01},
            "incumbent": {"profitability_after_fee": 0.04},
        },
    }[pair_state]
    manifest_path = tmp_path / "manifest.json"
    if pair_state == "historical_sidecar":
        manifest_path.write_text("{}", encoding="utf-8")
        sidecar_dir = tmp_path / "formal_reference_eval"
        sidecar_dir.mkdir()
        request = {"trader_type": "trend", "as_of_date": "2026-06-26"}
        (sidecar_dir / "formal_reference_eval_request.json").write_text(json_dumps(request), encoding="utf-8")
        (sidecar_dir / "formal_reference_eval_result.json").write_text(
            json_dumps({
                "request_sha256": show_batch_summary_mod._json_sha256(request),
                "status": "executed",
                "compare_summary": {
                    "recent_profitability_after_fee": 0.014,
                    "diagnostics_state": {"window_start": "2026-05-22", "window_end": "2026-06-26"},
                },
                "incumbent_compare_candidate": {"summary": {
                    "recent_profitability_after_fee": 0.021,
                    "diagnostics_state": {"window_start": "2026-05-21", "window_end": "2026-06-25"},
                }},
            }),
            encoding="utf-8",
        )
    batch_path = tmp_path / "failed_pair.json"
    batch_path.write_text(
        json_dumps(
            {
                "status": "finished",
                "batch_id": "failed-pair",
                "mode": "formal",
                "trader_types": ["trend"],
                "results_by_trader_type": {
                    "trend": {
                        "status": "done",
                        "result": {
                            "run_id": "trend-run",
                            "manifest_path": str(manifest_path),
                            "promotion_decision": {
                                "decision": "keep_incumbent",
                                "reason": "policy_raw_serving_date_semantics_invalid",
                                "challenger_compare_summary": {"recent_profitability_after_fee": 0.03},
                                "incumbent_compare_summary": {"recent_profitability_after_fee": 0.02},
                                "policy_raw_compare": compare,
                            },
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py", "--batch", str(batch_path)])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out
    assert "batch_id=failed-pair mode=formal status=finished" in out
    (pair_line,) = (line for line in out.splitlines() if line.startswith("policy_raw.trend "))
    if pair_state == "failed":
        assert pair_line == (
            "policy_raw.trend comparison=unavailable status=error reason=formal_reference_replay_not_ready "
            "replay_reason=rebuild_all_plan_generation_errors"
        )
    elif pair_state in {"historical_summary_only", "historical_sidecar"}:
        assert pair_line == (
            "policy_raw.trend comparison=unavailable status=unavailable reason=bound_paired_result_unavailable"
        )
        if pair_state == "historical_sidecar":
            (reference_line,) = (line for line in out.splitlines() if line.startswith("formal_reference.trend "))
            assert "challenger_window=2026-05-22->2026-06-26" in reference_line
            assert "incumbent_window=2026-05-21->2026-06-25" in reference_line
            assert "challenger_return=0.014000 incumbent_return=0.021000 promotion_input=no" in reference_line
    else:
        assert "scope=overlap_diagnostic" in pair_line
        assert "window=2026-05-22->2026-06-26" in pair_line
        assert "challenger25=0.010000 incumbent25=0.040000" in pair_line


def test_show_rl_training_batch_summary_does_not_pair_unbound_replay_and_incumbent(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    manifest_dir = runtime_dir / "training_runs" / "rl_trend_repeat1"
    sidecar_dir = manifest_dir / "formal_reference_eval"
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / "manifest.json"
    manifest_path.write_text(json_dumps({"metadata": {}}), encoding="utf-8")

    sidecar_request_path = sidecar_dir / "formal_reference_eval_request.json"
    sidecar_request_path.write_text(
        json_dumps(
            {
                "trader_type": "trend",
                "as_of_date": "2026-06-26",
                "runtime_channel": "research_formal_reference_trend_repeat1",
            }
        ),
        encoding="utf-8",
    )

    replay_last_path = runtime_dir / "production_aligned_replay_last__research_formal_reference_trend_repeat1.json"
    replay_last_path.write_text(
        json_dumps(
            {
                "results": {
                    "offline_eval_replay": {
                        "items": [
                            {
                                "artifacts": {
                                    "history": "runtime_data/trading_plan_offline_eval_history/2026-06-26_trend_repeat1_trading_plan_offline_eval.json"
                                }
                            }
                        ]
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    offline_eval_dir = runtime_dir / "trading_plan_offline_eval_history"
    offline_eval_dir.mkdir(parents=True, exist_ok=True)
    (offline_eval_dir / "2026-06-26_trend_repeat1_trading_plan_offline_eval.json").write_text(
        json_dumps(
            {
                "inputs": {"artifact_identity": "formal_official_historical"},
                "window_end": "2026-06-26",
                "results": {
                    "trend__25": {
                        "window_start": "2026-05-22",
                        "window_end": "2026-06-26",
                        "plan_coverage_ratio": 1.0,
                        "candidate": {
                            "metrics": {
                                "total_return": 0.13387788699999992,
                                "trade_count": 80,
                            },
                            "rolling_20d_profitability_after_fee_p50": 0.05992304373856161,
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    current_eval_path = runtime_dir / "research_current_fair25d" / "offline_eval.json"
    current_eval_path.parent.mkdir(parents=True, exist_ok=True)
    current_eval_path.write_text(
        json_dumps(
            {
                "window_end": "2026-06-26",
                "results": {
                    "trend__25": {
                        "window_start": "2026-05-22",
                        "window_end": "2026-06-26",
                        "plan_coverage_ratio": 1.0,
                        "candidate": {
                            "metrics": {
                                "total_return": 0.06666626299999989,
                                "trade_count": 75,
                            },
                            "rolling_20d_profitability_after_fee_p50": 0.10845495099999991,
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    batch_path = tmp_path / "rl_training_batch_last.json"
    batch_path.write_text(
        json_dumps(
            {
                "batch_id": "batch_formal_current_sidecar",
                "mode": "formal",
                "status": "finished",
                "as_of_date": "2026-06-26",
                "trader_types": ["trend"],
                "results_by_trader_type": {
                    "trend": {
                        "result": {
                            "run_id": "rl_trend_repeat1",
                            "manifest_path": str(manifest_path),
                            "metrics": {"eval": {}},
                            "success": False,
                            "error": "stale_error",
                            "promotion_decision": {
                                "decision": "keep_incumbent",
                                "reason": "max_drawdown_compensation_requirements_not_met",
                            },
                        },
                        "repeat_summary": {},
                        "repeat_search_reuse_diagnostics": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(show_batch_summary_mod, "build_rl_evaluation_p1_facts", lambda **kwargs: {})
    from zservices.trading import trading_plan_generation_service as generation_service

    monkeypatch.setattr(
        generation_service,
        "resolve_current_research_fair25d_evidence",
        lambda **_kwargs: {
            "status": "ok",
            "evaluation_target_source": "policy_raw_seat_local",
            "offline_eval_report_path": "runtime_data/research_current_fair25d/offline_eval.json",
            "offline_eval_payload": {
                "window_end": "2026-06-26",
                "results": {
                    "trend__25": {
                        "window_start": "2026-05-22",
                        "window_end": "2026-06-26",
                        "plan_coverage_ratio": 1.0,
                        "candidate": {
                            "metrics": {
                                "total_return": 0.06666626299999989,
                                "trade_count": 75,
                            }
                        },
                    }
                },
            },
        },
    )
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py", "--batch", str(batch_path)])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out

    assert "policy_raw.trend comparison=unavailable status=unavailable reason=bound_paired_result_unavailable" in out
    assert "formal_reference_sidecar_recomputed" not in out
    assert "challenger25=" not in out
    assert "incumbent25=" not in out
    assert "challenger_p50=" not in out
    assert "incumbent_p50=" not in out


def test_formal_current_summary_exposes_only_complete_recovery_as_readonly(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    run_dir = tmp_path / "runtime_data/training_runs/rl_trend_recovery"
    manifest_path = run_dir / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json_dumps(
            {
                "run_id": "rl_trend_recovery",
                "trader_type": "trend",
                "status": "running",
                "metadata": {"trace_id": "batch-trace", "repeat_index": 2, "repeat_total": 2},
            }
        ),
        encoding="utf-8",
    )
    sidecar_dir = run_dir / "formal_reference_eval"
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    (sidecar_dir / "formal_reference_eval_request.json").write_text(
        json_dumps({"trader_type": "trend", "as_of_date": "2026-07-17", "runtime_channel": "canonical"}),
        encoding="utf-8",
    )
    (sidecar_dir / "formal_reference_eval_result.json").write_text(
        json_dumps({"status": "error"}), encoding="utf-8"
    )
    attempt_dir = sidecar_dir / "recovery_attempts/recovery_001"
    candidate_root = attempt_dir / "generated_plans/challenger/demo"
    incumbent_root = attempt_dir / "generated_plans/incumbent/demo"
    for root in (candidate_root, incumbent_root):
        for day in range(1, 26):
            plan_path = root / f"2026-06-{day:02d}/trading_plan_trend.json"
            plan_path.parent.mkdir(parents=True, exist_ok=True)
            plan_path.write_text("{}\n", encoding="utf-8")
    request_payload = {"trader_type": "trend", "as_of_date": "2026-07-17", "runtime_channel": "recovery"}
    (attempt_dir / "formal_reference_eval_request.json").write_text(
        json_dumps(request_payload), encoding="utf-8"
    )
    fairness = {
        "status": "ok",
        "expected_trading_days": 25,
        "complete_trading_days": 25,
        "missing_days_union_count": 0,
        "can_be_used_for_replace_decision": True,
        "required_for_replace_decision": True,
        "facts_only": True,
    }
    diagnostics = {
        "window_start": "2026-06-12",
        "window_end": "2026-07-17",
        "plan_coverage_ratio": 1.0,
        "trade_count": 19,
        "replay_window_coverage_facts": fairness,
    }
    recovery_payload = {
        "status": "executed",
        "request_sha256": show_batch_summary_mod._json_sha256(request_payload),
        "effective_plan_root": str(candidate_root),
        "compare_summary": {
            "trader_type": "trend",
                "artifact_id": "trend-artifact_rl_trend_recovery",
            "recent_profitability_after_fee": 0.017,
            "rolling_20d_profitability_after_fee_p50": 0.013,
            "diagnostics_state": diagnostics,
        },
        "incumbent_compare_candidate": {
            "summary": {
                "recent_profitability_after_fee": 0.002,
                "rolling_20d_profitability_after_fee_p50": 0.004,
                "diagnostics_state": diagnostics,
                "formal_reference_eval": {"effective_plan_root": str(incumbent_root)},
            }
        },
    }
    (attempt_dir / "formal_reference_eval_result.json").write_text(
        json_dumps(recovery_payload), encoding="utf-8"
    )
    result_node = {
        "trader_type": "trend",
        "artifact_id": "trend-artifact_rl_trend_recovery",
        "manifest_path": str(manifest_path),
    }

    summary = show_batch_summary_mod._load_formal_current_compare_summary(result_node=result_node)

    assert summary["source"] == "formal_reference_recovery_readonly"
    assert summary["decision"] == "recovery_readonly_not_promotion_input"
    assert summary["challenger"]["total_return"] == 0.017
    recovery_rows = show_batch_summary_mod._find_recovery_only_repeat_summaries(
        trace_id="batch-trace",
        trader="trend",
        known_run_ids=set(),
    )
    assert recovery_rows[0]["run_id"] == "rl_trend_recovery"
    assert recovery_rows[0]["formal_current"]["source"] == "formal_reference_recovery_readonly"

    (candidate_root / "2026-06-25/trading_plan_trend.json").unlink()

    assert show_batch_summary_mod._load_formal_current_compare_summary(result_node=result_node) == {
        "status": "unavailable",
        "reason": "bound_paired_result_unavailable",
    }
    assert show_batch_summary_mod._find_recovery_only_repeat_summaries(
        trace_id="batch-trace",
        trader="trend",
        known_run_ids=set(),
    ) == []


def test_show_rl_training_batch_summary_prefers_live_running_run_id_over_stale_repeat_shell(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    progress_dir = runtime_dir / "tmp" / "rl_training_progress"
    progress_dir.mkdir(parents=True, exist_ok=True)
    manifest_dir = runtime_dir / "training_runs" / "rl_trend_live_repeat2"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / "manifest.json"
    manifest_path.write_text(
        json_dumps(
            {
                "run_id": "rl_trend_live_repeat2",
                "trader_type": "trend",
                "metadata": {
                    "trace_id": "manual_rl_batch_batch_running_repeat2",
                },
            }
        ),
        encoding="utf-8",
    )
    (progress_dir / "rl_trend_live_repeat2.json").write_text(
        json_dumps(
            {
                "status": "running",
                "run_id": "rl_trend_live_repeat2",
                "trader_type": "trend",
                "as_of_date": "2026-06-26",
                "manifest_path": str(manifest_path),
            }
        ),
        encoding="utf-8",
    )

    batch_path = tmp_path / "rl_training_batch_last.json"
    batch_path.write_text(
        json_dumps(
            {
                "batch_id": "batch_running_repeat2",
                "mode": "formal",
                "status": "running",
                "as_of_date": "2026-06-26",
                "trader_types": ["trend"],
                "results_by_trader_type": {
                    "trend": {
                        "result": {
                            "run_id": "rl_trend_repeat1_stale",
                            "metrics": {"eval": {}},
                            "success": False,
                            "error": "stale_error",
                        },
                        "repeat_summary": {
                            "repeat_runs_planned": 2,
                            "repeat_runs_completed": 1,
                        },
                        "repeat_search_reuse_diagnostics": {},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(show_batch_summary_mod, "build_rl_evaluation_p1_facts", lambda **kwargs: {})
    monkeypatch.setattr(sys, "argv", ["show_rl_training_batch_summary.py", "--batch", str(batch_path)])

    assert show_batch_summary_mod.main() == 0
    out = capsys.readouterr().out

    assert "rl_trend_live_repeat2" in out
    assert "rl_trend_repeat1_stale" not in out
