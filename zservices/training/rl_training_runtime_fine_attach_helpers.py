"""
文件路径：zservices/training/rl_training_runtime_fine_attach_helpers.py
文件名：rl_training_runtime_fine_attach_helpers.py
文件职责：承接 rl_training_runtime 中 fine_map 的 feature attach / coverage 记录逻辑。
"""

from __future__ import annotations

from typing import Any

import pandas as pd


def attach_fine_feature_layers(
    *,
    fine_map: dict[str, pd.DataFrame],
    meta: dict[str, Any],
    selection_mode: str,
    as_of_date: str,
    enable_sector_features: bool,
    sector_provider: Any,
    enable_cyq_features: bool,
    cyq_provider: Any,
    enable_market_env_features: bool,
    market_env_service: Any,
    market_env_data_manager: Any,
    market_env_index_symbol: str,
    market_env_lookback_days: int,
    market_env_feature_frame: pd.DataFrame | None,
    enable_market_env_raw_facts: bool,
    enable_market_env_raw_breadth: bool,
    market_env_probe_feature_names: list[str],
    enable_stock_behavior_features: bool,
    stock_behavior_provider: Any,
    enable_distribution_risk_candidate_features: bool,
    distribution_risk_feature_provider: Any,
    build_nonnull_coverage_payload_fn: Any,
    attach_sector_features_to_fine_map_fn: Any,
    attach_cyq_features_to_fine_map_fn: Any,
    resolve_fine_market_env_feature_frame_fn: Any,
    attach_market_env_feature_frame_to_symbol_map_fn: Any,
    diagnostic_exceptions: tuple[type[BaseException], ...],
    record_timing_fn: Any,
) -> dict[str, pd.DataFrame]:
    if enable_sector_features and sector_provider is not None and fine_map:
        fine_sector_started = __import__("time").perf_counter()
        try:
            fine_map = attach_sector_features_to_fine_map_fn(
                fine_map=fine_map,
                sector_provider=sector_provider,
                as_of_date=as_of_date,
                meta=meta,
            )
        except diagnostic_exceptions:
            pass
        finally:
            record_timing_fn(
                "fine_sector_attach",
                fine_sector_started,
                selection_mode=str(selection_mode),
                rows=int(sum(len(df) for df in fine_map.values())),
            )

    if enable_cyq_features and cyq_provider is not None and fine_map:
        fine_cyq_started = __import__("time").perf_counter()
        try:
            fine_map = attach_cyq_features_to_fine_map_fn(fine_map=fine_map, cyq_provider=cyq_provider)
        except diagnostic_exceptions:
            pass
        finally:
            record_timing_fn(
                "fine_cyq_attach",
                fine_cyq_started,
                selection_mode=str(selection_mode),
                rows=int(sum(len(df) for df in fine_map.values())),
            )

    if enable_market_env_features and market_env_service is not None and market_env_data_manager is not None and fine_map:
        fine_market_env_started = __import__("time").perf_counter()
        try:
            fine_frame, fine_frame_diag = resolve_fine_market_env_feature_frame_fn(
                fine_map=fine_map,
                broad_market_env_frame=market_env_feature_frame,
                market_env_data_manager=market_env_data_manager,
                market_env_service=market_env_service,
                market_env_index_symbol=str(market_env_index_symbol),
                market_env_lookback_days=int(market_env_lookback_days),
                enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            )
            if fine_frame is None or fine_frame.empty:
                raise RuntimeError(str(fine_frame_diag.get("reason") or "fine_market_env_feature_frame_empty"))
            fine_map, fine_attach_diag = attach_market_env_feature_frame_to_symbol_map_fn(
                symbol_map=fine_map,
                market_env_frame=fine_frame,
                probe_feature_names=list(market_env_probe_feature_names),
                enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            )
            meta.setdefault("market_env_features", {}).setdefault("coverage", {}).update(
                {
                    "fine_reused_broad_frame": bool(fine_frame_diag.get("reused_broad_frame", False)),
                    "fine_rows_total": int(fine_attach_diag.get("rows_total") or 0),
                    "fine_confidence_nonnull_ratio": float(fine_attach_diag.get("confidence_nonnull_ratio") or 0.0),
                }
            )
            meta.setdefault("market_env_probe_features", {}).setdefault("coverage", {}).update(
                {
                    "fine_rows_total": int(fine_attach_diag.get("rows_total") or 0),
                    "fine_probe_nonnull_ratio": float(fine_attach_diag.get("probe_nonnull_ratio") or 0.0),
                }
            )
        except diagnostic_exceptions as exc:
            meta.setdefault("market_env_features", {}).setdefault("coverage", {})
            meta["market_env_features"]["coverage"]["fine_attach_error"] = str(exc)
        finally:
            record_timing_fn(
                "fine_market_env_attach",
                fine_market_env_started,
                selection_mode=str(selection_mode),
                rows=int(sum(len(df) for df in fine_map.values())),
            )

    if enable_stock_behavior_features and stock_behavior_provider is not None and fine_map:
        fine_stock_behavior_started = __import__("time").perf_counter()
        try:
            for sym, df in list(fine_map.items()):
                fine_map[sym] = stock_behavior_provider.attach_stock_behavior_features_to_stock_df(
                    stock_df=df,
                    symbol=str(sym),
                )
        except diagnostic_exceptions as exc:
            meta.setdefault("stock_behavior_features", {}).setdefault("coverage", {})
            meta["stock_behavior_features"]["coverage"]["fine_attach_error"] = str(exc)
        finally:
            record_timing_fn(
                "fine_stock_behavior_attach",
                fine_stock_behavior_started,
                selection_mode=str(selection_mode),
                rows=int(sum(len(df) for df in fine_map.values())),
            )

    if enable_distribution_risk_candidate_features and distribution_risk_feature_provider is not None and fine_map:
        fine_distribution_risk_started = __import__("time").perf_counter()
        try:
            for sym, df in list(fine_map.items()):
                fine_map[sym] = distribution_risk_feature_provider.attach_distribution_risk_features_to_stock_df(
                    stock_df=df,
                    symbol=str(sym),
                )
            meta.setdefault("distribution_risk_candidate_features", {}).setdefault("coverage", {}).update(
                build_nonnull_coverage_payload_fn(
                    symbol_map=fine_map,
                    column_ratio_keys={
                        "distribution_risk_score": "fine_distribution_risk_score_nonnull_ratio",
                        "confidence_score": "fine_confidence_score_nonnull_ratio",
                        "rolling_3d_distribution_risk_score_mean": (
                            "fine_rolling_3d_distribution_risk_score_mean_nonnull_ratio"
                        ),
                        "rolling_3d_distribution_risk_score_max": (
                            "fine_rolling_3d_distribution_risk_score_max_nonnull_ratio"
                        ),
                        "rolling_3d_confidence_score_mean": "fine_rolling_3d_confidence_score_mean_nonnull_ratio",
                        "rolling_3d_high_or_critical_days": "fine_rolling_3d_high_or_critical_days_nonnull_ratio",
                    },
                )
            )
        except diagnostic_exceptions as exc:
            meta.setdefault("distribution_risk_candidate_features", {}).setdefault("coverage", {})
            meta["distribution_risk_candidate_features"]["coverage"]["fine_attach_error"] = str(exc)
        finally:
            record_timing_fn(
                "fine_distribution_risk_attach",
                fine_distribution_risk_started,
                selection_mode=str(selection_mode),
                rows=int(sum(len(df) for df in fine_map.values())),
            )

    return dict(fine_map)
