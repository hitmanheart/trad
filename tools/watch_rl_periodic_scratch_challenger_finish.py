#!/usr/bin/env python3
"""
文件路径：tools/watch_rl_periodic_scratch_challenger_finish.py
文件名：watch_rl_periodic_scratch_challenger_finish.py
文件职责：
- 轮询 `run_rl_periodic_scratch_challenger.py` 的 report，等待 formal challenger 结束；
- 优先从 report.execution.stdout 的 `result_path` 提取真正的 final batch，但只在它确认为 `4-trader formal batch` 时才采用；
- 若 stdout 里的路径缺失或不是 final batch，则保持未匹配，等待上游 report 修正或超时；
- 完成后自动生成首屏 summary 与 handoff，避免误读单 trader child batch。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_LAST_REPORT_PATH = _REPO_ROOT / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger_last.json"
_DEFAULT_REPORT_ROOT = _REPO_ROOT / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
_DEFAULT_SUMMARY_OUT_PATH = _REPO_ROOT / "runtime_data" / "tmp" / "challenger_finish_summary.txt"
_DEFAULT_LOG_PATH = _REPO_ROOT / "runtime_data" / "tmp" / "challenger_finish_watch.log"
_RESULT_PATH_RE = re.compile(r'"result_path"\s*:\s*"(?P<path>[^"]+)"')


def _utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().replace(microsecond=0).isoformat()


def _read_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _parse_utc(raw: Any) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _write_log(path: Path | None, message: str) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {message}\n"
    with path.open("a", encoding="utf-8") as f:
        f.write(line)


def _extract_result_path(stdout: str) -> str:
    match = _RESULT_PATH_RE.search(str(stdout or ""))
    return str(match.group("path") if match else "").strip()


def _resolve_repo_path(repo_root: Path, raw_path: str) -> Path | None:
    text = str(raw_path or "").strip()
    if not text:
        return None
    candidate = Path(text)
    if candidate.is_absolute():
        return candidate
    if text.startswith("runtime_data/") or text.startswith("runtime_data\\"):
        normalized = text.replace("\\", "/")
        return repo_root.joinpath(*[part for part in normalized.split("/") if part])
    return repo_root.joinpath(*[part for part in text.replace("\\", "/").split("/") if part])


def _resolve_expected_report_path(*, repo_root: Path, expected_batch_id: str) -> Path | None:
    batch_id = str(expected_batch_id or "").strip()
    if not batch_id:
        return None
    return (repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger" / f"{batch_id}.json").resolve()


def _infer_trader_count(payload: dict[str, Any]) -> int:
    trader_types = payload.get("trader_types")
    if isinstance(trader_types, list):
        return len([item for item in trader_types if str(item or "").strip()])
    results = payload.get("results_by_trader_type")
    if isinstance(results, dict):
        return len([key for key in results if str(key or "").strip()])
    return 0


def _read_batch_meta(path: Path) -> dict[str, Any]:
    payload = _read_json_if_exists(path)
    return {
        "path": path,
        "exists": path.exists(),
        "status": str(payload.get("status") or "").strip(),
        "mode": str(payload.get("mode") or "").strip(),
        "started_at_utc": _parse_utc(payload.get("started_at_utc")),
        "finished_at_utc": _parse_utc(payload.get("finished_at_utc")),
        "trader_count": _infer_trader_count(payload),
    }


def _is_final_formal_four_trader_batch(path: Path) -> bool:
    meta = _read_batch_meta(path)
    return bool(
        meta.get("exists")
        and str(meta.get("status") or "") == "finished"
        and str(meta.get("mode") or "") == "formal"
        and int(meta.get("trader_count") or 0) == 4
    )


def resolve_batch_path_from_report_payload(*, report: dict[str, Any], repo_root: Path) -> Path | None:
    execution_raw = report.get("execution")
    execution = execution_raw if isinstance(execution_raw, dict) else {}
    stdout = str(execution.get("stdout") or "")
    result_path = _extract_result_path(stdout)
    candidate = _resolve_repo_path(repo_root, result_path) if result_path else None
    if isinstance(candidate, Path) and _is_final_formal_four_trader_batch(candidate):
        return candidate
    return None


def _resolve_report_payload_for_watch(
    *,
    repo_root: Path,
    report_path: Path,
    expected_batch_id: str | None,
) -> tuple[Path, dict[str, Any]]:
    requested_report = _read_json_if_exists(report_path)
    expected = str(expected_batch_id or "").strip()
    if not expected:
        return report_path, requested_report

    requested_batch_id = str(requested_report.get("batch_id") or "").strip()
    if requested_batch_id == expected:
        return report_path, requested_report

    expected_report_path = _resolve_expected_report_path(repo_root=repo_root, expected_batch_id=expected)
    if expected_report_path is None:
        return report_path, {}
    expected_report = _read_json_if_exists(expected_report_path)
    expected_report_batch_id = str(expected_report.get("batch_id") or "").strip()
    if expected_report_batch_id == expected:
        return expected_report_path, expected_report

    # `last.json` 可能已经漂移到别的 challenger；在 expected report 出现前继续等待。
    return expected_report_path, {}


def _run_and_capture(*, repo_root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args],
        cwd=str(repo_root),
        text=True,
        capture_output=True,
        check=False,
    )


def _generate_summary_and_handoff(
    *,
    repo_root: Path,
    batch_path: Path,
    summary_out_path: Path,
    log_path: Path | None,
) -> dict[str, Any]:
    summary_proc = _run_and_capture(
        repo_root=repo_root,
        args=["-m", "tools.show_rl_training_batch_summary", "--batch", str(batch_path)],
    )
    summary_out_path.parent.mkdir(parents=True, exist_ok=True)
    summary_out_path.write_text(str(summary_proc.stdout or ""), encoding="utf-8")
    _write_log(log_path, f"summary rc={summary_proc.returncode} out={summary_out_path}")

    handoff_proc = _run_and_capture(
        repo_root=repo_root,
        args=["-m", "tools.write_rl_training_handoff", "--batch", str(batch_path)],
    )
    _write_log(
        log_path,
        "handoff rc="
        + str(handoff_proc.returncode)
        + " output="
        + str((handoff_proc.stdout or handoff_proc.stderr or "").strip()),
    )
    return {
        "summary_returncode": int(summary_proc.returncode or 0),
        "summary_out_path": str(summary_out_path),
        "handoff_returncode": int(handoff_proc.returncode or 0),
        "handoff_stdout": str(handoff_proc.stdout or "").strip(),
        "handoff_stderr": str(handoff_proc.stderr or "").strip(),
    }


def watch_challenger_finish(
    *,
    repo_root: Path,
    report_path: Path,
    expected_batch_id: str | None,
    summary_out_path: Path,
    log_path: Path | None,
    poll_sec: int,
    max_wait_sec: int,
) -> dict[str, Any]:
    started_at = _utc_now()
    deadline = started_at + timedelta(seconds=max_wait_sec) if int(max_wait_sec or 0) > 0 else None
    last_status = ""
    last_effective_report_path = ""
    _write_log(
        log_path,
        f"watcher started report={report_path}"
        + (f" expected_batch_id={expected_batch_id}" if str(expected_batch_id or "").strip() else ""),
    )

    while True:
        effective_report_path, report = _resolve_report_payload_for_watch(
            repo_root=repo_root,
            report_path=report_path,
            expected_batch_id=expected_batch_id,
        )
        effective_report_path_text = str(effective_report_path)
        if effective_report_path_text != last_effective_report_path:
            _write_log(log_path, f"effective_report_path={effective_report_path_text}")
            last_effective_report_path = effective_report_path_text
        if not report:
            _write_log(log_path, "expected report missing or json parse failed")
        else:
            status = str(report.get("status") or "").strip()
            if status != last_status:
                _write_log(log_path, f"report status={status}")
                last_status = status
            if status in {"running", "planned"}:
                pass
            elif status == "finished":
                batch_path = resolve_batch_path_from_report_payload(report=report, repo_root=repo_root)
                if isinstance(batch_path, Path):
                    _write_log(log_path, f"matched batch={batch_path}")
                    summary_meta = _generate_summary_and_handoff(
                        repo_root=repo_root,
                        batch_path=batch_path,
                        summary_out_path=summary_out_path,
                        log_path=log_path,
                    )
                    payload = {
                        "status": "finished",
                        "report_path": str(effective_report_path),
                        "requested_report_path": str(report_path),
                        "batch_path": str(batch_path),
                        "summary_out_path": str(summary_out_path),
                        "generated_at_utc": _utc_now_iso(),
                        **summary_meta,
                    }
                    _write_log(log_path, "watcher exiting")
                    return payload
                _write_log(log_path, "finished report found but matching 4-trader finished batch not found yet")
            else:
                _write_log(log_path, f"report ended with non-finished status={status}")
                return {
                    "status": "report_not_finished",
                    "report_status": status,
                    "report_path": str(effective_report_path),
                    "requested_report_path": str(report_path),
                    "generated_at_utc": _utc_now_iso(),
                }

        if deadline is not None and _utc_now() >= deadline:
            _write_log(log_path, "watcher timed out")
            return {
                "status": "timeout",
                "report_path": str(effective_report_path),
                "requested_report_path": str(report_path),
                "generated_at_utc": _utc_now_iso(),
                "waited_sec": int((_utc_now() - started_at).total_seconds()),
            }
        time.sleep(max(1, int(poll_sec)))


def main() -> int:
    parser = argparse.ArgumentParser(description="等待 periodic scratch challenger 完成，并自动收口最终 4-trader formal batch")
    parser.add_argument("--repo-root", default=str(_REPO_ROOT))
    parser.add_argument("--report-path", default="", help="默认读取 runtime_data/tmp/rl_periodic_scratch_challenger_last.json")
    parser.add_argument("--expected-batch-id", default="", help="可选：锁定指定 challenger batch_id，避免 last.json 漂移")
    parser.add_argument("--summary-out-path", default=str(_DEFAULT_SUMMARY_OUT_PATH))
    parser.add_argument("--log-path", default=str(_DEFAULT_LOG_PATH))
    parser.add_argument("--poll-sec", type=int, default=60)
    parser.add_argument("--max-wait-sec", type=int, default=0, help="0 表示一直等")
    args = parser.parse_args()

    repo_root = Path(str(args.repo_root)).resolve()
    report_path = (
        Path(str(args.report_path)).resolve()
        if str(args.report_path or "").strip()
        else _DEFAULT_LAST_REPORT_PATH.resolve()
    )
    summary_out_path = Path(str(args.summary_out_path)).resolve()
    log_path = Path(str(args.log_path)).resolve() if str(args.log_path or "").strip() else None

    out = watch_challenger_finish(
        repo_root=repo_root,
        report_path=report_path,
        expected_batch_id=str(args.expected_batch_id or "").strip() or None,
        summary_out_path=summary_out_path,
        log_path=log_path,
        poll_sec=int(args.poll_sec),
        max_wait_sec=int(args.max_wait_sec),
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if str(out.get("status") or "") == "finished" else 1


if __name__ == "__main__":
    raise SystemExit(main())
