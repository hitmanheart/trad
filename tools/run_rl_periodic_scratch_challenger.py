#!/usr/bin/env python3
"""
文件路径：tools/run_rl_periodic_scratch_challenger.py
文件名：run_rl_periodic_scratch_challenger.py
文件职责：
- 提供周期性 scratch-only challenger 的独立手动入口；
- 复用正式 `tools/run_rl_training_from_schedule.py`，不另造训练主链；
- 为 run 注入 release lane / cycle / container 等留痕，便于后续比较与替换门禁审计。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tools.export_rl_optuna_batch_algo_overrides import export_algo_overrides_from_batch_summary
from tools.rl_formal_batch_runner import _ensure_allow_diagnostic_schedule_flag
from tools.rl_training_schedule_batch_helpers import (
    _latest_snapshot_trade_date_ymd_from_receipts,
    _ymd_to_iso,
)
from tools.watch_rl_periodic_scratch_challenger_finish import (
    _generate_summary_and_handoff,
    resolve_batch_path_from_report_payload,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TMP_ROOT = Path("runtime_data/tmp/rl_periodic_scratch_challenger")
_LAST_PATH = Path("runtime_data/tmp/rl_periodic_scratch_challenger_last.json")
_FORMAL_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_INCUMBENT_REGISTRY_PATH = Path("runtime_data/trader_rl_incumbent_registry.json")
_DEFAULT_FINISH_SUMMARY_PATH = _REPO_ROOT / "runtime_data" / "tmp" / "challenger_finish_summary.txt"
_DEFAULT_FINISH_LOG_PATH = _REPO_ROOT / "runtime_data" / "tmp" / "challenger_finish_watch.log"
_FORMAL_CURRICULUM_KEYS = (
    "window_days",
    "recent_adaptation_window_days",
    "current_market_window_days",
)


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_utc_iso_to_ts(value: object) -> float:
    text = str(value or "").strip()
    if not text:
        return 0.0
    normalized = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized).timestamp()
    except ValueError:
        return 0.0


def _read_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"json_object_expected:{path}")
    return obj


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _normalize_repo_relative_path(value: object) -> str:
    text = str(value or "").strip().replace("\\", "/")
    if text.startswith("/app/"):
        text = text[len("/app/") :]
    while text.startswith("./"):
        text = text[2:]
    return text.rstrip("/")


def _resolve_training_run_manifest_path_by_run_id(run_id: str) -> Path | None:
    run_id_text = str(run_id or "").strip()
    if not run_id_text:
        return None

    top_level_path = Path("runtime_data") / "training_runs" / run_id_text / "manifest.json"
    if top_level_path.exists():
        return top_level_path

    optuna_root = Path("runtime_data") / "experiments" / "optuna"
    if not optuna_root.exists():
        return None
    matches = sorted(
        optuna_root.glob(f"*/trial_runtime/trial_*/training_runs/{run_id_text}/manifest.json")
    )
    if len(matches) > 1:
        joined = ",".join(str(path.as_posix()) for path in matches)
        raise ValueError(f"ambiguous_training_run_manifest:{run_id_text}:{joined}")
    return matches[0] if matches else None


def _resolve_training_run_selection_symbols_path_by_run_id(run_id: str) -> Path | None:
    run_id_text = str(run_id or "").strip()
    if not run_id_text:
        return None
    top_level_path = Path("runtime_data") / "training_runs" / run_id_text / "selection_symbols.json"
    if top_level_path.exists():
        return top_level_path
    manifest_path = _resolve_training_run_manifest_path_by_run_id(run_id)
    if manifest_path is None:
        return None
    selection_path = manifest_path.parent / "selection_symbols.json"
    return selection_path if selection_path.exists() else None


def _try_int_list(value: object) -> list[int]:
    items = value if isinstance(value, list) else []
    out: list[int] = []
    for item in items:
        try:
            out.append(int(item))
        except (TypeError, ValueError):
            continue
    return out


def _dict_node(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _dict_node_map(value: object) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(value, dict):
        return out
    for key, node in value.items():
        if isinstance(key, str) and isinstance(node, dict):
            out[str(key).strip()] = dict(node)
    return out


def _looks_like_completed_research_fairness_baseline(
    *,
    manifest: dict[str, Any],
    trader_type: str,
) -> bool:
    run_id = str(manifest.get("run_id") or "").strip()
    as_of_date = str(manifest.get("as_of_date") or "").strip()
    metadata = _dict_node(manifest.get("metadata"))
    formal_reference_eval = _dict_node(metadata.get("formal_reference_eval"))
    registry_override_path = _normalize_repo_relative_path(formal_reference_eval.get("registry_override_path"))
    if not run_id or not as_of_date or not registry_override_path:
        return False

    runtime_root = Path("runtime_data")
    runtime_candidates = sorted(runtime_root.glob("production_aligned_replay_runtime__research_formal_reference*.json"))
    for runtime_path in runtime_candidates:
        runtime_payload = _read_json(runtime_path)
        request = _dict_node(runtime_payload.get("request"))
        runtime_status = str(runtime_payload.get("status") or "").strip().lower()
        runtime_phase = str(runtime_payload.get("phase") or "").strip().lower()
        result_status = str(runtime_payload.get("result_status") or "").strip().lower()
        if runtime_status not in {"ok", "finished"}:
            continue
        if runtime_phase != "finished" and result_status not in {"", "ok"}:
            continue
        if str(runtime_payload.get("parent_trace_id") or "").strip() != run_id:
            continue
        if str(runtime_payload.get("alignment_mode") or request.get("alignment_mode") or "").strip() != "formal-current":
            continue
        if _try_int_list(request.get("horizons")) != [25]:
            continue
        if str(request.get("window_sampling") or "").strip() != "latest_only":
            continue
        if str(request.get("replay_mode") or "").strip() != "rebuild_all_with_current_incumbents":
            continue
        if str(request.get("end_date") or "").strip() != as_of_date:
            continue
        if (
            _normalize_repo_relative_path(request.get("trader_rl_serving_registry_override_path"))
            != registry_override_path
        ):
            continue
        effective_plan_root = _normalize_repo_relative_path(runtime_payload.get("effective_plan_root"))
        if not effective_plan_root:
            continue

        offline_eval_dir = runtime_root / "trading_plan_offline_eval_history"
        label = f"{str(trader_type).strip()}__25"
        for offline_eval_path in sorted(offline_eval_dir.glob("*.json")):
            report = _read_json(offline_eval_path)
            inputs = _dict_node(report.get("inputs"))
            config = _dict_node(report.get("config"))
            results = _dict_node(report.get("results"))
            plan_root = _normalize_repo_relative_path(inputs.get("plan_root") or report.get("plan_root"))
            if plan_root != effective_plan_root:
                continue
            if str(report.get("window_end") or "").strip() != as_of_date:
                continue
            if _try_int_list(report.get("horizons") or inputs.get("horizons") or config.get("horizons")) != [25]:
                continue
            result_node = _dict_node(results.get(label))
            try:
                coverage = result_node.get("plan_coverage_ratio") or report.get("plan_coverage_ratio")
                if float(coverage or 0.0) != 1.0:
                    continue
            except (TypeError, ValueError):
                continue
            summary_by_label = _dict_node(report.get("summary_by_label"))
            if not isinstance(summary_by_label.get(label), dict) and not result_node:
                continue
            return True
    return False


def _finalize_successful_periodic_scratch_challenger_report(
    *,
    report: dict[str, Any],
    repo_root: Path,
) -> dict[str, Any]:
    batch_path = resolve_batch_path_from_report_payload(report=report, repo_root=repo_root)
    if not isinstance(batch_path, Path):
        return {
            "status": "skipped",
            "reason": "final_formal_four_trader_batch_not_found",
        }

    summary_meta = _generate_summary_and_handoff(
        repo_root=repo_root,
        batch_path=batch_path,
        summary_out_path=_DEFAULT_FINISH_SUMMARY_PATH,
        log_path=_DEFAULT_FINISH_LOG_PATH,
    )
    summary_rc = int(summary_meta.get("summary_returncode") or 0)
    handoff_rc = int(summary_meta.get("handoff_returncode") or 0)
    return {
        "status": "generated" if summary_rc == 0 and handoff_rc == 0 else "generated_with_errors",
        "batch_path": str(batch_path),
        **summary_meta,
    }


def _resolve_selected_traders(raw: str, *, base_schedule: dict[str, Any]) -> list[str]:
    if not str(raw or "").strip():
        traders = [name for name in _FORMAL_TRADERS if isinstance(base_schedule.get(name), dict)]
    else:
        traders = [str(part).strip() for part in str(raw).split(",") if str(part).strip()]
    if not traders:
        raise ValueError("no_traders_selected")
    missing = [name for name in traders if not isinstance(base_schedule.get(name), dict)]
    if missing:
        raise ValueError(f"missing_trader_schedule:{','.join(missing)}")
    return traders


def _load_research_overrides_by_trader(path: Path | None) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    if path is None:
        return {}, {}
    payload = _read_json(path)
    algo_out: dict[str, dict[str, Any]] = {}
    schedule_out: dict[str, dict[str, Any]] = {}
    for trader_type, node in payload.items():
        if not isinstance(trader_type, str) or not isinstance(node, dict) or not node:
            continue
        normalized_trader = str(trader_type).strip()
        algo_node = node.get("algo_overrides") if isinstance(node.get("algo_overrides"), dict) else None
        schedule_node = node.get("schedule_overrides") if isinstance(node.get("schedule_overrides"), dict) else None
        if algo_node is not None or schedule_node is not None:
            if isinstance(algo_node, dict) and algo_node:
                algo_out[normalized_trader] = dict(algo_node)
            if isinstance(schedule_node, dict) and schedule_node:
                schedule_out[normalized_trader] = dict(schedule_node)
            continue
        algo_out[normalized_trader] = dict(node)
    return algo_out, schedule_out


def _resolve_algo_overrides_input(
    *,
    algo_overrides_json: str,
    optuna_batch_summary_path: str,
    traders: list[str],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, Any]]:
    direct_path = Path(str(algo_overrides_json)).resolve() if str(algo_overrides_json or "").strip() else None
    if direct_path is not None:
        algo_overrides, schedule_overrides = _load_research_overrides_by_trader(direct_path)
        return algo_overrides, schedule_overrides, {
            "source_type": "algo_overrides_json",
            "algo_overrides_json": str(direct_path.as_posix()),
        }

    batch_summary_path = (
        Path(str(optuna_batch_summary_path)).resolve() if str(optuna_batch_summary_path or "").strip() else None
    )
    if batch_summary_path is None:
        return {}, {}, {
            "source_type": "none",
            "algo_overrides_json": "",
        }

    export_payload = export_algo_overrides_from_batch_summary(
        summary_path=batch_summary_path,
        required_traders=list(traders),
    )
    algo_overrides = _dict_node_map(export_payload.get("algo_overrides_by_trader"))
    artifacts = _dict_node(export_payload.get("artifacts"))
    out: dict[str, dict[str, Any]] = {}
    schedule_out: dict[str, dict[str, Any]] = {}
    for trader_type, node in algo_overrides.items():
        if node:
            out[str(trader_type).strip()] = dict(node)
    schedule_overrides = _dict_node_map(export_payload.get("schedule_overrides_by_trader"))
    for trader_type, node in schedule_overrides.items():
        if node:
            schedule_out[str(trader_type).strip()] = dict(node)
    return out, schedule_out, {
        "source_type": "optuna_batch_summary",
        "optuna_batch_summary_path": str(batch_summary_path.as_posix()),
        "algo_overrides_json": str(artifacts.get("algo_overrides_path") or ""),
        "research_overrides_json": str(artifacts.get("research_overrides_path") or ""),
        "algo_overrides_export_report_path": str(artifacts.get("report_path") or ""),
        "optuna_source_batch_id": str(export_payload.get("source_batch_id") or ""),
        "optuna_source_study_tag": str(export_payload.get("source_study_tag") or ""),
    }


def _resolve_selection_artifact_path_by_trader(
    *,
    optuna_batch_summary_path: str,
    traders: list[str],
) -> dict[str, str]:
    batch_summary_path = (
        Path(str(optuna_batch_summary_path)).resolve() if str(optuna_batch_summary_path or "").strip() else None
    )
    if batch_summary_path is None:
        return {}
    batch_summary = _read_json(batch_summary_path)
    raw_map = _dict_node(batch_summary.get("selection_artifact_path_by_trader"))
    out: dict[str, str] = {}
    for trader in traders:
        path_text = str(raw_map.get(str(trader)) or "").strip()
        if path_text:
            out[str(trader)] = path_text
    return out


def _resolve_selection_artifact_path_from_run_id_by_trader(
    *,
    raw_mapping: str,
    traders: list[str],
) -> dict[str, str]:
    text = str(raw_mapping or "").strip()
    if not text:
        return {}
    items = [str(part).strip() for part in text.split(",") if str(part).strip()]
    if not items:
        return {}

    selection_run_id_by_trader: dict[str, str]
    if "=" not in text:
        if len(traders) != 1:
            raise ValueError("selection_artifact_from_run_id_by_trader_requires_mapping_for_multi_trader")
        selection_run_id_by_trader = {str(traders[0]): text}
    else:
        selection_run_id_by_trader = {}
        for item in items:
            if "=" not in item:
                raise ValueError(f"invalid_selection_artifact_from_run_id_by_trader_entry:{item}")
            trader_raw, run_id_raw = item.split("=", 1)
            trader = str(trader_raw).strip()
            run_id = str(run_id_raw).strip()
            if not trader or not run_id:
                raise ValueError(f"invalid_selection_artifact_from_run_id_by_trader_entry:{item}")
            selection_run_id_by_trader[trader] = run_id

    out: dict[str, str] = {}
    for trader in traders:
        run_id = str(selection_run_id_by_trader.get(str(trader)) or "").strip()
        if not run_id:
            continue
        selection_path = _resolve_training_run_selection_symbols_path_by_run_id(run_id)
        if selection_path is None:
            raise ValueError(f"selection_artifact_from_run_id_not_found:{trader}:{run_id}")
        out[str(trader)] = f"/app/{selection_path.as_posix()}"
    return out


def _resolve_continue_overrides_from_run_id_by_trader(
    *,
    raw_mapping: str,
    traders: list[str],
) -> dict[str, dict[str, str]]:
    text = str(raw_mapping or "").strip()
    if not text:
        return {}
    items = [str(part).strip() for part in text.split(",") if str(part).strip()]
    if not items:
        return {}

    continue_run_id_by_trader: dict[str, str]
    if "=" not in text:
        if len(traders) != 1:
            raise ValueError("continue_from_run_id_by_trader_requires_mapping_for_multi_trader")
        continue_run_id_by_trader = {str(traders[0]): text}
    else:
        continue_run_id_by_trader = {}
        for item in items:
            if "=" not in item:
                raise ValueError(f"invalid_continue_from_run_id_by_trader_entry:{item}")
            trader_raw, run_id_raw = item.split("=", 1)
            trader = str(trader_raw).strip()
            run_id = str(run_id_raw).strip()
            if not trader or not run_id:
                raise ValueError(f"invalid_continue_from_run_id_by_trader_entry:{item}")
            continue_run_id_by_trader[trader] = run_id

    out: dict[str, dict[str, str]] = {}
    for trader in traders:
        run_id = str(continue_run_id_by_trader.get(str(trader)) or "").strip()
        if not run_id:
            continue
        manifest_path = Path("runtime_data") / "training_runs" / run_id / "manifest.json"
        if not manifest_path.exists():
            raise ValueError(f"continue_manifest_not_found:{trader}:{run_id}")
        manifest = _read_json(manifest_path)
        stages = _dict_node(manifest.get("stages"))
        artifact = _dict_node(stages.get("artifact"))
        artifact_id = str(artifact.get("artifact_id") or "").strip()
        if not artifact_id:
            raise ValueError(f"continue_artifact_id_missing:{trader}:{run_id}")
        out[str(trader)] = {
            "force_continue_artifact_id": str(artifact_id),
            "force_continue_manifest_path": f"/app/{manifest_path.as_posix()}",
            "force_continue_source": "periodic_scratch_challenger_explicit_continue",
        }
    return out


def _resolve_compare_baseline_by_trader(
    *,
    traders: list[str],
) -> tuple[dict[str, str], dict[str, str], dict[str, str], dict[str, str], dict[str, str]]:
    if not _INCUMBENT_REGISTRY_PATH.exists():
        return {}, {}, {}, {}, {}
    payload = _read_json(_INCUMBENT_REGISTRY_PATH)
    incumbents = _dict_node(payload.get("incumbents"))
    run_id_map: dict[str, str] = {}
    manifest_path_map: dict[str, str] = {}
    artifact_id_map: dict[str, str] = {}
    as_of_date_map: dict[str, str] = {}
    source_map: dict[str, str] = {}
    for trader in traders:
        node = incumbents.get(str(trader))
        if not isinstance(node, dict):
            continue
        manifest_path = str(node.get("manifest_path") or "").strip()
        artifact_id = str(node.get("artifact_id") or "").strip()
        as_of_date = str(node.get("as_of_date") or "").strip()
        run_id = Path(manifest_path).parent.name if manifest_path else ""
        if run_id:
            run_id_map[str(trader)] = run_id
        if manifest_path:
            manifest_path_map[str(trader)] = manifest_path
        if artifact_id:
            artifact_id_map[str(trader)] = artifact_id
        if as_of_date:
            as_of_date_map[str(trader)] = as_of_date
        if run_id or manifest_path or artifact_id or as_of_date:
            source_map[str(trader)] = "registry"
    return run_id_map, manifest_path_map, artifact_id_map, as_of_date_map, source_map


def _resolve_completed_same_day_evidence_baseline_by_trader(
    *,
    traders: list[str],
    as_of_date: str,
) -> tuple[dict[str, str], dict[str, str], dict[str, str], dict[str, str], dict[str, str]]:
    target_date = str(as_of_date or "").strip()
    if not target_date:
        return {}, {}, {}, {}, {}
    training_runs_dir = Path("runtime_data") / "training_runs"
    if not training_runs_dir.exists():
        return {}, {}, {}, {}, {}

    run_id_map: dict[str, str] = {}
    manifest_path_map: dict[str, str] = {}
    artifact_id_map: dict[str, str] = {}
    as_of_date_map: dict[str, str] = {}
    source_map: dict[str, str] = {}
    candidate_rows: list[tuple[float, str, Path, dict[str, Any]]] = []
    for manifest_path in training_runs_dir.glob("*/manifest.json"):
        try:
            manifest = _read_json(manifest_path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        trader = str(manifest.get("trader_type") or "").strip()
        if trader not in traders:
            continue
        if str(manifest.get("status") or "").strip().lower() != "completed":
            continue
        finished_at_utc = str(manifest.get("finished_at_utc") or "").strip()
        if not finished_at_utc:
            continue
        if str(manifest.get("as_of_date") or "").strip() != target_date:
            continue
        metadata = _dict_node(manifest.get("metadata"))
        request_purpose = str(metadata.get("request_purpose") or "").strip().lower()
        if request_purpose != f"{trader}_same_day_current_formal_baseline_evidence":
            continue
        run_id = str(manifest.get("run_id") or manifest_path.parent.name).strip()
        if not run_id:
            continue
        candidate_rows.append((_parse_utc_iso_to_ts(finished_at_utc), run_id, manifest_path, manifest))

    candidates = sorted(candidate_rows, key=lambda item: (item[0], item[1]), reverse=True)
    for _, _, manifest_path, manifest in candidates:
        trader = str(manifest.get("trader_type") or "").strip()
        if trader in run_id_map:
            continue
        stages = _dict_node(manifest.get("stages"))
        artifact = _dict_node(stages.get("artifact"))
        artifact_id = str(artifact.get("artifact_id") or "").strip()
        run_id = str(manifest.get("run_id") or manifest_path.parent.name).strip()
        run_id_map[trader] = run_id
        manifest_path_map[trader] = f"/app/{manifest_path.as_posix()}"
        if artifact_id:
            artifact_id_map[trader] = artifact_id
        as_of_date_map[trader] = target_date
        source_map[trader] = "auto_same_day_evidence_run"
    return run_id_map, manifest_path_map, artifact_id_map, as_of_date_map, source_map


def _resolve_explicit_compare_baseline_by_trader(
    *,
    raw_mapping: str,
    traders: list[str],
) -> tuple[dict[str, str], dict[str, str], dict[str, str], dict[str, str], dict[str, str]]:
    text = str(raw_mapping or "").strip()
    if not text:
        return {}, {}, {}, {}, {}
    items = [str(part).strip() for part in text.split(",") if str(part).strip()]
    if not items:
        return {}, {}, {}, {}, {}

    baseline_run_id_by_trader: dict[str, str]
    if "=" not in text:
        if len(traders) != 1:
            raise ValueError("compare_baseline_run_id_by_trader_requires_mapping_for_multi_trader")
        baseline_run_id_by_trader = {str(traders[0]): text}
    else:
        baseline_run_id_by_trader = {}
        for item in items:
            if "=" not in item:
                raise ValueError(f"invalid_compare_baseline_run_id_by_trader_entry:{item}")
            trader_raw, run_id_raw = item.split("=", 1)
            trader = str(trader_raw).strip()
            run_id = str(run_id_raw).strip()
            if not trader or not run_id:
                raise ValueError(f"invalid_compare_baseline_run_id_by_trader_entry:{item}")
            baseline_run_id_by_trader[trader] = run_id

    run_id_map: dict[str, str] = {}
    manifest_path_map: dict[str, str] = {}
    artifact_id_map: dict[str, str] = {}
    as_of_date_map: dict[str, str] = {}
    source_map: dict[str, str] = {}
    for trader in traders:
        run_id = str(baseline_run_id_by_trader.get(str(trader)) or "").strip()
        if not run_id:
            continue
        manifest_path = _resolve_training_run_manifest_path_by_run_id(run_id)
        if manifest_path is None:
            raise ValueError(f"compare_baseline_manifest_not_found:{trader}:{run_id}")
        manifest = _read_json(manifest_path)
        stages = _dict_node(manifest.get("stages"))
        artifact = _dict_node(stages.get("artifact"))
        artifact_id = str(artifact.get("artifact_id") or "").strip()
        as_of_date = str(manifest.get("as_of_date") or "").strip()
        run_id_map[str(trader)] = run_id
        manifest_path_map[str(trader)] = f"/app/{manifest_path.as_posix()}"
        if artifact_id:
            artifact_id_map[str(trader)] = artifact_id
        if as_of_date:
            as_of_date_map[str(trader)] = as_of_date
        source_map[str(trader)] = "explicit_run_id"
    return run_id_map, manifest_path_map, artifact_id_map, as_of_date_map, source_map


def _resolve_effective_as_of_date(*, raw_as_of_date: str) -> str:
    text = str(raw_as_of_date or "").strip()
    if text:
        return text
    receipts_dir = Path("runtime_data/tmp/run_receipts")
    auto_ymd = _latest_snapshot_trade_date_ymd_from_receipts(receipts_dir=receipts_dir)
    auto_iso = _ymd_to_iso(auto_ymd) if auto_ymd else None
    return str(auto_iso or datetime.now(tz=timezone.utc).date().isoformat())


def _build_compare_baseline_mismatch_payload(
    *,
    as_of_date: str,
    traders: list[str],
    compare_baseline_run_id_by_trader: dict[str, str],
    compare_baseline_as_of_date_by_trader: dict[str, str],
    compare_baseline_source_by_trader: dict[str, str],
) -> dict[str, Any] | None:
    mismatches: list[dict[str, str]] = []
    for trader in traders:
        baseline_run_id = str(compare_baseline_run_id_by_trader.get(str(trader)) or "").strip()
        baseline_as_of_date = str(compare_baseline_as_of_date_by_trader.get(str(trader)) or "").strip()
        if not baseline_run_id or not baseline_as_of_date or baseline_as_of_date == str(as_of_date):
            continue
        mismatches.append(
            {
                "trader_type": str(trader),
                "compare_baseline_run_id": baseline_run_id,
                "compare_baseline_as_of_date": baseline_as_of_date,
                "current_as_of_date": str(as_of_date),
                "compare_baseline_source": str(compare_baseline_source_by_trader.get(str(trader)) or "none"),
            }
        )
    if not mismatches:
        return None
    return {
        "status": "blocked",
        "reason": "compare_baseline_as_of_date_mismatch_preflight",
        "current_as_of_date": str(as_of_date),
        "mismatches": mismatches,
        "note": (
            "periodic scratch challenger 需要 current as_of_date 对 current as_of_date baseline；"
            "若 registry incumbent 仍是旧窗口，先补 current-formal baseline 对齐证据，再启动长跑。"
        ),
    }


def _build_compare_baseline_completion_payload(
    *,
    traders: list[str],
    compare_baseline_run_id_by_trader: dict[str, str],
    compare_baseline_manifest_path_by_trader: dict[str, str],
    compare_baseline_source_by_trader: dict[str, str],
) -> dict[str, Any] | None:
    incomplete: list[dict[str, str]] = []
    for trader in traders:
        source = str(compare_baseline_source_by_trader.get(str(trader)) or "").strip()
        if source != "explicit_run_id":
            continue
        run_id = str(compare_baseline_run_id_by_trader.get(str(trader)) or "").strip()
        manifest_path = str(compare_baseline_manifest_path_by_trader.get(str(trader)) or "").strip()
        if not run_id or not manifest_path:
            continue
        normalized_path = manifest_path[len("/app/") :] if manifest_path.startswith("/app/") else manifest_path
        resolved = Path(normalized_path)
        if not resolved.is_absolute():
            resolved = Path.cwd() / resolved
        if not resolved.exists():
            incomplete.append(
                {
                    "trader_type": str(trader),
                    "compare_baseline_run_id": run_id,
                    "compare_baseline_manifest_path": manifest_path,
                    "compare_baseline_status": "missing_manifest",
                    "compare_baseline_finished_at_utc": "",
                }
            )
            continue
        manifest = _read_json(resolved)
        status = str(manifest.get("status") or "").strip()
        finished_at_utc = str(manifest.get("finished_at_utc") or "").strip()
        if status == "completed" and finished_at_utc:
            continue
        incomplete.append(
            {
                "trader_type": str(trader),
                "compare_baseline_run_id": run_id,
                "compare_baseline_manifest_path": manifest_path,
                "compare_baseline_status": status or "unknown",
                "compare_baseline_finished_at_utc": finished_at_utc,
            }
        )
    if not incomplete:
        return None
    return {
        "status": "blocked",
        "reason": "compare_baseline_not_completed_preflight",
        "incomplete": incomplete,
        "note": (
            "显式 same-day baseline 只能引用已完成 challenger/baseline run；"
            "若 baseline 仍在 running，继续 compare 会把未收口样本误当正式对照。"
        ),
    }


def _build_explicit_compare_baseline_forbidden_payload(
    *,
    raw_mapping: str,
    traders: list[str],
    compare_baseline_manifest_path_by_trader: dict[str, str],
) -> dict[str, Any] | None:
    text = str(raw_mapping or "").strip()
    if not text:
        return None
    disallowed: list[dict[str, str]] = []
    for trader in traders:
        manifest_path = str(compare_baseline_manifest_path_by_trader.get(str(trader)) or "").strip()
        if not manifest_path:
            disallowed.append(
                {
                    "trader_type": str(trader),
                    "compare_baseline_manifest_path": "",
                    "reason": "missing_manifest_path",
                }
            )
            continue
        normalized_path = manifest_path[len("/app/") :] if manifest_path.startswith("/app/") else manifest_path
        resolved = Path(normalized_path)
        if not resolved.is_absolute():
            resolved = Path.cwd() / resolved
        if not resolved.exists():
            disallowed.append(
                {
                    "trader_type": str(trader),
                    "compare_baseline_manifest_path": manifest_path,
                    "reason": "missing_manifest",
                }
            )
            continue
        manifest = _read_json(resolved)
        metadata = _dict_node(manifest.get("metadata"))
        request_purpose = str(metadata.get("request_purpose") or "").strip().lower()
        if request_purpose.endswith("_same_day_current_formal_baseline_evidence"):
            continue
        if _looks_like_completed_research_fairness_baseline(manifest=manifest, trader_type=str(trader)):
            continue
        disallowed.append(
            {
                "trader_type": str(trader),
                "compare_baseline_manifest_path": manifest_path,
                "reason": "not_same_day_current_formal_baseline_evidence",
                "request_purpose": str(metadata.get("request_purpose") or ""),
            }
        )
    if not disallowed:
        return None
    return {
        "status": "blocked",
        "reason": "explicit_compare_baseline_forbidden_for_periodic_scratch_challenger",
        "explicit_compare_baseline_run_id_by_trader": text,
        "disallowed": disallowed,
        "note": (
            "periodic scratch challenger 默认只允许挑战当前 registry incumbent；"
            "只有已完成、且 manifest 明确标记为 same-day current-formal baseline evidence 的显式 baseline，"
            "或已补齐 formal-current 25d replay/offline_eval 成对 fairness 证据的 research baseline，"
            "才允许作为 formal challenger 的受控同日对照。"
        ),
    }


def _build_curriculum_schedule_override_forbidden_payload(
    *,
    traders: list[str],
    base_schedule: dict[str, Any],
    schedule_overrides_by_trader: dict[str, dict[str, Any]],
    algo_overrides_source: dict[str, Any],
) -> dict[str, Any] | None:
    forbidden: list[dict[str, Any]] = []
    for trader in traders:
        trader_key = str(trader)
        base_node = _dict_node(base_schedule.get(trader_key))
        override_node = _dict_node(schedule_overrides_by_trader.get(trader_key))
        if not isinstance(base_node, dict) or not isinstance(override_node, dict) or not override_node:
            continue
        conflicting_keys: list[dict[str, Any]] = []
        for key in _FORMAL_CURRICULUM_KEYS:
            if key not in override_node:
                continue
            base_value = base_node.get(key)
            override_value = override_node.get(key)
            if base_value == override_value:
                continue
            conflicting_keys.append(
                {
                    "key": str(key),
                    "base_value": base_value,
                    "override_value": override_value,
                }
            )
        if conflicting_keys:
            forbidden.append(
                {
                    "trader_type": trader_key,
                    "conflicting_curriculum_overrides": conflicting_keys,
                }
            )
    if not forbidden:
        return None
    return {
        "status": "blocked",
        "reason": "curriculum_schedule_override_forbidden_for_periodic_scratch_challenger",
        "source_type": str(algo_overrides_source.get("source_type") or "unknown"),
        "algo_overrides_json": str(algo_overrides_source.get("algo_overrides_json") or ""),
        "research_overrides_json": str(algo_overrides_source.get("research_overrides_json") or ""),
        "optuna_batch_summary_path": str(algo_overrides_source.get("optuna_batch_summary_path") or ""),
        "forbidden": forbidden,
        "note": (
            "periodic scratch challenger 属于 formal challenger 车道；"
            "当前必须继承 formal base schedule 的训练课程窗口，"
            "不得通过 research overrides 把课程窗改成 long-cycle 或其他非当前正式口径。"
        ),
    }


def _build_selection_artifact_preflight_payload(
    *,
    traders: list[str],
    derived_schedule: dict[str, Any],
    selection_artifact_path_by_trader: dict[str, str],
) -> dict[str, Any] | None:
    missing_in_schedule: list[dict[str, str]] = []
    missing_files: list[dict[str, str]] = []
    for trader in traders:
        expected_path = str(selection_artifact_path_by_trader.get(str(trader)) or "").strip()
        if not expected_path:
            continue
        node = derived_schedule.get(str(trader)) if isinstance(derived_schedule.get(str(trader)), dict) else {}
        actual_path = str(node.get("selection_artifact_path") or "").strip() if isinstance(node, dict) else ""
        if actual_path != expected_path:
            missing_in_schedule.append(
                {
                    "trader_type": str(trader),
                    "expected_selection_artifact_path": expected_path,
                    "actual_selection_artifact_path": actual_path,
                }
            )
            continue
        normalized_path = expected_path[len("/app/") :] if expected_path.startswith("/app/") else expected_path
        resolved = Path(normalized_path)
        if not resolved.is_absolute():
            resolved = Path.cwd() / resolved
        if not resolved.exists():
            missing_files.append(
                {
                    "trader_type": str(trader),
                    "selection_artifact_path": expected_path,
                    "resolved_local_path": str(resolved.as_posix()),
                }
            )
    if missing_in_schedule:
        return {
            "status": "blocked",
            "reason": "selection_artifact_schedule_mismatch_preflight",
            "mismatches": missing_in_schedule,
            "note": "本轮 challenger 计划未完整承接 Optuna 固定选股 artifact，继续长跑会污染结果解释。",
        }
    if missing_files:
        return {
            "status": "blocked",
            "reason": "selection_artifact_path_not_found_preflight",
            "missing_files": missing_files,
            "note": "本轮 challenger 依赖的固定选股 artifact 本地不存在，继续长跑会退回独立采样或直接失真。",
        }
    return None


def _build_periodic_scratch_challenger_schedule(
    *,
    base_schedule: dict[str, Any],
    traders: list[str],
    cycle_id: str,
    observation_schema_version: str | None,
    stage1_timesteps: int | None,
    stage2_timesteps: int | None,
    eval_episodes: int | None,
    formal_repeat_runs: int | None = None,
    algo_overrides_by_trader: dict[str, dict[str, Any]] | None = None,
    schedule_overrides_by_trader: dict[str, dict[str, Any]] | None = None,
    selection_artifact_path_by_trader: dict[str, str] | None = None,
    continue_overrides_by_trader: dict[str, dict[str, Any]] | None = None,
    compare_baseline_run_id_by_trader: dict[str, str] | None = None,
    compare_baseline_manifest_path_by_trader: dict[str, str] | None = None,
    compare_baseline_artifact_id_by_trader: dict[str, str] | None = None,
    compare_baseline_as_of_date_by_trader: dict[str, str] | None = None,
    compare_baseline_source_by_trader: dict[str, str] | None = None,
    requested_max_parallel_traders: int,
    expected_container: str,
) -> dict[str, Any]:
    out = deepcopy(base_schedule)
    overrides_map = dict(algo_overrides_by_trader or {})
    schedule_map = dict(schedule_overrides_by_trader or {})
    selection_artifact_map = dict(selection_artifact_path_by_trader or {})
    continue_overrides_map = dict(continue_overrides_by_trader or {})
    baseline_run_map = dict(compare_baseline_run_id_by_trader or {})
    baseline_manifest_map = dict(compare_baseline_manifest_path_by_trader or {})
    baseline_artifact_map = dict(compare_baseline_artifact_id_by_trader or {})
    baseline_as_of_date_map = dict(compare_baseline_as_of_date_by_trader or {})
    baseline_source_map = dict(compare_baseline_source_by_trader or {})
    for trader in traders:
        node = out.get(str(trader))
        if not isinstance(node, dict):
            raise ValueError(f"missing_trader_schedule:{trader}")
        if formal_repeat_runs is not None and int(formal_repeat_runs) > 0:
            node["formal_repeat_runs"] = int(formal_repeat_runs)
        elif int(node.get("formal_repeat_runs") or 0) <= 0:
            node["formal_repeat_runs"] = 1
        node["disable_incumbent_continue"] = True
        node["request_source"] = "tool.run_rl_periodic_scratch_challenger"
        node["request_purpose"] = "periodic_scratch_challenger"
        node["training_release_lane"] = "periodic_scratch_challenger"
        node["scratch_challenger_cycle_id"] = str(cycle_id)
        node["scratch_challenger_schedule_mode"] = "periodic"
        node["scratch_challenger_expected_container"] = str(expected_container)
        node["scratch_challenger_replace_gate_version"] = "unified_champion_replace_gate_v1"
        node["requested_max_parallel_traders"] = int(requested_max_parallel_traders)
        node["preferred_container"] = str(expected_container)
        if stage1_timesteps is not None:
            node["stage1_timesteps"] = int(stage1_timesteps)
            node["cold_start_stage1_timesteps"] = int(stage1_timesteps)
            node["shadow_reset_stage1_timesteps"] = int(stage1_timesteps)
        if stage2_timesteps is not None:
            node["stage2_timesteps"] = int(stage2_timesteps)
            node["cold_start_stage2_timesteps"] = int(stage2_timesteps)
            node["shadow_reset_stage2_timesteps"] = int(stage2_timesteps)
        if eval_episodes is not None:
            node["eval_episodes"] = int(eval_episodes)
        if str(observation_schema_version or "").strip():
            node["observation_schema_version"] = str(observation_schema_version).strip()
        trader_overrides = overrides_map.get(str(trader))
        if isinstance(trader_overrides, dict) and trader_overrides:
            node["algo_overrides"] = dict(trader_overrides)
        trader_schedule_overrides = schedule_map.get(str(trader))
        if isinstance(trader_schedule_overrides, dict) and trader_schedule_overrides:
            for key, value in trader_schedule_overrides.items():
                node[str(key)] = value
        selection_artifact_path = str(selection_artifact_map.get(str(trader)) or "").strip()
        if selection_artifact_path:
            node["selection_artifact_path"] = selection_artifact_path
        continue_override = (
            continue_overrides_map.get(str(trader))
            if isinstance(continue_overrides_map.get(str(trader)), dict)
            else {}
        )
        if continue_override:
            for key in [
                "force_continue_artifact_id",
                "force_continue_manifest_path",
                "force_continue_source",
                "force_continue_signature",
            ]:
                value = continue_override.get(key)
                if value:
                    node[str(key)] = value
        compare_baseline_run_id = str(baseline_run_map.get(str(trader)) or "").strip()
        if compare_baseline_run_id:
            node["compare_baseline_run_id"] = compare_baseline_run_id
        compare_baseline_manifest_path = str(baseline_manifest_map.get(str(trader)) or "").strip()
        if compare_baseline_manifest_path:
            node["compare_baseline_manifest_path"] = compare_baseline_manifest_path
        compare_baseline_artifact_id = str(baseline_artifact_map.get(str(trader)) or "").strip()
        if compare_baseline_artifact_id:
            node["compare_baseline_artifact_id"] = compare_baseline_artifact_id
        compare_baseline_as_of_date = str(baseline_as_of_date_map.get(str(trader)) or "").strip()
        if compare_baseline_as_of_date:
            node["compare_baseline_as_of_date"] = compare_baseline_as_of_date
        compare_baseline_source = str(baseline_source_map.get(str(trader)) or "").strip()
        if compare_baseline_source:
            node["compare_baseline_source"] = compare_baseline_source
    out["__schedule_meta__"] = {
        "tool": "run_rl_periodic_scratch_challenger",
        "training_release_lane": "periodic_scratch_challenger",
        "scratch_challenger_cycle_id": str(cycle_id),
        "requested_max_parallel_traders": int(requested_max_parallel_traders),
        "expected_container": str(expected_container),
        "algo_overrides_trader_count": int(len([x for x in overrides_map.values() if isinstance(x, dict) and x])),
        "schedule_overrides_trader_count": int(len([x for x in schedule_map.values() if isinstance(x, dict) and x])),
        "selection_artifact_trader_count": int(len([x for x in selection_artifact_map.values() if str(x).strip()])),
        "compare_baseline_trader_count": int(len([x for x in baseline_run_map.values() if str(x).strip()])),
        "note": "正式 scratch challenger：从零训练后与 incumbent 比较，是否替换取决于 release gate，不单看 compare score。",
    }
    out["__periodic_scratch_challenger__"] = {
        "enabled": True,
        "cycle_id": str(cycle_id),
        "traders": list(traders),
        "requested_max_parallel_traders": int(requested_max_parallel_traders),
        "expected_container": str(expected_container),
    }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="周期性 scratch-only challenger 手动入口")
    parser.add_argument("--trader-types", default="", help="默认全部正式 trader；也可传 stable,trend 这种子集")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--as-of-date", default="")
    parser.add_argument("--base-schedule-path", default="config/training_schedule.json")
    parser.add_argument("--observation-schema-version", default="")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--stage1-timesteps", type=int, default=1000000, help="默认 1000000；传 0 表示沿用 base schedule")
    parser.add_argument("--stage2-timesteps", type=int, default=400000, help="默认 400000；传 0 表示沿用 base schedule")
    parser.add_argument("--eval-episodes", type=int, default=0, help="0 表示沿用 base schedule")
    parser.add_argument("--formal-repeat-runs", type=int, default=0, help="0 表示沿用 base schedule；>0 表示显式覆盖 formal_repeat_runs")
    parser.add_argument("--max-parallel-traders", type=int, default=4)
    parser.add_argument("--expected-container", default="scheduler_iofast")
    parser.add_argument("--cycle-id", default="")
    parser.add_argument("--algo-overrides-json", default="", help="可选：per-trader algo_overrides JSON，供 Optuna 结果接入正式 scratch challenger")
    parser.add_argument(
        "--optuna-batch-summary-path",
        default="",
        help="可选：直接传 RL Optuna batch summary.json；脚本会自动提炼 per-trader algo_overrides",
    )
    parser.add_argument(
        "--compare-baseline-run-id-by-trader",
        default="",
        help="可选：显式指定 same-day baseline run_id；支持单 run_id（仅单 trader）或 stable=run1,trend=run2 形式",
    )
    parser.add_argument(
        "--selection-artifact-from-run-id-by-trader",
        default="",
        help="可选：显式指定固定选股 artifact 的来源 run_id；支持单 run_id（仅单 trader）或 stable=run1,trend=run2 形式",
    )
    parser.add_argument(
        "--continue-from-run-id-by-trader",
        default="",
        help="可选：显式指定 formal 首轮继续训练来源 run_id；支持单 run_id（仅单 trader）或 stable=run1,trend=run2 形式",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    batch_id = uuid.uuid4().hex[:12]
    cycle_id = str(args.cycle_id or "").strip() or f"psc_{datetime.now(tz=timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    effective_as_of_date = _resolve_effective_as_of_date(raw_as_of_date=str(args.as_of_date or ""))
    run_dir = _TMP_ROOT / batch_id
    report_path = _TMP_ROOT / f"{batch_id}.json"
    base_schedule = _read_json(Path(str(args.base_schedule_path)))
    traders = _resolve_selected_traders(str(args.trader_types or ""), base_schedule=base_schedule)
    algo_overrides_by_trader, schedule_overrides_by_trader, algo_overrides_source = _resolve_algo_overrides_input(
        algo_overrides_json=str(args.algo_overrides_json or ""),
        optuna_batch_summary_path=str(args.optuna_batch_summary_path or ""),
        traders=traders,
    )
    curriculum_override_forbidden = _build_curriculum_schedule_override_forbidden_payload(
        traders=traders,
        base_schedule=base_schedule,
        schedule_overrides_by_trader=schedule_overrides_by_trader,
        algo_overrides_source=algo_overrides_source,
    )
    if isinstance(curriculum_override_forbidden, dict):
        _write_json(report_path, curriculum_override_forbidden)
        print(json.dumps(curriculum_override_forbidden, ensure_ascii=False, indent=2))
        return 2
    selection_artifact_path_by_trader = _resolve_selection_artifact_path_by_trader(
        optuna_batch_summary_path=str(args.optuna_batch_summary_path or ""),
        traders=traders,
    )
    explicit_selection_artifact_raw = str(args.selection_artifact_from_run_id_by_trader or "").strip()
    if explicit_selection_artifact_raw:
        selection_artifact_path_by_trader.update(
            _resolve_selection_artifact_path_from_run_id_by_trader(
                raw_mapping=explicit_selection_artifact_raw,
                traders=traders,
            )
        )
    continue_overrides_by_trader = _resolve_continue_overrides_from_run_id_by_trader(
        raw_mapping=str(args.continue_from_run_id_by_trader or ""),
        traders=traders,
    )
    (
        compare_baseline_run_id_by_trader,
        compare_baseline_manifest_path_by_trader,
        compare_baseline_artifact_id_by_trader,
        compare_baseline_as_of_date_by_trader,
        compare_baseline_source_by_trader,
    ) = _resolve_compare_baseline_by_trader(traders=traders)
    explicit_baseline_raw = str(args.compare_baseline_run_id_by_trader or "").strip()
    if explicit_baseline_raw:
        (
            compare_baseline_run_id_by_trader,
            compare_baseline_manifest_path_by_trader,
            compare_baseline_artifact_id_by_trader,
            compare_baseline_as_of_date_by_trader,
            compare_baseline_source_by_trader,
        ) = _resolve_explicit_compare_baseline_by_trader(
            raw_mapping=explicit_baseline_raw,
            traders=traders,
        )
        explicit_baseline_forbidden = _build_explicit_compare_baseline_forbidden_payload(
            raw_mapping=explicit_baseline_raw,
            traders=traders,
            compare_baseline_manifest_path_by_trader=compare_baseline_manifest_path_by_trader,
        )
        if isinstance(explicit_baseline_forbidden, dict):
            _write_json(report_path, explicit_baseline_forbidden)
            print(json.dumps(explicit_baseline_forbidden, ensure_ascii=False, indent=2))
            return 2
    else:
        (
            auto_run_id_map,
            auto_manifest_path_map,
            auto_artifact_id_map,
            auto_as_of_date_map,
            auto_source_map,
        ) = _resolve_completed_same_day_evidence_baseline_by_trader(
            traders=traders,
            as_of_date=str(effective_as_of_date),
        )
        for trader in traders:
            registry_as_of_date = str(compare_baseline_as_of_date_by_trader.get(str(trader)) or "").strip()
            if registry_as_of_date == str(effective_as_of_date):
                continue
            auto_run_id = str(auto_run_id_map.get(str(trader)) or "").strip()
            if not auto_run_id:
                continue
            compare_baseline_run_id_by_trader[str(trader)] = auto_run_id
            auto_manifest_path = str(auto_manifest_path_map.get(str(trader)) or "").strip()
            if auto_manifest_path:
                compare_baseline_manifest_path_by_trader[str(trader)] = auto_manifest_path
            auto_artifact_id = str(auto_artifact_id_map.get(str(trader)) or "").strip()
            if auto_artifact_id:
                compare_baseline_artifact_id_by_trader[str(trader)] = auto_artifact_id
            compare_baseline_as_of_date_by_trader[str(trader)] = str(
                auto_as_of_date_map.get(str(trader)) or effective_as_of_date
            ).strip()
            compare_baseline_source_by_trader[str(trader)] = str(
                auto_source_map.get(str(trader)) or "auto_same_day_evidence_run"
            ).strip()
    compare_baseline_mismatch = _build_compare_baseline_mismatch_payload(
        as_of_date=str(effective_as_of_date),
        traders=traders,
        compare_baseline_run_id_by_trader=compare_baseline_run_id_by_trader,
        compare_baseline_as_of_date_by_trader=compare_baseline_as_of_date_by_trader,
        compare_baseline_source_by_trader=compare_baseline_source_by_trader,
    )
    if isinstance(compare_baseline_mismatch, dict):
        _write_json(report_path, compare_baseline_mismatch)
        print(json.dumps(compare_baseline_mismatch, ensure_ascii=False, indent=2))
        return 2
    compare_baseline_completion = _build_compare_baseline_completion_payload(
        traders=traders,
        compare_baseline_run_id_by_trader=compare_baseline_run_id_by_trader,
        compare_baseline_manifest_path_by_trader=compare_baseline_manifest_path_by_trader,
        compare_baseline_source_by_trader=compare_baseline_source_by_trader,
    )
    if isinstance(compare_baseline_completion, dict):
        _write_json(report_path, compare_baseline_completion)
        print(json.dumps(compare_baseline_completion, ensure_ascii=False, indent=2))
        return 2
    derived_schedule = _build_periodic_scratch_challenger_schedule(
        base_schedule=base_schedule,
        traders=traders,
        cycle_id=cycle_id,
        observation_schema_version=str(args.observation_schema_version or "").strip() or None,
        stage1_timesteps=(int(args.stage1_timesteps) if int(args.stage1_timesteps or 0) > 0 else None),
        stage2_timesteps=(int(args.stage2_timesteps) if int(args.stage2_timesteps or 0) > 0 else None),
        eval_episodes=(int(args.eval_episodes) if int(args.eval_episodes or 0) > 0 else None),
        formal_repeat_runs=(int(args.formal_repeat_runs) if int(args.formal_repeat_runs or 0) > 0 else None),
        algo_overrides_by_trader=algo_overrides_by_trader,
        schedule_overrides_by_trader=schedule_overrides_by_trader,
        selection_artifact_path_by_trader=selection_artifact_path_by_trader,
        continue_overrides_by_trader=continue_overrides_by_trader,
        compare_baseline_run_id_by_trader=compare_baseline_run_id_by_trader,
        compare_baseline_manifest_path_by_trader=compare_baseline_manifest_path_by_trader,
        compare_baseline_artifact_id_by_trader=compare_baseline_artifact_id_by_trader,
        compare_baseline_as_of_date_by_trader=compare_baseline_as_of_date_by_trader,
        compare_baseline_source_by_trader=compare_baseline_source_by_trader,
        requested_max_parallel_traders=int(args.max_parallel_traders),
        expected_container=str(args.expected_container),
    )
    selection_artifact_preflight = _build_selection_artifact_preflight_payload(
        traders=traders,
        derived_schedule=derived_schedule,
        selection_artifact_path_by_trader=selection_artifact_path_by_trader,
    )
    if isinstance(selection_artifact_preflight, dict):
        _write_json(report_path, selection_artifact_preflight)
        print(json.dumps(selection_artifact_preflight, ensure_ascii=False, indent=2))
        return 3
    schedule_path = run_dir / "periodic_scratch_challenger_schedule.json"
    _write_json(schedule_path, derived_schedule)

    command = [
        sys.executable,
        "-m",
        "tools.run_rl_training_from_schedule",
        "--mode",
        "formal",
        "--device",
        str(args.device),
        "--schedule-path",
        str(schedule_path.as_posix()),
        "--trader-types",
        ",".join(traders),
        "--seed",
        str(int(args.seed)),
        "--max-parallel-traders",
        str(int(args.max_parallel_traders)),
    ]
    if str(effective_as_of_date or "").strip():
        command.extend(["--as-of-date", str(effective_as_of_date).strip()])
    if str(args.observation_schema_version or "").strip():
        command.extend(["--observation-schema-version", str(args.observation_schema_version).strip()])
    command = _ensure_allow_diagnostic_schedule_flag(base_command=command)

    report = {
        "status": "planned" if bool(args.dry_run) else "running",
        "tool": "run_rl_periodic_scratch_challenger",
        "batch_id": str(batch_id),
        "cycle_id": str(cycle_id),
        "generated_at_utc": _utc_now_iso(),
        "traders": list(traders),
        "generated_schedule_path": str(schedule_path.as_posix()),
        "command": list(command),
        "profile": {
            "as_of_date": str(effective_as_of_date),
            "stage1_timesteps": int(args.stage1_timesteps or 0),
            "stage2_timesteps": int(args.stage2_timesteps or 0),
            "eval_episodes": int(args.eval_episodes or 0),
            "formal_repeat_runs": int(args.formal_repeat_runs or 0),
            "seed": int(args.seed),
            "observation_schema_version": str(args.observation_schema_version or ""),
            "max_parallel_traders": int(args.max_parallel_traders),
            "expected_container": str(args.expected_container),
            "algo_overrides_json": str(algo_overrides_source.get("algo_overrides_json") or ""),
            "research_overrides_json": str(algo_overrides_source.get("research_overrides_json") or ""),
            "optuna_batch_summary_path": str(algo_overrides_source.get("optuna_batch_summary_path") or ""),
            "algo_overrides_source_type": str(algo_overrides_source.get("source_type") or "none"),
            "algo_overrides_export_report_path": str(algo_overrides_source.get("algo_overrides_export_report_path") or ""),
            "optuna_source_batch_id": str(algo_overrides_source.get("optuna_source_batch_id") or ""),
            "optuna_source_study_tag": str(algo_overrides_source.get("optuna_source_study_tag") or ""),
            "algo_overrides_trader_count": int(len([x for x in algo_overrides_by_trader.values() if isinstance(x, dict) and x])),
            "schedule_overrides_trader_count": int(len([x for x in schedule_overrides_by_trader.values() if isinstance(x, dict) and x])),
            "selection_artifact_trader_count": int(len([x for x in selection_artifact_path_by_trader.values() if str(x).strip()])),
            "compare_baseline_trader_count": int(len([x for x in compare_baseline_run_id_by_trader.values() if str(x).strip()])),
        },
    }
    _write_json(report_path, report)
    if not bool(args.dry_run):
        _write_json(_LAST_PATH, report)
    if bool(args.dry_run):
        print(json.dumps({"status": "planned", "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
        return 0

    proc = subprocess.run(command, text=True, capture_output=True, cwd=_REPO_ROOT)
    report["execution"] = {
        "returncode": int(proc.returncode),
        "stdout": str(proc.stdout or "").strip(),
        "stderr": str(proc.stderr or "").strip(),
        "finished_at_utc": _utc_now_iso(),
    }
    report["status"] = "finished" if int(proc.returncode or 0) == 0 else "failed"
    if report["status"] == "finished":
        report["post_run_finalize"] = _finalize_successful_periodic_scratch_challenger_report(
            report=report,
            repo_root=Path.cwd(),
        )
    _write_json(report_path, report)
    _write_json(_LAST_PATH, report)
    print(json.dumps({"status": report["status"], "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
    return int(proc.returncode or 0)


if __name__ == "__main__":
    raise SystemExit(main())
