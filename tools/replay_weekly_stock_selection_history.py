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
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import (
    STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
)

_CANONICAL_TRADER_TYPES = ("stable", "trend", "opportunistic", "explorer")
_STYLE_FIT_METADATA_KEYS = (
    "style_fit_source_mode",
    "style_fit_shadow_version_id",
    "style_fit_shadow_label_version",
    "style_fit_shadow_artifact_path",
    "style_fit_shadow_trained_at",
    "style_fit_shadow_status",
)


def _stable_digest(payload: dict[str, object]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _file_identity(path: Path) -> dict[str, object]:
    if not path.is_file():
        raise SystemExit(f"research_identity_file_missing:{path.as_posix()}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "path": path.as_posix(),
        "sha256": digest,
        "size_bytes": int(path.stat().st_size),
    }


def _model_identities(
    *,
    model_paths: dict[str, str],
    required_traders: list[str],
) -> dict[str, object]:
    missing = sorted(set(required_traders).difference(model_paths))
    if missing:
        raise SystemExit("research_identity_model_paths_missing:" + ",".join(missing))
    return {
        trader: _file_identity(Path(model_paths[trader]))
        for trader in required_traders
    }


def _load_json_dict(path: Path, *, error_prefix: str) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"{error_prefix}_unreadable:{exc}") from exc
    if not isinstance(payload, dict):
        raise SystemExit(f"{error_prefix}_root_not_object")
    return {str(key): value for key, value in payload.items()}


def _style_fit_manifest_model_paths(
    manifest: dict[str, object],
    *,
    required_traders: list[str],
) -> dict[str, str]:
    raw_models = manifest.get("models")
    models = raw_models if isinstance(raw_models, list) else []
    paths = {
        str(row.get("trader_type") or "").strip().lower(): str(row.get("model_path") or "").strip()
        for row in models
        if isinstance(row, dict) and bool(row.get("success"))
    }
    missing = sorted(set(required_traders).difference(paths))
    missing_files = sorted(path for path in paths.values() if not Path(path).is_file())
    if missing or missing_files:
        raise SystemExit("research_style_fit_manifest_model_paths_missing")
    return paths


