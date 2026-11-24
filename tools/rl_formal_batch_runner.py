#!/usr/bin/env python3
"""
文件路径：tools/rl_formal_batch_runner.py
文件名：rl_formal_batch_runner.py
文件职责：
- 为 RL 标准工具提供“净房检查 + 按 trader 分波次执行 + 子批次结果汇总”的薄执行层。
- 只负责编排，不改变训练业务语义；真实训练仍复用 `tools/run_rl_training_from_schedule.py`。
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_RL_TRAINING_COMMAND_PREFIX = "python tools/run_rl_training_from_schedule.py"
RECOVERABLE_BATCH_RUNNER_EXCEPTIONS = (
    OSError,
    UnicodeDecodeError,
    TypeError,
    ValueError,
    AttributeError,
    RuntimeError,
)


@dataclass
class ResidualTrainingProcessesError(RuntimeError):
    residuals: list[dict[str, Any]]

    def __str__(self) -> str:
        return f"residual_training_process_detected:{len(self.residuals)}"


def _split_traders_into_waves(*, traders: list[str], wave_size: int) -> list[list[str]]:
    if wave_size <= 1:
        return [[trader] for trader in traders]
    return [list(traders[idx : idx + wave_size]) for idx in range(0, len(traders), wave_size)]


def _normalize_max_parallel_traders(*, requested: int, trader_count: int) -> int:
    if trader_count <= 1:
        return 1
    if requested <= 1:
        return 1
    return max(1, min(int(requested), int(trader_count)))


def _replace_named_arg(*, base_command: list[str], flag_name: str, value: str) -> list[str]:
    command = list(base_command)
    for idx, token in enumerate(command):
        if token == str(flag_name) and idx + 1 < len(command):
            command[idx + 1] = str(value)
            return command
    command.extend([str(flag_name), str(value)])
    return command


def _replace_trader_types_arg(*, base_command: list[str], trader: str) -> list[str]:
    command = _replace_named_arg(base_command=base_command, flag_name="--trader-types", value=str(trader))
    return command


def _ensure_allow_diagnostic_schedule_flag(*, base_command: list[str]) -> list[str]:
    command = list(base_command)
    if "--allow-diagnostic-schedule" not in command:
        command.append("--allow-diagnostic-schedule")
    return command


def list_residual_processes(
    *,
    proc_root: Path = Path("/proc"),
    ignore_pids: set[int] | None = None,
    command_prefix: str,
) -> list[dict[str, Any]]:
    residuals: list[dict[str, Any]] = []
    ignored = set(ignore_pids or set())
    if not proc_root.exists():
        return residuals
    for item in proc_root.iterdir():
        if not item.name.isdigit():
            continue
        if int(item.name) in ignored:
            continue
        cmdline_path = item / "cmdline"
        try:
            argv = cmdline_path.read_bytes().decode("utf-8", errors="ignore").rstrip("\x00").split("\x00")
        except RECOVERABLE_BATCH_RUNNER_EXCEPTIONS:
            continue
        raw = " ".join(argv).strip()
        if command_prefix == _RL_TRAINING_COMMAND_PREFIX:
            matches = (
                len(argv) >= 2
                and Path(argv[0]).name in {"python", Path(sys.executable).name}
                and Path(argv[1]).parts[-2:] == ("tools", "run_rl_training_from_schedule.py")
            )
        else:
            matches = raw.startswith(command_prefix)
        if matches:
            residuals.append({"pid": int(item.name), "cmdline": raw})
    return sorted(residuals, key=lambda node: int(node.get("pid") or 0))


def list_residual_training_processes(
    *,
    proc_root: Path = Path("/proc"),
    ignore_pids: set[int] | None = None,
) -> list[dict[str, Any]]:
    return list_residual_processes(
        proc_root=proc_root,
        ignore_pids=ignore_pids,
        command_prefix=_RL_TRAINING_COMMAND_PREFIX,
    )


def ensure_clean_process_room(
    *,
    proc_root: Path = Path("/proc"),
    ignore_pids: set[int] | None = None,
    command_prefix: str,
) -> list[dict[str, Any]]:
    residuals = list_residual_processes(
        proc_root=proc_root,
        ignore_pids=ignore_pids,
        command_prefix=str(command_prefix),
    )
    if residuals:
        raise ResidualTrainingProcessesError(residuals=residuals)
    return residuals


def ensure_clean_training_room(
    *,
    proc_root: Path = Path("/proc"),
    ignore_pids: set[int] | None = None,
) -> list[dict[str, Any]]:
    return ensure_clean_process_room(
        proc_root=proc_root,
        ignore_pids=ignore_pids,
        command_prefix=_RL_TRAINING_COMMAND_PREFIX,
    )


def _emit_progress_event(
    *,
    progress_callback: Any,
    payload: dict[str, Any],
) -> None:
    if progress_callback is None:
        return
    try:
        progress_callback(dict(payload))
    except RECOVERABLE_BATCH_RUNNER_EXCEPTIONS:
        return


def _terminate_parallel_children(*, running: list[dict[str, Any]]) -> None:
    active_processes: list[Any] = []
    for node in running:
        proc = node.get("proc")
        if proc is None or proc.poll() is not None:
            continue
        try:
            proc.terminate()
            active_processes.append(proc)
        except OSError:
            continue
    for proc in active_processes:
        try:
            proc.wait(timeout=10.0)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
                proc.wait(timeout=5.0)
            except (OSError, subprocess.TimeoutExpired):
                continue


def _communicate_parallel_process(
    *,
    trader: str,
    command: list[str],
    proc: subprocess.Popen[str],
    started_at: float,
    result_sink: dict[str, dict[str, Any]],
    sink_lock: threading.Lock,
    stdout_path: Path | None = None,
    stderr_path: Path | None = None,
) -> None:
    def _read_file_text(path: Path | None) -> str:
        if path is None or not path.exists():
            return ""
        try:
            return path.read_text(encoding="utf-8")
        except RECOVERABLE_BATCH_RUNNER_EXCEPTIONS:
            return ""

    def _drain_stream_to_file(*, stream: Any, path: Path, sink: list[str]) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", encoding="utf-8", newline="") as fh:
                while True:
                    chunk = stream.readline()
                    if chunk == "":
                        break
                    text = str(chunk)
                    sink.append(text)
                    fh.write(text)
                    fh.flush()
        except RECOVERABLE_BATCH_RUNNER_EXCEPTIONS:
            return
        finally:
            try:
                stream.close()
            except RECOVERABLE_BATCH_RUNNER_EXCEPTIONS:
                pass

    try:
        if (
            stdout_path is not None
            and stderr_path is not None
            and getattr(proc, "stdout", None) is not None
            and getattr(proc, "stderr", None) is not None
        ):
            stdout_chunks: list[str] = []
            stderr_chunks: list[str] = []
            stdout_worker = threading.Thread(
                target=_drain_stream_to_file,
                kwargs={"stream": proc.stdout, "path": stdout_path, "sink": stdout_chunks},
                daemon=True,
            )
            stderr_worker = threading.Thread(
                target=_drain_stream_to_file,
                kwargs={"stream": proc.stderr, "path": stderr_path, "sink": stderr_chunks},
                daemon=True,
            )
            stdout_worker.start()
            stderr_worker.start()
            proc.wait()
            stdout_worker.join()
            stderr_worker.join()
            stdout = "".join(stdout_chunks)
            stderr = "".join(stderr_chunks)
        else:
            stdout, stderr = proc.communicate()
        payload = {
            "trader": str(trader),
            "command": list(command),
            "returncode": int(proc.returncode),
            "stdout": str(stdout or ""),
            "stderr": str(stderr or ""),
            "wall_seconds": round(time.monotonic() - float(started_at), 3),
        }
        if stdout_path is not None:
            payload["stdout_path"] = str(stdout_path)
        if stderr_path is not None:
            payload["stderr_path"] = str(stderr_path)
    except RECOVERABLE_BATCH_RUNNER_EXCEPTIONS as exc:
        payload = {
            "trader": str(trader),
            "command": list(command),
            "returncode": int(getattr(proc, "returncode", -1) or -1),
            "stdout": _read_file_text(stdout_path),
            "stderr": f"parallel_child_communicate_failed:{exc}",
            "wall_seconds": round(time.monotonic() - float(started_at), 3),
        }
        existing_stderr = _read_file_text(stderr_path)
        if existing_stderr:
            payload["stderr"] = f"{existing_stderr}\nparallel_child_communicate_failed:{exc}"
        if stdout_path is not None:
            payload["stdout_path"] = str(stdout_path)
        if stderr_path is not None:
            payload["stderr_path"] = str(stderr_path)
    with sink_lock:
        result_sink[str(trader)] = payload


def run_trader_batches(
    *,
    traders: list[str],
    base_command: list[str],
    max_parallel_traders: int,
    progress_callback: Any = None,
    ignore_pids: set[int] | None = None,
    trader_arg: str = "--trader-types",
    residual_process_prefix: str = _RL_TRAINING_COMMAND_PREFIX,
    command_builder: Any = None,
    logs_root: Path | None = None,
) -> dict[str, Any]:
    normalized_parallel = _normalize_max_parallel_traders(
        requested=int(max_parallel_traders),
        trader_count=len(list(traders or [])),
    )
    if str(residual_process_prefix) == _RL_TRAINING_COMMAND_PREFIX:
        residuals_before = ensure_clean_training_room(ignore_pids=ignore_pids)
    else:
        residuals_before = ensure_clean_process_room(
            ignore_pids=ignore_pids,
            command_prefix=str(residual_process_prefix),
        )
    started = time.monotonic()
    waves: list[dict[str, Any]] = []
    results_by_trader: dict[str, dict[str, Any]] = {}

    for wave_index, wave_traders in enumerate(
        _split_traders_into_waves(traders=list(traders or []), wave_size=normalized_parallel),
        start=1,
    ):
        wave_started = time.monotonic()
        _emit_progress_event(
            progress_callback=progress_callback,
            payload={
                "event": "wave_started",
                "wave_index": int(wave_index),
                "wave_traders": list(wave_traders),
                "completed_traders": sorted(results_by_trader.keys()),
                "remaining_traders": [str(x) for x in traders if str(x) not in results_by_trader],
                "effective_max_parallel_traders": int(normalized_parallel),
            },
        )
        running: list[dict[str, Any]] = []
        parallel_results: dict[str, dict[str, Any]] = {}
        parallel_results_lock = threading.Lock()
        for trader in wave_traders:
            command = (
                list(command_builder(str(trader), list(base_command)))
                if callable(command_builder)
                else _replace_named_arg(base_command=base_command, flag_name=str(trader_arg), value=str(trader))
            )
            if normalized_parallel <= 1:
                completed = subprocess.run(command, capture_output=True, text=True, check=False)
                results_by_trader[str(trader)] = {
                    "trader": str(trader),
                    "command": list(command),
                    "returncode": int(completed.returncode),
                    "stdout": str(completed.stdout or ""),
                    "stderr": str(completed.stderr or ""),
                    "wall_seconds": round(time.monotonic() - wave_started, 3),
                    "wave_index": int(wave_index),
                }
                _emit_progress_event(
                    progress_callback=progress_callback,
                    payload={
                        "event": "trader_completed",
                        "wave_index": int(wave_index),
                        "trader": str(trader),
                        "wave_traders": list(wave_traders),
                        "completed_traders": sorted(results_by_trader.keys()),
                        "remaining_traders": [str(x) for x in traders if str(x) not in results_by_trader],
                        "returncode": int(completed.returncode),
                        "wall_seconds": round(time.monotonic() - wave_started, 3),
                        "effective_max_parallel_traders": int(normalized_parallel),
                    },
                )
                running = []
            else:
                stdout_path = Path(logs_root) / f"{trader}.stdout.log" if logs_root is not None else None
                stderr_path = Path(logs_root) / f"{trader}.stderr.log" if logs_root is not None else None
                proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                worker = threading.Thread(
                    target=_communicate_parallel_process,
                    kwargs={
                        "trader": str(trader),
                        "command": list(command),
                        "proc": proc,
                        "started_at": time.monotonic(),
                        "result_sink": parallel_results,
                        "sink_lock": parallel_results_lock,
                        "stdout_path": stdout_path,
                        "stderr_path": stderr_path,
                    },
                    daemon=True,
                )
                running.append(
                    {
                        "trader": str(trader),
                        "command": list(command),
                        "proc": proc,
                        "worker": worker,
                    }
                )
                worker.start()

        if normalized_parallel > 1:
            try:
                for node in running:
                    worker = node["worker"]
                    worker.join()
                    child_result = dict(parallel_results.get(str(node["trader"])) or {})
                    child_result["wave_index"] = int(wave_index)
                    results_by_trader[str(node["trader"])] = child_result
                    _emit_progress_event(
                        progress_callback=progress_callback,
                        payload={
                            "event": "trader_completed",
                            "wave_index": int(wave_index),
                            "trader": str(node["trader"]),
                            "wave_traders": list(wave_traders),
                            "completed_traders": sorted(results_by_trader.keys()),
                            "remaining_traders": [str(x) for x in traders if str(x) not in results_by_trader],
                            "returncode": int(child_result.get("returncode") or 0),
                            "wall_seconds": float(child_result.get("wall_seconds") or 0.0),
                            "effective_max_parallel_traders": int(normalized_parallel),
                        },
                    )
            except BaseException:
                _terminate_parallel_children(running=running)
                raise

        wave_wall_seconds = round(time.monotonic() - wave_started, 3)
        wave_result = {
            "wave_index": int(wave_index),
            "traders": list(wave_traders),
            "wall_seconds": float(wave_wall_seconds),
            "returncodes": {
                str(trader): int((results_by_trader.get(str(trader)) or {}).get("returncode") or 0)
                for trader in wave_traders
            },
        }
        waves.append(wave_result)
        _emit_progress_event(
            progress_callback=progress_callback,
            payload={
                "event": "wave_completed",
                "wave_index": int(wave_index),
                "wave_traders": list(wave_traders),
                "completed_traders": sorted(results_by_trader.keys()),
                "remaining_traders": [str(x) for x in traders if str(x) not in results_by_trader],
                "wave_wall_seconds": float(wave_wall_seconds),
                "effective_max_parallel_traders": int(normalized_parallel),
            },
        )
        if any(int((results_by_trader.get(str(trader)) or {}).get("returncode") or 0) != 0 for trader in wave_traders):
            break

    if str(residual_process_prefix) == _RL_TRAINING_COMMAND_PREFIX:
        residuals_after = list_residual_training_processes(ignore_pids=ignore_pids)
    else:
        residuals_after = list_residual_processes(
            ignore_pids=ignore_pids,
            command_prefix=str(residual_process_prefix),
        )
    return {
        "requested_max_parallel_traders": int(max_parallel_traders),
        "effective_max_parallel_traders": int(normalized_parallel),
        "serial_fallback": bool(normalized_parallel <= 1),
        "wave_count": int(len(waves)),
        "waves": list(waves),
        "results_by_trader": dict(results_by_trader),
        "preflight_before": list(residuals_before),
        "preflight_after": list(residuals_after),
        "clean_after": not bool(residuals_after),
        "wall_seconds": round(time.monotonic() - started, 3),
    }
