#!/usr/bin/env python3
"""
文件路径：tools/run_fair25d_local_intent_shadow_attribution.py
文件名：run_fair25d_local_intent_shadow_attribution.py
文件职责：基于已冻结 fair25d 证据，生成本地学习意图影子与正式计划的同源研究对照。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping
from pathlib import Path

from tools.diagnostics.build_local_intent_shadow_plan_sandbox import (
    build_local_intent_shadow_plan_sandbox,
)
from zservices.trading.offline_eval_history_source_policy import resolve_offline_eval_artifact_path
from zservices.trading.replay.index_service import resolve_replay_window_coverage_facts
from zservices.trading.trading_plan_offline_evaluation_service import (
    generate_paper_trading_last_report,
)

FORMAL_TRADERS = ("stable", "trend", "opportunistic", "explorer")


def bootstrap_fair25d_attribution_services() -> None:
    """Use the standard composition root before the offline evaluator reads market/calendar data."""
    from zinfra.di.bootstrap import get_container
    from zinfra.di.service_bootstrap import bootstrap_services

    bootstrap_services(get_container())


def _dict_or_empty(value: object) -> dict[str, object]:
    return dict(value) if isinstance(value, Mapping) else {}


def _read_json_dict(path: Path) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise RuntimeError(f"json_read_failed:{path.as_posix()}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"json_not_object:{path.as_posix()}")
    return dict(payload)


def _repo_path(raw_path: object) -> Path:
    text = str(raw_path or "").strip()
    if not text:
        raise RuntimeError("reference_path_missing")
    path = Path(text)
    if path.exists():
        return path
    if path.is_absolute() and path.parts[:2] == ("/", "app"):
        candidate = Path(*path.parts[2:])
        if candidate.exists():
            return candidate
    raise RuntimeError(f"reference_path_not_found:{text}")


def _safe_float(value: object) -> float | None:
    try:
        if not isinstance(value, (int, float, str)) or isinstance(value, bool):
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _metric_delta(left: object, right: object) -> float | None:
    left_value = _safe_float(left)
    right_value = _safe_float(right)
    return None if left_value is None or right_value is None else left_value - right_value


def _ensure_temp_root(path: Path) -> None:
    root = (Path.cwd() / "temp").resolve(strict=False)
    candidate = path.resolve(strict=False)
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise RuntimeError(f"sandbox_root_must_be_under_temp:{path.as_posix()}") from exc


def _extract_offline_eval_artifact(results: Mapping[str, object]) -> tuple[Path, dict[str, object]]:
    replay = _dict_or_empty(results.get("offline_eval_replay"))
    items = replay.get("items")
    if not isinstance(items, list) or len(items) != 1:
        raise RuntimeError("fair25d_offline_eval_item_missing_or_ambiguous")
    item = _dict_or_empty(items[0])
    artifacts = _dict_or_empty(item.get("artifacts"))
    path_text, report, view_result = resolve_offline_eval_artifact_path(artifacts, view="active")
    if str(view_result.get("status") or "") != "ok" or not path_text:
        raise RuntimeError("fair25d_offline_eval_artifact_missing")
    return Path(path_text), report


def _extract_plan_identity(
    *,
    plan: Mapping[str, object],
    trader: str,
) -> tuple[str, str]:
    metadata = _dict_or_empty(plan.get("plan_metadata"))
    selector = _dict_or_empty(metadata.get("stock_selection"))
    selector_id = str(selector.get("stock_selector_version_id") or "").strip()
    runtime = _dict_or_empty(metadata.get("rl_runtime"))
    incumbents = _dict_or_empty(runtime.get("incumbents_by_trader"))
    trader_row = _dict_or_empty(incumbents.get(trader))
    artifact_id = str(trader_row.get("artifact_id") or "").strip()
    if not selector_id or not artifact_id:
        raise RuntimeError(f"fair25d_plan_identity_missing:{trader}")
    return selector_id, artifact_id


def _formal_metrics(row: Mapping[str, object]) -> dict[str, object]:
    candidate = _dict_or_empty(row.get("candidate"))
    metrics = _dict_or_empty(candidate.get("metrics"))
    execution = _dict_or_empty(candidate.get("execution_diagnostics"))
    cash_utilization = _dict_or_empty(execution.get("cash_utilization"))
    return {
        "total_return": metrics.get("total_return"),
        "max_drawdown": metrics.get("max_drawdown"),
        "sharpe_ratio": metrics.get("sharpe_ratio"),
        "trade_count": metrics.get("trade_count"),
        "final_value": metrics.get("final_value"),
        "avg_invested_ratio": cash_utilization.get("avg_invested_ratio"),
        "avg_cash_ratio": cash_utilization.get("avg_cash_ratio"),
        "plan_coverage_ratio": row.get("plan_coverage_ratio"),
    }


def _local_intent_shadow_metrics(report: Mapping[str, object]) -> dict[str, object]:
    result = _dict_or_empty(report.get("result"))
    metrics = _dict_or_empty(result.get("metrics_basic"))
    execution = _dict_or_empty(result.get("execution_diagnostics"))
    cash_utilization = _dict_or_empty(execution.get("cash_utilization"))
    coverage = _dict_or_empty(execution.get("plan_coverage"))
    return {
        "total_return": metrics.get("total_return"),
        "max_drawdown": metrics.get("max_drawdown"),
        "sharpe_ratio": metrics.get("sharpe_ratio"),
        "trade_count": metrics.get("trade_count"),
        "final_value": metrics.get("final_value"),
        "avg_invested_ratio": cash_utilization.get("avg_invested_ratio"),
        "avg_cash_ratio": cash_utilization.get("avg_cash_ratio"),
        "plan_coverage_ratio": coverage.get("plan_coverage_ratio"),
    }


def _compare_metrics(
    *,
    local_intent_shadow: Mapping[str, object],
    formal: Mapping[str, object],
) -> dict[str, object]:
    return {
        "total_return_delta_local_intent_shadow_minus_formal": _metric_delta(
            local_intent_shadow.get("total_return"),
            formal.get("total_return"),
        ),
        "max_drawdown_delta_local_intent_shadow_minus_formal": _metric_delta(
            local_intent_shadow.get("max_drawdown"),
            formal.get("max_drawdown"),
        ),
        "sharpe_ratio_delta_local_intent_shadow_minus_formal": _metric_delta(
            local_intent_shadow.get("sharpe_ratio"),
            formal.get("sharpe_ratio"),
        ),
        "trade_count_delta_local_intent_shadow_minus_formal": _metric_delta(
            local_intent_shadow.get("trade_count"),
            formal.get("trade_count"),
        ),
        "avg_invested_ratio_delta_local_intent_shadow_minus_formal": _metric_delta(
            local_intent_shadow.get("avg_invested_ratio"),
            formal.get("avg_invested_ratio"),
        ),
    }


def _parse_traders(raw: str) -> list[str]:
    traders = [item.strip() for item in str(raw or "").split(",") if item.strip()]
    selected = list(FORMAL_TRADERS) if not traders else traders
    unknown = sorted(set(selected) - set(FORMAL_TRADERS))
    if unknown:
        raise RuntimeError("unsupported_trader_types:" + ",".join(unknown))
    return list(dict.fromkeys(selected))


def _extract_fair25d_window_days(*, offline: Mapping[str, object], traders: list[str]) -> tuple[str, str]:
    """Read the frozen evaluator window instead of inferring it from replay plan directories."""
    offline_results = _dict_or_empty(offline.get("results"))
    windows: set[tuple[str, str]] = set()
    for trader in traders:
        row = _dict_or_empty(offline_results.get(f"{trader}__25"))
        start = str(row.get("window_start") or "").strip()
        end = str(row.get("window_end") or "").strip()
        if not start or not end or start > end:
            raise RuntimeError(f"fair25d_offline_eval_window_missing:{trader}")
        windows.add((start, end))
    if len(windows) != 1:
        raise RuntimeError("fair25d_offline_eval_window_not_shared")
    return next(iter(windows))


def _validate_fair25d_plan_layout(
    *,
    all_plan_days: list[str],
    window_start: str,
    window_end: str,
    seed_path: Path,
    rolling_account: Mapping[str, object],
) -> tuple[list[str], int]:
    """Accept the frozen 25 execution-day account layout, including its optional seed-day plan."""
    plan_days = [day for day in all_plan_days if window_start <= day <= window_end]
    seed_day = seed_path.name.split("_account_snapshot", 1)[0]
    if len(plan_days) == 25:
        return plan_days, 25
    if len(plan_days) != 26 or not plan_days or plan_days[0] != seed_day:
        raise RuntimeError("fair25d_plan_days_must_be_25_execution_days")

    execution_days_raw = rolling_account.get("execution_days")
    if not isinstance(execution_days_raw, list):
        raise RuntimeError("fair25d_seed_plan_execution_days_missing")
    execution_days = [
        str(_dict_or_empty(item).get("execution_date") or "").strip()
        for item in execution_days_raw
        if isinstance(item, Mapping)
    ]
    execution_day_count = _safe_float(rolling_account.get("execution_day_count"))
    if (
        execution_day_count != 25.0
        or len(execution_days) != 25
        or execution_days != plan_days[1:]
    ):
        raise RuntimeError("fair25d_seed_plan_execution_days_invalid")
    return plan_days, 25


def _load_fair25d_reference(replay_path: Path, traders: list[str]) -> dict[str, object]:
    replay = _read_json_dict(replay_path)
    if str(replay.get("status") or "") != "ok":
        raise RuntimeError("fair25d_replay_not_ok")
    if str(replay.get("alignment_mode") or "") != "formal-current":
        raise RuntimeError("fair25d_alignment_mode_must_be_formal_current")
    results = _dict_or_empty(replay.get("results"))
    qualification = resolve_replay_window_coverage_facts(results)
    if str(qualification.get("status") or "") != "ok":
        raise RuntimeError("fair25d_qualification_not_ok")
    plan_root = _repo_path(results.get("effective_plan_root"))
    rolling = _dict_or_empty(_dict_or_empty(results.get("backfill")).get("rolling_research_account"))
    account_root = _repo_path(rolling.get("account_snapshot_root"))
    seed_path = _repo_path(rolling.get("seed_snapshot_path"))
    seed = _read_json_dict(seed_path)
    initial_cash = _safe_float(seed.get("cash"))
    initial_value = _safe_float(seed.get("current_portfolio_value"))
    if initial_cash != 200000.0 or initial_value != 200000.0:
        raise RuntimeError("fair25d_seed_must_be_200k")
    offline_path, offline = _extract_offline_eval_artifact(results)
    window_start, window_end = _extract_fair25d_window_days(offline=offline, traders=traders)
    all_plan_days = sorted(
        path.name for path in plan_root.iterdir() if path.is_dir() and (path / "trading_plan_stable.json").exists()
    )
    days, execution_day_count = _validate_fair25d_plan_layout(
        all_plan_days=all_plan_days,
        window_start=window_start,
        window_end=window_end,
        seed_path=seed_path,
        rolling_account=rolling,
    )
    seed_day = seed_path.name.split("_account_snapshot", 1)[0]
    outside_days = [day for day in all_plan_days if day not in days]
    if outside_days and outside_days != [seed_day]:
        raise RuntimeError("fair25d_plan_days_outside_frozen_window")
    if str(offline.get("window_end") or "") != window_end or days[0] != window_start or days[-1] != window_end:
        raise RuntimeError("fair25d_offline_eval_window_mismatch")
    current = _dict_or_empty(results.get("current_incumbents_snapshot"))
    selector_id = str(_dict_or_empty(current.get("stock_selector")).get("version_id") or "").strip()
    incumbent_rows = _dict_or_empty(_dict_or_empty(current.get("rl_incumbents")).get("by_trader"))
    if not selector_id:
        raise RuntimeError("fair25d_selector_identity_missing")
    for trader in traders:
        expected_artifact = str(_dict_or_empty(incumbent_rows.get(trader)).get("artifact_id") or "").strip()
        if not expected_artifact:
            raise RuntimeError(f"fair25d_rl_identity_missing:{trader}")
        for day in days:
            plan_path = plan_root / day / f"trading_plan_{trader}.json"
            plan = _read_json_dict(plan_path)
            actual_selector, actual_artifact = _extract_plan_identity(plan=plan, trader=trader)
            if actual_selector != selector_id or actual_artifact != expected_artifact:
                raise RuntimeError(f"fair25d_plan_identity_mismatch:{trader}:{day}")
        offline_row = _dict_or_empty(_dict_or_empty(offline.get("results")).get(f"{trader}__25"))
        evidence = _dict_or_empty(offline_row.get("effective_25d_evidence"))
        if str(evidence.get("status") or "") != "ok":
            raise RuntimeError(f"fair25d_evidence_not_ok:{trader}")
        if (
            "days_with_valid_decision" not in evidence
            or "valid_decision_ratio" not in evidence
            or _safe_float(evidence.get("days_with_valid_decision")) is None
            or _safe_float(evidence.get("valid_decision_ratio")) is None
        ):
            raise RuntimeError(f"fair25d_valid_decision_evidence_missing:{trader}")
    return {
        "replay_path": replay_path.as_posix(),
        "request_fingerprint": str(replay.get("request_fingerprint") or ""),
        "plan_root": plan_root.as_posix(),
        "account_snapshot_root": account_root.as_posix(),
        "seed_snapshot_path": seed_path.as_posix(),
        "offline_eval_path": offline_path.as_posix(),
        "window_start": window_start,
        "window_end": window_end,
        "plan_days": days,
        "execution_day_count": execution_day_count,
        "seed_plan_day": seed_day if outside_days else "",
        "selector_version_id": selector_id,
        "rl_artifact_id_by_trader": {
            trader: str(_dict_or_empty(incumbent_rows.get(trader)).get("artifact_id") or "")
            for trader in traders
        },
        "offline": offline,
    }


def generate_fair25d_local_intent_shadow_attribution(
    *,
    fair25d_replay_report: str | Path,
    sandbox_root: str | Path,
    traders: list[str] | None = None,
    capital_scope: str = "shared",
    write: bool = True,
) -> dict[str, object]:
    selected = list(FORMAL_TRADERS) if traders is None else _parse_traders(",".join(traders))
    replay_path = _repo_path(fair25d_replay_report)
    output_root = Path(sandbox_root)
    _ensure_temp_root(output_root)
    reference = _load_fair25d_reference(replay_path, selected)
    offline = _dict_or_empty(reference.pop("offline"))
    rows: dict[str, object] = {}
    plan_days_raw = reference.get("plan_days")
    if not isinstance(plan_days_raw, list) or not all(isinstance(day, str) for day in plan_days_raw):
        raise RuntimeError("fair25d_reference_plan_days_invalid")
    plan_days = list(plan_days_raw)
    for trader in selected:
        trader_root = output_root / "local_intent_shadow" / trader
        adapter = build_local_intent_shadow_plan_sandbox(
            source_plan_root=str(reference["plan_root"]),
            sandbox_plan_root=trader_root.as_posix(),
            start_date=str(reference["window_start"]),
            end_date=str(reference["window_end"]),
            source_trader_type=trader,
            capital_scope=capital_scope,
        )
        if _safe_float(_dict_or_empty(adapter.get("counts")).get("written")) != float(len(plan_days)):
            raise RuntimeError(f"local_intent_shadow_adapter_plan_coverage_invalid:{trader}")
        shadow_report = generate_paper_trading_last_report(
            plan_root=trader_root.as_posix(),
            trader_type="default",
            window_end=str(reference["window_end"]),
            horizon=25,
            retention_days=9999,
            apply_epoch_reset=False,
            initial_account_snapshot_path=str(reference["seed_snapshot_path"]),
            available_plan_days=plan_days,
            write=False,
        )
        if str(shadow_report.get("status") or "") not in {"ok", "partial_data"}:
            raise RuntimeError(f"local_intent_shadow_replay_failed:{trader}")
        formal_row = _dict_or_empty(_dict_or_empty(offline.get("results")).get(f"{trader}__25"))
        formal = _formal_metrics(formal_row)
        local_intent_shadow = _local_intent_shadow_metrics(shadow_report)
        rows[trader] = {
            "formal": formal,
            "local_intent_shadow": local_intent_shadow,
            "delta": _compare_metrics(
                local_intent_shadow=local_intent_shadow,
                formal=formal,
            ),
            "formal_metric_source": "fair25d_offline_eval_exact",
            "local_intent_shadow_metric_scope": (
                "same_frozen_plan_local_learning_intent_shadow_shared_capital"
                if capital_scope == "shared"
                else "same_frozen_plan_local_learning_intent_shadow_frozen_seat_cap"
            ),
            "local_intent_shadow_adapter": adapter,
        }
    output = {
        "schema_version": "fair25d_local_intent_shadow_attribution_v1",
        "status": "ok",
        "mode": "fair25d_local_intent_shadow_reference",
        "facts_only": True,
        "promotion_eligible": False,
        "weight_eligible": False,
        "reference": reference,
        "by_trader": rows,
        "governance": {
            "formal_is_page_comparable": True,
            "local_learning_intent_shadow_is_diagnostic_only": True,
            "is_rl_pre_downstream_attribution": False,
            "forbidden_uses": [
                "promotion",
                "capital_weight",
                "formal_current_replacement",
                "formal_downstream_loss_attribution",
            ],
            "capital_scope": capital_scope,
        },
    }
    if write:
        output_path = output_root / "fair25d_local_intent_shadow_attribution_last.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        output["artifacts"] = {"last": output_path.as_posix()}
    return output


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="fair25d 本地学习意图影子与正式计划同源归因")
    parser.add_argument("--fair25d-replay-report", required=True, help="已完成 fair25d replay 报告路径")
    parser.add_argument("--sandbox-root", required=True, help="temp/ 下的研究输出目录")
    parser.add_argument("--trader-types", default=",".join(FORMAL_TRADERS), help="逗号分隔 trader 列表")
    parser.add_argument(
        "--capital-scope",
        choices=("shared", "seat_cap"),
        default="shared",
        help="本地意图影子资金语义；仅 research-only。",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    bootstrap_fair25d_attribution_services()
    output = generate_fair25d_local_intent_shadow_attribution(
        fair25d_replay_report=str(args.fair25d_replay_report),
        sandbox_root=str(args.sandbox_root),
        traders=_parse_traders(str(args.trader_types)),
        capital_scope=str(args.capital_scope),
        write=True,
    )
    sys.stdout.write(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
