"""
文件路径：tools/replay_model_gate_v3.py
文件名：replay_model_gate_v3.py
文件职责：
- 只读重放历史 RL training manifest 的 `model_gate` 判定；
- 对照 manifest 中已落盘的旧 gate 结果，与当前 `V3-card-1` 代码重判结果并排输出；
- 为 `score_delta_min` 重标定、翻转样本复核和文档方向性结论提供 facts-only 证据。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from zservices.training.rl_training_runtime_promotion import _apply_training_release_gate
from zservices.training.rl_training_runtime_incumbent import _hydrate_incumbent_candidate


def _read_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"expected dict json: {path}")
    return obj


def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _optional_float(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def _host_path_from_container_path(raw: str) -> Path:
    path_s = str(raw or "").strip()
    if path_s.startswith("/app/"):
        path_s = path_s[len("/app/") :]
    return Path(path_s)


def _resolve_path(raw: str) -> Path:
    direct = Path(str(raw or "").strip())
    if direct.exists():
        return direct
    host = _host_path_from_container_path(str(raw or ""))
    if host.exists():
        return host
    return direct


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="只读重放 RL model gate V3，并排输出旧结果与新结果。")
    parser.add_argument("manifest_paths", nargs="*", help="一组 manifest.json 路径")
    parser.add_argument("--cycle-id", default="", help="按 scratch_challenger_cycle_id 自动筛选 manifest")
    parser.add_argument("--training-runs-root", default="runtime_data/training_runs")
    parser.add_argument("--limit", type=int, default=0, help="最多处理多少个 manifest；<=0 表示不限制")
    return parser


def _resolve_manifest_paths(*, manifest_paths: list[str], cycle_id: str, training_runs_root: str) -> list[Path]:
    resolved: list[Path] = []
    seen: set[str] = set()

    for raw in manifest_paths:
        path = _resolve_path(raw)
        if path.is_dir():
            path = path / "manifest.json"
        if path.exists():
            key = str(path.resolve())
            if key not in seen:
                seen.add(key)
                resolved.append(path)

    cycle_key = str(cycle_id or "").strip()
    if cycle_key:
        root = _resolve_path(training_runs_root)
        for manifest_path in sorted(root.glob("*/manifest.json")):
            try:
                obj = _read_json(manifest_path)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                continue
            metadata = _as_dict(obj.get("metadata"))
            optimization_context = _as_dict(metadata.get("optimization_context"))
            candidate_cycle_id = str(
                optimization_context.get("scratch_challenger_cycle_id")
                or metadata.get("scratch_challenger_cycle_id")
                or ""
            ).strip()
            if candidate_cycle_id != cycle_key:
                continue
            key = str(manifest_path.resolve())
            if key not in seen:
                seen.add(key)
                resolved.append(manifest_path)

    return resolved


def _extract_compare_cfg(metadata: dict[str, Any], promotion_decision: dict[str, Any]) -> dict[str, Any]:
    metadata_cfg = _as_dict(metadata.get("compare_config_effective"))
    if metadata_cfg:
        return metadata_cfg
    return _as_dict(promotion_decision.get("compare_score_formula"))


def _extract_base_promotion_decision(promotion_decision: dict[str, Any]) -> dict[str, Any]:
    legacy = _as_dict(promotion_decision.get("legacy_compare_decision"))
    if legacy:
        return {
            **legacy,
            "challenger_artifact_id": str(promotion_decision.get("challenger_artifact_id") or ""),
            "incumbent_artifact_id": str(promotion_decision.get("incumbent_artifact_id") or ""),
            "challenger_compare_score": promotion_decision.get("challenger_compare_score"),
            "incumbent_compare_score": promotion_decision.get("incumbent_compare_score"),
            "compare_score_formula": _as_dict(promotion_decision.get("compare_score_formula")),
            "rollback_ready": bool(promotion_decision.get("rollback_ready", True)),
        }
    keep_keys = {
        "decision",
        "promoted",
        "reason",
        "decision_reasons",
        "challenger_artifact_id",
        "incumbent_artifact_id",
        "challenger_compare_score",
        "incumbent_compare_score",
        "compare_score_formula",
        "rollback_ready",
    }
    return {key: promotion_decision.get(key) for key in keep_keys if key in promotion_decision}


def _build_incumbent_candidate(compare: dict[str, Any], promotion_decision: dict[str, Any]) -> dict[str, Any] | None:
    incumbent_candidate = _as_dict(compare.get("incumbent_candidate"))
    if not incumbent_candidate:
        incumbent_summary = _as_dict(promotion_decision.get("incumbent_compare_summary"))
        if not incumbent_summary:
            return None
        incumbent_candidate = {
        "artifact_id": str(promotion_decision.get("incumbent_artifact_id") or ""),
        "summary": dict(incumbent_summary),
        "compare_score": promotion_decision.get("incumbent_compare_score"),
        }
    return _hydrate_incumbent_candidate(
        incumbent_candidate,
        read_json_dict_fn=lambda path: _read_json(_resolve_path(str(path))),
        diagnostic_exceptions=(OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError),
    )


def replay_manifest(manifest_path: Path) -> dict[str, Any]:
    manifest = _read_json(manifest_path)
    metadata = _as_dict(manifest.get("metadata"))
    metrics = _as_dict(manifest.get("metrics"))
    compare = _as_dict(metrics.get("compare"))
    promotion_decision = _as_dict(compare.get("promotion_decision"))
    challenger_summary = _as_dict(promotion_decision.get("challenger_compare_summary"))
    if not challenger_summary:
        challenger_summary = _as_dict(compare.get("challenger_summary"))
    manifest_trader_type = str(manifest.get("trader_type") or "").strip()
    if manifest_trader_type and not str(challenger_summary.get("trader_type") or "").strip():
        challenger_summary["trader_type"] = manifest_trader_type
    incumbent_candidate = _build_incumbent_candidate(compare, promotion_decision)
    compare_cfg = _extract_compare_cfg(metadata, promotion_decision)
    optimization_context = _as_dict(compare.get("optimization_context"))
    training_release_lane = str(
        optimization_context.get("training_release_lane")
        or promotion_decision.get("training_release_lane")
        or ""
    ).strip()
    release_gate_version = str(
        optimization_context.get("scratch_challenger_replace_gate_version")
        or promotion_decision.get("release_gate_mode")
        or promotion_decision.get("model_gate_version")
        or ""
    ).strip()
    base_promotion_decision = _extract_base_promotion_decision(promotion_decision)
    replayed = _apply_training_release_gate(
        promotion_decision=base_promotion_decision,
        challenger_summary=dict(challenger_summary or {}),
        incumbent_candidate=incumbent_candidate,
        compare_cfg=dict(compare_cfg or {}),
        training_release_lane=training_release_lane,
        release_gate_version=release_gate_version,
    )
    old_gate_score = promotion_decision.get("model_gate_score")
    old_gate_score_delta = promotion_decision.get("model_gate_score_delta")
    old_gate_score_delta_float = _optional_float(old_gate_score_delta)
    new_gate_score_delta_float = _optional_float(replayed.get("model_gate_score_delta"))
    old_passed = bool(promotion_decision.get("model_gate_passed"))
    new_passed = bool(replayed.get("model_gate_passed"))
    old_reason = str(promotion_decision.get("reason") or "")
    new_reason = str(replayed.get("reason") or "")
    cycle_id = str(
        optimization_context.get("scratch_challenger_cycle_id")
        or _as_dict(metadata.get("optimization_context")).get("scratch_challenger_cycle_id")
        or ""
    ).strip()
    trader_type = str(
        manifest.get("trader_type")
        or challenger_summary.get("trader_type")
        or ""
    ).strip()
    return {
        "manifest_path": str(manifest_path.as_posix()),
        "run_id": str(manifest.get("run_id") or ""),
        "trader_type": trader_type,
        "cycle_id": cycle_id,
        "release_gate_version": release_gate_version,
        "training_release_lane": training_release_lane,
        "old": {
            "decision": str(promotion_decision.get("decision") or ""),
            "promoted": bool(promotion_decision.get("promoted")),
            "reason": old_reason,
            "model_gate_version": str(promotion_decision.get("model_gate_version") or ""),
            "model_gate_profile_id": str(promotion_decision.get("model_gate_profile_id") or ""),
            "model_gate_passed": old_passed,
            "model_gate_score": _optional_float(old_gate_score),
            "model_gate_score_delta": old_gate_score_delta_float,
        },
        "new": {
            "decision": str(replayed.get("decision") or ""),
            "promoted": bool(replayed.get("promoted")),
            "reason": new_reason,
            "model_gate_version": str(replayed.get("model_gate_version") or ""),
            "model_gate_profile_id": str(replayed.get("model_gate_profile_id") or ""),
            "model_gate_passed": new_passed,
            "model_gate_score": float(replayed.get("model_gate_score") or 0.0),
            "model_gate_score_delta": new_gate_score_delta_float,
        },
        "flip_summary": {
            "model_gate_passed_flipped": bool(old_passed != new_passed),
            "promoted_flipped": bool(bool(promotion_decision.get("promoted")) != bool(replayed.get("promoted"))),
            "reason_changed": bool(old_reason != new_reason),
            "model_gate_score_delta_diff": (
                None if old_gate_score_delta_float is None or new_gate_score_delta_float is None else new_gate_score_delta_float - old_gate_score_delta_float
            ),
        },
        "new_model_gate_reason": str(replayed.get("model_gate_reason") or ""),
        "new_model_gate_breakdown": {
            "hard_failures": list(_as_dict(replayed.get("model_gate_metric_breakdown")).get("hard_failures") or []),
            "diagnostic_flags": list(
                _as_dict(replayed.get("model_gate_metric_breakdown")).get("diagnostic_flags") or []
            ),
            "thresholds": _as_dict(_as_dict(replayed.get("model_gate_metric_breakdown")).get("thresholds")),
            "max_drawdown_gate": _as_dict(
                _as_dict(replayed.get("model_gate_metric_breakdown")).get("max_drawdown_gate")
            ),
            "interpretability": _as_dict(
                _as_dict(replayed.get("model_gate_metric_breakdown")).get("interpretability_metrics")
            ),
        },
    }


def replay_manifests(manifest_paths: list[Path]) -> dict[str, Any]:
    rows = [replay_manifest(path) for path in manifest_paths]
    flip_rows = [row for row in rows if bool((row.get("flip_summary") or {}).get("model_gate_passed_flipped"))]
    summary: dict[str, Any] = {
        "manifest_count": len(rows),
        "flip_count": len(flip_rows),
        "promote_flip_count": sum(1 for row in rows if bool((row.get("flip_summary") or {}).get("promoted_flipped"))),
        "by_trader": {},
    }
    by_trader: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        trader = str(row.get("trader_type") or "unknown")
        by_trader.setdefault(trader, []).append(row)
    for trader, trader_rows in by_trader.items():
        summary["by_trader"][trader] = {
            "count": len(trader_rows),
            "old_passed": sum(1 for row in trader_rows if bool((row.get("old") or {}).get("model_gate_passed"))),
            "new_passed": sum(1 for row in trader_rows if bool((row.get("new") or {}).get("model_gate_passed"))),
            "flip_count": sum(
                1 for row in trader_rows if bool((row.get("flip_summary") or {}).get("model_gate_passed_flipped"))
            ),
        }
    return {
        "facts_only": True,
        "tool": "replay_model_gate_v3",
        "summary": summary,
        "rows": rows,
    }


def main() -> int:
    args = _build_parser().parse_args()
    manifest_paths = _resolve_manifest_paths(
        manifest_paths=list(args.manifest_paths or []),
        cycle_id=str(args.cycle_id or ""),
        training_runs_root=str(args.training_runs_root or "runtime_data/training_runs"),
    )
    if int(args.limit or 0) > 0:
        manifest_paths = manifest_paths[: int(args.limit)]
    payload = replay_manifests(manifest_paths)
    payload["input"] = {
        "cycle_id": str(args.cycle_id or ""),
        "training_runs_root": str(args.training_runs_root or ""),
        "manifest_paths": [str(path.as_posix()) for path in manifest_paths],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
