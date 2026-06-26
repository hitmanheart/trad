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

_TMP_ROOT = Path("runtime_data/tmp/rl_periodic_scratch_challenger")
_LAST_PATH = Path("runtime_data/tmp/rl_periodic_scratch_challenger_last.json")
_FORMAL_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_INCUMBENT_REGISTRY_PATH = Path("runtime_data/trader_rl_incumbent_registry.json")


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat().replace("+00:00", "Z")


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
    algo_overrides = export_payload.get("algo_overrides_by_trader")
    artifacts = export_payload.get("artifacts") if isinstance(export_payload.get("artifacts"), dict) else {}
    out: dict[str, dict[str, Any]] = {}
    schedule_out: dict[str, dict[str, Any]] = {}
    if isinstance(algo_overrides, dict):
        for trader_type, node in algo_overrides.items():
            if isinstance(trader_type, str) and isinstance(node, dict) and node:
                out[str(trader_type).strip()] = dict(node)
    schedule_overrides = export_payload.get("schedule_overrides_by_trader")
    if isinstance(schedule_overrides, dict):
        for trader_type, node in schedule_overrides.items():
            if isinstance(trader_type, str) and isinstance(node, dict) and node:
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
    raw_map = (
        batch_summary.get("selection_artifact_path_by_trader")
        if isinstance(batch_summary.get("selection_artifact_path_by_trader"), dict)
        else {}
    )
    out: dict[str, str] = {}
    for trader in traders:
        path_text = str(raw_map.get(str(trader)) or "").strip()
        if path_text:
            out[str(trader)] = path_text
    return out


def _resolve_compare_baseline_by_trader(
    *,
    traders: list[str],
) -> tuple[dict[str, str], dict[str, str], dict[str, str], dict[str, str], dict[str, str]]:
    if not _INCUMBENT_REGISTRY_PATH.exists():
        return {}, {}, {}, {}, {}
    payload = _read_json(_INCUMBENT_REGISTRY_PATH)
    incumbents = payload.get("incumbents") if isinstance(payload.get("incumbents"), dict) else {}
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

    if "=" not in text:
        if len(traders) != 1:
            raise ValueError("compare_baseline_run_id_by_trader_requires_mapping_for_multi_trader")
        parsed = {str(traders[0]): text}
    else:
        parsed: dict[str, str] = {}
        for item in items:
            if "=" not in item:
                raise ValueError(f"invalid_compare_baseline_run_id_by_trader_entry:{item}")
            trader_raw, run_id_raw = item.split("=", 1)
            trader = str(trader_raw).strip()
            run_id = str(run_id_raw).strip()
            if not trader or not run_id:
                raise ValueError(f"invalid_compare_baseline_run_id_by_trader_entry:{item}")
            parsed[trader] = run_id

    run_id_map: dict[str, str] = {}
    manifest_path_map: dict[str, str] = {}
    artifact_id_map: dict[str, str] = {}
    as_of_date_map: dict[str, str] = {}
    source_map: dict[str, str] = {}
    for trader in traders:
        run_id = str(parsed.get(str(trader)) or "").strip()
        if not run_id:
            continue
        manifest_path = Path("runtime_data") / "training_runs" / run_id / "manifest.json"
        if not manifest_path.exists():
            raise ValueError(f"compare_baseline_manifest_not_found:{trader}:{run_id}")
        manifest = _read_json(manifest_path)
        artifact_id = str((manifest.get("stages") or {}).get("artifact", {}).get("artifact_id") or "").strip()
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
        metadata = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
        request_purpose = str(metadata.get("request_purpose") or "").strip().lower()
        if request_purpose.endswith("_same_day_current_formal_baseline_evidence"):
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
            "才允许作为 formal challenger 的受控同日对照。"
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
    selection_artifact_path_by_trader = _resolve_selection_artifact_path_by_trader(
        optuna_batch_summary_path=str(args.optuna_batch_summary_path or ""),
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
        "python",
        "tools/run_rl_training_from_schedule.py",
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

    proc = subprocess.run(command, text=True, capture_output=True)
    report["execution"] = {
        "returncode": int(proc.returncode),
        "stdout": str(proc.stdout or "").strip(),
        "stderr": str(proc.stderr or "").strip(),
        "finished_at_utc": _utc_now_iso(),
    }
    report["status"] = "finished" if int(proc.returncode or 0) == 0 else "failed"
    _write_json(report_path, report)
    _write_json(_LAST_PATH, report)
    print(json.dumps({"status": report["status"], "report_path": str(report_path.as_posix())}, ensure_ascii=False, indent=2))
    return int(proc.returncode or 0)


if __name__ == "__main__":
    raise SystemExit(main())
