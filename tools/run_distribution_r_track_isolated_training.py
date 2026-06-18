#!/usr/bin/env python3
"""
文件路径：tools/run_distribution_r_track_isolated_training.py
文件名：run_distribution_r_track_isolated_training.py
文件职责：提供 `fix-yj-1 -> P2-R1` 的手动 research-only 隔离训练入口，
只允许在 `runtime_data/tmp/rl_distribution_risk_isolated_training/` 下运行首轮 `stable + trend` 对照，
并在首轮结果人工确认后，受控扩到 `4 trader` 与多 seed 研究重复，
不写正式 registry / serving / training_history / rl_training_batch 产物。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import zservices.training.rl_training_runtime as rl_training_runtime_module
from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from zinfra.persistence.model_persistence_factory import ModelPersistenceFactory
from zinfra.utils.run_receipts import best_effort_write_run_receipt
from zservices.preflight.distribution_r_track_isolated_training_result_readout_service import (
    generate_distribution_r_track_isolated_training_result_readout,
)
from zservices.preflight.distribution_r_track_isolated_training_runtime_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_ISOLATED_OUTPUT_ROOT,
)
from zservices.preflight.distribution_r_track_isolated_training_spec_review_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_RESEARCH_OUTPUT_ROOT,
    generate_distribution_r_track_isolated_training_spec_review,
)

run_scheduled_trader_rl_training_job = rl_training_runtime_module.run_scheduled_trader_rl_training_job

SCHEMA_VERSION = "distribution_r_track_isolated_training_run_v1"
PRODUCER_VERSION = "run_distribution_r_track_isolated_training_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = DEFAULT_ISOLATED_OUTPUT_ROOT
DEFAULT_FIRST_PASS_TRADERS = ("stable", "trend")
DEFAULT_REPEAT_RUNS = 1
DEFAULT_REPEAT_SEED_STRIDE = 1000
_HISTORY_KEEP = 30
_DEFAULT_OUTPUT_ROOT_TEXT = DEFAULT_OUTPUT_ROOT.as_posix()


def _research_output_root_under(runtime_root: Path) -> Path:
    return runtime_root / DEFAULT_RESEARCH_OUTPUT_ROOT.relative_to(DEFAULT_RUNTIME_ROOT)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _safe_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="手动运行一次 R轨 research-only 隔离训练。")
    parser.add_argument("--as-of-date", default="", help="训练窗口结束日，YYYY-MM-DD。")
    parser.add_argument(
        "--runtime-root",
        default="runtime_data",
        help="runtime 根目录（默认：runtime_data）。",
    )
    parser.add_argument(
        "--isolated-output-root",
        default=_DEFAULT_OUTPUT_ROOT_TEXT,
        help=f"隔离输出根目录（默认：{_DEFAULT_OUTPUT_ROOT_TEXT}）。",
    )
    parser.add_argument(
        "--trader-types",
        default="stable,trend",
        help="默认 stable,trend；若首轮结果已人工确认可扩圈，可配合 --allow-expansion 扩到 4 trader。",
    )
    parser.add_argument("--device", default="cpu", help="训练设备（默认：cpu）。")
    parser.add_argument("--seed", type=int, default=42, help="随机种子（默认：42）。")
    parser.add_argument("--window-days", type=int, default=365, help="训练窗口天数（默认：365）。")
    parser.add_argument("--stage1-timesteps", type=int, default=0, help="覆盖 spec draft 的 stage1 步数。")
    parser.add_argument("--stage2-timesteps", type=int, default=0, help="覆盖 spec draft 的 stage2 步数。")
    parser.add_argument("--eval-episodes", type=int, default=0, help="覆盖 spec draft 的评估局数。")
    parser.add_argument(
        "--allow-expansion",
        action="store_true",
        help="允许在首轮 stable+trend 已准备好扩圈时，受控扩到 opportunistic/explorer。",
    )
    parser.add_argument(
        "--repeat-runs",
        type=int,
        default=DEFAULT_REPEAT_RUNS,
        help="每个 trader 重复运行次数（默认：1）。",
    )
    parser.add_argument(
        "--repeat-seed-stride",
        type=int,
        default=DEFAULT_REPEAT_SEED_STRIDE,
        help="重复运行时 seed 步进（默认：1000）。",
    )
    parser.add_argument(
        "--max-parallel-traders",
        type=int,
        default=1,
        help="外层 trader 并行度（默认：1；传 4 表示 4 trader 并行拉起独立隔离子任务）。",
    )
    parser.add_argument(
        "--parent-approved-scope",
        choices=["", "first_pass", "expansion"],
        default="",
        help=argparse.SUPPRESS,
    )
    parser.add_argument("--dry-run", action="store_true", help="只打印本次计划，不实际启动训练。")
    return parser


def _parse_traders(raw: str) -> list[str]:
    traders: list[str] = []
    seen: set[str] = set()
    for item in str(raw or "").split(","):
        trader = str(item or "").strip()
        if not trader or trader in seen:
            continue
        seen.add(trader)
        traders.append(trader)
    return traders


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _write_json_with_last(*, history_dir: Path, stem: str, payload: dict[str, Any], last_path: Path) -> Path:
    history_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    history_path = history_dir / f"{ts}__{stem}.json"
    _write_json(history_path, payload)
    _write_json(last_path, payload)
    entries = sorted(history_dir.glob("*.json"))
    overflow = max(0, len(entries) - _HISTORY_KEEP)
    for old in entries[:overflow]:
        old.unlink(missing_ok=True)
    return history_path


@contextmanager
def _isolated_model_store(model_base_dir: Path) -> Iterator[Path]:
    previous_model_base_dir = os.environ.get("MODEL_BASE_DIR")
    previous_instances = dict(ModelPersistenceFactory._instances)
    os.environ["MODEL_BASE_DIR"] = str(model_base_dir)
    ModelPersistenceFactory._instances = {}
    try:
        yield model_base_dir
    finally:
        if previous_model_base_dir is None:
            os.environ.pop("MODEL_BASE_DIR", None)
        else:
            os.environ["MODEL_BASE_DIR"] = previous_model_base_dir
        ModelPersistenceFactory._instances = previous_instances


@contextmanager
def _patched_rl_runtime_receipts(receipt_root: Path) -> Iterator[Path]:
    original = rl_training_runtime_module.best_effort_write_run_receipt

    def _write_receipt(**kwargs: Any) -> str | None:
        kwargs.setdefault("root_dir", str(receipt_root))
        return best_effort_write_run_receipt(**kwargs)

    rl_training_runtime_module.best_effort_write_run_receipt = _write_receipt
    try:
        yield receipt_root
    finally:
        rl_training_runtime_module.best_effort_write_run_receipt = original


def _build_preflight_block_payload(
    *,
    spec_review: dict[str, Any],
    requested_traders: list[str],
) -> dict[str, Any]:
    preflight = _safe_dict(spec_review.get("shadow_run_preflight_readiness"))
    return {
        "status": "blocked_preflight",
        "requested_traders": list(requested_traders),
        "spec_review_status": str(spec_review.get("status") or ""),
        "preflight_status": str(preflight.get("status") or ""),
        "blocking_reasons": [
            str(item)
            for item in _safe_list(preflight.get("blocking_reasons"))
            if str(item or "").strip()
        ],
    }


def _resolve_budget(
    *,
    spec_review: dict[str, Any],
    args: argparse.Namespace,
) -> dict[str, int]:
    spec = _safe_dict(spec_review.get("isolated_training_spec"))
    budget_draft = _safe_dict(spec.get("training_budget_draft"))
    stage1 = int(args.stage1_timesteps or budget_draft.get("stage1_timesteps") or 0)
    stage2 = int(args.stage2_timesteps or budget_draft.get("stage2_timesteps") or 0)
    eval_episodes = int(args.eval_episodes or budget_draft.get("eval_episodes") or 0)
    if stage1 <= 0 or stage2 <= 0 or eval_episodes <= 0:
        raise ValueError("isolated_training_budget_missing_or_invalid")
    return {
        "stage1_timesteps": stage1,
        "stage2_timesteps": stage2,
        "eval_episodes": eval_episodes,
    }


def _read_json(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return {}
        payload = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _resolve_expansion_traders(spec_review: dict[str, Any]) -> list[str]:
    spec = _safe_dict(spec_review.get("isolated_training_spec"))
    compare_scope = _safe_dict(spec.get("compare_scope"))
    out: list[str] = []
    seen: set[str] = set()
    for item in _safe_list(compare_scope.get("expand_only_if_first_pass_not_clearly_negative")):
        trader = str(item or "").strip()
        if not trader or trader in seen:
            continue
        seen.add(trader)
        out.append(trader)
    return out


def _read_last_result_readout_status(*, runtime_root: Path) -> dict[str, Any]:
    path = (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json"
    )
    return _read_json(path)


def _readout_traders(value: Any) -> list[str]:
    traders: list[str] = []
    seen: set[str] = set()
    for item in _safe_list(value):
        trader = str(item or "").strip()
        if not trader or trader in seen:
            continue
        seen.add(trader)
        traders.append(trader)
    return traders


def _expansion_scope_ready_for_run(
    *,
    prior_readout: dict[str, Any],
    requested_traders: list[str],
    expanded_scope: list[str],
) -> bool:
    review_summary = _safe_dict(prior_readout.get("review_summary"))
    if bool(review_summary.get("ready_for_expansion_discussion")):
        return True
    review_status = str(review_summary.get("review_status") or prior_readout.get("status") or "").strip()
    if review_status != "ready_for_manual_multi_trader_review":
        return False
    if any(trader not in expanded_scope for trader in requested_traders):
        return False
    first_pass_result_summary = _safe_dict(prior_readout.get("first_pass_result_summary"))
    completed_traders = _readout_traders(first_pass_result_summary.get("completed_traders"))
    return all(trader in completed_traders for trader in expanded_scope)


def _resolve_candidate_snapshot_path(*, runtime_root: Path, as_of_date: str) -> str:
    target_date = str(as_of_date or "").strip()
    if not target_date:
        return ""
    dated_path = runtime_root / "candidate_history" / f"{target_date}_candidate_symbols_by_trader.json"
    if dated_path.exists():
        return dated_path.as_posix()
    latest_path = runtime_root / "candidate_symbols_by_trader.json"
    latest_payload = _read_json(latest_path)
    request = _safe_dict(latest_payload.get("request"))
    latest_as_of_date = str(request.get("as_of_date") or "").strip()
    if latest_as_of_date == target_date:
        return latest_path.as_posix()
    return ""


def _extract_manifest_enrichment(manifest_path: str) -> dict[str, Any]:
    manifest = _read_json(Path(str(manifest_path or "")))
    metadata = _safe_dict(manifest.get("metadata"))
    metrics = _safe_dict(manifest.get("metrics"))
    compare_metrics = _safe_dict(metrics.get("compare"))
    return {
        "manifest_status": str(manifest.get("status") or ""),
        "quality_gate": _safe_dict(metrics.get("quality_gate")),
        "compare_summary": _safe_dict(metadata.get("compare_summary")) or _safe_dict(compare_metrics.get("challenger_summary")),
        "promotion_decision": _safe_dict(metadata.get("promotion_decision")) or _safe_dict(compare_metrics.get("promotion_decision")),
        "serving_model_snapshots": _safe_dict(metadata.get("serving_model_snapshots")),
        "registry_write_skip_reason": str(metadata.get("registry_write_skip_reason") or ""),
        "registry_write_gate": _safe_dict(metadata.get("registry_write_gate")),
        "metrics": _safe_dict(metrics.get("eval")),
        "training_mode": str(metadata.get("training_mode") or ""),
    }


def _ensure_spec_review_snapshot(
    *,
    runtime_root: Path,
    spec_review: dict[str, Any],
) -> Path:
    artifacts = _safe_dict(spec_review.get("artifacts"))
    explicit_last_path = str(artifacts.get("last_path") or "").strip()
    last_path = (
        Path(explicit_last_path)
        if explicit_last_path
        else runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_spec_review_last.json"
    )
    _write_json(last_path, spec_review)
    return last_path


def _build_run_metadata(
    *,
    args: argparse.Namespace,
    run_id: str,
    trader_type: str,
    pass_seed: int,
    repeat_index: int,
    repeat_runs: int,
    repeat_seed_stride: int,
    first_pass_only: bool,
    isolated_output_root: Path,
    candidate_observation_schema_version: str,
    candidate_feature_set_id: str,
    spec_review: dict[str, Any],
    budget: dict[str, int],
    run_receipt_root: Path,
    candidate_snapshot_path: str,
) -> dict[str, Any]:
    # R轨候选当前只增量打开 drisk6；主 observation schema 仍保持正式 d1 语义。
    return {
        "trace_id": f"manual_distribution_r_track_isolated_training_{run_id}",
        "as_of_date": str(args.as_of_date or "").strip(),
        "device": str(args.device),
        "seed": int(pass_seed),
        "window_days": int(args.window_days),
        "stage1_timesteps": int(budget["stage1_timesteps"]),
        "stage2_timesteps": int(budget["stage2_timesteps"]),
        "eval_episodes": int(budget["eval_episodes"]),
        "formal_repeat_runs": 1,
        "repeat_seed_stride": int(repeat_seed_stride),
        "repeat_index": int(repeat_index),
        "mode": "formal",
        "schedule_mode": "formal",
        "runtime_dir": str(isolated_output_root.as_posix()),
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "observation_profile": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "enable_distribution_risk_candidate_features": True,
        "registry_write_enabled": False,
        "disable_incumbent_resolution": True,
        "disable_incumbent_continue": True,
        "request_source": "tool.run_distribution_r_track_isolated_training",
        "request_purpose": "distribution_r_track_isolated_research_only",
        "distribution_r_track_isolated_training": True,
        "distribution_r_track_isolated_run_id": str(run_id),
        "distribution_r_track_candidate_observation_schema_version_draft": str(
            candidate_observation_schema_version
        ),
        "distribution_r_track_candidate_feature_set_id": str(candidate_feature_set_id),
        "candidate_snapshot_path": str(candidate_snapshot_path or ""),
        "distribution_r_track_isolated_receipt_root": str(run_receipt_root.as_posix()),
        "distribution_r_track_input_spec_review_status": str(spec_review.get("status") or ""),
        "distribution_r_track_first_pass_only": bool(first_pass_only),
        "distribution_r_track_repeat_runs_requested": int(repeat_runs),
        "trader_type_scope": str(trader_type),
    }


def _build_stdout_summary(
    *,
    payload: dict[str, Any],
) -> list[str]:
    lines = [
        "distribution_r_track_isolated_training ok",
        f"status {str(payload.get('status') or '')}",
        f"run_id {str(payload.get('run_id') or '')}",
        f"as_of_date {str(payload.get('as_of_date') or '')}",
        f"isolated_output_root {str(payload.get('isolated_output_root') or '')}",
        f"model_artifact_root {str(payload.get('model_artifact_root') or '')}",
        f"run_receipt_root {str(payload.get('run_receipt_root') or '')}",
        f"result_readout_path {str(payload.get('result_readout_path') or '')}",
        f"trader_types {','.join(str(x) for x in _safe_list(payload.get('requested_traders')))}",
    ]
    results_by_trader = _safe_dict(payload.get("results_by_trader"))
    for trader in payload.get("requested_traders") or []:
        node = _safe_dict(results_by_trader.get(str(trader)))
        lines.append(
            f"trader {trader} success={bool(node.get('success'))} "
            f"manifest={str(node.get('manifest_path') or '')}"
        )
    return lines


def _build_repeat_result_node(
    *,
    result: dict[str, Any],
    repeat_index: int,
    pass_seed: int,
) -> dict[str, Any]:
    enrichment = _extract_manifest_enrichment(str(_safe_dict(result).get("manifest_path") or ""))
    return {
        "repeat_index": int(repeat_index),
        "seed": int(pass_seed),
        "success": bool(_safe_dict(result).get("success")),
        "run_id": str(_safe_dict(result).get("run_id") or ""),
        "manifest_path": str(_safe_dict(result).get("manifest_path") or ""),
        "history_path": str(_safe_dict(result).get("history_path") or ""),
        "manifest_status": str(enrichment.get("manifest_status") or ""),
        "training_mode": str(enrichment.get("training_mode") or _safe_dict(result).get("training_mode") or ""),
        "compare_baseline_run_id": str(_safe_dict(result).get("compare_baseline_run_id") or ""),
        "promotion_decision": _safe_dict(enrichment.get("promotion_decision"))
        or _safe_dict(_safe_dict(result).get("promotion_decision")),
        "evidence_gate": _safe_dict(_safe_dict(result).get("evidence_gate")),
        "quality_gate": _safe_dict(enrichment.get("quality_gate")) or _safe_dict(_safe_dict(result).get("quality_gate")),
        "compare_summary": _safe_dict(enrichment.get("compare_summary")),
        "serving_model_snapshots": _safe_dict(enrichment.get("serving_model_snapshots")),
        "registry_write_skip_reason": str(enrichment.get("registry_write_skip_reason") or ""),
        "registry_write_gate": _safe_dict(enrichment.get("registry_write_gate")),
        "metrics": _safe_dict(enrichment.get("metrics")),
        "error": str(_safe_dict(result).get("error") or ""),
    }


def _run_trader_serial(
    *,
    trader: str,
    args: argparse.Namespace,
    run_id: str,
    first_pass_only: bool,
    isolated_output_root: Path,
    candidate_observation_schema_version: str,
    candidate_feature_set_id: str,
    spec_review: dict[str, Any],
    budget: dict[str, int],
    run_receipt_root: Path,
    candidate_snapshot_path: str,
    repeat_runs: int,
    repeat_seed_stride: int,
) -> dict[str, Any]:
    repeat_nodes: list[dict[str, Any]] = []
    latest_node: dict[str, Any] = {}
    all_success = True
    for repeat_index in range(int(repeat_runs)):
        pass_seed = int(args.seed) + int(repeat_index * repeat_seed_stride)
        try:
            result = run_scheduled_trader_rl_training_job(
                trader_type=str(trader),
                window_days=int(args.window_days),
                trigger_source="manual_distribution_r_track_isolated_training",
                extra_metadata=_build_run_metadata(
                    args=args,
                    run_id=run_id,
                    trader_type=str(trader),
                    pass_seed=pass_seed,
                    repeat_index=int(repeat_index),
                    repeat_runs=int(repeat_runs),
                    repeat_seed_stride=int(repeat_seed_stride),
                    first_pass_only=bool(first_pass_only),
                    isolated_output_root=isolated_output_root,
                    candidate_observation_schema_version=candidate_observation_schema_version,
                    candidate_feature_set_id=candidate_feature_set_id,
                    spec_review=spec_review,
                    budget=budget,
                    run_receipt_root=run_receipt_root,
                    candidate_snapshot_path=candidate_snapshot_path,
                ),
            )
        except Exception as exc:  # noqa: BLE001
            result = {
                "success": False,
                "error": str(exc),
                "trader_type": str(trader),
            }
        node = _build_repeat_result_node(
            result=_safe_dict(result),
            repeat_index=int(repeat_index),
            pass_seed=int(pass_seed),
        )
        repeat_nodes.append(node)
        latest_node = dict(node)
        if not node["success"]:
            all_success = False
    return {
        **latest_node,
        "repeat_runs_planned": int(repeat_runs),
        "repeat_seed_stride": int(repeat_seed_stride),
        "seed_list": [int(item.get("seed") or 0) for item in repeat_nodes],
        "runs": repeat_nodes,
        "success": bool(all_success),
    }


def _child_output_root(*, isolated_output_root: Path, trader: str) -> Path:
    return isolated_output_root / "per_trader" / str(trader)


def _build_child_command(
    *,
    args: argparse.Namespace,
    trader: str,
    child_output_root: Path,
    scope_kind: str,
) -> list[str]:
    command = [
        sys.executable,
        str(Path(__file__).as_posix()),
        "--as-of-date",
        str(args.as_of_date or "").strip(),
        "--runtime-root",
        str(args.runtime_root),
        "--isolated-output-root",
        str(child_output_root.as_posix()),
        "--trader-types",
        str(trader),
        "--device",
        str(args.device),
        "--seed",
        str(int(args.seed)),
        "--window-days",
        str(int(args.window_days)),
        "--stage1-timesteps",
        str(int(args.stage1_timesteps or 0)),
        "--stage2-timesteps",
        str(int(args.stage2_timesteps or 0)),
        "--eval-episodes",
        str(int(args.eval_episodes or 0)),
        "--repeat-runs",
        str(int(args.repeat_runs or DEFAULT_REPEAT_RUNS)),
        "--repeat-seed-stride",
        str(int(args.repeat_seed_stride or DEFAULT_REPEAT_SEED_STRIDE)),
        "--max-parallel-traders",
        "1",
        "--parent-approved-scope",
        str(scope_kind),
    ]
    if bool(args.allow_expansion):
        command.append("--allow-expansion")
    return command


def _run_parallel_child(
    *,
    command: list[str],
    trader: str,
    child_output_root: Path,
) -> dict[str, Any]:
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    child_last_path = child_output_root / "distribution_r_track_isolated_training_run_last.json"
    child_payload = _read_json(child_last_path) if child_last_path.exists() else {}
    child_results = _safe_dict(child_payload.get("results_by_trader"))
    child_trader_node = _safe_dict(child_results.get(str(trader)))
    return {
        "trader": str(trader),
        "returncode": int(completed.returncode),
        "stdout": str(completed.stdout or ""),
        "stderr": str(completed.stderr or ""),
        "child_output_root": str(child_output_root.as_posix()),
        "child_last_path": str(child_last_path.as_posix()),
        "child_payload": child_payload,
        "child_trader_node": child_trader_node,
    }


def _chunked(items: list[str], chunk_size: int) -> list[list[str]]:
    size = max(1, int(chunk_size))
    return [list(items[idx : idx + size]) for idx in range(0, len(items), size)]


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    requested_traders = _parse_traders(args.trader_types)
    if not requested_traders:
        print("distribution_r_track_isolated_training error")
        print("missing_trader_types")
        return 4
    if not str(args.as_of_date or "").strip():
        print("distribution_r_track_isolated_training error")
        print("as_of_date_required")
        return 4
    repeat_runs = max(int(args.repeat_runs or DEFAULT_REPEAT_RUNS), 1)
    repeat_seed_stride = max(int(args.repeat_seed_stride or DEFAULT_REPEAT_SEED_STRIDE), 1)

    runtime_root = Path(str(args.runtime_root))
    isolated_output_root = Path(str(args.isolated_output_root))
    spec_review_output_root = _research_output_root_under(runtime_root)
    spec_review = generate_distribution_r_track_isolated_training_spec_review(
        runtime_root=runtime_root,
        output_root=spec_review_output_root,
        as_of_date=str(args.as_of_date or "").strip() or None,
        write=True,
    )
    spec_review_last_path = _ensure_spec_review_snapshot(
        runtime_root=runtime_root,
        spec_review=spec_review,
    )
    preflight = _safe_dict(spec_review.get("shadow_run_preflight_readiness"))
    if str(preflight.get("status") or "") != "manual_isolated_run_approval_prereqs_ready":
        blocked = _build_preflight_block_payload(
            spec_review=spec_review,
            requested_traders=requested_traders,
        )
        print("distribution_r_track_isolated_training blocked")
        print(json.dumps(blocked, ensure_ascii=False))
        return 4

    spec = _safe_dict(spec_review.get("isolated_training_spec"))
    compare_scope = _safe_dict(spec.get("compare_scope"))
    first_pass_traders = [
        str(item)
        for item in _safe_list(compare_scope.get("first_pass_traders"))
        if str(item or "").strip()
    ]
    expansion_traders = _resolve_expansion_traders(spec_review)
    expanded_scope = list(first_pass_traders)
    for trader in expansion_traders:
        if trader not in expanded_scope:
            expanded_scope.append(trader)
    scope_kind = str(args.parent_approved_scope or "").strip()
    if scope_kind == "first_pass":
        first_pass_requested = True
        expansion_requested = False
    elif scope_kind == "expansion":
        first_pass_requested = False
        expansion_requested = True
    else:
        first_pass_requested = requested_traders == first_pass_traders
        expansion_requested = requested_traders != first_pass_traders
        if expansion_requested:
            if not bool(args.allow_expansion):
                print("distribution_r_track_isolated_training error")
                print("expansion_scope_requires_allow_expansion")
                return 4
            invalid_traders = [tt for tt in requested_traders if tt not in expanded_scope]
            if invalid_traders:
                print("distribution_r_track_isolated_training error")
                print(f"requested_traders_outside_expansion_scope:{','.join(invalid_traders)}")
                return 4
            prior_readout = _read_last_result_readout_status(runtime_root=runtime_root)
            expansion_scope_ready = _expansion_scope_ready_for_run(
                prior_readout=prior_readout,
                requested_traders=requested_traders,
                expanded_scope=expanded_scope,
            )
            missing_first_pass = [tt for tt in first_pass_traders if tt not in requested_traders]
            if missing_first_pass and not expansion_scope_ready:
                print("distribution_r_track_isolated_training error")
                print(f"expansion_scope_must_include_first_pass:{','.join(missing_first_pass)}")
                return 4
            if not expansion_scope_ready:
                print("distribution_r_track_isolated_training error")
                print("expansion_scope_not_ready_from_first_pass")
                return 4
        else:
            invalid_traders = [tt for tt in requested_traders if tt not in first_pass_traders]
            if invalid_traders:
                print("distribution_r_track_isolated_training error")
                print(f"first_pass_only_supports_stable_trend:{','.join(invalid_traders)}")
                return 4

    candidate_versions = _safe_dict(spec.get("candidate_versions"))
    candidate_observation_schema_version = str(
        candidate_versions.get("candidate_observation_schema_version_draft") or ""
    ).strip()
    candidate_feature_set_id = str(candidate_versions.get("candidate_feature_set_id_draft") or "").strip()
    if not candidate_observation_schema_version or not candidate_feature_set_id:
        print("distribution_r_track_isolated_training error")
        print("candidate_version_contract_missing")
        return 4

    try:
        budget = _resolve_budget(spec_review=spec_review, args=args)
    except ValueError as exc:
        print("distribution_r_track_isolated_training error")
        print(str(exc))
        return 4
    candidate_snapshot_path = _resolve_candidate_snapshot_path(
        runtime_root=runtime_root,
        as_of_date=str(args.as_of_date or "").strip(),
    )

    run_id = f"distribution_r_track_isolated_{uuid.uuid4().hex[:12]}"
    model_artifact_root = isolated_output_root / "model_artifacts"
    run_receipt_root = isolated_output_root / "tmp" / "run_receipts"
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "run_id": run_id,
        "status": "dry_run_planned" if bool(args.dry_run) else "running",
        "facts_only": True,
        "as_of_date": str(args.as_of_date or "").strip(),
        "requested_traders": list(requested_traders),
        "expanded_scope_enabled": bool(expansion_requested),
        "repeat_runs": int(repeat_runs),
        "repeat_seed_stride": int(repeat_seed_stride),
        "max_parallel_traders": int(max(int(args.max_parallel_traders or 1), 1)),
        "isolated_output_root": str(isolated_output_root.as_posix()),
        "model_artifact_root": str(model_artifact_root.as_posix()),
        "run_receipt_root": str(run_receipt_root.as_posix()),
        "candidate_observation_schema_version_draft": candidate_observation_schema_version,
        "candidate_feature_set_id_draft": candidate_feature_set_id,
        "training_budget": dict(budget),
        "formal_boundary": {
            "registry_write_enabled": False,
            "disable_incumbent_resolution": True,
            "formal_training_history_written": False,
            "formal_training_batch_written": False,
            "formal_incumbent_registry_written": False,
            "formal_serving_snapshot_written": False,
        },
        "input_artifacts": {
            "spec_review_last": str(spec_review_last_path.as_posix()),
            "observation_runtime_last": str(_safe_dict(spec_review.get("runtime_artifacts")).get("observation_runtime_last") or ""),
            "manifest_last": str(_safe_dict(spec_review.get("runtime_artifacts")).get("manifest_last") or ""),
            "candidate_snapshot_path": str(candidate_snapshot_path or ""),
        },
        "results_by_trader": {},
        "started_at_utc": _utc_now_iso(),
    }

    if bool(args.dry_run):
        print("distribution_r_track_isolated_training dry_run")
        print(json.dumps(payload, ensure_ascii=False))
        return 0

    best_effort_write_run_receipt(
        tool="run_distribution_r_track_isolated_training",
        kind="distribution_r_track_isolated_training",
        stage="start",
        receipt_id=run_id,
        payload=payload,
        root_dir=str(run_receipt_root),
    )

    max_parallel_traders = max(int(args.max_parallel_traders or 1), 1)
    use_parallel_parent = len(requested_traders) > 1 and max_parallel_traders > 1
    all_success = True
    if use_parallel_parent:
        payload["parallel_execution"] = {
            "enabled": True,
            "requested_max_parallel_traders": int(max_parallel_traders),
            "effective_max_parallel_traders": int(min(max_parallel_traders, len(requested_traders))),
            "child_mode": "single_trader_isolated_subrun",
            "child_output_root": str((isolated_output_root / "per_trader").as_posix()),
            "waves": [],
        }
        child_scope_kind = "first_pass" if first_pass_requested else "expansion"
        for wave_index, wave_traders in enumerate(
            _chunked(requested_traders, int(min(max_parallel_traders, len(requested_traders)))),
            start=1,
        ):
            wave_nodes: list[dict[str, Any]] = []
            with ThreadPoolExecutor(max_workers=len(wave_traders)) as pool:
                future_map = {}
                for trader in wave_traders:
                    child_output_root = _child_output_root(
                        isolated_output_root=isolated_output_root,
                        trader=str(trader),
                    )
                    command = _build_child_command(
                        args=args,
                        trader=str(trader),
                        child_output_root=child_output_root,
                        scope_kind=str(child_scope_kind),
                    )
                    future = pool.submit(
                        _run_parallel_child,
                        command=command,
                        trader=str(trader),
                        child_output_root=child_output_root,
                    )
                    future_map[future] = (str(trader), child_output_root, command)
                for future in as_completed(future_map):
                    trader, child_output_root, command = future_map[future]
                    child_result = future.result()
                    child_payload = _safe_dict(child_result.get("child_payload"))
                    trader_node = _safe_dict(child_result.get("child_trader_node"))
                    if not trader_node:
                        trader_node = {
                            "success": False,
                            "error": (
                                f"child_run_missing_result:returncode={int(child_result.get('returncode') or 0)}"
                            ),
                            "manifest_path": "",
                            "history_path": "",
                            "run_id": "",
                            "repeat_runs_planned": int(repeat_runs),
                            "repeat_seed_stride": int(repeat_seed_stride),
                            "seed_list": [],
                            "runs": [],
                        }
                    payload["results_by_trader"][str(trader)] = trader_node
                    wave_nodes.append(
                        {
                            "trader": str(trader),
                            "returncode": int(child_result.get("returncode") or 0),
                            "success": bool(trader_node.get("success")),
                            "child_output_root": str(child_output_root.as_posix()),
                            "child_last_path": str(child_result.get("child_last_path") or ""),
                            "child_status": str(child_payload.get("status") or ""),
                            "command": command,
                        }
                    )
                    if int(child_result.get("returncode") or 0) != 0 or not bool(trader_node.get("success")):
                        all_success = False
            _safe_dict(payload.get("parallel_execution")).setdefault("waves", []).append(
                {
                    "wave_index": int(wave_index),
                    "traders": list(wave_traders),
                    "children": wave_nodes,
                }
            )
    else:
        with _isolated_model_store(model_artifact_root), _patched_rl_runtime_receipts(run_receipt_root):
            for trader in requested_traders:
                payload["results_by_trader"][str(trader)] = _run_trader_serial(
                    trader=str(trader),
                    args=args,
                    run_id=run_id,
                    first_pass_only=bool(first_pass_requested),
                    isolated_output_root=isolated_output_root,
                    candidate_observation_schema_version=candidate_observation_schema_version,
                    candidate_feature_set_id=candidate_feature_set_id,
                    spec_review=spec_review,
                    budget=budget,
                    run_receipt_root=run_receipt_root,
                    candidate_snapshot_path=candidate_snapshot_path,
                    repeat_runs=int(repeat_runs),
                    repeat_seed_stride=int(repeat_seed_stride),
                )
                if not bool(_safe_dict(payload["results_by_trader"]).get(str(trader), {}).get("success")):
                    all_success = False

    payload["finished_at_utc"] = _utc_now_iso()
    payload["status"] = "completed" if all_success else "partially_failed"
    last_path = isolated_output_root / "distribution_r_track_isolated_training_run_last.json"
    history_dir = isolated_output_root / "distribution_r_track_isolated_training_run_history"
    history_path = _write_json_with_last(
        history_dir=history_dir,
        stem="distribution_r_track_isolated_training_run",
        payload=payload,
        last_path=last_path,
    )
    payload["history_path"] = str(history_path.as_posix())
    _write_json(last_path, payload)
    result_readout = generate_distribution_r_track_isolated_training_result_readout(
        runtime_root=runtime_root,
        output_root=spec_review_output_root,
        isolated_output_root=isolated_output_root,
        as_of_date=str(args.as_of_date or "").strip() or None,
        write=True,
    )
    payload["result_readout_path"] = str(_safe_dict(result_readout.get("artifacts")).get("last_path") or "")
    _write_json(last_path, payload)
    best_effort_write_run_receipt(
        tool="run_distribution_r_track_isolated_training",
        kind="distribution_r_track_isolated_training",
        stage="finish" if all_success else "exception",
        receipt_id=run_id,
        payload=payload,
        root_dir=str(run_receipt_root),
    )
    for line in _build_stdout_summary(payload=payload):
        print(line)
    return 0 if all_success else 2


if __name__ == "__main__":
    raise SystemExit(main())
