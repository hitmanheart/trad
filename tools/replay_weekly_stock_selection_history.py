#!/usr/bin/env python3
"""
文件路径：tools/replay_weekly_stock_selection_history.py
文件名：replay_weekly_stock_selection_history.py
文件职责：
- 为 fix-rl-1 的 A1-严格版（ReplayWeekly 证据）补齐 `每周 window_end` 的选股快照 SSOT：
  runtime_data/stock_selection_history/<as_of_date>_stock_selection_by_trader.json
  （人话：把历史每周的 `当时会选哪些票、分数多少` 落盘，后续才能稳定回放生成 trading_plan）
  - 也支持按 `每日 trading_day` 补齐（用于 DataQuality：提高计划覆盖率，避免离线评估因 coverage 过低而无效）。

关键约束（贴近赚钱，防 `偷看未来/挑窗口`）：
- 强制离线（禁止隐式下载）；缺数据会体现在失败统计里，避免 `悄悄用未来数据`。
- 以 trading calendar 为准：按 ISO week 聚合，选择每周 `最后一个交易日` 作为 window_end 快照日。
- 默认不覆盖已有快照（overwrite=off），避免误伤已验证过的历史事实。
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any


def _require_trading_days(value: object) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise TypeError("trading calendar must return list[str]")
    return list(value)


def _pick_weekly_window_ends_from_trading_days(trading_days: list[str]) -> list[str]:
    # Group by ISO week and pick the latest (last trading day) in each week.
    by_week: dict[tuple[int, int], list[str]] = {}
    for d in [str(x).strip() for x in (trading_days or []) if str(x).strip()]:
        try:
            dt = date.fromisoformat(d)
        except ValueError:
            continue
        iso = dt.isocalendar()
        by_week.setdefault((int(iso.year), int(iso.week)), []).append(d)

    out: list[str] = []
    for _k, ds in sorted(by_week.items(), key=lambda x: x[0]):
        out.append(sorted(ds)[-1])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start-day", required=True, help="Start day inclusive (YYYY-MM-DD)")
    ap.add_argument("--end-day", required=True, help="End day inclusive (YYYY-MM-DD)")
    ap.add_argument(
        "--granularity",
        default="weekly",
        choices=["weekly", "daily"],
        help="weekly=每周最后一个交易日；daily=范围内每个交易日都补齐（default: weekly）",
    )
    ap.add_argument(
        "--trader-types",
        default="stable,trend,opportunistic,explorer",
        help="Comma-separated trader types used to generate snapshots (default: stable,trend,opportunistic,explorer)",
    )
    ap.add_argument("--overwrite", action="store_true", help="Overwrite existing snapshot files (default: off)")
    ap.add_argument("--snapshot-out-dir", default="runtime_data/stock_selection_history", help="快照输出目录；research manifest 必须显式传隔离目录")
    ap.add_argument("--selector-manifest-path", default="", help="research-only 冻结 LGBM manifest；不得替换正式 registry")
    ap.add_argument("--candidate-generation-config-path", default="", help="research-only 候选配置 JSON；必须输出到隔离目录")
    ap.add_argument(
        "--max-candidates-by-trader-json",
        default="",
        help='research-only 候选上限 JSON，例如 {"trend":400}；仅允许 research-compare 隔离输出',
    )
    ap.add_argument("--dry-run", action="store_true", help="Only print weekly window_ends; do not write")
    ap.add_argument(
        "--alignment-mode",
        default="formal-current",
        choices=["formal-current", "historical-baseline", "research-compare"],
        help="默认按当前正式系统口径补快照；只有做历史归因时才允许 historical-baseline",
    )
    args = ap.parse_args()

    sd = date.fromisoformat(str(args.start_day).strip())
    ed = date.fromisoformat(str(args.end_day).strip())
    if ed < sd:
        raise SystemExit("end_day_must_be_gte_start_day")

    trader_types = [str(x).strip().lower() for x in str(args.trader_types or "").split(",") if str(x).strip()]
    trader_types = trader_types or ["stable"]

    # Standalone CLI must initialize the composition root before calendar readiness.
    from zinfra.di.bootstrap import get_container
    from zinfra.di.service_bootstrap import bootstrap_services

    bootstrap_services(get_container())

    # --- Calendar (offline) ---
    from zinfra.utils.offline_mode import enforce_offline_env
    from zservices.preflight.coverage_readiness.index_service import ensure_coverage_readiness

    with enforce_offline_env(reason="replay_weekly_stock_selection_history_calendar", enabled=True):
        trading_days = ensure_coverage_readiness(
            kind="trading_calendar",
            start_date=sd.isoformat(),
            end_date=ed.isoformat(),
            context={"tool": "replay_weekly_stock_selection_history", "start_day": sd.isoformat(), "end_day": ed.isoformat()},
        )

    calendar_days = _require_trading_days(trading_days)
    weekly_window_ends = _pick_weekly_window_ends_from_trading_days(calendar_days)
    if str(args.granularity) == "daily":
        picked = list(calendar_days)
    else:
        picked = list(weekly_window_ends)

    print(
        f"calendar_days={len(calendar_days)} picked_days={len(picked)} granularity={args.granularity} "
        f"range={sd.isoformat()}..{ed.isoformat()} overwrite={bool(args.overwrite)} alignment_mode={args.alignment_mode}"
    )
    for d in picked:
        print(f"as_of_date={d}")

    if bool(args.dry_run):
        return 0

    selector_config_override: dict[str, object] | None = None
    selector_version_id_override = ""
    manifest_raw = str(args.selector_manifest_path or "").strip()
    manifest_path = Path(manifest_raw) if manifest_raw else None
    snapshot_out_dir = Path(str(args.snapshot_out_dir or "").strip())
    candidate_generation_config_override: dict[str, object] | None = None
    max_candidates_by_trader: dict[str, int] | None = None
    candidate_config_raw = str(args.candidate_generation_config_path or "").strip()
    if candidate_config_raw:
        candidate_config_path = Path(candidate_config_raw)
        if snapshot_out_dir == Path("runtime_data/stock_selection_history") or not candidate_config_path.exists():
            raise SystemExit("research_candidate_generation_config_requires_existing_file_and_isolated_snapshot_out_dir")
        try:
            candidate_payload = json.loads(candidate_config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"research_candidate_generation_config_unreadable:{exc}") from exc
        if not isinstance(candidate_payload, dict) or not str(candidate_payload.get("config_version_id") or "").strip():
            raise SystemExit("research_candidate_generation_config_requires_version_id")
        candidate_generation_config_override = dict(candidate_payload)
    raw_candidate_limits = str(args.max_candidates_by_trader_json or "").strip()
    if raw_candidate_limits:
        if (
            snapshot_out_dir == Path("runtime_data/stock_selection_history")
            or str(args.alignment_mode) != "research-compare"
        ):
            raise SystemExit(
                "research_candidate_limits_require_research_compare_and_isolated_snapshot_out_dir"
            )
        try:
            parsed_candidate_limits = json.loads(raw_candidate_limits)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"research_candidate_limits_invalid_json:{exc}") from exc
        allowed_traders = {"stable", "trend", "opportunistic", "explorer"}
        if not isinstance(parsed_candidate_limits, dict) or not parsed_candidate_limits:
            raise SystemExit("research_candidate_limits_require_nonempty_object")
        normalized_limits: dict[str, int] = {}
        for raw_trader, raw_limit in parsed_candidate_limits.items():
            trader = str(raw_trader).strip().lower()
            if trader not in allowed_traders or isinstance(raw_limit, bool):
                raise SystemExit(f"research_candidate_limit_invalid:{trader or 'unknown'}")
            try:
                limit = int(raw_limit)
            except (TypeError, ValueError, OverflowError) as exc:
                raise SystemExit(f"research_candidate_limit_invalid:{trader}") from exc
            if limit <= 0 or limit > 1200:
                raise SystemExit(f"research_candidate_limit_invalid:{trader}")
            normalized_limits[trader] = int(limit)
        max_candidates_by_trader = normalized_limits
    if manifest_path is not None:
        if not manifest_path.exists() or snapshot_out_dir == Path("runtime_data/stock_selection_history"):
            raise SystemExit("research_selector_manifest_requires_existing_manifest_and_isolated_snapshot_out_dir")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"research_selector_manifest_unreadable:{exc}") from exc
        models = manifest.get("models") if isinstance(manifest, dict) else []
        paths = {
            str(row.get("trader_type")): str(row.get("model_path"))
            for row in models if isinstance(row, dict) and row.get("trader_type") and row.get("model_path")
        }
        missing_trader_paths = sorted(set(trader_types).difference(paths))
        missing_model_files = sorted(path for path in paths.values() if not Path(path).is_file())
        if not paths or missing_trader_paths or missing_model_files:
            raise SystemExit("research_selector_manifest_model_paths_missing")
        selector_config_override = {"lgbm_ranker_enabled": True, "lgbm_ranker_model_paths": paths}
        selector_version_id_override = str(manifest.get("version_id") or manifest.get("job_id") or "").strip()
        if not selector_version_id_override:
            raise SystemExit("research_selector_manifest_version_missing")

    # --- Snapshot replay (offline) ---
    from zservices.data.unified_symbol_service import get_unified_symbol_service
    from zservices.trading.team_gate_long_window_compare_service import _replay_stock_selection_history_for_days

    res: dict[str, Any] = _replay_stock_selection_history_for_days(
        trading_days=list(picked),
        trader_types=list(trader_types),
        snapshot_out_dir=snapshot_out_dir,
        overwrite=bool(args.overwrite),
        progress_path=None,
        symbol_service_provider=get_unified_symbol_service,
        selector_config_override=selector_config_override,
        selector_version_id_override=selector_version_id_override or None,
        candidate_generation_config_override=candidate_generation_config_override,
        max_candidates_by_trader=max_candidates_by_trader,
    )
    ok = bool(res.get("success", False))
    failed = int(res.get("failed_days") or 0)
    written = (res.get("written") or {}) if isinstance(res.get("written"), dict) else {}
    summary = {
        "tool": "replay_weekly_stock_selection_history",
        "alignment_mode": str(args.alignment_mode),
        "granularity": str(args.granularity),
        "picked_days": int(len(picked)),
        "success": bool(ok),
        "failed_days": int(failed),
        "written_sl": written.get("sl"),
        "max_candidates_by_trader": dict(max_candidates_by_trader or {}),
    }
    print("replay_done " + json.dumps(summary, ensure_ascii=False, sort_keys=True))
    if ok and failed == 0 and manifest_path is not None and selector_version_id_override:
        mismatched_dates: list[str] = []
        for as_of_date in picked:
            snapshot_path = snapshot_out_dir / f"{as_of_date}_stock_selection_by_trader.json"
            try:
                payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                mismatched_dates.append(str(as_of_date))
                continue
            if str(payload.get("stock_selector_version_id") or "") != selector_version_id_override:
                mismatched_dates.append(str(as_of_date))
        if mismatched_dates:
            print("research_selector_snapshot_version_mismatch dates=" + ",".join(mismatched_dates))
            return 2
    return 0 if ok and failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
