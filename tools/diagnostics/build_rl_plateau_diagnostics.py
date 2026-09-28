#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_rl_plateau_diagnostics.py
文件名：build_rl_plateau_diagnostics.py
文件职责：
- 生成 Trader RL "冠军高原"只读诊断报告（facts-only）；
- 复用 training_history / training_runs manifest / rl_training_batch latest 等现有产物，
  回答"是否持续未晋升、主要卡点是什么、当前更多是 scratch 还是 self_bootstrap_continue"；
- 新 manifest 以 registry_write_applied 作为实际晋级事实；字段缺失的旧 manifest
  才兼容读取 promotion_decision.promoted；
- 不修改正式 registry/current/serving，不触发训练或评估。
"""

from __future__ import annotations

import argparse
import json
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "rl_plateau_diagnostics_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "rl_plateau_diagnostics_history"
TRAINING_HISTORY_PATH = RUNTIME_DIR / "training_history.json"
TRAINING_RUNS_DIR = RUNTIME_DIR / "training_runs"
RL_BATCH_LAST_PATH = RUNTIME_DIR / "tmp" / "rl_training_batch_last.json"
RL_MANUAL_COMPAT_LAST_PATH = RUNTIME_DIR / "tmp" / "rl_manual_compat_training_last.json"
SCHEMA_VERSION = "rl_plateau_diagnostics_v2"
DEFAULT_HISTORY_KEEP = 20
DEFAULT_RECENT_RUNS = 40
DEFAULT_FORMAL_TRADERS = ("stable", "trend", "opportunistic", "explorer")


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = _load_json(path)
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _load_json_list(path: Path) -> list[Any]:
    try:
        if not path.exists():
            return []
        obj = _load_json(path)
        return obj if isinstance(obj, list) else []
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for stale in rows[int(max(0, keep)) :]:
        try:
            stale.unlink()
        except OSError:
            pass


def _coerce_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(sum(values) / float(len(values)))


def _rate(count: int, total: int) -> float | None:
    if total <= 0:
        return None
    return float(count / float(total))


def _host_path_from_container_path(path_like: str | None) -> Path:
    raw = str(path_like or "").strip()
    if raw.startswith("/app/"):
        raw = raw[len("/app/") :]
    return Path(raw)


def _resolve_manifest_path(entry: dict[str, Any]) -> Path | None:
    raw = str(entry.get("manifest_path") or "").strip()
    if not raw:
        run_id = str(entry.get("run_id") or "").strip()
        if run_id:
            p = TRAINING_RUNS_DIR / run_id / "manifest.json"
            return p if p.exists() else None
        return None
    p = Path(raw)
    if p.exists():
        return p
    alt = _host_path_from_container_path(raw)
    return alt if alt.exists() else None


def _extract_manifest_metadata(entry: dict[str, Any]) -> dict[str, Any]:
    p = _resolve_manifest_path(entry)
    obj = _load_json_dict(p) if isinstance(p, Path) else None
    return _as_dict(_as_dict(obj).get("metadata"))


def _collect_training_entries(*, traders: tuple[str, ...], recent_runs: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in _load_json_list(TRAINING_HISTORY_PATH):
        if not isinstance(item, dict):
            continue
        trader = str(item.get("trader_type") or "").strip().lower()
        if trader not in traders:
            continue
        rows.append(dict(item))
    rows.sort(key=lambda x: str(x.get("timestamp") or ""), reverse=True)
    return rows[: max(1, int(recent_runs))]


def _extract_compare_metrics(*, entry: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    promotion = _as_dict(meta.get("promotion_decision"))
    registry_gate = _as_dict(meta.get("registry_write_gate"))
    observation_schema_version = str(
        meta.get("observation_schema_version") or entry.get("observation_schema_version") or ""
    ).strip()
    reward_mode = str(meta.get("reward_mode") or "").strip()
    training_mode = str(meta.get("training_mode") or "").strip()
    training_release_lane = str(meta.get("training_release_lane") or "").strip().lower()
    compare_score = _coerce_float(meta.get("compare_score"))
    challenger_compare_score = _coerce_float(promotion.get("challenger_compare_score"))
    incumbent_compare_score = _coerce_float(promotion.get("incumbent_compare_score"))
    score_improvement = _coerce_float(promotion.get("score_improvement"))
    registry_gate_reason = str(registry_gate.get("reason") or "").strip()
    has_registry_commit_fact = "registry_write_applied" in meta
    promoted = meta.get("registry_write_applied") is True if has_registry_commit_fact else bool(promotion.get("promoted"))
    decision_reason = str(promotion.get("reason") or "").strip()
    promotion_reason = (
        str(meta.get("registry_write_skip_reason") or registry_gate_reason or "registry_write_not_applied")
        if has_registry_commit_fact and not promoted
        else decision_reason or ("promoted" if promoted else "unknown")
    )
    return {
        "observation_schema_version": observation_schema_version,
        "reward_mode": reward_mode,
        "training_mode": training_mode,
        "training_release_lane": training_release_lane,
        "compare_score": compare_score,
        "challenger_compare_score": challenger_compare_score,
        "incumbent_compare_score": incumbent_compare_score,
        "score_improvement": score_improvement,
        "promoted": promoted,
        "promotion_reason": promotion_reason,
        "registry_write_gate_reason": registry_gate_reason,
        "promotion_evidence_eligible": bool(
            training_mode not in {"", "smoke_precheck"}
            and training_release_lane not in {"research_only", "diagnostic_only"}
        ),
    }


def _build_trader_plateau_summary(*, trader: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    mode_counter: Counter[str] = Counter()
    schema_counter: Counter[str] = Counter()
    reward_counter: Counter[str] = Counter()
    registry_reason_counter: Counter[str] = Counter()
    compare_scores: list[float] = []
    challenger_scores: list[float] = []
    score_improvements: list[float] = []
    promoted_count = 0
    non_promoted_streak = 0
    promotion_evidence_run_count = 0
    smoke_precheck_count = 0
    research_only_count = 0
    diagnostic_only_count = 0
    latest_streak_open = True

    latest_runs: list[dict[str, Any]] = []
    for entry in rows:
        meta = _extract_manifest_metadata(entry)
        metrics = _extract_compare_metrics(entry=entry, meta=meta)
        training_mode = str(metrics.get("training_mode") or "unknown")
        training_release_lane = str(metrics.get("training_release_lane") or "")
        observation_schema_version = str(metrics.get("observation_schema_version") or "unknown")
        reward_mode = str(metrics.get("reward_mode") or "unknown")
        promotion_reason = str(metrics.get("promotion_reason") or "unknown")
        registry_reason = str(metrics.get("registry_write_gate_reason") or "")
        promoted = bool(metrics.get("promoted"))
        promotion_evidence_eligible = bool(metrics.get("promotion_evidence_eligible"))

        if training_mode == "smoke_precheck":
            smoke_precheck_count += 1
        if training_release_lane == "research_only":
            research_only_count += 1
        elif training_release_lane == "diagnostic_only":
            diagnostic_only_count += 1

        mode_counter[training_mode] += 1
        schema_counter[observation_schema_version] += 1
        reward_counter[reward_mode] += 1
        if registry_reason:
            registry_reason_counter[registry_reason] += 1

        if promotion_evidence_eligible and metrics.get("compare_score") is not None:
            compare_scores.append(float(metrics["compare_score"]))
        if promotion_evidence_eligible and metrics.get("challenger_compare_score") is not None:
            challenger_scores.append(float(metrics["challenger_compare_score"]))
        if promotion_evidence_eligible and metrics.get("score_improvement") is not None:
            score_improvements.append(float(metrics["score_improvement"]))

        if promotion_evidence_eligible:
            promotion_evidence_run_count += 1
            if promoted:
                promoted_count += 1
                latest_streak_open = False
            elif latest_streak_open:
                non_promoted_streak += 1

        latest_runs.append(
            {
                "timestamp": str(entry.get("timestamp") or ""),
                "run_id": str(entry.get("run_id") or ""),
                "training_mode": training_mode,
                "training_release_lane": training_release_lane or None,
                "observation_schema_version": observation_schema_version,
                "reward_mode": reward_mode,
                "promoted": promoted,
                "promotion_reason": promotion_reason,
                "registry_write_gate_reason": registry_reason or None,
                "score_improvement": metrics.get("score_improvement"),
                "promotion_evidence_eligible": promotion_evidence_eligible,
            }
        )

    total = len(rows)
    dominant_mode = mode_counter.most_common(1)[0][0] if mode_counter else "unknown"
    dominant_schema = schema_counter.most_common(1)[0][0] if schema_counter else "unknown"
    eligible_reasons = Counter(
        str(item.get("promotion_reason") or "unknown")
        for item in latest_runs
        if bool(item.get("promotion_evidence_eligible"))
    )
    dominant_reason = eligible_reasons.most_common(1)[0][0] if eligible_reasons else "unknown"
    promoted_rate = _rate(promoted_count, promotion_evidence_run_count)

    headline_parts: list[str] = [f"{trader} 最近{total}次"]
    if promotion_evidence_run_count == 0:
        headline_parts.append("暂无晋级型证据")
    elif promoted_count == 0:
        headline_parts.append("未见晋升")
    else:
        headline_parts.append(f"晋升{promoted_count}次")
    if promotion_evidence_run_count > 0 and non_promoted_streak > 0:
        headline_parts.append(f"连续未晋升{non_promoted_streak}次")
    if smoke_precheck_count:
        headline_parts.append(f"smoke预检{smoke_precheck_count}次不计晋级")
    if research_only_count:
        headline_parts.append(f"research-only{research_only_count}次不计晋级")
    if diagnostic_only_count:
        headline_parts.append(f"diagnostic-only{diagnostic_only_count}次不计晋级")
    headline_parts.append(f"主训练模式={dominant_mode}")
    if promotion_evidence_run_count:
        headline_parts.append(f"晋级判定主原因={dominant_reason}")
    elif registry_reason_counter:
        headline_parts.append(f"登记门记录主因={registry_reason_counter.most_common(1)[0][0]}")

    return {
        "trader_type": trader,
        "recent_run_count": int(total),
        "promotion_evidence_run_count": int(promotion_evidence_run_count),
        "smoke_precheck_count": int(smoke_precheck_count),
        "research_only_count": int(research_only_count),
        "diagnostic_only_count": int(diagnostic_only_count),
        "promoted_count": int(promoted_count),
        "promoted_rate": promoted_rate,
        "non_promoted_streak": int(non_promoted_streak),
        "dominant_training_mode": dominant_mode,
        "dominant_observation_schema_version": dominant_schema,
        "dominant_promotion_reason": dominant_reason,
        "training_mode_counts": dict(mode_counter),
        "observation_schema_counts": dict(schema_counter),
        "reward_mode_counts": dict(reward_counter),
        "promotion_reason_counts": dict(eligible_reasons),
        "registry_write_gate_reason_counts": dict(registry_reason_counter),
        "compare_score_mean": _mean(compare_scores),
        "challenger_compare_score_mean": _mean(challenger_scores),
        "score_improvement_mean": _mean(score_improvements),
        "score_improvement_positive_rate": (
            _rate(sum(1 for x in score_improvements if x > 0), len(score_improvements)) if score_improvements else None
        ),
        "headline": "｜".join(headline_parts),
        "latest_runs": latest_runs[:10],
    }


def _load_batch_summary(path: Path) -> dict[str, Any]:
    obj = _load_json_dict(path) or {}
    by_trader = _as_dict(obj.get("results_by_trader_type"))
    out: dict[str, Any] = {}
    for trader, node in by_trader.items():
        node = _as_dict(node)
        result = _as_dict(node.get("result"))
        meta = _extract_manifest_metadata(result)
        metrics = _extract_compare_metrics(entry=result, meta=meta)
        out[str(trader)] = {
            "status": str(node.get("status") or ""),
            "run_id": str(result.get("run_id") or ""),
            "training_mode": str(metrics.get("training_mode") or ""),
            "promoted": bool(metrics.get("promoted")),
            "promotion_reason": str(metrics.get("promotion_reason") or ""),
            "score_improvement": metrics.get("score_improvement"),
        }
    return {
        "path": str(path).replace("\\", "/"),
        "batch_id": str(obj.get("batch_id") or ""),
        "mode": str(obj.get("mode") or ""),
        "status": str(obj.get("status") or ""),
        "as_of_date": str(obj.get("as_of_date") or ""),
        "by_trader": out,
    }


def generate_rl_plateau_diagnostics(
    *,
    output_root: Path = RUNTIME_DIR,
    recent_runs: int = DEFAULT_RECENT_RUNS,
    history_keep: int = DEFAULT_HISTORY_KEEP,
    write: bool = True,
) -> dict[str, Any]:
    traders = tuple(DEFAULT_FORMAL_TRADERS)
    history_rows = _collect_training_entries(traders=traders, recent_runs=recent_runs)
    rows_by_trader: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in history_rows:
        rows_by_trader[str(row.get("trader_type") or "").strip().lower()].append(row)

    trader_summaries = {
        trader: _build_trader_plateau_summary(trader=trader, rows=rows_by_trader.get(trader, []))
        for trader in traders
    }

    non_promoted_streaks = {trader: int(summary.get("non_promoted_streak") or 0) for trader, summary in trader_summaries.items()}
    streak_candidates = [(trader, streak) for trader, streak in non_promoted_streaks.items() if streak > 0]
    worst_trader = max(streak_candidates, key=lambda item: item[1])[0] if streak_candidates else ""
    promotion_evidence_run_count = sum(
        int(summary.get("promotion_evidence_run_count") or 0) for summary in trader_summaries.values()
    )
    smoke_precheck_count = sum(int(summary.get("smoke_precheck_count") or 0) for summary in trader_summaries.values())
    research_only_count = sum(int(summary.get("research_only_count") or 0) for summary in trader_summaries.values())
    diagnostic_only_count = sum(int(summary.get("diagnostic_only_count") or 0) for summary in trader_summaries.values())
    dominant_reasons = Counter(
        str(summary.get("dominant_promotion_reason") or "")
        for summary in trader_summaries.values()
        if int(summary.get("promotion_evidence_run_count") or 0) > 0
        and str(summary.get("dominant_promotion_reason") or "")
        and str(summary.get("dominant_promotion_reason") or "") != "unknown"
    )
    dominant_registry_reasons: Counter[str] = Counter()
    for summary in trader_summaries.values():
        for reason, count in _as_dict(summary.get("registry_write_gate_reason_counts")).items():
            if str(reason).strip():
                dominant_registry_reasons[str(reason)] += int(count or 0)
    dominant_training_modes = Counter(
        str(summary.get("dominant_training_mode") or "")
        for summary in trader_summaries.values()
        if str(summary.get("dominant_training_mode") or "")
    )

    batch_last = _load_batch_summary(RL_BATCH_LAST_PATH) if RL_BATCH_LAST_PATH.exists() else {}
    manual_last = _load_batch_summary(RL_MANUAL_COMPAT_LAST_PATH) if RL_MANUAL_COMPAT_LAST_PATH.exists() else {}

    if promotion_evidence_run_count == 0:
        headline = (
            f"最近{len(history_rows)}条训练记录中暂无晋级型证据；"
            f"smoke预检={smoke_precheck_count}次、research-only={research_only_count}次、"
            f"diagnostic-only={diagnostic_only_count}次均不计晋级；"
            f"主训练模式={dominant_training_modes.most_common(1)[0][0] if dominant_training_modes else 'unknown'}"
        )
        if dominant_registry_reasons:
            headline += f"；登记门记录主因={dominant_registry_reasons.most_common(1)[0][0]}"
    else:
        headline = (
            f"最近{len(history_rows)}条训练记录中，"
            f"最长连续未晋升 trader={worst_trader or '-'}:{non_promoted_streaks.get(worst_trader, 0)}次；"
            f"晋级判定主原因={dominant_reasons.most_common(1)[0][0] if dominant_reasons else 'unknown'}；"
            f"主训练模式={dominant_training_modes.most_common(1)[0][0] if dominant_training_modes else 'unknown'}"
        )

    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": _utc_now_iso(),
        "facts_only": True,
        "monitoring_only": True,
        "inputs": {
            "training_history_path": str(TRAINING_HISTORY_PATH).replace("\\", "/"),
            "training_runs_dir": str(TRAINING_RUNS_DIR).replace("\\", "/"),
            "rl_training_batch_last_path": str(RL_BATCH_LAST_PATH).replace("\\", "/"),
            "manual_compat_training_last_path": str(RL_MANUAL_COMPAT_LAST_PATH).replace("\\", "/"),
            "recent_runs": int(recent_runs),
            "formal_traders": list(traders),
        },
        "summary": {
            "headline": headline,
            "recent_training_history_count": int(len(history_rows)),
            "promotion_evidence_run_count": int(promotion_evidence_run_count),
            "smoke_precheck_count": int(smoke_precheck_count),
            "research_only_count": int(research_only_count),
            "diagnostic_only_count": int(diagnostic_only_count),
            "worst_non_promoted_streak_trader": str(worst_trader or ""),
            "worst_non_promoted_streak": int(non_promoted_streaks.get(worst_trader, 0) if worst_trader else 0),
            "dominant_promotion_reason_overview": dict(dominant_reasons),
            "dominant_training_mode_overview": dict(dominant_training_modes),
        },
        "by_trader": trader_summaries,
        "latest_batches": {
            "formal_or_smoke_last": batch_last,
            "manual_training_last": manual_last,
        },
    }

    if write:
        run_id = uuid.uuid4().hex[:8]
        out_last = output_root / OUT_LAST.relative_to(RUNTIME_DIR)
        out_hist_dir = output_root / OUT_HIST_DIR.relative_to(RUNTIME_DIR)
        hist_path = out_hist_dir / f"{payload['generated_at_utc'].replace(':', '').replace('-', '')}_{run_id}.json"
        _safe_write_json(out_last, payload)
        _safe_write_json(hist_path, payload)
        _prune_history(out_hist_dir, int(history_keep))
        payload["artifacts"] = {
            "last_path": str(out_last).replace("\\", "/"),
            "history_dir": str(out_hist_dir).replace("\\", "/"),
            "history_path": str(hist_path).replace("\\", "/"),
        }

    return payload


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成 RL 冠军高原只读诊断报告")
    parser.add_argument("--output-root", default=str(RUNTIME_DIR), help="输出根目录（默认：runtime_data）")
    parser.add_argument("--recent-runs", type=int, default=DEFAULT_RECENT_RUNS, help="最多读取最近多少条 training_history")
    parser.add_argument("--history-keep", type=int, default=DEFAULT_HISTORY_KEEP, help="历史最多保留多少份")
    parser.add_argument("--print-json", action="store_true", help="打印完整 JSON 到 stdout（调试用）")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = generate_rl_plateau_diagnostics(
        output_root=Path(args.output_root),
        recent_runs=int(args.recent_runs),
        history_keep=int(args.history_keep),
        write=True,
    )
    if bool(args.print_json):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        summary = _as_dict(payload.get("summary"))
        artifacts = _as_dict(payload.get("artifacts"))
        print("build_rl_plateau_diagnostics ok")
        print(f"headline {str(summary.get('headline') or '')}")
        print(f"wrote {str(artifacts.get('last_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
