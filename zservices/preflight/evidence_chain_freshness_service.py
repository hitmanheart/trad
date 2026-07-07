"""
文件路径：zservices/preflight/evidence_chain_freshness_service.py
文件名：evidence_chain_freshness_service.py
文件职责：只读检查正式赚钱证据链的窗口新鲜度，避免用旧 offline_eval / promotion / profit_path 误判新计划效果。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

from zservices.preflight.profit_path_diagnostics_service import (
    OUT_LAST_RELATIVE_PATH as PROFIT_PATH_OUT_LAST_RELATIVE_PATH,
)
from zservices.trading.trading_plan_generation_shared import (
    resolve_current_formal_team_plan_path,
)

SCHEMA_VERSION = "evidence_chain_freshness_v1"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "test"
DEFAULT_REPORTS_ROOT = Path("reports") / "trader_plans"
BLOCKING_STATUSES = {"missing_required", "stale_vs_latest_plan", "stale_vs_registry", "window_unknown"}

JsonObject = dict[str, object]


class RegistryCurrent(TypedDict):
    version_id: str
    updated_at: str
    manifest_path: str


class EvidenceChainAssetNode(TypedDict, total=False):
    key: str
    required: bool
    exists: bool
    status: str
    snapshot_path: str
    window_end: str
    generated_at: str
    target_window_end: str
    stock_selector_version_id: str
    target_stock_selector_version_id: str


class EvidenceChainNextAction(TypedDict):
    action: str
    reason: str
    command_hint: str


class PostAdoptRefreshPlan(TypedDict):
    status: str
    preflight_command: str
    formal_refresh_commands_require_confirmation: list[str]
    validation_command: str
    acceptance_criteria: list[str]


class PostAdoptFreshness(TypedDict):
    status: str
    read_only: bool
    behavior_changed: bool
    formal_refresh_performed: bool
    formal_behavior_change_allowed: bool
    formal_refresh_requires_confirmation: bool
    registry_current_version_id: str
    registry_updated_at: str
    registry_manifest_path: str
    latest_plan_window_end: str
    latest_stock_selection_window_end: str
    latest_plan_stock_selector_version_id: str
    latest_stock_selection_version_id: str
    plan_matches_registry_current: bool
    stock_selection_matches_registry_current: bool
    required_actions: list[str]
    refresh_plan: PostAdoptRefreshPlan
    claim_boundary: str


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: JsonObject) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> JsonObject | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _as_dict(value: object) -> JsonObject:
    return value if isinstance(value, dict) else {}


def _is_iso_date(value: str) -> bool:
    try:
        datetime.strptime(str(value), "%Y-%m-%d")
        return True
    except ValueError:
        return False


def _latest_plan_date(reports_root: Path) -> tuple[str, str]:
    latest_date = ""
    latest_path = ""
    if not reports_root.exists() or not reports_root.is_dir():
        return latest_date, latest_path
    for item in sorted(reports_root.iterdir(), key=lambda path: path.name):
        if not item.is_dir() or not _is_iso_date(item.name):
            continue
        plan_path = resolve_current_formal_team_plan_path(item)
        if plan_path is None:
            continue
        latest_date = item.name
        latest_path = plan_path.as_posix()
    return latest_date, latest_path


def _latest_stock_selection_date(input_root: Path) -> tuple[str, str]:
    history_dir = input_root / "stock_selection_history"
    latest_date = ""
    latest_path = ""
    if not history_dir.exists() or not history_dir.is_dir():
        return latest_date, latest_path
    for item in sorted(history_dir.glob("*_stock_selection_by_trader.json"), key=lambda path: path.name):
        date_text = item.name.split("_stock_selection_by_trader.json", 1)[0]
        if not _is_iso_date(date_text):
            continue
        latest_date = date_text
        latest_path = item.as_posix()
    return latest_date, latest_path


def _extract_window_for_asset(asset_key: str, payload: Mapping[str, object] | None) -> str:
    if not isinstance(payload, dict):
        return ""
    if asset_key == "promotion_evidence":
        inputs = _as_dict(payload.get("inputs"))
        if inputs.get("offline_eval_window_end"):
            return str(inputs.get("offline_eval_window_end") or "")
    if asset_key == "review_case_pack":
        case_meta = _as_dict(payload.get("case_meta"))
        if case_meta.get("as_of_date"):
            return str(case_meta.get("as_of_date") or "")
    paper = _as_dict(payload.get("paper"))
    if paper.get("window_end"):
        return str(paper.get("window_end") or "")
    return str(
        payload.get("window_end")
        or payload.get("as_of_date")
        or payload.get("window_end_latest")
        or payload.get("batch_as_of_date")
        or ""
    )


def _extract_generated_at(payload: Mapping[str, object] | None) -> str:
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("generated_at") or payload.get("updated_at") or "")


def _extract_registry_current(input_root: Path) -> RegistryCurrent:
    payload = _try_read_json(input_root / "stock_selector_registry__global.json")
    payload_dict = _as_dict(payload)
    current = _as_dict(payload_dict.get("current"))
    metadata = _as_dict(current.get("metadata"))
    return {
        "version_id": str(current.get("version_id") or ""),
        "updated_at": str(current.get("updated_at") or ""),
        "manifest_path": str(metadata.get("manifest_path") or ""),
    }


def _extract_stock_selection_version(payload: Mapping[str, object] | None) -> str:
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("stock_selector_version_id") or payload.get("snapshot_stock_selector_version_id") or "")


def _extract_plan_stock_selection_version(payload: Mapping[str, object] | None) -> str:
    if not isinstance(payload, dict):
        return ""
    plan_metadata = _as_dict(payload.get("plan_metadata"))
    stock_selection = _as_dict(plan_metadata.get("stock_selection"))
    return str(
        stock_selection.get("stock_selector_version_id")
        or stock_selection.get("snapshot_stock_selector_version_id")
        or stock_selection.get("registry_current_version_id")
        or ""
    )


def _asset_node(
    *,
    key: str,
    snapshot_path: Path,
    required: bool,
    target_window_end: str,
) -> EvidenceChainAssetNode:
    payload = _try_read_json(snapshot_path)
    exists = isinstance(payload, dict)
    window_end = _extract_window_for_asset(key, payload)
    generated_at = _extract_generated_at(payload)
    if not exists:
        status = "missing_required" if required else "missing_optional"
    elif target_window_end and window_end and window_end < target_window_end:
        status = "stale_vs_latest_plan"
    elif target_window_end and not window_end:
        status = "window_unknown"
    else:
        status = "fresh"
    return {
        "key": key,
        "required": required,
        "exists": exists,
        "status": status,
        "snapshot_path": snapshot_path.as_posix(),
        "window_end": window_end,
        "generated_at": generated_at,
        "target_window_end": target_window_end,
    }


def _build_next_action(assets: list[EvidenceChainAssetNode], latest_plan_date: str) -> EvidenceChainNextAction:
    assets_by_key = {str(item.get("key") or ""): item for item in assets}

    def stale_or_missing(key: str) -> bool:
        status = str((assets_by_key.get(key) or {}).get("status") or "")
        return status in BLOCKING_STATUSES

    if not latest_plan_date:
        return {
            "action": "restore_or_generate_trading_plan",
            "reason": "latest_trading_plan_missing",
            "command_hint": "",
        }
    if stale_or_missing("latest_trading_plan") or stale_or_missing("latest_stock_selection"):
        return {
            "action": "refresh_stock_selection_and_trading_plan",
            "reason": "selector_registry_not_reflected_by_latest_plan_or_selection",
            "command_hint": "只读诊断已发现最新 selector registry 未进入最新计划/选股快照；是否重生成正式计划必须另走正式调度和人工确认。",
        }
    if stale_or_missing("trading_plan_offline_eval"):
        return {
            "action": "refresh_trading_plan_offline_eval",
            "reason": "offline_eval_not_aligned_with_latest_plan",
            "command_hint": 'docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_weekend_offline_eval_once.py"',
        }
    if stale_or_missing("promotion_evidence"):
        return {
            "action": "refresh_promotion_evidence",
            "reason": "promotion_evidence_not_aligned_with_offline_eval",
            "command_hint": "由 trading_plan_offline_eval 正式任务联动刷新；若单独处理，需走对应服务的 Docker 验证。",
        }
    if stale_or_missing("profit_path_diagnostics"):
        return {
            "action": "refresh_profit_path_diagnostics",
            "reason": "profit_path_not_aligned_with_offline_eval",
            "command_hint": (
                'docker compose exec -T scheduler_iofast sh -lc "cd /app && '
                "python tools/diagnostics/build_profit_path_diagnostics.py "
                "--scene-type official_offline_eval_latest --input-root runtime_data "
                '--output-root runtime_data --reports-root reports/trader_plans"'
            ),
        }
    if stale_or_missing("trading_plan_brief") or stale_or_missing("review_case_pack"):
        return {
            "action": "refresh_brief_or_review_case_pack",
            "reason": "readout_not_aligned_with_latest_plan",
            "command_hint": "优先走正式 trader_plan_export / offline_eval 联动刷新；临时分析可用 cognitive_review_smoke 写 runtime_data/test。",
        }
    return {"action": "no_action", "reason": "evidence_chain_windows_aligned", "command_hint": ""}


def _build_post_adopt_freshness(
    *,
    registry_current: Mapping[str, object],
    latest_plan_date: str,
    latest_selection_date: str,
    latest_plan_selector_version_id: str,
    latest_selection_selector_version_id: str,
) -> PostAdoptFreshness:
    registry_version_id = str(registry_current.get("version_id") or "").strip()
    plan_matches = bool(
        registry_version_id
        and latest_plan_selector_version_id
        and latest_plan_selector_version_id == registry_version_id
    )
    selection_matches = bool(
        registry_version_id
        and latest_selection_selector_version_id
        and latest_selection_selector_version_id == registry_version_id
    )
    if not registry_version_id:
        status = "registry_missing"
    elif plan_matches and selection_matches:
        status = "aligned_with_registry_current"
    else:
        status = "post_adopt_refresh_required"
    refresh_day = str(latest_plan_date or latest_selection_date or "<YYYY-MM-DD>")
    preflight_command = (
        'docker compose exec -T scheduler_iofast sh -lc "cd /app && '
        f'python tools/replay_weekly_stock_selection_history.py --start-day {refresh_day} --end-day {refresh_day} '
        '--granularity daily --dry-run && '
        'python tools/diagnostics/build_evidence_chain_freshness.py --input-root runtime_data '
        '--output-root runtime_data/test --reports-root reports/trader_plans"'
    )
    stock_selection_refresh_command = (
        'docker compose exec -T scheduler_iofast sh -lc "cd /app && '
        f'python tools/replay_weekly_stock_selection_history.py --start-day {refresh_day} --end-day {refresh_day} '
        '--granularity daily --overwrite"'
    )
    trader_plan_refresh_command = (
        'docker compose exec -T scheduler_iofast sh -lc "cd /app && '
        f'python tools/run_trader_plan_export_once.py --as-of-date {refresh_day} --plan-mode force_regenerate"'
    )
    validation_command = (
        'docker compose exec -T scheduler_iofast sh -lc "cd /app && '
        'python tools/diagnostics/build_evidence_chain_freshness.py --input-root runtime_data '
        '--output-root runtime_data/test --reports-root reports/trader_plans"'
    )
    return {
        "status": status,
        "read_only": True,
        "behavior_changed": False,
        "formal_refresh_performed": False,
        "formal_behavior_change_allowed": False,
        "formal_refresh_requires_confirmation": True,
        "registry_current_version_id": registry_version_id,
        "registry_updated_at": str(registry_current.get("updated_at") or ""),
        "registry_manifest_path": str(registry_current.get("manifest_path") or ""),
        "latest_plan_window_end": str(latest_plan_date or ""),
        "latest_stock_selection_window_end": str(latest_selection_date or ""),
        "latest_plan_stock_selector_version_id": str(latest_plan_selector_version_id or ""),
        "latest_stock_selection_version_id": str(latest_selection_selector_version_id or ""),
        "plan_matches_registry_current": bool(plan_matches),
        "stock_selection_matches_registry_current": bool(selection_matches),
        "required_actions": (
            []
            if status == "aligned_with_registry_current"
            else [
                "refresh_stock_selection_history_with_registry_current_or_wait_next_trading_day",
                "regenerate_trader_plans_from_matching_stock_selection_snapshot",
                "rerun_evidence_chain_freshness_before_claiming_post_adopt_money_effect",
            ]
        ),
        "refresh_plan": {
            "status": "not_executed",
            "preflight_command": preflight_command,
            "formal_refresh_commands_require_confirmation": [
                stock_selection_refresh_command,
                trader_plan_refresh_command,
            ],
            "validation_command": validation_command,
            "acceptance_criteria": [
                "latest_plan_stock_selector_version_id == registry_current_version_id",
                "latest_stock_selection_version_id == registry_current_version_id",
                "post_adopt_freshness.status == aligned_with_registry_current",
            ],
        },
        "claim_boundary": (
            "本字段只说明 latest 计划和选股快照是否吃到 registry current；"
            "它不重算收益、不覆盖正式 latest、不允许改订单/仓位。"
        ),
    }


def generate_evidence_chain_freshness_report(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    reports_root: str | Path = DEFAULT_REPORTS_ROOT,
    write: bool = False,
) -> JsonObject:
    input_root_path = Path(input_root)
    output_root_path = Path(output_root)
    reports_root_path = Path(reports_root)
    latest_plan_date, latest_plan_path = _latest_plan_date(reports_root_path)
    latest_selection_date, latest_selection_path = _latest_stock_selection_date(input_root_path)
    registry_current = _extract_registry_current(input_root_path)
    registry_version_id = str(registry_current.get("version_id") or "")
    latest_plan_payload = _try_read_json(Path(latest_plan_path)) if latest_plan_path else None
    latest_selection_payload = _try_read_json(Path(latest_selection_path)) if latest_selection_path else None
    latest_plan_selector_version_id = _extract_plan_stock_selection_version(latest_plan_payload)
    latest_selection_selector_version_id = _extract_stock_selection_version(latest_selection_payload)

    asset_specs = [
        ("trading_plan_offline_eval", input_root_path / "trading_plan_offline_eval_last.json", True),
        ("promotion_evidence", input_root_path / "promotion_evidence_last.json", True),
        ("profit_path_diagnostics", input_root_path / PROFIT_PATH_OUT_LAST_RELATIVE_PATH, True),
        ("trading_plan_brief", input_root_path / "trading_plan_brief_last.json", False),
        ("review_case_pack", input_root_path / "review" / "review_case_pack_last.json", False),
        ("team_seat_budget", input_root_path / "team_seat_budget_last.json", False),
    ]
    assets = [
        _asset_node(
            key=key,
            snapshot_path=snapshot_path,
            required=required,
            target_window_end=latest_plan_date,
        )
        for key, snapshot_path, required in asset_specs
    ]
    assets.insert(
        0,
        {
            "key": "latest_trading_plan",
            "required": True,
            "exists": bool(latest_plan_date),
            "status": (
                "missing_required"
                if not latest_plan_date
                else (
                    "stale_vs_registry"
                    if registry_version_id
                    and latest_plan_selector_version_id
                    and latest_plan_selector_version_id != registry_version_id
                    else "fresh"
                )
            ),
            "snapshot_path": latest_plan_path,
            "window_end": latest_plan_date,
            "generated_at": "",
            "target_window_end": latest_plan_date,
            "stock_selector_version_id": latest_plan_selector_version_id,
            "target_stock_selector_version_id": registry_version_id,
        },
    )
    assets.append(
        {
            "key": "latest_stock_selection",
            "required": bool(registry_version_id),
            "exists": bool(latest_selection_date),
            "status": (
                "missing_required"
                if registry_version_id and not latest_selection_date
                else (
                    "stale_vs_latest_plan"
                    if latest_plan_date and latest_selection_date and latest_selection_date < latest_plan_date
                    else (
                        "stale_vs_registry"
                        if registry_version_id
                        and latest_selection_selector_version_id
                        and latest_selection_selector_version_id != registry_version_id
                        else "fresh"
                    )
                )
            ),
            "snapshot_path": latest_selection_path,
            "window_end": latest_selection_date,
            "generated_at": "",
            "target_window_end": latest_plan_date,
            "stock_selector_version_id": latest_selection_selector_version_id,
            "target_stock_selector_version_id": registry_version_id,
        }
    )

    blockers = [
        f"{item['key']}_{item['status']}"
        for item in assets
        if str(item.get("status") or "") in BLOCKING_STATUSES
    ]
    required_blockers = [
        f"{item['key']}_{item['status']}"
        for item in assets
        if bool(item.get("required")) and str(item.get("status") or "") in BLOCKING_STATUSES
    ]
    status = "ok" if not required_blockers else "stale_required_evidence"
    next_action = _build_next_action(assets, latest_plan_date)
    post_adopt_freshness = _build_post_adopt_freshness(
        registry_current=registry_current,
        latest_plan_date=latest_plan_date,
        latest_selection_date=latest_selection_date,
        latest_plan_selector_version_id=latest_plan_selector_version_id,
        latest_selection_selector_version_id=latest_selection_selector_version_id,
    )
    out_last = output_root_path / "evaluation" / "evidence_chain_freshness_last.json"
    out_hist = output_root_path / "evaluation" / "evidence_chain_freshness_history"

    payload: JsonObject = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": status,
        "read_only": True,
        "behavior_changed": False,
        "input_root": input_root_path.as_posix(),
        "output_root": output_root_path.as_posix(),
        "reports_root": reports_root_path.as_posix(),
        "latest_plan_window_end": latest_plan_date,
        "latest_stock_selection_window_end": latest_selection_date,
        "latest_stock_selector_registry_version_id": registry_version_id,
        "latest_plan_stock_selector_version_id": latest_plan_selector_version_id,
        "latest_stock_selection_version_id": latest_selection_selector_version_id,
        "artifacts": {
            "last_path": out_last.as_posix(),
            "history_dir": out_hist.as_posix(),
        },
        "summary": {
            "headline": (
                "赚钱证据链窗口已对齐。"
                if status == "ok"
                else "赚钱证据链窗口未对齐；禁止据此判断最新 selector 上线后的真钱效果。"
            ),
            "required_blockers": required_blockers,
            "all_blockers": blockers,
            "next_refresh_action": next_action,
            "post_adopt_freshness_status": str(post_adopt_freshness.get("status") or ""),
        },
        "post_adopt_freshness": post_adopt_freshness,
        "assets": assets,
        "redlines": [
            "本报告只检查窗口新鲜度，不重算收益。",
            "本报告默认写 runtime_data/test，不覆盖正式 latest。",
            "offline_eval 未对齐最新计划前，不得宣称 post-adopt selector 已改善或未改善真钱主链。",
            "最新计划或选股快照未吃到当前 selector registry 前，不得宣称最新 selector adopt 已改善或未改善真钱主链。",
        ],
    }
    if write:
        _safe_write_json(out_last, payload)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist / f"{latest_plan_date or 'unknown'}__{stamp}.json", payload)
    return payload


__all__ = [
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_REPORTS_ROOT",
    "generate_evidence_chain_freshness_report",
]
