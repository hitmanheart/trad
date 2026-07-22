#!/usr/bin/env python3
"""
文件路径：tools/show_rl_training_batch_summary.py
文件名：show_rl_training_batch_summary.py
文件职责：
- 读取 `runtime_data/tmp/rl_training_batch_last.json`（或指定 batch 文件），用“人话一行/表格”汇总 4-trader RL batch 的关键结论：
  - 是否完成、run_id、证据门禁（evidence_gate）、核心收益指标、近似20日窗口收益解释、成交情况、真实费用对照（cost_diagnostics）
  - 同质化摘要（homogeneity：action_rates_cosine）

设计约束：
- facts-only：只读文件，不触网、不改业务 SSOT。
- 防脑裂：把“怎么判断这次 batch 是否可用”的口径写死在统一脚本里，避免不同窗口各自拼字段。
- 当前近似窗口读法固定为：
  - `5d=4-6d`
  - `10d=8-12d`
  - `20d=18-22d`
  - `60d=55-65d`
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

JsonDict = dict[str, object]

from tools.rl_evaluation_p1_facts import build_rl_evaluation_p1_facts
from zservices.training.rl_training_runtime_schedule import resolve_canonical_repeat_result

_OFFLINE_EVAL_HISTORY_DIR = Path("runtime_data/trading_plan_offline_eval_history")
_APPROX_WINDOW_GUIDE = "approx_windows: 5d=4-6d | 10d=8-12d | 20d=18-22d | 60d=55-65d"


def _read_json(path: Path) -> JsonDict:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"expected dict json: {path}")
    return obj


def _host_path_from_container_path(s: str) -> Path:
    p = str(s or "").strip()
    if p.startswith("/app/"):
        p = p[len("/app/") :]
    return Path(p)


def _fmt_float(v: object, nd: int = 4) -> str:
    value = _coerce_float(v)
    if value is None:
        return "-"
    return f"{value:.{nd}f}"


def _fmt_int(v: object) -> str:
    value = _coerce_int(v)
    if value is None:
        return "-"
    return str(value)


def _coerce_float(v: object) -> float | None:
    if not isinstance(v, (int, float, str)):
        return None
    try:
        return float(v)
    except (ValueError, OverflowError):
        return None


def _coerce_int(v: object) -> int | None:
    if not isinstance(v, (int, float, str)):
        return None
    try:
        return int(v)
    except (ValueError, OverflowError):
        return None


def _as_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _batch_request_purposes(batch_obj: JsonDict) -> set[str]:
    results = _as_dict(batch_obj.get("results_by_trader_type"))
    purposes: set[str] = set()
    for node in results.values():
        if not isinstance(node, dict):
            continue
        planned = _as_dict(node.get("planned"))
        meta = _as_dict(planned.get("meta"))
        purpose = str(meta.get("request_purpose") or "").strip().lower()
        if purpose:
            purposes.add(purpose)
    return purposes


def _formal_batch_priority(batch_obj: JsonDict) -> int:
    purposes = _batch_request_purposes(batch_obj)
    if "periodic_scratch_challenger" in purposes:
        return 0
    if "same_pool_paired_control" in purposes:
        return 3
    if any(purpose.endswith("_same_day_current_formal_baseline_evidence") for purpose in purposes):
        return 2
    if purposes:
        return 1
    return 1


def _resolve_default_batch_path(batch_path: Path) -> Path:
    if batch_path.as_posix() != "runtime_data/tmp/rl_training_batch_last.json":
        return batch_path
    payload = _read_json(batch_path)
    batch_dir = Path("runtime_data/tmp/rl_training_batch")
    candidates: list[tuple[int, float, Path]] = []
    if batch_dir.exists():
        for path in batch_dir.glob("*.json"):
            try:
                obj = _read_json(path)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                continue
            if str(obj.get("mode") or "").strip().lower() != "formal":
                continue
            try:
                mtime = path.stat().st_mtime
            except OSError:
                mtime = 0.0
            candidates.append((_formal_batch_priority(obj), mtime, path))
    if not candidates:
        return batch_path
    candidates.sort(key=lambda item: (item[0], -item[1]))
    best_priority, _, best_path = candidates[0]
    if best_priority < _formal_batch_priority(payload):
        return best_path
    return batch_path


def _extract_turnover_cost_ratio(evalm: JsonDict) -> float | None:
    direct = _coerce_float(evalm.get("turnover_cost_ratio"))
    if direct is not None:
        return direct
    fees = _as_dict(evalm.get("cost_diagnostics"))
    fee_ratio = _as_dict(fees.get("estimated_fees_ratio_of_notional"))
    return _coerce_float(fee_ratio.get("realistic_with_min_commission"))


def _load_monthly_return_summary_for_trader(*, trader: str, history_dir: Path = _OFFLINE_EVAL_HISTORY_DIR, horizon_days: int = 20) -> JsonDict:
    trader_key = str(trader or "").strip()
    if not trader_key or not history_dir.exists():
        return {}
    result_key = f"{trader_key}__{int(horizon_days)}"
    latest_by_window_end: dict[str, JsonDict] = {}
    for path in sorted(history_dir.glob("*.json")):
        try:
            obj = _read_json(path)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            continue
        results = _as_dict(obj.get("results"))
        node = _as_dict(results.get(result_key))
        candidate = _as_dict(node.get("candidate"))
        metrics = _as_dict(candidate.get("metrics"))
        total_return = _coerce_float(metrics.get("total_return"))
        window_end = str(node.get("window_end") or obj.get("window_end") or "").strip()
        generated_at = str(obj.get("generated_at") or "")
        if total_return is None or not window_end:
            continue
        row = {
            "window_end": window_end,
            "generated_at": generated_at,
            "total_return": float(total_return),
            "source_file": str(path.name),
        }
        previous = latest_by_window_end.get(window_end)
        if previous is None or (str(row.get("generated_at") or ""), str(row.get("source_file") or "")) >= (
            str(previous.get("generated_at") or ""),
            str(previous.get("source_file") or ""),
        ):
            latest_by_window_end[window_end] = row
    rows = list(latest_by_window_end.values())
    if not rows:
        return {}
    returns: list[float] = []
    for item in rows:
        value = _coerce_float(item.get("total_return"))
        if value is not None:
            returns.append(value)
    if not returns:
        return {}
    positive_count = sum(1 for value in returns if value > 0)
    return {
        "offline_eval_window_average_return_20d": round(sum(returns) / float(len(returns)), 6),
        "profitable_month_ratio_20d": round(positive_count / float(len(returns)), 6),
        "sample_months_20d": int(len(returns)),
    }


def _safe_get(d: object, *keys: str) -> object:
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _load_quality_gate_from_progress(run_id: str) -> object:
    rid = str(run_id or "").strip()
    if not rid:
        return None
    p = Path("runtime_data/tmp/rl_training_progress") / f"{rid}.json"
    if not p.exists():
        return None
    try:
        obj = _read_json(p)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return None
    return obj.get("quality_gate_passed")


def _load_optional_json(path_s: str) -> tuple[JsonDict, str]:
    raw = str(path_s or "").strip()
    if not raw:
        return {}, ""
    p = Path(raw)
    if not p.exists():
        p2 = _host_path_from_container_path(raw)
        p = p2 if p2.exists() else p
    if not p.exists():
        return {}, ""
    try:
        return _read_json(p), str(p.as_posix())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return {}, str(p.as_posix())


def _resolve_existing_path(path_s: str) -> Path | None:
    raw = str(path_s or "").strip()
    if not raw:
        return None
    candidates = [Path(raw), _host_path_from_container_path(raw)]
    seen: set[str] = set()
    for candidate in candidates:
        norm = str(candidate.as_posix())
        if norm in seen:
            continue
        seen.add(norm)
        try:
            if candidate.exists():
                return candidate
        except OSError:
            continue
    return None


def _extract_offline_eval_current25_summary(*, payload: JsonDict, trader: str) -> JsonDict:
    result_key = f"{str(trader or '').strip()}__25"
    results = _as_dict(payload.get("results"))
    node = _as_dict(results.get(result_key))
    candidate = _as_dict(node.get("candidate"))
    metrics = _as_dict(candidate.get("metrics"))
    return {
        "window_start": str(node.get("window_start") or payload.get("window_start") or "").strip(),
        "window_end": str(node.get("window_end") or payload.get("window_end") or "").strip(),
        "plan_coverage_ratio": _coerce_float(node.get("plan_coverage_ratio")),
        "total_return": _coerce_float(metrics.get("total_return")),
        "rolling_20d_profitability_after_fee_p50": _coerce_float(
            candidate.get("rolling_20d_profitability_after_fee_p50")
        ),
        "trade_count": _coerce_float(metrics.get("trade_count")),
        "win_rate": _coerce_float(metrics.get("win_rate")),
        "max_drawdown": _coerce_float(metrics.get("max_drawdown")),
    }


def _load_current_incumbent_fair25_summary(*, trader: str, as_of_date: str) -> JsonDict:
    suffix = str(as_of_date or "").replace("-", "").strip()
    if not suffix:
        return {}
    runtime_path = Path(
        f"runtime_data/production_aligned_replay_runtime__research_current_incumbents_fair25d_{suffix}.json"
    )
    runtime_payload = _read_json(runtime_path) if runtime_path.exists() else {}
    report_path = _resolve_existing_path(str(runtime_payload.get("report_last_path") or ""))
    if report_path is None:
        report_path = Path(
            f"runtime_data/production_aligned_replay_last__research_current_incumbents_fair25d_{suffix}.json"
        )
        if not report_path.exists():
            return {}
    try:
        report_payload = _read_json(report_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return {}
    replay = _as_dict(_as_dict(report_payload.get("results")).get("offline_eval_replay"))
    items = _as_list(replay.get("items"))
    offline_eval_history_path = ""
    for item in reversed(items):
        if not isinstance(item, dict):
            continue
        artifacts = _as_dict(item.get("artifacts"))
        offline_eval_history_path = str(artifacts.get("history") or "").strip()
        if offline_eval_history_path:
            break
    offline_eval_path = _resolve_existing_path(offline_eval_history_path)
    if offline_eval_path is None:
        return {}
    try:
        offline_eval_payload = _read_json(offline_eval_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return {}
    summary = _extract_offline_eval_current25_summary(payload=offline_eval_payload, trader=trader)
    summary["source_file"] = str(offline_eval_path.as_posix())
    return summary


def _json_sha256(payload: JsonDict) -> str:
    try:
        return hashlib.sha256(
            json.dumps(payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
        ).hexdigest()
    except (TypeError, ValueError):
        return ""


def _recovery_plan_root_complete(*, root_value: object, attempt_dir: Path, trader: str, expected_days: int) -> bool:
    root = _resolve_existing_path(str(root_value or ""))
    if root is None or expected_days <= 0:
        return False
    try:
        resolved_attempt = attempt_dir.resolve()
        resolved_root = root.resolve()
    except OSError:
        return False
    if resolved_attempt not in resolved_root.parents:
        return False
    plan_name = f"trading_plan_{trader}.json"
    plan_days = [
        path.parent.name
        for path in root.glob(f"????-??-??/{plan_name}")
        if path.parent.name.count("-") == 2
    ]
    return len(plan_days) == expected_days and len(set(plan_days)) == expected_days


def _load_recovery_formal_current_compare_summary(
    *, result_node: JsonDict, manifest_path: Path
) -> JsonDict:
    """Expose only complete recovery evidence; it is never a promotion input."""
    expected_trader = str(result_node.get("trader_type") or "").strip()
    expected_artifact = str(result_node.get("artifact_id") or "").strip()
    expected_run_id = str(result_node.get("run_id") or "").strip()
    if not expected_trader or (not expected_artifact and not expected_run_id):
        return {}
    attempts_dir = manifest_path.parent / "formal_reference_eval" / "recovery_attempts"
    if not attempts_dir.exists():
        return {}
    result_paths = sorted(
        attempts_dir.glob("*/formal_reference_eval_result.json"),
        key=lambda path: (path.stat().st_mtime, path.as_posix()),
        reverse=True,
    )
    for result_path in result_paths:
        attempt_dir = result_path.parent
        request_path = attempt_dir / "formal_reference_eval_request.json"
        if not request_path.exists():
            continue
        try:
            request_payload = _read_json(request_path)
            recovery_payload = _read_json(result_path)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            continue
        if (
            str(recovery_payload.get("status") or "").strip() != "executed"
            or str(recovery_payload.get("request_sha256") or "") != _json_sha256(request_payload)
            or str(request_payload.get("trader_type") or "").strip() != expected_trader
        ):
            continue
        challenger = _as_dict(recovery_payload.get("compare_summary"))
        incumbent = _as_dict(_as_dict(recovery_payload.get("incumbent_compare_candidate")).get("summary"))
        challenger_diag = _as_dict(challenger.get("diagnostics_state"))
        incumbent_diag = _as_dict(incumbent.get("diagnostics_state"))
        challenger_fairness = _as_dict(challenger_diag.get("fairness_window_qualification"))
        incumbent_fairness = _as_dict(incumbent_diag.get("fairness_window_qualification"))
        expected_days = _coerce_int(challenger_fairness.get("expected_trading_days"))
        complete_days = _coerce_int(challenger_fairness.get("complete_trading_days"))
        incumbent_complete_days = _coerce_int(incumbent_fairness.get("complete_trading_days"))
        incumbent_formal = _as_dict(incumbent.get("formal_reference_eval"))
        if (
            str(challenger.get("trader_type") or "").strip() != expected_trader
            or (
                bool(expected_artifact)
                and str(challenger.get("artifact_id") or "").strip() != expected_artifact
            )
            or (
                not expected_artifact
                and not str(challenger.get("artifact_id") or "").strip().endswith(f"_{expected_run_id}")
            )
            or str(challenger_fairness.get("status") or "") != "ok"
            or str(incumbent_fairness.get("status") or "") != "ok"
            or expected_days != 25
            or complete_days != expected_days
            or incumbent_complete_days != expected_days
            or _coerce_float(challenger_diag.get("plan_coverage_ratio")) != 1.0
            or _coerce_float(incumbent_diag.get("plan_coverage_ratio")) != 1.0
            or str(challenger_diag.get("window_start") or "") != str(incumbent_diag.get("window_start") or "")
            or str(challenger_diag.get("window_end") or "") != str(incumbent_diag.get("window_end") or "")
            or not _recovery_plan_root_complete(
                root_value=recovery_payload.get("effective_plan_root"),
                attempt_dir=attempt_dir,
                trader=expected_trader,
                expected_days=expected_days,
            )
            or not _recovery_plan_root_complete(
                root_value=incumbent_formal.get("effective_plan_root"),
                attempt_dir=attempt_dir,
                trader=expected_trader,
                expected_days=expected_days,
            )
        ):
            continue
        return {
            "source": "formal_reference_recovery_readonly",
            "decision": "recovery_readonly_not_promotion_input",
            "reason": "canonical_sidecar_not_rewritten",
            "challenger": {
                "window_start": str(challenger_diag.get("window_start") or "").strip(),
                "window_end": str(challenger_diag.get("window_end") or "").strip(),
                "plan_coverage_ratio": _coerce_float(challenger_diag.get("plan_coverage_ratio")),
                "total_return": _coerce_float(challenger.get("recent_profitability_after_fee")),
                "rolling_20d_profitability_after_fee_p50": _coerce_float(
                    challenger.get("rolling_20d_profitability_after_fee_p50")
                ),
                "trade_count": _coerce_float(challenger_diag.get("trade_count")),
            },
            "incumbent": {
                "window_start": str(incumbent_diag.get("window_start") or "").strip(),
                "window_end": str(incumbent_diag.get("window_end") or "").strip(),
                "plan_coverage_ratio": _coerce_float(incumbent_diag.get("plan_coverage_ratio")),
                "total_return": _coerce_float(incumbent.get("recent_profitability_after_fee")),
                "rolling_20d_profitability_after_fee_p50": _coerce_float(
                    incumbent.get("rolling_20d_profitability_after_fee_p50")
                ),
                "trade_count": _coerce_float(incumbent_diag.get("trade_count")),
            },
        }
    return {}


def _find_recovery_only_repeat_summaries(
    *, trace_id: str, trader: str, known_run_ids: set[str]
) -> list[JsonDict]:
    trace_key = str(trace_id or "").strip()
    trader_key = str(trader or "").strip()
    if not trace_key or not trader_key:
        return []
    found: list[JsonDict] = []
    root = Path("runtime_data/training_runs")
    for manifest_path in sorted(root.glob(f"rl_{trader_key}_*/manifest.json")):
        try:
            manifest = _read_json(manifest_path)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            continue
        metadata = _as_dict(manifest.get("metadata"))
        run_id = str(manifest.get("run_id") or manifest_path.parent.name).strip()
        if run_id in known_run_ids or str(metadata.get("trace_id") or "").strip() != trace_key:
            continue
        summary = _load_recovery_formal_current_compare_summary(
            result_node={
                "run_id": run_id,
                "trader_type": str(manifest.get("trader_type") or trader_key),
                "artifact_id": str(manifest.get("artifact_id") or ""),
            },
            manifest_path=manifest_path,
        )
        if not summary:
            continue
        progress_path = Path("runtime_data/tmp/rl_training_progress") / f"{run_id}.json"
        progress_state = "missing"
        if progress_path.exists():
            try:
                progress_payload = _read_json(progress_path)
                progress_state = str(progress_payload.get("status") or "missing").strip() or "missing"
                updated_at = str(progress_payload.get("updated_at_utc") or "").strip()
                try:
                    progress_updated_epoch = datetime.fromisoformat(updated_at.replace("Z", "+00:00")).timestamp()
                except ValueError:
                    progress_updated_epoch = 0.0
                recovery_result_mtimes = [
                    path.stat().st_mtime
                    for path in (manifest_path.parent / "formal_reference_eval" / "recovery_attempts").glob(
                        "*/formal_reference_eval_result.json"
                    )
                ]
                if (
                    progress_state == "running"
                    and progress_updated_epoch > 0.0
                    and recovery_result_mtimes
                    and max(recovery_result_mtimes) > progress_updated_epoch
                ):
                    progress_state = "stale_running_recovery_evidence_newer"
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                progress_state = "unreadable"
        found.append(
            {
                "run_id": run_id,
                "repeat_index": _coerce_int(metadata.get("repeat_index")),
                "repeat_total": _coerce_int(metadata.get("repeat_total")),
                "manifest_status": str(manifest.get("status") or "unknown").strip() or "unknown",
                "progress_status": progress_state,
                "formal_current": summary,
            }
        )
    return sorted(
        found,
        key=lambda item: (
            _coerce_int(item.get("repeat_index")) or 0,
            str(item.get("run_id") or ""),
        ),
    )


def _load_formal_current_compare_summary(*, result_node: JsonDict) -> JsonDict:
    promotion = _as_dict(result_node.get("promotion_decision"))
    challenger = _as_dict(promotion.get("challenger_compare_summary"))
    incumbent = _as_dict(promotion.get("incumbent_compare_summary"))
    if challenger and incumbent:
        return {
            "source": "promotion_decision",
            "decision": str(promotion.get("decision") or "").strip(),
            "reason": str(promotion.get("reason") or "").strip(),
            "challenger": {
                "window_start": str(_safe_get(challenger, "diagnostics_state", "window_start") or "").strip(),
                "window_end": str(_safe_get(challenger, "diagnostics_state", "window_end") or "").strip(),
                "plan_coverage_ratio": _coerce_float(_safe_get(challenger, "diagnostics_state", "plan_coverage_ratio")),
                "total_return": _coerce_float(challenger.get("recent_profitability_after_fee")),
                "rolling_20d_profitability_after_fee_p50": _coerce_float(
                    challenger.get("rolling_20d_profitability_after_fee_p50")
                ),
                "trade_count": _coerce_float(_safe_get(challenger, "diagnostics_state", "trade_count")),
            },
            "incumbent": {
                "window_start": str(_safe_get(incumbent, "diagnostics_state", "window_start") or "").strip(),
                "window_end": str(_safe_get(incumbent, "diagnostics_state", "window_end") or "").strip(),
                "plan_coverage_ratio": _coerce_float(_safe_get(incumbent, "diagnostics_state", "plan_coverage_ratio")),
                "total_return": _coerce_float(incumbent.get("recent_profitability_after_fee")),
                "rolling_20d_profitability_after_fee_p50": _coerce_float(
                    incumbent.get("rolling_20d_profitability_after_fee_p50")
                ),
                "trade_count": _coerce_float(_safe_get(incumbent, "diagnostics_state", "trade_count")),
            },
        }
    manifest_path = _resolve_existing_path(str(result_node.get("manifest_path") or ""))
    if manifest_path is None:
        return {}
    request_path = manifest_path.parent / "formal_reference_eval" / "formal_reference_eval_request.json"
    if not request_path.exists():
        return {}
    try:
        request_payload = _read_json(request_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return {}
    try:
        request_sha256 = hashlib.sha256(
            json.dumps(request_payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
        ).hexdigest()
    except (TypeError, ValueError):
        request_sha256 = ""

    result_path = request_path.parent / "formal_reference_eval_result.json"
    if result_path.exists():
        try:
            result_payload = _read_json(result_path)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            result_payload = {}
        if (
            str(result_payload.get("request_sha256") or "") == request_sha256
            and str(result_payload.get("status") or "") == "executed"
        ):
            challenger = _as_dict(result_payload.get("compare_summary"))
            incumbent = _as_dict(_as_dict(result_payload.get("incumbent_compare_candidate")).get("summary"))
            challenger_diag = _as_dict(challenger.get("diagnostics_state"))
            incumbent_diag = _as_dict(incumbent.get("diagnostics_state"))
            if challenger and incumbent:
                return {
                    "source": "formal_reference_sidecar_result",
                    "decision": str(promotion.get("decision") or "").strip(),
                    "reason": str(promotion.get("reason") or "").strip(),
                    "challenger": {
                        "window_start": str(challenger_diag.get("window_start") or "").strip(),
                        "window_end": str(challenger_diag.get("window_end") or "").strip(),
                        "plan_coverage_ratio": _coerce_float(challenger_diag.get("plan_coverage_ratio")),
                        "total_return": _coerce_float(challenger.get("recent_profitability_after_fee")),
                        "rolling_20d_profitability_after_fee_p50": _coerce_float(
                            challenger.get("rolling_20d_profitability_after_fee_p50")
                        ),
                        "trade_count": _coerce_float(challenger_diag.get("trade_count")),
                    },
                    "incumbent": {
                        "window_start": str(incumbent_diag.get("window_start") or "").strip(),
                        "window_end": str(incumbent_diag.get("window_end") or "").strip(),
                        "plan_coverage_ratio": _coerce_float(incumbent_diag.get("plan_coverage_ratio")),
                        "total_return": _coerce_float(incumbent.get("recent_profitability_after_fee")),
                        "rolling_20d_profitability_after_fee_p50": _coerce_float(
                            incumbent.get("rolling_20d_profitability_after_fee_p50")
                        ),
                        "trade_count": _coerce_float(incumbent_diag.get("trade_count")),
                    },
                }
    recovery_summary = _load_recovery_formal_current_compare_summary(
        result_node=result_node,
        manifest_path=manifest_path,
    )
    if recovery_summary:
        return recovery_summary
    trader = str(request_payload.get("trader_type") or result_node.get("trader_type") or "").strip()
    as_of_date = str(request_payload.get("as_of_date") or "").strip()
    runtime_channel = str(request_payload.get("runtime_channel") or "").strip()
    if not trader or not as_of_date or not runtime_channel:
        return {}
    report_path = Path(f"runtime_data/production_aligned_replay_last__{runtime_channel}.json")
    if not report_path.exists():
        return {}
    try:
        report_payload = _read_json(report_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return {}
    replay = _as_dict(_as_dict(report_payload.get("results")).get("offline_eval_replay"))
    items = _as_list(replay.get("items"))
    offline_eval_history_path = ""
    for item in reversed(items):
        if not isinstance(item, dict):
            continue
        artifacts = _as_dict(item.get("artifacts"))
        offline_eval_history_path = str(artifacts.get("history") or "").strip()
        if offline_eval_history_path:
            break
    offline_eval_path = _resolve_existing_path(offline_eval_history_path)
    if offline_eval_path is None:
        return {}
    try:
        offline_eval_payload = _read_json(offline_eval_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return {}
    challenger_summary = _extract_offline_eval_current25_summary(payload=offline_eval_payload, trader=trader)
    incumbent_summary = _load_current_incumbent_fair25_summary(trader=trader, as_of_date=as_of_date)
    if not challenger_summary or not incumbent_summary:
        return {}
    return {
        "source": "formal_reference_sidecar_recomputed",
        "decision": str(promotion.get("decision") or "").strip(),
        "reason": str(promotion.get("reason") or "").strip(),
        "challenger": dict(challenger_summary),
        "incumbent": dict(incumbent_summary),
    }


def _load_live_running_run_id_for_batch_trader(*, batch_id: str, trader: str, as_of_date: str) -> str:
    batch_key = str(batch_id or "").strip()
    trader_key = str(trader or "").strip()
    as_of_date_key = str(as_of_date or "").strip()
    if not batch_key or not trader_key:
        return ""
    progress_dir = Path("runtime_data/tmp/rl_training_progress")
    if not progress_dir.exists():
        return ""
    expected_trace_id = f"manual_rl_batch_{batch_key}"
    candidates = sorted(
        progress_dir.glob(f"rl_{trader_key}_*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for progress_path in candidates[:20]:
        try:
            progress_payload = _read_json(progress_path)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            continue
        if str(progress_payload.get("status") or "").strip().lower() != "running":
            continue
        if as_of_date_key and str(progress_payload.get("as_of_date") or "").strip() != as_of_date_key:
            continue
        manifest_path = _resolve_existing_path(str(progress_payload.get("manifest_path") or ""))
        if manifest_path is None:
            continue
        try:
            manifest_payload = _read_json(manifest_path)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            continue
        metadata = _as_dict(manifest_payload.get("metadata"))
        if str(metadata.get("trace_id") or "").strip() != expected_trace_id:
            continue
        run_id = str(progress_payload.get("run_id") or manifest_payload.get("run_id") or "").strip()
        if run_id:
            return run_id
    return ""


def _fmt_budget_compact(node: object) -> str:
    if not isinstance(node, dict) or not node:
        return "-"
    preferred = [
        "population_size",
        "elite_k",
        "mutations_per_elite",
        "max_symbols_per_trader",
        "window_calendar_days",
    ]
    keys = [k for k in preferred if k in node]
    if not keys:
        keys = sorted([str(k) for k in node.keys()])[:4]
    parts: list[str] = []
    for key in keys[:4]:
        val = node.get(key)
        if isinstance(val, float):
            parts.append(f"{key}={val:.4f}")
        else:
            parts.append(f"{key}={val}")
    return ",".join(parts) if parts else "-"


def _load_result_manifest_metadata(result_node: JsonDict) -> JsonDict:
    manifest_path = str(result_node.get("manifest_path") or "").strip()
    if not manifest_path:
        return {}
    p = Path(manifest_path)
    if not p.exists():
        p = _host_path_from_container_path(manifest_path)
    if not p.exists():
        return {}
    try:
        obj = _read_json(p)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return {}
    return _as_dict(obj.get("metadata"))


def _build_role_behavior_summary(meta: JsonDict) -> str:
    if not isinstance(meta, dict) or not meta:
        return "role=- role_source=- style_card=- gate=- behavior=-"
    role = str(meta.get("role_contract_version") or "-").strip() or "-"
    role_identity = str(meta.get("role_identity") or "-").strip() or "-"
    role_source = str(meta.get("role_source") or "-").strip() or "-"
    style_card = str(meta.get("role_profit_style_summary_line") or "-").strip() or "-"
    style = _as_dict(meta.get("style_divergence_report"))
    own = _as_dict(style.get("own_metrics"))
    behavior = str(own.get("behavior_profile_summary_line") or "-").strip() or "-"
    gate = _as_dict(meta.get("research_divergence_gate"))
    if not gate:
        gate = _as_dict(style.get("research_gate"))
    gate_status = str(gate.get("status") or "").strip()
    gate_label = {
        "pass": "通过",
        "review_required": "需复核",
        "restricted_independent_alpha_claim": "限制独立腿宣称",
    }.get(gate_status, "-")
    return f"role={role} role_note={role_identity} source={role_source} style_card={style_card} gate={gate_label} behavior={behavior}"


def _build_market_env_summary(meta: JsonDict) -> str:
    if not isinstance(meta, dict):
        return "market=unknown"
    market_node = _as_dict(meta.get("market_env_features"))
    enabled_effective = bool(market_node.get("enabled_effective"))
    if not enabled_effective:
        return "market=off"
    preflight = _as_dict(market_node.get("preflight"))
    ready = bool(preflight.get("ready"))
    model_version_id = str(meta.get("market_env_model_version_id") or preflight.get("model_version_id") or "-")
    trade_date_max = str(meta.get("market_env_daily_facts_trade_date_max") or preflight.get("cache_trade_date_max") or "-")
    feature_profile = str(meta.get("market_env_feature_profile") or preflight.get("feature_profile") or "-")
    feature_count = _coerce_int(meta.get("market_env_feature_count") or preflight.get("feature_count")) or 0
    source = "daily_facts" if ready else str(preflight.get("effective_source") or preflight.get("status") or "degraded")
    return (
        f"market={'ready' if ready else 'degraded'}"
        f"(v={model_version_id},date={trade_date_max},profile={feature_profile}/{feature_count},src={source})"
    )


def _build_sector_env_summary(meta: JsonDict) -> str:
    if not isinstance(meta, dict):
        return "sector=unknown"
    sector_node = _as_dict(meta.get("sector_features"))
    enabled_effective = bool(sector_node.get("enabled_effective"))
    if not enabled_effective:
        return "sector=off"
    ready = bool(meta.get("sector_env_calibration_ready"))
    model_version_id = str(meta.get("sector_env_model_version_id") or "-")
    source = str(meta.get("sector_env_calibration_source") or "-")
    status = "ready" if ready else str(meta.get("sector_env_calibration_status") or "default")
    return f"sector={'ready' if ready else status}(v={model_version_id},src={source})"


def _build_fundamental_runtime_summary(meta: JsonDict) -> str:
    if not isinstance(meta, dict):
        return "fund=unknown"
    node = _as_dict(meta.get("fundamental"))
    if not node:
        enabled = bool(meta.get("enable_fundamental"))
        return f"fund(req={1 if enabled else 0},eff={1 if enabled else 0})"
    req = bool(node.get("enabled_requested"))
    eff = bool(node.get("enabled_effective"))
    mode = str(node.get("mode") or "disabled_by_request").strip() or "disabled_by_request"
    boundary = str(node.get("compatibility_boundary") or "-").strip() or "-"
    dep = str(node.get("formal_mainline_dependency") or "-").strip() or "-"
    src = str(node.get("analyzer_source") or "-").strip() or "-"
    return (
        f"fund(req={1 if req else 0},eff={1 if eff else 0},mode={mode},"
        f"boundary={boundary},dep={dep},src={src})"
    )


def _build_registry_write_gate_summary(meta: JsonDict) -> str:
    if not isinstance(meta, dict):
        return "registry_gate=-"
    gate = _as_dict(meta.get("registry_write_gate"))
    if not gate:
        return "registry_gate=-"
    allowed = gate.get("allowed")
    reason = str(gate.get("reason") or "").strip()
    compare_status = str(gate.get("compare_summary_status") or "").strip()
    if allowed is True:
        return f"registry_gate=allow(compare={compare_status or 'ready'})"
    if reason == "compare_summary_not_ready":
        return f"registry_gate=block(compare={compare_status or 'unknown'},reason=训练对比摘要未就绪)"
    if reason == "compare_baseline_as_of_date_missing":
        current_as_of_date = str(gate.get("current_as_of_date") or "").strip()
        return f"registry_gate=block(reason=冠军对照窗口日期缺失,current={current_as_of_date or 'unknown'})"
    if reason == "compare_baseline_as_of_date_mismatch":
        baseline_as_of_date = str(gate.get("compare_baseline_as_of_date") or "").strip()
        current_as_of_date = str(gate.get("current_as_of_date") or "").strip()
        return (
            "registry_gate=block(reason=冠军对照窗口不是当前交易日,"
            f"baseline={baseline_as_of_date or 'unknown'},current={current_as_of_date or 'unknown'})"
        )
    return f"registry_gate=block(reason={reason or '未满足晋升条件'})"


def _build_reward_knob_audit_summary(meta: JsonDict) -> str:
    if not isinstance(meta, dict):
        return "reward_audit=-"
    audit = _as_dict(meta.get("reward_knob_influence_audit"))
    if not audit:
        return "reward_audit=-"
    status = str(audit.get("status") or "-").strip() or "-"
    summary_line = str(audit.get("summary_line") or "").strip()
    if not summary_line:
        return f"reward_audit={status}"
    return f"reward_audit={status} {summary_line}"


def _build_observation_fit_summary(meta: JsonDict) -> str:
    if not isinstance(meta, dict):
        return "obs_fit=-"
    audit = _as_dict(meta.get("role_observation_fit_audit"))
    if not audit:
        return "obs_fit=-"
    status = str(audit.get("status") or "-").strip() or "-"
    summary_line = str(audit.get("summary_line") or "").strip()
    if not summary_line:
        return f"obs_fit={status}"
    return f"obs_fit={status} {summary_line}"


def _build_reward_candidate_pack_summary(meta: JsonDict) -> str:
    if not isinstance(meta, dict):
        return "reward_pack=-"
    pack = _as_dict(meta.get("reward_candidate_pack_summary"))
    if not pack:
        return "reward_pack=-"
    pack_id = str(pack.get("pack_id") or "-").strip() or "-"
    status = str(pack.get("status") or "-").strip() or "-"
    summary_line = str(pack.get("summary_line") or "").strip()
    if not summary_line:
        return f"reward_pack={pack_id} status={status}"
    return f"reward_pack={pack_id} status={status} {summary_line}"


def _build_new_standard_precheck_summary(meta: JsonDict) -> str:
    if not isinstance(meta, dict):
        return "new_standard_precheck=-"
    if not bool(meta.get("new_standard_precheck")):
        return "new_standard_precheck=-"
    summary_line = str(meta.get("new_standard_precheck_summary_line") or "").strip()
    source = str(meta.get("new_standard_precheck_source") or "").strip()
    parts = ["new_standard_precheck=on"]
    if summary_line:
        parts.append(summary_line)
    if source:
        parts.append(f"source={source}")
    return " ".join(parts)


def _build_execution_friction_summary(meta: JsonDict) -> str:
    if not isinstance(meta, dict):
        return "exec=-"
    summary = _as_dict(meta.get("execution_friction_summary"))
    if not summary:
        return "exec=-"
    status = str(summary.get("status") or "-").strip() or "-"
    summary_line = str(summary.get("summary_line") or "").strip()
    if not summary_line:
        return f"exec={status}"
    return f"exec={status} {summary_line}"


@dataclass(frozen=True)
class _TraderRow:
    trader: str
    quality_passed: str
    run_id: str
    evidence_passed: str
    repeats: str
    repeat_quality: str
    repeat_evidence: str
    repeat_promoted: str
    repeat_search: str
    action_family: str
    eval_schema: str
    epm_n: str
    profitability: str
    prof_after_fee_min0: str
    prof_after_fee_min5: str
    sharpe_like: str
    mdd: str
    turnover_cost_ratio: str
    buy_rate: str
    sell_rate: str
    hold_rate: str
    executed_buy: str
    executed_sell: str
    fee_ratio_min0: str
    fee_ratio_min5: str


def _fmt_repeat_stat(summary: JsonDict, *, key: str) -> str:
    if not isinstance(summary, dict):
        return "-"
    planned = summary.get("repeat_runs_planned")
    value = summary.get(key)
    planned_int = _coerce_int(planned)
    value_int = _coerce_int(value)
    if planned_int is None or value_int is None:
        return "-"
    return f"{value_int}/{planned_int}"


def _extract_trader_row(
    tt: str,
    result_node: JsonDict,
    repeat_summary: JsonDict,
    repeat_search_diag: JsonDict,
    *,
    run_id_override: str = "",
) -> _TraderRow:
    run_id = str(run_id_override or result_node.get("run_id") or "")
    qg = result_node.get("quality_gate_passed")
    if qg is None:
        qg = _load_quality_gate_from_progress(run_id)
    qg_s = "True" if qg is True else ("False" if qg is False else "-")
    eg = _as_dict(result_node.get("evidence_gate"))
    evp = eg.get("passed")
    evp_s = "True" if evp is True else ("False" if evp is False else "-")

    evalm = _as_dict(_safe_get(result_node, "metrics", "eval"))
    schema_v = evalm.get("schema_version")
    if isinstance(schema_v, int):
        schema_s = str(schema_v)
    else:
        schema_s = "-"
    epm = evalm.get("episode_metrics")
    epm_n = str(len(epm)) if isinstance(epm, list) else "-"

    ad = _as_dict(evalm.get("action_diagnostics"))
    ar = _as_dict(ad.get("action_rates"))
    action_space_summary = _as_dict(ad.get("action_space_summary"))
    action_family = str(action_space_summary.get("family") or "-")
    te = _as_dict(ad.get("trade_execution"))
    buy_exec = _safe_get(te, "buy", "executed")
    sell_exec = _safe_get(te, "sell", "executed")

    fees = _as_dict(evalm.get("cost_diagnostics"))
    fee_ratio = _as_dict(fees.get("estimated_fees_ratio_of_notional"))
    repeat_search_status = str(repeat_search_diag.get("status") or "-").strip()
    duplicate_count = _coerce_int(repeat_search_diag.get("duplicate_signature_count")) or 0
    repeat_search = repeat_search_status if repeat_search_status in {"-", ""} else f"{repeat_search_status}:{duplicate_count}"

    return _TraderRow(
        trader=str(tt),
        quality_passed=qg_s,
        run_id=run_id or "-",
        evidence_passed=evp_s,
        repeats=_fmt_repeat_stat(repeat_summary, key="repeat_runs_completed"),
        repeat_quality=_fmt_repeat_stat(repeat_summary, key="quality_gate_passed_runs"),
        repeat_evidence=_fmt_repeat_stat(repeat_summary, key="evidence_gate_passed_runs"),
        repeat_promoted=_fmt_repeat_stat(repeat_summary, key="promoted_runs"),
        repeat_search=repeat_search,
        action_family=action_family,
        eval_schema=schema_s,
        epm_n=epm_n,
        profitability=_fmt_float(evalm.get("profitability_mean"), 6),
        prof_after_fee_min0=_fmt_float(_safe_get(evalm, "profitability_after_fee_estimate", "rate_only_min0"), 6),
        prof_after_fee_min5=_fmt_float(
            _safe_get(evalm, "profitability_after_fee_estimate", "realistic_with_min_commission"), 6
        ),
        sharpe_like=_fmt_float(evalm.get("risk_adjusted_return_mean"), 6),
        mdd=_fmt_float(evalm.get("max_drawdown_mean"), 6),
        turnover_cost_ratio=_fmt_float(_extract_turnover_cost_ratio(evalm), 6),
        buy_rate=_fmt_float(ar.get("buy"), 4),
        sell_rate=_fmt_float(ar.get("sell"), 4),
        hold_rate=_fmt_float(ar.get("hold"), 4),
        executed_buy=_fmt_int(buy_exec),
        executed_sell=_fmt_int(sell_exec),
        fee_ratio_min0=_fmt_float(fee_ratio.get("rate_only_min0"), 6),
        fee_ratio_min5=_fmt_float(fee_ratio.get("realistic_with_min_commission"), 6),
    )


def _load_homogeneity_summary(batch_obj: JsonDict) -> tuple[str, str]:
    """
    Returns:
      (cosine_avg_str, homogeneity_path_str)
    """
    hp = batch_obj.get("homogeneity_report_path") or batch_obj.get("homogeneity_report_last_path") or ""
    hp_s = str(hp or "").strip()
    if not hp_s:
        return "-", "-"
    p = Path(hp_s)
    if not p.exists():
        p2 = _host_path_from_container_path(hp_s)
        p = p2 if p2.exists() else p
    if not p.exists():
        return "-", hp_s

    try:
        obj = _read_json(p)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return "-", str(p.as_posix())

    # Preferred (new): summary.action_rates_cosine.avg or avg_cosine_similarity alias.
    v = _safe_get(obj, "summary", "action_rates_cosine", "avg")
    if not isinstance(v, (int, float)):
        v = obj.get("avg_cosine_similarity")
    if isinstance(v, (int, float)):
        return _fmt_float(v, 6), str(p.as_posix())

    # Fallback (old): compute from pairwise list.
    pr = _as_list(obj.get("pairwise"))
    vals: list[float] = []
    for x in pr:
        if not isinstance(x, dict):
            continue
        value = x.get("action_rates_cosine")
        if isinstance(value, (int, float)):
            vals.append(float(value))
    if not vals:
        return "-", str(p.as_posix())
    return _fmt_float(sum(vals) / float(len(vals)), 6), str(p.as_posix())


def _infer_batch_duration_from_receipts(batch_id: str) -> str:
    bid = str(batch_id or "").strip()
    if not bid:
        return "-"
    d = Path("runtime_data/tmp/run_receipts")
    if not d.exists():
        return "-"

    start = next(iter(sorted(d.glob(f"*__run_rl_training_from_schedule__rl_training_batch__start__{bid}.json"))), None)
    finish = next(iter(sorted(d.glob(f"*__run_rl_training_from_schedule__rl_training_batch__finish__{bid}.json"))), None)
    if not start or not finish:
        return "-"
    try:
        a = _as_dict(_read_json(start).get("receipt")).get("written_at_utc")
        b = _as_dict(_read_json(finish).get("receipt")).get("written_at_utc")
        if not (isinstance(a, str) and isinstance(b, str) and a and b):
            return "-"
        ta = datetime.fromisoformat(a.replace("Z", "+00:00"))
        tb = datetime.fromisoformat(b.replace("Z", "+00:00"))
        sec = max(0, int((tb - ta).total_seconds()))
        m, s = divmod(sec, 60)
        h, m = divmod(m, 60)
        if h > 0:
            return f"{h}h{m}m{s}s"
        return f"{m}m{s}s"
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError, AttributeError):
        return "-"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--batch",
        type=str,
        default="runtime_data/tmp/rl_training_batch_last.json",
        help="batch json path (default: runtime_data/tmp/rl_training_batch_last.json)",
    )
    ap.add_argument(
        "--auto-mode",
        type=str,
        default="",
        choices=["", "formal", "smoke"],
        help="auto pick latest batch file under runtime_data/tmp/rl_training_batch/ with this mode; overrides --batch",
    )
    args = ap.parse_args()

    if str(args.auto_mode or "").strip():
        batch_dir = Path("runtime_data/tmp/rl_training_batch")
        mode = str(args.auto_mode).strip()
        cands: list[Path] = []
        if batch_dir.exists():
            for p in batch_dir.glob("*.json"):
                try:
                    obj = _read_json(p)
                except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                    continue
                if str(obj.get("mode") or "") != mode:
                    continue
                # Prefer finished batches; allow others if needed.
                cands.append(p)
        if not cands:
            print(f"未找到 mode={mode} 的 batch 文件：{batch_dir.as_posix()}")
            return 2
        cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        batch_path = cands[0]
    else:
        batch_path = _resolve_default_batch_path(Path(str(args.batch)))
    if not batch_path.exists():
        print(f"未找到 batch 文件：{batch_path}")
        return 2

    batch_obj = _read_json(batch_path)
    batch_id = str(batch_obj.get("batch_id") or "")
    mode = str(batch_obj.get("mode") or "")
    status = str(batch_obj.get("status") or "")
    as_of_date = str(batch_obj.get("as_of_date") or "")
    traders = _as_list(batch_obj.get("trader_types"))

    dur = _infer_batch_duration_from_receipts(batch_id)
    homo_avg, homo_path = _load_homogeneity_summary(batch_obj)

    print(f"batch_id={batch_id} mode={mode} status={status} as_of_date={as_of_date} duration={dur}")
    print(_APPROX_WINDOW_GUIDE)
    if homo_path and homo_path != "-":
        print(f"homogeneity.action_rates_cosine.avg={homo_avg} report={homo_path}")

    rb = _as_dict(batch_obj.get("results_by_trader_type"))
    rows: list[_TraderRow] = []
    for tt in [str(x) for x in traders]:
        node = _as_dict(rb.get(tt))
        result_payload = _as_dict(resolve_canonical_repeat_result(batch_node=node))
        rs = _as_dict(node.get("repeat_summary"))
        sd = _as_dict(node.get("repeat_search_reuse_diagnostics"))
        live_run_id = ""
        if str(status).strip().lower() == "running":
            live_run_id = _load_live_running_run_id_for_batch_trader(
                batch_id=batch_id,
                trader=tt,
                as_of_date=as_of_date,
            )
        rows.append(_extract_trader_row(tt, result_payload, rs, sd, run_id_override=live_run_id))

    # Simple table (ASCII, stable).
    header = (
        "trader         quality  evidence  repeats  q_ok   e_ok   promo  search     action_family              "
        "schema  epm  prof     net0     net5     sharpe_like  mdd       turnovr  hold    buy     sell    exe_buy  "
        "exe_sell  fee_min0  fee_min5  run_id"
    )
    print(header)
    for r in rows:
        print(
            f"{r.trader:<13}  {r.quality_passed:<7}  {r.evidence_passed:<8}  {r.repeats:<7}  "
            f"{r.repeat_quality:<5}  {r.repeat_evidence:<5}  {r.repeat_promoted:<5}  {r.repeat_search:<9}  "
            f"{r.action_family:<25}  {r.eval_schema:<6}  {r.epm_n:<3}  {r.profitability:<7}  "
            f"{r.prof_after_fee_min0:<7}  {r.prof_after_fee_min5:<7}  {r.sharpe_like:<10}  {r.mdd:<8}  "
            f"{r.turnover_cost_ratio:<7}  "
            f"{r.hold_rate:<6}  {r.buy_rate:<6}  {r.sell_rate:<6}  {r.executed_buy:<7}  {r.executed_sell:<8}  "
            f"{r.fee_ratio_min0:<8}  {r.fee_ratio_min5:<8}  {r.run_id}"
        )

    for tt in [str(x) for x in traders]:
        node = _as_dict(rb.get(tt))
        result_node = _as_dict(resolve_canonical_repeat_result(batch_node=node))
        promotion = _as_dict(result_node.get("promotion_decision"))
        compare_summary = _as_dict(promotion.get("challenger_compare_summary"))
        meta = _load_result_manifest_metadata(result_node)
        monthly = _load_monthly_return_summary_for_trader(trader=tt)
        model_fixed20 = _fmt_float(compare_summary.get("approx_window_profitability_after_fee_20d"), 6)
        model_fixed20_window = (
            f"{_fmt_int(compare_summary.get('approx_window_profitability_after_fee_20d_window_min_days') or 18)}-"
            f"{_fmt_int(compare_summary.get('approx_window_profitability_after_fee_20d_window_max_days') or 22)}"
        )
        model_fixed20_window_human = f"{model_fixed20_window}d(~20d)"
        model_fixed20_source = str(
            compare_summary.get("approx_window_profitability_after_fee_20d_source") or ""
        ).strip() or "-"
        if not meta:
            if monthly or compare_summary:
                print(
                    "model20."
                    f"{tt} "
                    f"approx20={model_fixed20} "
                    f"approx_window={model_fixed20_window_human} "
                    f"approx_source={model_fixed20_source}"
                )
            if monthly:
                print(
                    "context."
                    f"{tt} "
                    f"offline_eval_avg20={_fmt_float(monthly.get('offline_eval_window_average_return_20d'), 6)} "
                    f"month_win20={_fmt_float(monthly.get('profitable_month_ratio_20d'), 4)} "
                    f"month_n20={monthly.get('sample_months_20d')}"
                )
            formal_current = _load_formal_current_compare_summary(result_node=result_node)
            if formal_current:
                challenger = _as_dict(formal_current.get("challenger"))
                incumbent = _as_dict(formal_current.get("incumbent"))
                print(
                    "fair25."
                    f"{tt} "
                    f"src={str(formal_current.get('source') or '-')} "
                    f"window={str(challenger.get('window_start') or '-')}"
                    f"->{str(challenger.get('window_end') or '-')}"
                    f" cov={_fmt_float(challenger.get('plan_coverage_ratio'), 4)} "
                    f"challenger25={_fmt_float(challenger.get('total_return'), 6)} "
                    f"incumbent25={_fmt_float(incumbent.get('total_return'), 6)} "
                    f"challenger_p50={_fmt_float(challenger.get('rolling_20d_profitability_after_fee_p50'), 6)} "
                    f"incumbent_p50={_fmt_float(incumbent.get('rolling_20d_profitability_after_fee_p50'), 6)} "
                    f"decision={str(formal_current.get('decision') or '-') or '-'} "
                    f"reason={str(formal_current.get('reason') or '-') or '-'}"
                )
            continue
        optimization_summary_line = str(meta.get("optimization_summary_line") or "").strip()
        selection_reuse_summary_line = str(meta.get("selection_reuse_summary_line") or "").strip()
        repeat_summary = _as_dict(node.get("repeat_summary"))
        repeat_modes = ",".join(
            str(x).strip() for x in _as_list(repeat_summary.get("repeat_selection_modes")) if str(x).strip()
        ) or "-"
        repeat_digest = (
            f"primary#{repeat_summary.get('primary_repeat_index') or '-'}"
            f"/{repeat_summary.get('primary_repeat_selection_mode') or '-'} "
            f"latest#{repeat_summary.get('latest_repeat_index') or '-'}"
            f"/{repeat_summary.get('latest_repeat_selection_mode') or '-'} "
            f"best#{repeat_summary.get('best_repeat_index') or '-'}"
            f"/net5={_fmt_float(repeat_summary.get('best_repeat_net5'), 6)}"
        )
        p1 = build_rl_evaluation_p1_facts(trader=tt, result_node=result_node, manifest_meta=meta)
        if optimization_summary_line or selection_reuse_summary_line or monthly:
            registry_gate_summary = _build_registry_write_gate_summary(meta)
            print(
                "context."
                f"{tt} "
                f"opt={optimization_summary_line or '-'} "
                f"selection={selection_reuse_summary_line or '-'} "
                f"registry={registry_gate_summary} "
                f"repeat_modes={repeat_modes} "
                f"repeat_digest={repeat_digest} "
                f"train_pool=runtime_data/candidate_symbols_by_trader.json "
                f"prod_pool=runtime_data/stock_selection_by_trader.json "
                f"offline_eval_avg20={_fmt_float(monthly.get('offline_eval_window_average_return_20d'), 6) if monthly else '-'} "
                f"month_win20={_fmt_float(monthly.get('profitable_month_ratio_20d'), 4) if monthly else '-'} "
                f"month_n20={monthly.get('sample_months_20d') if monthly else '-'}"
            )
        print(
            "model20."
            f"{tt} "
            f"approx20={model_fixed20} "
            f"approx_window={model_fixed20_window_human} "
            f"approx_source={model_fixed20_source}"
        )
        print(
            "behavior."
            f"{tt} "
            f"{_build_role_behavior_summary(meta)}"
        )
        print(
            "env."
            f"{tt} "
            f"{_build_market_env_summary(meta)} "
            f"{_build_sector_env_summary(meta)} "
            f"{_build_fundamental_runtime_summary(meta)}"
        )
        print(
            "reward."
            f"{tt} "
            f"{_build_reward_knob_audit_summary(meta)}"
        )
        print(
            "research."
            f"{tt} "
            f"{_build_observation_fit_summary(meta)} "
            f"{_build_new_standard_precheck_summary(meta)} "
            f"{_build_reward_candidate_pack_summary(meta)} "
            f"{_build_execution_friction_summary(meta)}"
        )
        print(
            "evalp1."
            f"{tt} "
            f"baseline={str(_as_dict(p1.get('baseline_delta')).get('summary_line') or '-')}"
            f" multi_window={str(_as_dict(p1.get('multi_window_consistency')).get('summary_line') or '-')}"
            f" cross_seed={str(_as_dict(p1.get('cross_seed_consistency')).get('summary_line') or '-')}"
            f" stage_fit={str(_as_dict(p1.get('market_stage_fit')).get('summary_line') or '-')}"
        )
        formal_current = _load_formal_current_compare_summary(result_node=result_node)
        if formal_current:
            challenger = _as_dict(formal_current.get("challenger"))
            incumbent = _as_dict(formal_current.get("incumbent"))
            print(
                "fair25."
                f"{tt} "
                f"src={str(formal_current.get('source') or '-')} "
                f"window={str(challenger.get('window_start') or '-')}"
                f"->{str(challenger.get('window_end') or '-')}"
                f" cov={_fmt_float(challenger.get('plan_coverage_ratio'), 4)} "
                f"challenger25={_fmt_float(challenger.get('total_return'), 6)} "
                f"incumbent25={_fmt_float(incumbent.get('total_return'), 6)} "
                f"challenger_p50={_fmt_float(challenger.get('rolling_20d_profitability_after_fee_p50'), 6)} "
                f"incumbent_p50={_fmt_float(incumbent.get('rolling_20d_profitability_after_fee_p50'), 6)} "
                f"decision={str(formal_current.get('decision') or '-') or '-'} "
                f"reason={str(formal_current.get('reason') or '-') or '-'}"
            )
        planned_meta = _as_dict(_as_dict(node.get("planned")).get("meta"))
        trace_id = str(planned_meta.get("trace_id") or "").strip()
        known_run_ids = {
            str(_as_dict(result_node).get("run_id") or "").strip(),
            *[
                str(_as_dict(_as_dict(item).get("result")).get("run_id") or "").strip()
                for item in _as_list(node.get("repeat_results"))
                if isinstance(item, dict)
            ],
        }
        for recovery_repeat in _find_recovery_only_repeat_summaries(
            trace_id=trace_id,
            trader=tt,
            known_run_ids=known_run_ids,
        ):
            recovery_current = _as_dict(recovery_repeat.get("formal_current"))
            challenger = _as_dict(recovery_current.get("challenger"))
            incumbent = _as_dict(recovery_current.get("incumbent"))
            print(
                "recovery_repeat."
                f"{tt} "
                f"run={str(recovery_repeat.get('run_id') or '-')} "
                f"repeat={_fmt_int(recovery_repeat.get('repeat_index'))}/{_fmt_int(recovery_repeat.get('repeat_total'))} "
                f"manifest={str(recovery_repeat.get('manifest_status') or '-')} "
                f"progress={str(recovery_repeat.get('progress_status') or '-')} "
                f"src={str(recovery_current.get('source') or '-')} "
                f"window={str(challenger.get('window_start') or '-')}->{str(challenger.get('window_end') or '-')} "
                f"challenger25={_fmt_float(challenger.get('total_return'), 6)} "
                f"incumbent25={_fmt_float(incumbent.get('total_return'), 6)} "
                "promotion_input=no"
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
