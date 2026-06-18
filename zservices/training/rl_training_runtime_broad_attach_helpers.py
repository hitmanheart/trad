"""
文件路径：zservices/training/rl_training_runtime_broad_attach_helpers.py
文件名：rl_training_runtime_broad_attach_helpers.py
文件职责：承接 rl_training_runtime 中 broad_map 的 feature attach / preflight / coverage 记录逻辑。
"""

from __future__ import annotations

from typing import Any

import pandas as pd


def attach_broad_feature_layers(
    *,
    broad_map: dict[str, pd.DataFrame],
    meta: dict[str, Any],
    enable_sector_features: bool,
    sector_provider: Any,
    enable_cyq_features: bool,
    cyq_provider: Any,
    enable_market_env_features: bool,
    market_env_service: Any,
    market_env_data_manager: Any,
    market_env_index_symbol: str,
    market_env_lookback_days: int,
    enable_market_env_raw_facts: bool,
    enable_market_env_raw_breadth: bool,
    market_env_probe_feature_names: list[str],
    enable_stock_behavior_features: bool,
    stock_behavior_provider: Any,
    enable_distribution_risk_candidate_features: bool,
    distribution_risk_feature_provider: Any,
    build_nonnull_coverage_payload_fn: Any,
    build_market_env_preflight_summary_fn: Any,
    build_market_env_feature_frame_for_symbol_map_fn: Any,
    attach_market_env_feature_frame_to_symbol_map_fn: Any,
    reconcile_market_env_preflight_effective_state_fn: Any,
    attach_sector_features_to_fine_map_fn: Any,
    attach_cyq_features_to_fine_map_fn: Any,
    diagnostic_exceptions: tuple[type[BaseException], ...],
    record_timing_fn: Any,
) -> dict[str, Any]:
    market_env_feature_frame: pd.DataFrame | None = None

    if enable_sector_features and sector_provider is not None:
        sector_attach_started = __import__("time").perf_counter()
        try:
            min_dt = min(df.index.min() for df in broad_map.values() if isinstance(df.index, pd.DatetimeIndex))
            max_dt = max(df.index.max() for df in broad_map.values() if isinstance(df.index, pd.DatetimeIndex))
            start_s = pd.Timestamp(min_dt).strftime("%Y%m%d")
            end_s = pd.Timestamp(max_dt).strftime("%Y%m%d")
            sector_provider.prepare_range(start_date=start_s, end_date=end_s, member_date=end_s)

            member_snapshot_fallback_used = False
            member_snapshot_earliest_anchor_used = False
            member_snapshot_requested_date = ""
            member_snapshot_effective_date = ""
            member_snapshot_missing_reason = ""
            try:
                diag = sector_provider.diagnostics() if hasattr(sector_provider, "diagnostics") else {}
                diag = diag if isinstance(diag, dict) else {}
                member_snapshot_fallback_used = bool(diag.get("member_snapshot_fallback_used", False))
                member_snapshot_earliest_anchor_used = bool(diag.get("member_snapshot_earliest_anchor_used", False))
                member_snapshot_requested_date = str(diag.get("member_snapshot_requested_date") or "")
                member_snapshot_effective_date = str(diag.get("member_snapshot_effective_date") or "")
                member_snapshot_missing_reason = str(diag.get("member_snapshot_missing_reason") or "")
            except diagnostic_exceptions:
                member_snapshot_fallback_used = False
                member_snapshot_earliest_anchor_used = False
                member_snapshot_requested_date = ""
                member_snapshot_effective_date = ""
                member_snapshot_missing_reason = ""

            for sym, df in list(broad_map.items()):
                df2 = sector_provider.attach_sector_features_to_stock_df(stock_df=df, con_code=str(sym), member_date=end_s)
                broad_map[sym] = df2
            meta.setdefault("sector_features", {}).setdefault("coverage", {})
            sector_coverage = build_nonnull_coverage_payload_fn(
                symbol_map=broad_map,
                column_ratio_keys={
                    "sector_pct_change": "pct_change_nonnull_ratio",
                    "sector_turnover_rate": "turnover_rate_nonnull_ratio",
                    "sector_heat_strength": "sector_heat_strength_nonnull_ratio",
                    "sector_breadth_ratio": "sector_breadth_ratio_nonnull_ratio",
                },
            )
            meta["sector_features"]["coverage"].update(
                {
                    "range_start": start_s,
                    "range_end": end_s,
                    "member_snapshot_date": end_s,
                    "member_snapshot_fallback_used": bool(member_snapshot_fallback_used),
                    "member_snapshot_earliest_anchor_used": bool(member_snapshot_earliest_anchor_used),
                    "member_snapshot_requested_date": str(member_snapshot_requested_date or ""),
                    "member_snapshot_effective_date": str(member_snapshot_effective_date or ""),
                    "member_snapshot_missing_reason": str(member_snapshot_missing_reason or ""),
                    "member_snapshot_policy": "no_future_or_latest_member_snapshot_fallback",
                    **sector_coverage,
                }
            )
        except diagnostic_exceptions as exc:
            meta.setdefault("sector_features", {}).setdefault("coverage", {})
            meta["sector_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            record_timing_fn("broad_sector_attach", sector_attach_started, rows=int(sum(len(df) for df in broad_map.values())))

    if enable_cyq_features and cyq_provider is not None:
        cyq_attach_started = __import__("time").perf_counter()
        try:
            for sym, df in list(broad_map.items()):
                df2 = cyq_provider.attach_cyq_features_to_stock_df(stock_df=df, symbol=str(sym))
                broad_map[sym] = df2
            meta.setdefault("cyq_features", {}).setdefault("coverage", {})
            meta["cyq_features"]["coverage"].update(
                build_nonnull_coverage_payload_fn(
                    symbol_map=broad_map,
                    column_ratio_keys={
                        "cyq_winner_rate": "winner_rate_nonnull_ratio",
                        "cyq_cost_50pct": "cost_50pct_nonnull_ratio",
                        "cyq_cost_band_width": "cost_band_width_nonnull_ratio",
                        "cyq_price_to_cost50": "price_to_cost50_nonnull_ratio",
                    },
                )
            )
        except diagnostic_exceptions as exc:
            meta.setdefault("cyq_features", {}).setdefault("coverage", {})
            meta["cyq_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            record_timing_fn("broad_cyq_attach", cyq_attach_started, rows=int(sum(len(df) for df in broad_map.values())))

    if enable_market_env_features and market_env_service is not None and market_env_data_manager is not None:
        broad_market_env_started = __import__("time").perf_counter()
        try:
            market_env_preflight = build_market_env_preflight_summary_fn(
                symbol_map=broad_map,
                index_symbol=str(market_env_index_symbol),
                lookback_days=int(market_env_lookback_days),
            )
            meta.setdefault("market_env_features", {})["preflight"] = dict(market_env_preflight)
            meta["market_env_model_version_id"] = str(market_env_preflight.get("model_version_id") or "")
            meta["market_env_daily_facts_path"] = str(market_env_preflight.get("data_path") or "")
            meta["market_env_daily_facts_trade_date_max"] = str(market_env_preflight.get("cache_trade_date_max") or "")
            meta["market_env_feature_profile"] = str(market_env_preflight.get("feature_profile") or "")
            meta["market_env_feature_count"] = int(market_env_preflight.get("feature_count") or 0)
            market_env_feature_frame, frame_diag = build_market_env_feature_frame_for_symbol_map_fn(
                symbol_map=broad_map,
                data_manager=market_env_data_manager,
                market_env_service=market_env_service,
                index_symbol=str(market_env_index_symbol),
                lookback_days=int(market_env_lookback_days),
                enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            )
            if market_env_feature_frame.empty:
                meta.setdefault("market_env_features", {}).setdefault("coverage", {}).update(dict(frame_diag))
                raise RuntimeError(str(frame_diag.get("reason") or "market_env_feature_frame_empty"))
            broad_map, attach_diag = attach_market_env_feature_frame_to_symbol_map_fn(
                symbol_map=broad_map,
                market_env_frame=market_env_feature_frame,
                probe_feature_names=list(market_env_probe_feature_names),
                enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
                enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            )
            meta.setdefault("market_env_features", {}).setdefault("coverage", {}).update(
                {
                    **dict(frame_diag),
                    **dict(attach_diag),
                }
            )
            meta.setdefault("market_env_probe_features", {}).setdefault("coverage", {}).update(
                {
                    "rows_total": int(attach_diag.get("rows_total") or 0),
                    "probe_nonnull_ratio": float(attach_diag.get("probe_nonnull_ratio") or 0.0),
                }
            )
            preflight_meta = reconcile_market_env_preflight_effective_state_fn(
                preflight=meta.setdefault("market_env_features", {}).setdefault("preflight", {}),
                frame_diag=dict(frame_diag),
            )
            meta.setdefault("market_env_features", {})["preflight"] = dict(preflight_meta)
            if str(frame_diag.get("cache_source") or "") == "market_env_daily_facts":
                meta["market_env_daily_facts_path"] = str(frame_diag.get("path") or meta.get("market_env_daily_facts_path") or "")
                meta["market_env_daily_facts_trade_date_max"] = str(
                    frame_diag.get("trade_date_max")
                    or frame_diag.get("feature_trade_date_max")
                    or meta.get("market_env_daily_facts_trade_date_max")
                    or ""
                )
        except diagnostic_exceptions as exc:
            meta.setdefault("market_env_features", {}).setdefault("coverage", {})
            meta["market_env_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            record_timing_fn(
                "broad_market_env_attach",
                broad_market_env_started,
                rows=int(sum(len(df) for df in broad_map.values())),
            )

    if enable_stock_behavior_features and stock_behavior_provider is not None:
        broad_stock_behavior_started = __import__("time").perf_counter()
        try:
            for sym, df in list(broad_map.items()):
                df2 = stock_behavior_provider.attach_stock_behavior_features_to_stock_df(stock_df=df, symbol=str(sym))
                broad_map[sym] = df2
            meta.setdefault("stock_behavior_features", {}).setdefault("coverage", {}).update(
                build_nonnull_coverage_payload_fn(
                    symbol_map=broad_map,
                    column_ratio_keys={
                        "amplitude_mean_20d": "amplitude_mean_20d_nonnull_ratio",
                        "turnover_spike_freq_20d": "turnover_spike_freq_20d_nonnull_ratio",
                        "return_skew_20d": "return_skew_20d_nonnull_ratio",
                        "crash_tail_ratio_20d": "crash_tail_ratio_20d_nonnull_ratio",
                        "gap_up_freq_20d": "gap_up_freq_20d_nonnull_ratio",
                    },
                )
            )
        except diagnostic_exceptions as exc:
            meta.setdefault("stock_behavior_features", {}).setdefault("coverage", {})
            meta["stock_behavior_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            record_timing_fn(
                "broad_stock_behavior_attach",
                broad_stock_behavior_started,
                rows=int(sum(len(df) for df in broad_map.values())),
            )

    if enable_distribution_risk_candidate_features and distribution_risk_feature_provider is not None:
        broad_distribution_risk_started = __import__("time").perf_counter()
        try:
            for sym, df in list(broad_map.items()):
                broad_map[sym] = distribution_risk_feature_provider.attach_distribution_risk_features_to_stock_df(
                    stock_df=df,
                    symbol=str(sym),
                )
            meta.setdefault("distribution_risk_candidate_features", {}).setdefault("coverage", {}).update(
                build_nonnull_coverage_payload_fn(
                    symbol_map=broad_map,
                    column_ratio_keys={
                        "distribution_risk_score": "distribution_risk_score_nonnull_ratio",
                        "confidence_score": "confidence_score_nonnull_ratio",
                        "rolling_3d_distribution_risk_score_mean": "rolling_3d_distribution_risk_score_mean_nonnull_ratio",
                        "rolling_3d_distribution_risk_score_max": "rolling_3d_distribution_risk_score_max_nonnull_ratio",
                        "rolling_3d_confidence_score_mean": "rolling_3d_confidence_score_mean_nonnull_ratio",
                        "rolling_3d_high_or_critical_days": "rolling_3d_high_or_critical_days_nonnull_ratio",
                    },
                )
            )
        except diagnostic_exceptions as exc:
            meta.setdefault("distribution_risk_candidate_features", {}).setdefault("coverage", {})
            meta["distribution_risk_candidate_features"]["coverage"]["attach_error"] = str(exc)
        finally:
            record_timing_fn(
                "broad_distribution_risk_attach",
                broad_distribution_risk_started,
                rows=int(sum(len(df) for df in broad_map.values())),
            )

    return {
        "broad_map": dict(broad_map),
        "market_env_feature_frame": market_env_feature_frame,
    }