def _normalise_model_paths(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {
        str(trader).strip().lower(): str(path or "").strip()
        for trader, path in value.items()
        if str(trader).strip() and str(path or "").strip()
    }


def _require_selector_manifest_matches_registry(
    *,
    registry_current: dict[str, object],
    selector_manifest: dict[str, object],
    selector_version_id: str,
    selector_model_paths: dict[str, str],
    selector_market_env_bindings: dict[str, str],
) -> None:
    registry_version_id = str(registry_current.get("version_id") or "").strip()
    registry_config_raw = registry_current.get("config")
    registry_metadata_raw = registry_current.get("metadata")
    if not isinstance(registry_config_raw, dict) or not isinstance(registry_metadata_raw, dict):
        raise SystemExit("style_fit_experiment_current_selector_registry_missing")
    registry_config = {str(key): value for key, value in registry_config_raw.items()}
    registry_metadata = {str(key): value for key, value in registry_metadata_raw.items()}
    if registry_version_id != selector_version_id:
        raise SystemExit("style_fit_experiment_selector_manifest_version_mismatch")
    registry_model_paths = _normalise_model_paths(
        registry_config.get("lgbm_ranker_model_paths")
    )
    if registry_model_paths != selector_model_paths:
        raise SystemExit("style_fit_experiment_selector_manifest_model_paths_mismatch")
    registry_market_env_bindings = _normalise_model_paths(
        registry_config.get("lgbm_ranker_market_env_model_version_ids")
    )
    if registry_market_env_bindings != selector_market_env_bindings:
        raise SystemExit("style_fit_experiment_selector_manifest_market_env_mismatch")
    missing_metadata = [
        key
        for key in _STYLE_FIT_METADATA_KEYS
        if not str(registry_metadata.get(key) or "").strip()
        or not str(selector_manifest.get(key) or "").strip()
    ]
    if missing_metadata:
        raise SystemExit(
            "style_fit_experiment_selector_manifest_style_metadata_missing:"
            + ",".join(missing_metadata)
        )
    mismatched_metadata = [
        key
        for key in _STYLE_FIT_METADATA_KEYS
        if str(registry_metadata.get(key) or "").strip()
        != str(selector_manifest.get(key) or "").strip()
    ]
    if mismatched_metadata:
        raise SystemExit(
            "style_fit_experiment_selector_manifest_style_metadata_mismatch:"
            + ",".join(mismatched_metadata)
        )
    registry_design = str(
        registry_metadata.get("style_fit_shadow_design_version") or ""
    ).strip()
    manifest_design = str(
        selector_manifest.get("style_fit_shadow_design_version") or ""
    ).strip()
    if registry_design != manifest_design:
        raise SystemExit(
            "style_fit_experiment_selector_manifest_style_metadata_mismatch:"
            "style_fit_shadow_design_version"
        )


def _require_style_manifest_matches_metadata(
    *,
    manifest: dict[str, object],
    manifest_path: Path,
    metadata: dict[str, object],
    error_prefix: str,
) -> None:
    metadata_artifact_path = Path(
        str(metadata.get("style_fit_shadow_artifact_path") or "").strip()
    )
    if metadata_artifact_path.resolve() != manifest_path.resolve():
        raise SystemExit(f"{error_prefix}_artifact_path_mismatch")
    style_selector_version = str(manifest.get("selector_version_id") or "").strip()
    if not style_selector_version:
        raise SystemExit(f"{error_prefix}_selector_version_missing")
    manifest_design_version = str(manifest.get("design_version") or "").strip()
    manifest_version_id = str(
        manifest.get("style_fit_shadow_version_id") or ""
    ).strip()
    metadata_version_id = str(
        metadata.get("style_fit_shadow_version_id") or ""
    ).strip()
    if manifest_version_id:
        manifest_metadata_design = str(
            manifest.get("style_fit_shadow_design_version") or ""
        ).strip()
        metadata_design = str(
            metadata.get("style_fit_shadow_design_version") or ""
        ).strip()
        if (
            not manifest_design_version
            or manifest_metadata_design != manifest_design_version
            or metadata_design != manifest_design_version
        ):
            raise SystemExit(f"{error_prefix}_design_version_mismatch")
        if metadata_version_id != manifest_version_id:
            raise SystemExit(f"{error_prefix}_version_mismatch")
        if manifest_design_version == STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION:
            job_id = str(manifest.get("job_id") or "").strip()
            expected_version_id = (
                f"supervised_shadow::{manifest_design_version}::"
                f"{style_selector_version}::{job_id}"
            )
            if not job_id or manifest_version_id != expected_version_id:
                raise SystemExit(f"{error_prefix}_version_mismatch")
    elif manifest_design_version == "style_fit_shadow_supervised_v1":
        expected_version_id = f"supervised_shadow::{style_selector_version}"
        if metadata_version_id != expected_version_id:
            raise SystemExit(f"{error_prefix}_version_mismatch")
    else:
        raise SystemExit(f"{error_prefix}_explicit_version_id_missing")
    if str(manifest.get("source_mode") or "").strip() != str(
        metadata.get("style_fit_source_mode") or ""
    ).strip():
        raise SystemExit(f"{error_prefix}_source_mode_mismatch")
    if str(manifest.get("label_version") or "").strip() != str(
        metadata.get("style_fit_shadow_label_version") or ""
    ).strip():
        raise SystemExit(f"{error_prefix}_label_version_mismatch")
    trained_at = str(manifest.get("timestamp") or manifest.get("generated_at") or "").strip()
    if trained_at != str(metadata.get("style_fit_shadow_trained_at") or "").strip():
        raise SystemExit(f"{error_prefix}_trained_at_mismatch")


def _resolve_selector_market_env_bindings(
    manifest: dict[str, object],
    *,
    required_traders: list[str],
    explicit_json: str,
) -> dict[str, str]:
    raw_models = manifest.get("models")
    models = raw_models if isinstance(raw_models, list) else []
    rows_by_trader = {
        str(row.get("trader_type") or "").strip().lower(): row
        for row in models
        if isinstance(row, dict) and str(row.get("trader_type") or "").strip()
    }
    explicit_bindings: dict[str, str] = {}
    if explicit_json:
        try:
            parsed = json.loads(explicit_json)
        except json.JSONDecodeError as exc:
            raise SystemExit(
                f"research_selector_market_env_bindings_invalid_json:{exc}"
            ) from exc
        if not isinstance(parsed, dict) or not parsed:
            raise SystemExit("research_selector_market_env_bindings_require_nonempty_object")
        for raw_trader, raw_version_id in parsed.items():
            trader = str(raw_trader).strip().lower()
            version_id = str(raw_version_id or "").strip()
            if trader not in _CANONICAL_TRADER_TYPES or not version_id:
                raise SystemExit(
                    f"research_selector_market_env_binding_invalid:{trader or 'unknown'}"
                )
            explicit_bindings[trader] = version_id
        unrequested = sorted(set(explicit_bindings).difference(required_traders))
        if unrequested:
            raise SystemExit(
                "research_selector_market_env_bindings_unrequested_traders:"
                + ",".join(unrequested)
            )

    resolved: dict[str, str] = {}
    for trader in required_traders:
        row = rows_by_trader.get(trader, {})
        raw_feature_cols = row.get("effective_feature_cols")
        if not isinstance(raw_feature_cols, list):
            raw_feature_cols = row.get("feature_cols")
        if not isinstance(raw_feature_cols, list):
            raw_feature_cols = manifest.get("feature_cols")
        feature_cols = (
            [str(value).strip() for value in raw_feature_cols if str(value).strip()]
            if isinstance(raw_feature_cols, list)
            else []
        )
        uses_market_env = any(value.startswith("market_env_") for value in feature_cols)
        manifest_binding = str(row.get("market_env_model_version_id") or "").strip()
        explicit_binding = explicit_bindings.get(trader, "")
        if (
            manifest_binding
            and explicit_binding
            and manifest_binding != explicit_binding
        ):
            raise SystemExit(
                f"research_selector_market_env_binding_conflict:{trader}"
            )
        binding = manifest_binding or explicit_binding
        if uses_market_env and not binding:
            raise SystemExit(
                f"research_selector_market_env_binding_missing:{trader}"
            )
        if binding:
            resolved[trader] = binding
    return resolved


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
    ap.add_argument(
        "--selector-market-env-model-version-ids-json",
        default="",
        help="旧冻结 LGBM manifest 缺绑定时，显式提供逐席训练时 MarketEnv 版本 JSON",
    )
    ap.add_argument(
        "--style-fit-experiment-arm",
        default="",
        choices=["", "production_current", "research_challenger", "off"],
        help="research-only style-fit 三臂；仅允许 research-compare + 隔离目录",
    )
    ap.add_argument(
        "--style-fit-manifest-path",
        default="",
        help="production_current/research_challenger 的显式 style-fit manifest；不得写入或替换正式 registry",
    )
    ap.add_argument(
        "--style-fit-blend-weight",
        type=float,
        default=None,
        help="三臂混分权重；production_current/research_challenger 固定 0.10，off 固定 0",
    )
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
    if str(args.alignment_mode) == "formal-current" and any(
        (
            str(args.selector_manifest_path or "").strip(),
            str(args.candidate_generation_config_path or "").strip(),
            str(args.max_candidates_by_trader_json or "").strip(),
            str(args.style_fit_experiment_arm or "").strip(),
        )
    ):
        raise SystemExit(
            "formal_current_replay_forbids_research_overrides_use_research_compare"
        )

    selector_config_override: dict[str, object] | None = None
    selector_version_id_override = ""
    selector_manifest: dict[str, object] | None = None
    manifest_raw = str(args.selector_manifest_path or "").strip()
    manifest_path = Path(manifest_raw) if manifest_raw else None
    snapshot_out_dir = Path(str(args.snapshot_out_dir or "").strip())
    if (
        str(args.alignment_mode) != "formal-current"
        and snapshot_out_dir.resolve()
        == Path("runtime_data/stock_selection_history").resolve()
    ):
        raise SystemExit(
            "non_formal_selector_replay_requires_isolated_snapshot_out_dir"
        )
    candidate_generation_config_override: dict[str, object] | None = None
    max_candidates_by_trader: dict[str, int] | None = None
    style_fit_shadow_metadata_override: dict[str, object] | None = None
    style_fit_formal_blend_weight_override: float | None = None
    replay_request_identity: dict[str, object] | None = None
    selector_market_env_bindings: dict[str, str] = {}
    selector_manifest_identity: dict[str, object] | None = None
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
        if snapshot_out_dir == Path("runtime_data/stock_selection_history") or str(args.alignment_mode) != "research-compare":
            raise SystemExit("research_candidate_limits_require_research_compare_and_isolated_snapshot_out_dir")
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
        selector_manifest = (
            {str(key): value for key, value in manifest.items()}
            if isinstance(manifest, dict)
            else None
        )
        if selector_manifest is None:
            raise SystemExit("research_selector_manifest_root_not_object")
        raw_models = selector_manifest.get("models")
        models = raw_models if isinstance(raw_models, list) else []
        paths = {str(row.get("trader_type")): str(row.get("model_path")) for row in models if isinstance(row, dict) and row.get("trader_type") and row.get("model_path")}
        missing_trader_paths = sorted(set(trader_types).difference(paths))
        missing_model_files = sorted(path for path in paths.values() if not Path(path).is_file())
        if not paths or missing_trader_paths or missing_model_files:
            raise SystemExit("research_selector_manifest_model_paths_missing")
        selector_market_env_bindings = _resolve_selector_market_env_bindings(
            selector_manifest,
            required_traders=list(trader_types),
            explicit_json=str(
                args.selector_market_env_model_version_ids_json or ""
            ).strip(),
        )
        selector_config_override = {
            "lgbm_ranker_enabled": True,
            "lgbm_ranker_model_paths": paths,
            **(
                {
                    "lgbm_ranker_market_env_model_version_ids": dict(
                        selector_market_env_bindings
                    )
                }
                if selector_market_env_bindings
                else {}
            ),
        }
        selector_version_id_override = str(
            selector_manifest.get("version_id") or selector_manifest.get("job_id") or ""
        ).strip()
        if not selector_version_id_override:
            raise SystemExit("research_selector_manifest_version_missing")
        selector_manifest_identity = _file_identity(manifest_path)
        replay_request_identity = {
            "schema_version": "selector_manifest_replay_identity_v1",
            "alignment_mode": str(args.alignment_mode),
            "trader_types": list(trader_types),
            "selector_version_id": selector_version_id_override,
            "selector_manifest": selector_manifest_identity,
            "selector_config_digest": _stable_digest(
                dict(selector_config_override)
            ),
            "lgbm_models": _model_identities(
                model_paths=paths,
                required_traders=list(trader_types),
            ),
            "selector_market_env_model_version_ids": dict(
                selector_market_env_bindings
            ),
        }
    elif str(args.selector_market_env_model_version_ids_json or "").strip():
        raise SystemExit("research_selector_market_env_bindings_require_selector_manifest")

    # formal-current must always bind to the live per-seat registry when no
    # explicit research manifest is supplied.  Previously this left the
    # override empty, allowing downstream code to fall back to stale mixed
    # snapshots (or fail with an opaque identity mismatch).  The registry is
    # the sole source of truth for the four seat model paths and bindings.
    if str(args.alignment_mode) == "formal-current" and selector_config_override is None:
        from zservices.trading.stock_selector_config_registry import (
            get_stock_selector_config_registry,
        )

        current = get_stock_selector_config_registry(bootstrap=False).get_current("global") or {}
        current_config = current.get("config") if isinstance(current, dict) else None
        if not isinstance(current_config, dict):
            raise SystemExit("formal_current_selector_registry_missing")
        paths = _normalise_model_paths(current_config.get("lgbm_ranker_model_paths"))
        missing = sorted(set(trader_types).difference(paths))
        missing_files = sorted(path for path in paths.values() if not Path(path).is_file())
        if missing or missing_files:
            raise SystemExit("formal_current_selector_registry_model_paths_missing")
        selector_config_override = dict(current_config)
        selector_version_id_override = str(current.get("version_id") or "").strip()
        if not selector_version_id_override:
            raise SystemExit("formal_current_selector_registry_version_missing")
        selector_market_env_bindings = _normalise_model_paths(
            current_config.get("lgbm_ranker_market_env_model_version_ids")
        )
        replay_request_identity = {
            "schema_version": "selector_registry_replay_identity_v1",
            "alignment_mode": "formal-current",
            "trader_types": list(trader_types),
            "selector_version_id": selector_version_id_override,
            "selector_registry": "runtime_data/stock_selector_registry__global.json",
            "selector_config_digest": _stable_digest(dict(selector_config_override)),
            "selector_model_paths": dict(paths),
            "selector_market_env_model_version_ids": dict(selector_market_env_bindings),
        }

    style_fit_arm = str(args.style_fit_experiment_arm or "").strip()
    style_fit_manifest_raw = str(args.style_fit_manifest_path or "").strip()
    if style_fit_manifest_raw and not style_fit_arm:
        raise SystemExit("style_fit_manifest_requires_experiment_arm")
    if args.style_fit_blend_weight is not None and not style_fit_arm:
        raise SystemExit("style_fit_blend_weight_requires_experiment_arm")
    if style_fit_arm:
        if str(args.alignment_mode) != "research-compare":
            raise SystemExit("style_fit_experiment_requires_research_compare")
        if snapshot_out_dir.resolve() == Path("runtime_data/stock_selection_history").resolve():
            raise SystemExit("style_fit_experiment_requires_isolated_snapshot_out_dir")
        if set(trader_types) != set(_CANONICAL_TRADER_TYPES) or len(trader_types) != len(_CANONICAL_TRADER_TYPES):
            raise SystemExit("style_fit_experiment_requires_four_canonical_traders")

        expected_weight = 0.0 if style_fit_arm == "off" else 0.10
        requested_weight = (
            float(args.style_fit_blend_weight)
            if args.style_fit_blend_weight is not None
            else expected_weight
        )
        if abs(requested_weight - expected_weight) > 1e-12:
            raise SystemExit("style_fit_experiment_arm_weight_mismatch")
        if style_fit_arm == "research_challenger" and not style_fit_manifest_raw:
            raise SystemExit("research_challenger_requires_style_fit_manifest")
        if style_fit_arm == "production_current" and not style_fit_manifest_raw:
            raise SystemExit("production_current_requires_style_fit_manifest")
        if style_fit_arm == "off" and style_fit_manifest_raw:
            raise SystemExit("style_fit_manifest_not_allowed_for_off")

        from zservices.trading.stock_selector_config_registry import (
            get_stock_selector_config_registry,
        )

        registry = get_stock_selector_config_registry(bootstrap=False)
        current = registry.get_current("global") or {}
        current_config = current.get("config") if isinstance(current, dict) else None
        current_metadata = current.get("metadata") if isinstance(current, dict) else None
        if not isinstance(current_config, dict) or not isinstance(current_metadata, dict):
            raise SystemExit("style_fit_experiment_current_selector_registry_missing")
        registry_version_id = str(current.get("version_id") or "").strip()
        registry_model_paths = _normalise_model_paths(
            current_config.get("lgbm_ranker_model_paths")
        )
        registry_market_env_bindings = _normalise_model_paths(
            current_config.get("lgbm_ranker_market_env_model_version_ids")
        )
        if not registry_version_id:
            raise SystemExit("style_fit_experiment_selector_version_missing")
        if set(registry_model_paths) != set(_CANONICAL_TRADER_TYPES):
            raise SystemExit("style_fit_experiment_lgbm_model_paths_missing")
        if set(registry_market_env_bindings) != set(_CANONICAL_TRADER_TYPES):
            raise SystemExit("style_fit_experiment_market_env_bindings_missing")
        if selector_manifest is not None:
            if selector_config_override is None:
                raise SystemExit("style_fit_experiment_selector_manifest_config_missing")
            selector_model_paths = _normalise_model_paths(
                selector_config_override.get("lgbm_ranker_model_paths")
            )
            _require_selector_manifest_matches_registry(
                registry_current={str(key): value for key, value in current.items()},
                selector_manifest=selector_manifest,
                selector_version_id=selector_version_id_override,
                selector_model_paths=selector_model_paths,
                selector_market_env_bindings=selector_market_env_bindings,
            )
        selector_config_override = dict(current_config)
        selector_version_id_override = registry_version_id
        selector_market_env_bindings = dict(registry_market_env_bindings)
        if candidate_generation_config_override is None:
            from zservices.trading.candidate_generation_config.index_service import (
                load_effective_candidate_generation_config_readonly,
            )

            candidate_config, candidate_config_version_id = (
                load_effective_candidate_generation_config_readonly({}, env_tag="global")
            )
            if not isinstance(candidate_config, dict) or not str(
                candidate_config_version_id or ""
            ).strip():
                raise SystemExit("style_fit_experiment_candidate_generation_config_missing")
            candidate_generation_config_override = dict(candidate_config)
            candidate_generation_config_override["config_version_id"] = str(
                candidate_config_version_id
            )

        if style_fit_arm == "production_current":
            missing_metadata = [
                key
                for key in _STYLE_FIT_METADATA_KEYS
                if not str(current_metadata.get(key) or "").strip()
            ]
            if missing_metadata:
                raise SystemExit(
                    "production_current_style_metadata_missing:"
                    + ",".join(missing_metadata)
                )
            style_fit_shadow_metadata_override = {
                key: current_metadata[key] for key in _STYLE_FIT_METADATA_KEYS
            }
            production_design_version = str(
                current_metadata.get("style_fit_shadow_design_version") or ""
            ).strip()
            if production_design_version:
                style_fit_shadow_metadata_override[
                    "style_fit_shadow_design_version"
                ] = production_design_version
            style_manifest_path = Path(style_fit_manifest_raw)
            style_manifest = _load_json_dict(
                style_manifest_path,
                error_prefix="production_current_style_fit_manifest",
            )
            _require_style_manifest_matches_metadata(
                manifest=style_manifest,
                manifest_path=style_manifest_path,
                metadata=style_fit_shadow_metadata_override,
                error_prefix="production_current_style_fit",
            )
        elif style_fit_arm == "research_challenger":
            style_manifest_path = Path(style_fit_manifest_raw)
            style_manifest = _load_json_dict(
                style_manifest_path,
                error_prefix="research_style_fit_manifest",
            )
            if str(style_manifest.get("design_version") or "").strip() != (
                STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION
            ):
                raise SystemExit(
                    "research_challenger_requires_current_style_fit_design_version"
                )
            missing_metadata = [
                key for key in _STYLE_FIT_METADATA_KEYS if not str(style_manifest.get(key) or "").strip()
            ]
            if missing_metadata:
                raise SystemExit(
                    "research_style_fit_manifest_metadata_missing:" + ",".join(missing_metadata)
                )
            style_fit_shadow_metadata_override = {
                key: style_manifest[key]
                for key in _STYLE_FIT_METADATA_KEYS
            }
            challenger_design_version = str(
                style_manifest.get("style_fit_shadow_design_version") or ""
            ).strip()
            if challenger_design_version:
                style_fit_shadow_metadata_override[
                    "style_fit_shadow_design_version"
                ] = challenger_design_version
            style_selector_version = str(style_manifest.get("selector_version_id") or "").strip()
            if style_selector_version != selector_version_id_override:
                raise SystemExit("research_challenger_selector_version_mismatch")
            if selector_manifest is not None and manifest_path is not None:
                style_selector_manifest_raw = str(
                    style_manifest.get("selector_manifest_path") or ""
                ).strip()
                if not style_selector_manifest_raw or (
                    Path(style_selector_manifest_raw).resolve() != manifest_path.resolve()
                ):
                    raise SystemExit(
                        "research_challenger_selector_manifest_path_mismatch"
                    )
            _require_style_manifest_matches_metadata(
                manifest=style_manifest,
                manifest_path=style_manifest_path,
                metadata=style_fit_shadow_metadata_override,
                error_prefix="research_challenger_style_fit",
            )
            active_style_raw = str(
                current_metadata.get("style_fit_shadow_artifact_path") or ""
            ).strip()
            if not active_style_raw:
                raise SystemExit(
                    "research_challenger_current_style_fit_identity_missing"
                )
            if Path(active_style_raw).resolve() == style_manifest_path.resolve():
                raise SystemExit(
                    "research_challenger_requires_isolated_style_fit_manifest"
                )
        else:
            missing_metadata = [
                key for key in _STYLE_FIT_METADATA_KEYS if not str(current_metadata.get(key) or "").strip()
            ]
            if missing_metadata:
                raise SystemExit(
                    "current_style_fit_registry_metadata_missing:" + ",".join(missing_metadata)
                )
            style_fit_shadow_metadata_override = {
                key: current_metadata[key]
                for key in _STYLE_FIT_METADATA_KEYS
            }
            current_design_version = str(
                current_metadata.get("style_fit_shadow_design_version") or ""
            ).strip()
            if current_design_version:
                style_fit_shadow_metadata_override[
                    "style_fit_shadow_design_version"
                ] = current_design_version
            style_manifest_path = Path(
                str(style_fit_shadow_metadata_override["style_fit_shadow_artifact_path"])
            )
            style_manifest = _load_json_dict(
                style_manifest_path,
                error_prefix="current_style_fit_manifest",
            )

        style_model_paths = _style_fit_manifest_model_paths(
            style_manifest,
            required_traders=list(_CANONICAL_TRADER_TYPES),
        )
        raw_lgbm_paths = selector_config_override.get("lgbm_ranker_model_paths")
        if not isinstance(raw_lgbm_paths, dict):
            raise SystemExit("style_fit_experiment_lgbm_model_paths_missing")
        lgbm_model_paths = {
            str(trader).strip().lower(): str(path or "").strip()
            for trader, path in raw_lgbm_paths.items()
            if str(path or "").strip()
        }
        style_fit_formal_blend_weight_override = float(requested_weight)
        replay_request_identity = {
            "schema_version": "style_fit_selector_replay_identity_v3",
            "alignment_mode": "research-compare",
            "experiment_arm": style_fit_arm,
            "trader_types": list(_CANONICAL_TRADER_TYPES),
            "selector_version_id": selector_version_id_override,
            "selector_manifest": selector_manifest_identity,
            "selector_config_digest": _stable_digest(dict(selector_config_override)),
            "selector_market_env_model_version_ids": dict(
                selector_market_env_bindings
            ),
            "lgbm_models": _model_identities(
                model_paths=lgbm_model_paths,
                required_traders=list(_CANONICAL_TRADER_TYPES),
            ),
            "style_fit_manifest": _file_identity(style_manifest_path),
            "style_fit_version_id": str(
                style_fit_shadow_metadata_override.get("style_fit_shadow_version_id") or ""
            ),
            "style_fit_shadow_metadata_digest": _stable_digest(
                style_fit_shadow_metadata_override
            ),
            "style_fit_models": _model_identities(
                model_paths=style_model_paths,
                required_traders=list(_CANONICAL_TRADER_TYPES),
            ),
            "style_fit_formal_blend_weight": float(requested_weight),
            "candidate_generation_config_digest": _stable_digest(
                candidate_generation_config_override
            ),
            "max_candidates_by_trader": dict(max_candidates_by_trader or {}),
        }

    # --- Snapshot replay (offline) ---
    from config.path_manager import get_path_manager
    from zservices.data.unified_symbol_service import get_unified_symbol_service
    from zservices.trading.replay.index_service import (
        build_formal_current_replay_request_identity,
        build_stock_selection_replay_runtime_inputs_identity,
        calculate_stock_selection_replay_fingerprint,
        replay_stock_selection_history_for_days,
    )

    unified_root = Path(get_path_manager().get_data_dir())
    alignment_mode = str(args.alignment_mode)
    if alignment_mode in {"formal-current", "research-compare"}:
        base_identity = build_formal_current_replay_request_identity(
            trading_days=list(picked),
            trader_types=list(trader_types),
            unified_root=unified_root,
        )
        if alignment_mode == "formal-current":
            replay_request_identity = base_identity
        else:
            research_identity = dict(replay_request_identity or {})
            replay_request_identity = {
                **base_identity,
                **research_identity,
                "alignment_mode": "research-compare",
                "apply_formal_score_return_blend": False,
                "trading_days": sorted({str(day) for day in picked}),
                "trader_types": list(trader_types),
                **(
                    {
                        "candidate_generation_config_digest": _stable_digest(
                            candidate_generation_config_override
                        )
                    }
                    if candidate_generation_config_override is not None
                    else {}
                ),
                "max_candidates_by_trader": dict(max_candidates_by_trader or {}),
            }
            raw_market_env_bindings = replay_request_identity.get(
                "selector_market_env_model_version_ids"
            )
            market_env_bindings = (
                raw_market_env_bindings
                if isinstance(raw_market_env_bindings, dict)
                else {}
            )
            runtime_inputs = build_stock_selection_replay_runtime_inputs_identity(
                trading_days=list(picked),
                market_env_bindings=market_env_bindings,
                apply_formal_score_return_blend=False,
            )
            replay_request_identity["runtime_inputs"] = runtime_inputs
            replay_request_identity["runtime_inputs_digest"] = calculate_stock_selection_replay_fingerprint(
                runtime_inputs
            )

    res: dict[str, Any] = replay_stock_selection_history_for_days(
        trading_days=list(picked),
        trader_types=list(trader_types),
        snapshot_out_dir=snapshot_out_dir,
        overwrite=bool(args.overwrite),
        progress_path=(
            snapshot_out_dir / "progress.json"
            if replay_request_identity
            else None
        ),
        symbol_service_provider=get_unified_symbol_service,
        selector_config_override=selector_config_override,
        selector_version_id_override=selector_version_id_override or None,
        candidate_generation_config_override=candidate_generation_config_override,
        max_candidates_by_trader=max_candidates_by_trader,
        style_fit_shadow_metadata_override=style_fit_shadow_metadata_override,
        style_fit_formal_blend_weight_override=style_fit_formal_blend_weight_override,
        replay_request_identity=replay_request_identity,
        stage_input_fingerprint=(
            calculate_stock_selection_replay_fingerprint(replay_request_identity)
            if isinstance(replay_request_identity, dict)
            else None
        ),
        apply_formal_score_return_blend=str(args.alignment_mode) == "formal-current",
        replay_unified_root=unified_root,
    )
    if str(args.alignment_mode) == "formal-current":
        post_run_identity = build_formal_current_replay_request_identity(
            trading_days=list(picked),
            trader_types=list(trader_types),
            unified_root=unified_root,
        )
        if calculate_stock_selection_replay_fingerprint(post_run_identity) != calculate_stock_selection_replay_fingerprint(
            replay_request_identity or {}
        ):
            raise SystemExit("formal_current_replay_inputs_changed_during_run")
    ok = bool(res.get("success", False))
    failed = int(res.get("failed_days") or 0)
    raw_written = res.get("written")
    written = dict(raw_written) if isinstance(raw_written, dict) else {}
    raw_attribution_qualification = res.get("attribution_qualification")
    attribution_qualification = (
        dict(raw_attribution_qualification)
        if isinstance(raw_attribution_qualification, dict)
        else {}
    )
    summary = {
        "tool": "replay_weekly_stock_selection_history",
        "alignment_mode": str(args.alignment_mode),
        "granularity": str(args.granularity),
        "picked_days": int(len(picked)),
        "success": bool(ok),
        "failed_days": int(failed),
        "written_sl": written.get("sl"),
        "max_candidates_by_trader": dict(max_candidates_by_trader or {}),
        "style_fit_experiment_arm": style_fit_arm,
        "replay_request_fingerprint": str(res.get("replay_request_fingerprint") or ""),
        "attribution_qualification": str(
            attribution_qualification.get("status") or "do_not_attribute"
        ),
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
