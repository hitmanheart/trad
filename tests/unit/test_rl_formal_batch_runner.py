from __future__ import annotations

import subprocess
import threading
from io import StringIO
from pathlib import Path
from typing import cast

import pytest

from tools import rl_formal_batch_runner as mod
from tools.rl_formal_batch_runner import (
    _ensure_allow_diagnostic_schedule_flag,
    _normalize_max_parallel_traders,
    _replace_trader_types_arg,
    list_residual_training_processes,
    run_trader_batches,
)


def test_normalize_max_parallel_traders_falls_back_for_single_trader() -> None:
    assert _normalize_max_parallel_traders(requested=2, trader_count=1) == 1
    assert _normalize_max_parallel_traders(requested=1, trader_count=4) == 1
    assert _normalize_max_parallel_traders(requested=3, trader_count=2) == 2


def test_replace_trader_types_arg_rewrites_single_target() -> None:
    base = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
        "--trader-types",
        "stable,trend",
    ]

    out = _replace_trader_types_arg(base_command=base, trader="stable")

    assert out[-1] == "stable"
    assert out[:-1] == base[:-1]


def test_ensure_allow_diagnostic_schedule_flag_appends_once() -> None:
    base = [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
    ]

    out = _ensure_allow_diagnostic_schedule_flag(base_command=base)
    out2 = _ensure_allow_diagnostic_schedule_flag(base_command=out)

    assert out[-1] == "--allow-diagnostic-schedule"
    assert out2.count("--allow-diagnostic-schedule") == 1


def test_list_residual_training_processes_reads_proc_cmdline(tmp_path: Path) -> None:
    proc_root = tmp_path / "proc"
    pid_dir = proc_root / "1234"
    pid_dir.mkdir(parents=True)
    (pid_dir / "cmdline").write_bytes(
        b"python\x00tools/run_rl_training_from_schedule.py\x00--trader-types\x00stable\x00"
    )
    release_dir = proc_root / "1235"
    release_dir.mkdir()
    (release_dir / "cmdline").write_bytes(
        b"/usr/local/bin/python\x00/opt/trad_release/tools/run_rl_training_from_schedule.py\x00"
    )
    other_dir = proc_root / "9"
    other_dir.mkdir(parents=True)
    (other_dir / "cmdline").write_bytes(b"python\x00other.py\x00")

    out = list_residual_training_processes(proc_root=proc_root)

    assert out == [
        {
            "pid": 1234,
            "cmdline": "python tools/run_rl_training_from_schedule.py --trader-types stable",
        },
        {
            "pid": 1235,
            "cmdline": "/usr/local/bin/python /opt/trad_release/tools/run_rl_training_from_schedule.py",
        },
    ]


def test_list_residual_training_processes_can_ignore_current_pid(tmp_path: Path) -> None:
    proc_root = tmp_path / "proc"
    pid_dir = proc_root / "1234"
    pid_dir.mkdir(parents=True)
    (pid_dir / "cmdline").write_bytes(
        b"python\x00tools/run_rl_training_from_schedule.py\x00--trader-types\x00stable\x00"
    )

    out = list_residual_training_processes(proc_root=proc_root, ignore_pids={1234})

    assert out == []


