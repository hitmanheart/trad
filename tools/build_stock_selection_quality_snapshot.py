"""
文件路径：tools/build_stock_selection_quality_snapshot.py
文件名：build_stock_selection_quality_snapshot.py
文件职责：
- 统一生成 `ICIR / 选股质量` 快照的正式 CLI 入口；
- 支持正式 selector live history、`training_manifest` 与冻结 selector 快照三种来源；
- 统一落盘到 `runtime_data/stock_selection_quality_history/`，并可选择是否刷新 latest。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import config.path_manager as _path_manager


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生成 ICIR / 选股质量快照（正式入口）")
    parser.add_argument(
        "--source",
        default="stock_selection_history_live",
        choices=("stock_selection_history_live", "training_manifest", "frozen_selector_snapshot"),
        help="快照来源：正式 selector TopK 历史、训练 manifest，或仅 history-only 的冻结 selector TopK 后验。",
    )
    parser.add_argument("--as-of-date", default="", help="可选：截至日期（YYYY-MM-DD）")
    parser.add_argument(
        "--selector-version-id",
        default="",
        help=(
            "stock_selection_history_live 或 frozen_selector_snapshot 使用：指定 selector 版本；"
            "正式 current 可省略；冻结快照当前只接受与 registry current 一致的版本。"
        ),
    )
    parser.add_argument(
        "--frozen-selector-snapshot-root",
        default="",
        help="仅 frozen_selector_snapshot 使用：formal-current fair25d 的冻结 selector 快照根目录。",
    )
    parser.add_argument(
        "--recent-mature-signal-days",
        type=int,
        default=20,
        help="stock_selection_history_live 和 frozen_selector_snapshot 使用：每个 trader 最近成熟信号日数量；0 表示不截断。",
    )
    parser.add_argument(
        "--short-mature-signal-days",
        type=int,
        default=12,
        help="仅 stock_selection_history_live 使用：同时嵌入的短窗成熟信号日数量；0 表示不生成短窗。",
    )
    parser.add_argument("--manifest-path", default="", help="仅 training_manifest 使用：指定 manifest 路径")
    parser.add_argument(
        "--trader-types",
        default="",
        help=(
            "可选：逗号分隔，只生成指定 trader；training_manifest 可用；"
            "stock_selection_history_live 正式快照固定四席，不能用子集刷新；"
            "frozen_selector_snapshot 仅 history-only 可用。"
        ),
    )
    parser.add_argument("--topk", type=int, default=10, help="TopK 统计口径")
    parser.add_argument("--job-id", default="", help="可选：自定义 quality_run_id")
    parser.add_argument(
        "--history-only",
        action="store_true",
        help="只写质量 history，不覆盖质量快照或派生读板的任何 latest 文件",
    )
    return parser


def _split_csv(text: str) -> list[str]:
    return [item.strip().lower() for item in str(text or "").split(",") if item.strip()]


def _resolve_current_selector_lineage(runtime_dir: Path) -> tuple[str, dict[str, int], dict[str, str]]:
    from share.utils.stock_selection_supervised_features import resolve_ranker_label_maturity_horizon_days

    def _resolve_manifest_path(raw_path: object) -> Path | None:
        manifest_text = str(raw_path or "").strip().replace("\\", "/")
        if not manifest_text:
            return None
        if manifest_text.startswith("/app/"):
            manifest_text = manifest_text[len("/app/") :]
        manifest_path = Path(manifest_text)
        if not manifest_path.is_absolute() and not manifest_path.exists():
            repo_relative = runtime_dir.parent / manifest_path
            if repo_relative.exists():
                manifest_path = repo_relative
        return manifest_path

    def _merge_manifest_horizons(
        *,
        manifest_path: Path | None,
        horizons: dict[str, int],
        label_versions: dict[str, str],
        trader_filter: str = "",
    ) -> None:
        if manifest_path is None or not manifest_path.exists():
            return
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        models = manifest.get("models") if isinstance(manifest, dict) else []
        if not isinstance(models, list):
            return
        for model in models:
            if not isinstance(model, dict):
                continue
            trader = str(model.get("trader_type") or "").strip().lower()
            if not trader or (trader_filter and trader != trader_filter):
                continue
            horizon = model.get("horizon_days")
            if isinstance(horizon, int | float) and int(horizon) > 0:
                horizons[trader] = resolve_ranker_label_maturity_horizon_days(
                    label_family=str(model.get("label_family") or ""),
                    fallback_horizon_days=int(horizon),
                )
            label_version = str(model.get("label_version") or "").strip()
            if label_version:
                label_versions[trader] = label_version

    registry_path = runtime_dir / "stock_selector_registry__global.json"
    if not registry_path.exists():
        return "", {}, {}
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    current = registry.get("current") if isinstance(registry, dict) else None
    if not isinstance(current, dict):
        return "", {}, {}
    version_id = str(current.get("version_id") or "").strip()
    metadata = current.get("metadata")
    manifest_raw = metadata.get("manifest_path") if isinstance(metadata, dict) else ""
    horizons: dict[str, int] = {}
    label_versions: dict[str, str] = {}
    _merge_manifest_horizons(
        manifest_path=_resolve_manifest_path(manifest_raw),
        horizons=horizons,
        label_versions=label_versions,
    )
    manifest_paths_by_trader = metadata.get("manifest_path_by_trader") if isinstance(metadata, dict) else None
    if isinstance(manifest_paths_by_trader, dict):
        for trader_raw, trader_manifest_raw in manifest_paths_by_trader.items():
            trader = str(trader_raw or "").strip().lower()
            if not trader:
                continue
            _merge_manifest_horizons(
                manifest_path=_resolve_manifest_path(trader_manifest_raw),
                horizons=horizons,
                label_versions=label_versions,
                trader_filter=trader,
            )
    return version_id, horizons, label_versions


def main() -> int:
    args = _build_parser().parse_args()

    from zservices.training.stock_selection_factor_governance_service import (
        generate_stock_selection_factor_governance,
    )
    from zservices.training.stock_selection_quality_regime_slice_service import (
        generate_stock_selection_quality_regime_slice,
    )
    from zservices.training.stock_selection_quality_service import (
        build_stock_selection_quality_snapshot_from_frozen_selector_snapshots,
        build_stock_selection_quality_snapshot_from_live_selector_history,
        build_stock_selection_quality_snapshot_from_training_manifest,
        build_trader_quality_manifest_summary,
        persist_stock_selection_quality_snapshot,
    )
    from zservices.training.stock_selection_quality_weekly_rollup_service import (
        generate_stock_selection_quality_weekly_rollup,
    )

    pm = _path_manager.get_path_manager()
    runtime_dir = Path(pm.get_runtime_dir())
    source = str(args.source or "").strip()
    job_id = str(args.job_id or "").strip()
    requested_traders = _split_csv(args.trader_types)

    if source == "stock_selection_history_live" and requested_traders:
        raise RuntimeError(
            "stock_selection_history_live_requires_all_four_traders;"
            " use training_manifest or frozen_selector_snapshot for trader-scoped history-only diagnostics"
        )

    if source == "stock_selection_history_live":
        current_selector_version, mature_horizons, label_versions = _resolve_current_selector_lineage(runtime_dir)
        requested_selector_version = str(args.selector_version_id or current_selector_version).strip()
        if not requested_selector_version:
            raise RuntimeError("stock_selection_history_live_requires_current_selector_version")
        snapshot = build_stock_selection_quality_snapshot_from_live_selector_history(
            runtime_dir=runtime_dir,
            as_of_date=(args.as_of_date or None),
            selector_version_id=requested_selector_version,
            mature_horizon_days_by_trader=mature_horizons,
            expected_label_versions_by_trader=label_versions,
            recent_mature_signal_days=int(args.recent_mature_signal_days),
            topk=int(args.topk),
            quality_run_id=(job_id or "stock_selection_history_live_scores"),
        )
        short_window_days = max(0, int(args.short_mature_signal_days))
        if short_window_days > 0:
            short_snapshot = build_stock_selection_quality_snapshot_from_live_selector_history(
                runtime_dir=runtime_dir,
                as_of_date=(args.as_of_date or None),
                selector_version_id=requested_selector_version,
                mature_horizon_days_by_trader=mature_horizons,
                expected_label_versions_by_trader=label_versions,
                recent_mature_signal_days=short_window_days,
                topk=int(args.topk),
                quality_run_id=f"{job_id or 'stock_selection_history_live_scores'}__short{short_window_days}",
            )
            snapshot.metadata["short_mature_readout"] = {
                "requested_signal_days": int(short_window_days),
                "window_by_trader": short_snapshot.metadata.get("recent_mature_window_by_trader") or {},
                "by_trader": short_snapshot.to_dict().get("by_trader") or {},
            }
    elif source == "frozen_selector_snapshot":
        if not bool(args.history_only):
            raise RuntimeError("frozen_selector_snapshot_requires_history_only")
        current_selector_version, mature_horizons, label_versions = _resolve_current_selector_lineage(runtime_dir)
        requested_selector_version = str(args.selector_version_id or current_selector_version).strip()
        snapshot_root = Path(str(args.frozen_selector_snapshot_root or "").strip())
        if not requested_selector_version:
            raise RuntimeError("frozen_selector_snapshot_requires_current_selector_version")
        if requested_selector_version != current_selector_version:
            raise RuntimeError("frozen_selector_snapshot_maturity_lineage_requires_current_selector_version")
        if not str(args.frozen_selector_snapshot_root or "").strip():
            raise RuntimeError("frozen_selector_snapshot_requires_snapshot_root")
        snapshot = build_stock_selection_quality_snapshot_from_frozen_selector_snapshots(
            snapshot_root=snapshot_root,
            as_of_date=(args.as_of_date or None),
            selector_version_id=requested_selector_version,
            mature_horizon_days_by_trader=mature_horizons,
            expected_label_versions_by_trader=label_versions,
            trader_types=_split_csv(args.trader_types),
            recent_mature_signal_days=int(args.recent_mature_signal_days),
            topk=int(args.topk),
            quality_run_id=(job_id or "frozen_selector_topk_posterior"),
        )
    else:
        snapshot = build_stock_selection_quality_snapshot_from_training_manifest(
            runtime_dir=runtime_dir,
            manifest_path=(Path(str(args.manifest_path)) if str(args.manifest_path or "").strip() else None),
            trader_types=_split_csv(args.trader_types),
            topk=int(args.topk),
            quality_run_id=(job_id or ""),
        )

    paths = persist_stock_selection_quality_snapshot(
        runtime_dir=runtime_dir,
        snapshot=snapshot,
        update_last=(not bool(args.history_only)),
        derived_readout_eligible=(not bool(args.history_only)),
    )
    payload = snapshot.to_dict()
    summary = {
        trader: build_trader_quality_manifest_summary(
            snapshot,
            trader_type=str(trader),
            source_path=str(paths.get("last_path") or paths.get("history_path") or ""),
        )
        for trader in sorted((payload.get("by_trader") or {}).keys())
    }
    out = {
        "source": source,
        "history_only": bool(args.history_only),
        "last_path": str(paths.get("last_path") or ""),
        "history_path": str(paths.get("history_path") or ""),
        "as_of_date": str(payload.get("as_of_date") or ""),
        "window_start": str(payload.get("window_start") or ""),
        "window_end": str(payload.get("window_end") or ""),
        "execution_mode": str(payload.get("execution_mode") or ""),
        "snapshot_source": str(payload.get("source") or ""),
        "lineage": payload.get("metadata", {}),
        "traders": summary,
    }
    if bool(args.history_only):
        out["weekly_rollup_status"] = "skipped_history_only"
        out["weekly_rollup_path"] = ""
        out["regime_slice_status"] = "skipped_history_only"
        out["regime_slice_path"] = ""
        out["factor_governance_status"] = "skipped_history_only"
        out["factor_governance_path"] = ""
    else:
        weekly_rollup = generate_stock_selection_quality_weekly_rollup(runtime_dir=runtime_dir, write=True)
        out["weekly_rollup_status"] = str(weekly_rollup.get("status") or "")
        out["weekly_rollup_path"] = str((runtime_dir / "stock_selection_quality_weekly_rollup_last.json").as_posix())
        regime_slice = generate_stock_selection_quality_regime_slice(runtime_dir=runtime_dir, write=True)
        out["regime_slice_status"] = str(regime_slice.get("status") or "")
        out["regime_slice_path"] = str((runtime_dir / "stock_selection_quality_regime_slice_last.json").as_posix())
        factor_governance = generate_stock_selection_factor_governance(runtime_dir=runtime_dir, write=True)
        out["factor_governance_status"] = str(factor_governance.get("status") or "")
        out["factor_governance_path"] = str((runtime_dir / "stock_selection_factor_governance_last.json").as_posix())
    sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
