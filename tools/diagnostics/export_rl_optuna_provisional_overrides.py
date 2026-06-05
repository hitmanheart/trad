#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/export_rl_optuna_provisional_overrides.py
文件名：export_rl_optuna_provisional_overrides.py
文件职责：
- 从运行中的 RL Optuna batch progress 中提炼当前“已完成 trial 的临时最优参数”；
- 输出 provisional algo_overrides，供 research-only 预览和人工复核；
- 明确不冒充正式 completed batch export，不改正式 current / latest 指针。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.diagnostics.show_rl_optuna_batch_progress import (  # noqa: E402
    build_rl_optuna_batch_progress,
    infer_study_tag_from_batch_id,
)

_DEFAULT_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_EXPORT_SCHEMA_VERSION = "rl_optuna_provisional_algo_overrides_export_v1"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _normalize_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def _normalize_trader_types(raw: str | None) -> list[str]:
    out: list[str] = []
    for token in str(raw or "").split(","):
        trader = str(token or "").strip().lower()
        if trader and trader not in out:
            out.append(trader)
    return out


def _resolve_required_traders(raw: str | None) -> list[str]:
    explicit = _normalize_trader_types(raw)
    return explicit if explicit else list(_DEFAULT_TRADERS)


def _resolve_output_root(*, runtime_root: Path, batch_id: str) -> Path:
    safe_batch = str(batch_id or "unknown_batch").strip() or "unknown_batch"
    return runtime_root / "tmp" / "rl_optuna_provisional_overrides" / safe_batch


def build_provisional_overrides_export(
    *,
    progress_payload: dict[str, Any],
    batch_id: str,
    required_traders: list[str],
) -> dict[str, Any]:
    studies = {
        str(item.get("trader_type") or "").strip().lower(): dict(item)
        for item in list(progress_payload.get("studies") or [])
        if isinstance(item, dict) and str(item.get("trader_type") or "").strip()
    }
    algo_overrides_by_trader: dict[str, dict[str, Any]] = {}
    trader_sources: list[dict[str, Any]] = []
    missing: list[str] = []
    for trader in required_traders:
        node = studies.get(str(trader))
        if not isinstance(node, dict):
            missing.append(str(trader))
            continue
        params = node.get("best_completed_params") if isinstance(node.get("best_completed_params"), dict) else {}
        if not params:
            missing.append(str(trader))
            continue
        algo_overrides_by_trader[str(trader)] = dict(params)
        trader_sources.append(
            {
                "trader_type": str(trader),
                "study_id": str(node.get("study_id") or ""),
                "best_completed_trial_number": node.get("best_completed_trial_number"),
                "best_completed_value": node.get("best_completed_value"),
                "best_completed_params": dict(params),
                "progress_path": str(node.get("progress_path") or ""),
                "manifest_path": str(node.get("manifest_path") or ""),
            }
        )
    status = "completed_for_required_traders" if not missing else "partial"
    return {
        "schema_version": _EXPORT_SCHEMA_VERSION,
        "status": status,
        "generated_at_utc": _utc_now_iso(),
        "source_type": "running_batch_progress",
        "source_batch_id": str(batch_id or ""),
        "source_study_tag": infer_study_tag_from_batch_id(str(batch_id or "")),
        "source_progress_status": str(progress_payload.get("status") or ""),
        "required_traders": list(required_traders),
        "missing_traders": list(missing),
        "exported_trader_count": int(len(algo_overrides_by_trader)),
        "algo_overrides_by_trader": dict(algo_overrides_by_trader),
        "trader_sources": list(trader_sources),
        "usage_hint": (
            "这是 running RL Optuna batch 的 provisional research-only 参数导出；"
            "适合人工复核与中途读板，不应冒充已完成 batch 的正式 challenger 输入。"
        ),
    }


def write_provisional_overrides_export(*, export_payload: dict[str, Any], output_root: Path) -> dict[str, str]:
    output_root.mkdir(parents=True, exist_ok=True)
    algo_overrides_path = output_root / "provisional_algo_overrides_by_trader.json"
    report_path = output_root / "provisional_algo_overrides_report.json"
    _write_json(algo_overrides_path, dict(export_payload.get("algo_overrides_by_trader") or {}))
    _write_json(report_path, export_payload)
    return {
        "algo_overrides_path": _normalize_path(algo_overrides_path),
        "report_path": _normalize_path(report_path),
    }


def export_provisional_overrides_from_progress(
    *,
    repo_root: Path,
    runtime_root: Path,
    batch_id: str,
    required_traders: list[str],
) -> dict[str, Any]:
    progress_payload = build_rl_optuna_batch_progress(
        repo_root=repo_root,
        runtime_root=runtime_root,
        batch_id=batch_id,
    )
    export_payload = build_provisional_overrides_export(
        progress_payload=progress_payload,
        batch_id=batch_id,
        required_traders=required_traders,
    )
    artifacts = write_provisional_overrides_export(
        export_payload=export_payload,
        output_root=_resolve_output_root(runtime_root=runtime_root, batch_id=batch_id),
    )
    return {
        **export_payload,
        "artifacts": dict(artifacts),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="从运行中的 RL Optuna batch progress 导出 provisional algo_overrides")
    parser.add_argument("--batch-id", required=True, help="例如 optuna_batch_rl4trader_formal_hb_nt6_20260604_053617")
    parser.add_argument("--trader-types", default="", help="默认 stable,trend,opportunistic,explorer；也可显式传子集")
    parser.add_argument("--repo-root", default="", help="默认使用仓库根目录")
    parser.add_argument("--runtime-root", default="", help="默认使用 <repo_root>/runtime_data")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    repo_root = Path(args.repo_root).resolve() if str(args.repo_root).strip() else _REPO_ROOT
    runtime_root = Path(args.runtime_root).resolve() if str(args.runtime_root).strip() else (repo_root / "runtime_data")
    required_traders = _resolve_required_traders(str(args.trader_types or ""))
    export_payload = export_provisional_overrides_from_progress(
        repo_root=repo_root,
        runtime_root=runtime_root,
        batch_id=str(args.batch_id or ""),
        required_traders=required_traders,
    )
    if bool(args.json):
        print(json.dumps(export_payload, ensure_ascii=False, indent=2))
    else:
        print(f"algo_overrides_path: {export_payload['artifacts']['algo_overrides_path']}")
        print(f"report_path: {export_payload['artifacts']['report_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