def test_run_trader_batches_drains_parallel_children_without_pipe_head_of_line_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release_first = threading.Event()

    class _FakeProc:
        def __init__(self, trader: str) -> None:
            self.trader = trader
            self.returncode = 0

        def communicate(self) -> tuple[str, str]:
            if self.trader == "stable":
                assert release_first.wait(timeout=1.0), "stable child should be released by trend child output drain"
                return ("stable-stdout", "")
            release_first.set()
            return ("trend-stdout", "")

    def _fake_popen(
        command: list[str],
        stdout: object = None,
        stderr: object = None,
        text: object = None,
    ) -> _FakeProc:
        _ = (stdout, stderr, text)
        trader = command[command.index("--trader-types") + 1]
        return _FakeProc(trader)

    monkeypatch.setattr(mod, "ensure_clean_training_room", lambda **kwargs: [])  # noqa: ANN003
    monkeypatch.setattr(mod, "list_residual_training_processes", lambda **kwargs: [])  # noqa: ANN003
    monkeypatch.setattr(subprocess, "Popen", _fake_popen)

    result_box: dict[str, object] = {}
    failure_box: list[BaseException] = []

    def _runner() -> None:
        try:
            result_box["value"] = run_trader_batches(
                traders=["stable", "trend"],
                base_command=[
                    "python",
                    "tools/run_rl_training_from_schedule.py",
                    "--mode",
                    "formal",
                    "--trader-types",
                    "stable,trend",
                ],
                max_parallel_traders=2,
            )
        except BaseException as exc:  # pragma: no cover - just for test handoff
            failure_box.append(exc)

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    thread.join(timeout=2.0)

    assert not thread.is_alive(), "并行收口不应因单个 child 的 stdout/stderr 管道而卡死"
    assert not failure_box
    result = result_box["value"]
    assert isinstance(result, dict)
    results_by_trader = cast(dict[str, dict[str, str]], result["results_by_trader"])
    assert results_by_trader["stable"]["stdout"] == "stable-stdout"
    assert results_by_trader["trend"]["stdout"] == "trend-stdout"


def test_run_trader_batches_parallel_streams_live_logs_to_disk(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeProc:
        def __init__(self, trader: str) -> None:
            self.trader = trader
            self.returncode = 0
            self.stdout = StringIO(f"{trader}-stdout\n")
            self.stderr = StringIO(f"{trader}-stderr\n")

        def wait(self) -> int:
            self.returncode = 0
            return 0

    def _fake_popen(
        command: list[str],
        stdout: object = None,
        stderr: object = None,
        text: object = None,
    ) -> _FakeProc:
        _ = (stdout, stderr, text)
        trader = command[command.index("--trader-types") + 1]
        return _FakeProc(trader)

    monkeypatch.setattr(mod, "ensure_clean_training_room", lambda **kwargs: [])  # noqa: ANN003
    monkeypatch.setattr(mod, "list_residual_training_processes", lambda **kwargs: [])  # noqa: ANN003
    monkeypatch.setattr(subprocess, "Popen", _fake_popen)

    logs_root = tmp_path / "logs"
    result = run_trader_batches(
        traders=["stable", "trend"],
        base_command=[
            "python",
            "tools/run_rl_training_from_schedule.py",
            "--mode",
            "formal",
            "--trader-types",
            "stable,trend",
        ],
        max_parallel_traders=2,
        logs_root=logs_root,
    )

    results_by_trader = cast(dict[str, dict[str, str]], result["results_by_trader"])
    assert results_by_trader["stable"]["stdout_path"].endswith("stable.stdout.log")
    assert results_by_trader["trend"]["stderr_path"].endswith("trend.stderr.log")
    assert (logs_root / "stable.stdout.log").read_text(encoding="utf-8") == "stable-stdout\n"
    assert (logs_root / "trend.stderr.log").read_text(encoding="utf-8") == "trend-stderr\n"


def test_terminate_parallel_children_terminates_then_kills_only_running_processes() -> None:
    class _RunningProc:
        def __init__(self) -> None:
            self.events: list[str] = []
            self.wait_calls = 0

        def poll(self) -> None:
            return None

        def terminate(self) -> None:
            self.events.append("terminate")

        def wait(self, timeout: float) -> None:
            self.wait_calls += 1
            self.events.append(f"wait:{timeout}")
            if self.wait_calls == 1:
                raise subprocess.TimeoutExpired(cmd="python", timeout=timeout)

        def kill(self) -> None:
            self.events.append("kill")

    class _FinishedProc:
        def poll(self) -> int:
            return 0

    running = _RunningProc()
    finished = _FinishedProc()

    mod._terminate_parallel_children(running=[{"proc": running}, {"proc": finished}])

    assert running.events == ["terminate", "wait:10.0", "kill", "wait:5.0"]
