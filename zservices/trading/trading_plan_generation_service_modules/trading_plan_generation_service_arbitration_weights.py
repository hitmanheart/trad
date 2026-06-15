"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py
文件名：trading_plan_generation_service_arbitration_weights.py
文件职责：
- 从 trading_plan_generation_service.py 拆分：Phase B2 离线评估权重读取/归一化/平滑/持久化，以及 bounded carry-forward 逻辑；
- 主文件保留稳定入口（thin wrapper），本模块仅被主文件调用/导入。
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS = (
    ImportError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    json.JSONDecodeError,
)


def _as_yyyymmdd(v: object) -> str:
    """Best-effort: normalize date-like value into YYYYMMDD (facts-only helper)."""
    try:
        s = str(v or "").strip()
        if not s:
            return ""
        # Accept YYYY-MM-DD / ISO datetime; keep date part only.
        return s[:10].replace("-", "")
    except (TypeError, ValueError):
        return ""


def _load_trader_weights_from_offline_eval(
    *,
    cfg: TradingPlanGenerationConfig,
    trader_types: list[str],
    as_of_date: str,
    market_env_trader_suggestions: dict[str, Any] | None = None,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Phase B2: derive per-trader weights from offline evaluation SSOT (local only).

    Minimal rule:
    - Prefer horizon=cfg.offline_eval_horizon if available.
    - Use relative performance vs equal_weight baseline as the main signal.
    - Always return deterministic, normalized weights (no silent "equal-weight orders" fallback).
    """
    out_diag: dict[str, Any] = {
        "enabled": bool(cfg.enable_offline_eval_weights),
        "report_path": str(cfg.offline_eval_report_path),
        "horizon": int(cfg.offline_eval_horizon),
        "as_of_date": str(as_of_date),
        "max_staleness_trading_days": int(cfg.offline_eval_max_staleness_trading_days),
        "carry_forward_max_staleness_trading_days": int(
            cfg.offline_eval_carry_forward_max_staleness_trading_days
        ),
        "smoothing": {
            "ema_alpha": float(cfg.offline_eval_weight_ema_alpha),
            "max_delta_per_update": float(cfg.offline_eval_weight_max_delta_per_update),
        },
        "weights": {},
        "raw": {},
    }
    if not cfg.enable_offline_eval_weights:
        out_diag["mode"] = "disabled"
        return {}, out_diag

    # ---- Arbitration weights SSOT (facts-only) ----
    #
    # Why we need a separate SSOT:
    # - Offline-eval can be missing or stale (weekly job failure / data gap).
    # - We still want plan generation to be stable (carry-forward last applied weights),
    #   but only within a bounded trading-day window to avoid "stable but wrong forever".
    weights_last_override = str(getattr(cfg, "arbitration_weights_last_path_override", "") or "").strip()
    weights_history_override = str(getattr(cfg, "arbitration_weights_history_dir_override", "") or "").strip()
    WEIGHTS_LAST = Path(weights_last_override) if weights_last_override else Path("runtime_data") / "trading_plan_arbitration_weights_last.json"
    WEIGHTS_HIST_DIR = (
        Path(weights_history_override)
        if weights_history_override
        else Path("runtime_data") / "trading_plan_arbitration_weights_history"
    )

    def _safe_read_json_dict(path: Path) -> dict[str, Any] | None:
        try:
            if not path.exists():
                return None
            obj = json.loads(path.read_text(encoding="utf-8"))
            return obj if isinstance(obj, dict) else None
        except (OSError, json.JSONDecodeError):
            return None

    def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
        # Keep this best-effort and local-only. Atomic write reduces partial/corrupt SSOT risk.
        try:
            from zinfra.utils.atomic_file_writer import AtomicFileWriter

            path.parent.mkdir(parents=True, exist_ok=True)
            AtomicFileWriter.write_text(
                path,
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                backup=False,
            )
        except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def _now_utc_iso() -> str:
        return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"

    def _load_last_weights() -> dict[str, Any] | None:
        return _safe_read_json_dict(WEIGHTS_LAST)

    def _normalize_weights_for_traders(
        weights_raw: dict[str, Any] | None,
        *,
        traders: list[str],
    ) -> dict[str, float]:
        base: dict[str, float] = {}
        for tr in traders:
            try:
                base[str(tr)] = float((weights_raw or {}).get(str(tr), 0.0) or 0.0)
            except (AttributeError, TypeError, ValueError, OverflowError):
                base[str(tr)] = 0.0
        total = float(sum(base.values()))
        if total <= 0.0:
            n = int(len(traders))
            if n <= 0:
                return {}
            return {str(tr): 1.0 / float(n) for tr in traders}
        return {k: float(v) / total for k, v in base.items()}

    def _apply_market_env_weight_policy(
        weights_in: dict[str, float],
        *,
        trader_types2: list[str],
        env_key: str | None,
        market_env_trader_suggestions2: dict[str, Any] | None,
    ) -> tuple[dict[str, float], dict[str, Any]]:
        """Apply MarketEnv->trader multipliers from calibrated SSOT (optional).

       赚钱语义优先：
        - 默认 off：不读取、不应用（仅 offline-eval 权重）。
        - shadow：读取并记录“将如何调整”，但不改写权重。
        - apply：在样本量门禁 + multiplier clip 后应用；证据不足自然退化为 1.0。
        """
        mode_raw = str(getattr(cfg, "market_env_weight_policy_mode", "off") or "off").lower().strip()
        mode = mode_raw if mode_raw in {"off", "shadow", "apply"} else "off"

        def _parse_ymd(s: object) -> date | None:
            try:
                ss = str(s or "").strip()
                if not ss:
                    return None
                return date.fromisoformat(ss[:10])
            except ValueError:
                return None

        def _parse_iso_dt(s: object) -> datetime | None:
            try:
                ss = str(s or "").strip()
                if not ss:
                    return None
                if ss.endswith("Z"):
                    ss = ss[:-1] + "+00:00"
                return datetime.fromisoformat(ss)
            except ValueError:
                return None

        diag: dict[str, Any] = {
            "mode": mode,
            "env_key": str(env_key or "") or "unknown",
            "status": "off" if mode == "off" else "skipped",
            "reason": "disabled_by_config" if mode == "off" else None,
            "policy_path": str(getattr(cfg, "market_env_weight_policy_path", "") or "").strip(),
            "min_samples": int(max(0, int(getattr(cfg, "market_env_weight_policy_min_samples", 0) or 0))),
            "clip": float(max(0.0, float(getattr(cfg, "market_env_weight_policy_clip", 0.0) or 0.0))),
            "max_window_end_lag_days": int(
                max(0, int(getattr(cfg, "market_env_weight_policy_max_window_end_lag_days", 0) or 0))
            ),
            # Evidence snapshot: base weights before any MarketEnv bias (facts-only).
            # This makes off vs shadow/apply comparable in downstream governance reports.
            "weights_base": dict(weights_in),
            "multipliers": {},
            "multipliers_clipped": {},
        }
        if mode == "off":
            return dict(weights_in), diag
        try:
            from zservices.trading.market_env_behavior_gate import evaluate_market_env_behavior_gate

            behavior_gate = evaluate_market_env_behavior_gate(
                market_env_trader_suggestions2
                if isinstance(market_env_trader_suggestions2, dict)
                else None
            )
        except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
            behavior_gate = {
                "allowed": False,
                "reason": f"market_env_behavior_gate_error:{exc}",
            }
        diag["market_env_behavior_gate"] = dict(behavior_gate)
        if behavior_gate.get("allowed") is False:
            diag["status"] = "skipped"
            diag["reason"] = str(behavior_gate.get("reason") or "market_env_behavior_gate_noop")
            return dict(weights_in), diag

        p = Path(str(diag.get("policy_path") or "").strip())
        if not str(p):
            diag["status"] = "skipped"
            diag["reason"] = "policy_path_empty"
            return dict(weights_in), diag
        if not p.exists():
            diag["status"] = "skipped"
            diag["reason"] = "policy_missing"
            return dict(weights_in), diag

        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            diag["status"] = "skipped"
            diag["reason"] = f"policy_load_error:{exc}"
            return dict(weights_in), diag
        if not isinstance(obj, dict):
            diag["status"] = "skipped"
            diag["reason"] = "policy_invalid_type"
            return dict(weights_in), diag
        if str(obj.get("status") or "").lower() != "ok":
            diag["status"] = "skipped"
            diag["reason"] = f"policy_status:{obj.get('status')}"
            return dict(weights_in), diag

        try:
            by_env = ((obj.get("policy") or {}).get("by_environment") or {}) if isinstance(obj.get("policy"), dict) else {}
        except AttributeError:
            by_env = {}
        env = str(env_key or "").strip() or "unknown"
        bucket = by_env.get(env)
        if not isinstance(bucket, dict) or not bucket:
            diag["status"] = "skipped"
            diag["reason"] = "env_bucket_missing"
            diag["available_env_keys_preview"] = sorted([str(k) for k in list(by_env.keys())])[:10]
            return dict(weights_in), diag

        multipliers_raw = bucket.get("multipliers") if isinstance(bucket.get("multipliers"), dict) else {}
        traders_meta = bucket.get("traders") if isinstance(bucket.get("traders"), dict) else {}
        min_samples = int(diag.get("min_samples") or 0)
        clip = float(diag.get("clip") or 0.0)
        lo = float(max(0.0, 1.0 - clip))
        hi = float(1.0 + clip)

        mult: dict[str, float] = {}
        mult_clipped: dict[str, float] = {}
        for tr in trader_types2:
            tr2 = str(tr)
            try:
                m = float(multipliers_raw.get(tr2, 1.0) or 1.0)
            except (TypeError, ValueError, OverflowError):
                m = 1.0
            # Sample gate (evidence-driven): low sample -> no-op.
            try:
                sc = int((traders_meta.get(tr2) or {}).get("sample_count") or 0)
            except (AttributeError, TypeError, ValueError, OverflowError):
                sc = 0
            if min_samples > 0 and sc < min_samples:
                m = 1.0
            mult[tr2] = float(m)
            if clip > 0.0:
                m2 = float(min(hi, max(lo, float(m))))
            else:
                m2 = 1.0 if float(m) != 1.0 else float(m)
            mult_clipped[tr2] = float(m2)

        diag["multipliers"] = dict(mult)
        diag["multipliers_clipped"] = dict(mult_clipped)
        diag["policy_window_end_latest"] = obj.get("window_end_latest")
        diag["policy_generated_at"] = obj.get("generated_at")
        diag["status"] = "ok"

        # Freshness gate (B1-3): do not suggest/apply policy if it is too old vs as_of_date.
        # - Primary: window_end_latest lag.
        # - Fallback: policy_generated_at age (date part).
        #
        # Notes:
        # - shadow mode can still compute weights_shadow for observability, but should not
        #   surface "apply_candidate" when stale (avoid misleading ops/AI).
        # - apply mode must no-op when stale (fail-safe).
        freshness_ok: bool | None = None
        freshness_reason: str | None = None
        lag_days: int | None = None
        as_of_d = _parse_ymd(as_of_date)
        we_d = _parse_ymd(diag.get("policy_window_end_latest"))
        if as_of_d is not None and we_d is not None:
            lag_days = int((as_of_d - we_d).days)
        diag["policy_window_end_latest_lag_days"] = lag_days

        max_lag = int(diag.get("max_window_end_lag_days") or 0)
        if max_lag <= 0:
            freshness_ok = None
        else:
            if lag_days is not None:
                freshness_ok = bool(lag_days <= max_lag)
                if not freshness_ok:
                    freshness_reason = f"policy_window_end_latest_stale:{lag_days}>{max_lag}"
            else:
                gen_dt = _parse_iso_dt(diag.get("policy_generated_at"))
                if as_of_d is not None and gen_dt is not None:
                    age = int((as_of_d - gen_dt.date()).days)
                    diag["policy_generated_at_age_days"] = age
                    freshness_ok = bool(age <= max_lag)
                    if not freshness_ok:
                        freshness_reason = f"policy_generated_at_stale:{age}>{max_lag}"
                else:
                    freshness_ok = False
                    freshness_reason = "policy_freshness_unknown"
        diag["freshness_ok"] = freshness_ok
        if freshness_reason:
            diag["freshness_reason"] = freshness_reason

        # Compute adjusted weights (always produce for diagnostics; apply depends on mode).
        base = _normalize_weights_for_traders(weights_in, traders=trader_types2)
        adjusted_raw = {tr: float(base.get(tr, 0.0)) * float(mult_clipped.get(tr, 1.0)) for tr in trader_types2}
        adjusted = _normalize_weights_for_traders(adjusted_raw, traders=trader_types2)
        diag["weights_shadow"] = dict(adjusted)

        # Explicit reminder (non-interactive, evidence-driven):
        # When running in shadow mode and the policy would materially change weights,
        # produce a structured "apply_candidate" marker so UI/scheduler can surface it.
        try:
            deltas = [abs(float(adjusted.get(tr, 0.0)) - float(base.get(tr, 0.0))) for tr in trader_types2]
            delta_max = float(max(deltas)) if deltas else 0.0
        except (TypeError, ValueError, OverflowError):
            delta_max = 0.0
        try:
            eff = [tr for tr in trader_types2 if abs(float(mult_clipped.get(tr, 1.0)) - 1.0) > 1e-9]
        except (TypeError, ValueError, OverflowError):
            eff = []
        apply_candidate = bool(
            mode == "shadow"
            and diag.get("status") == "ok"
            and eff
            and delta_max >= 0.03
            and (freshness_ok is not False)
        )
        diag["apply_candidate"] = bool(apply_candidate)
        diag["apply_candidate_delta_max"] = float(delta_max)
        diag["apply_candidate_effective_traders"] = list(eff)
        if apply_candidate:
            diag["apply_candidate_reason"] = "policy_has_effect_under_gates; consider_try_apply"
            diag["apply_candidate_how_to_enable"] = {
                "ssot_key": "trading_plan_generation.market_env_weight_policy_mode",
                "set_to": "apply",
                "rollback_to": "off",
                "note": "apply affects default/team fused weights only; per-trader plans remain unchanged",
            }
        else:
            if freshness_ok is False:
                diag["apply_candidate_reason"] = "policy_stale_or_unknown_freshness"
            else:
                diag["apply_candidate_reason"] = "no_material_effect_or_not_shadow"
        if mode == "shadow":
            return dict(weights_in), diag
        if mode == "apply":
            if freshness_ok is False:
                # Fail-safe: do not apply stale policy.
                diag["status"] = "skipped"
                diag["reason"] = str(freshness_reason or "policy_stale_or_unknown_freshness")
                return dict(weights_in), diag
            diag["weights_applied"] = dict(adjusted)
            return dict(adjusted), diag
        return dict(weights_in), diag

    def _clip_delta(
        prev: dict[str, float],
        target: dict[str, float],
        *,
        max_delta: float,
    ) -> dict[str, float]:
        md = float(max(0.0, max_delta))
        if md <= 0.0:
            return dict(target)
        out: dict[str, float] = {}
        for k in prev.keys():
            p = float(prev.get(k, 0.0))
            t = float(target.get(k, 0.0))
            d = t - p
            if d > md:
                t = p + md
            elif d < -md:
                t = p - md
            out[k] = float(max(0.0, t))
        return out

    def _persist_weights(
        *,
        mode: str,
        window_end: str | None,
        weights: dict[str, float],
        meta: dict[str, Any],
    ) -> dict[str, str]:
        generated_at = _now_utc_iso()
        payload = {
            "generated_at": generated_at,
            "as_of_date": str(as_of_date),
            "window_end": str(window_end or ""),
            "mode": str(mode),
            "weights": dict(weights),
            "meta": dict(meta),
            "facts_only": True,
        }
        _atomic_write_json(WEIGHTS_LAST, payload)
        try:
            WEIGHTS_HIST_DIR.mkdir(parents=True, exist_ok=True)
            # Keep file name readable + low collision risk.
            suffix = datetime.utcnow().strftime("%H%M%S%f")
            hist = WEIGHTS_HIST_DIR / f"{str(as_of_date)}_{suffix}.json"
            _atomic_write_json(hist, payload)
            return {
                "last": str(WEIGHTS_LAST).replace("\\", "/"),
                "history": str(hist).replace("\\", "/"),
                "generated_at": str(generated_at),
            }
        except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS:
            return {
                "last": str(WEIGHTS_LAST).replace("\\", "/"),
                "generated_at": str(generated_at),
            }

    path = str(cfg.offline_eval_report_path or "").strip()
    if not path or not os.path.exists(path):
        out_diag["reason"] = "offline_eval_missing"
        # Try carry-forward last applied weights (bounded).
        last = _load_last_weights()
        if isinstance(last, dict) and isinstance(last.get("weights"), dict):
            out_diag["carry_forward"] = {"available": True, "source": str(WEIGHTS_LAST).replace("\\", "/")}
        else:
            out_diag["carry_forward"] = {"available": False, "reason": "weights_last_missing"}
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )

    try:
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
        out_diag["reason"] = f"offline_eval_load_error: {exc}"
        last = _load_last_weights()
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )

    # Staleness guard (facts-only): ignore weights when evidence is too old vs current as_of_date.
    # Motivation: a stale offline_eval report can silently bias weights away from current market regime.
    try:
        rep_end = payload.get("window_end") or (payload.get("inputs") or {}).get("window_end")
    except AttributeError:
        rep_end = None
    out_diag["window_end"] = rep_end
    rep_end_ymd = _as_yyyymmdd(rep_end)
    as_of_ymd = _as_yyyymmdd(as_of_date)
    if rep_end_ymd and as_of_ymd and rep_end_ymd > as_of_ymd:
        out_diag["reason"] = "offline_eval_future_window_end"
        last = _load_last_weights()
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )

    def _read_local_open_days_upto(end_ymd: str) -> list[str]:
        try:
            from config.path_manager import PathManager

            pm = PathManager()
            p = pm.get_data_dir() / "trading_calendar.csv"
            if not p.exists():
                return []
            df = pd.read_csv(p, dtype=str)
            if df.empty:
                return []
            col = None
            for c in ("cal_date", "trade_date", "date"):
                if c in df.columns:
                    col = c
                    break
            if col is None:
                return []
            if "is_open" in df.columns:
                try:
                    df = df[df["is_open"].astype(int) == 1]
                except (TypeError, ValueError, OverflowError):
                    pass
            s = df[col].astype(str).str.replace("-", "", regex=False)
            s = s[s.str.len() >= 8]
            days = sorted({str(x)[:8] for x in s.tolist() if str(x)[:8].isdigit()})
            return [d for d in days if d <= str(end_ymd)[:8]]
        except (ImportError, OSError, KeyError, TypeError, ValueError):
            return []

    def _trading_day_gap(start_ymd: str, end_ymd2: str) -> int | None:
        if not start_ymd or not end_ymd2:
            return None
        if str(end_ymd2) <= str(start_ymd):
            return 0
        days = _read_local_open_days_upto(end_ymd2)
        if not days:
            return None
        # Map to nearest open day <= given date.
        s_idx = None
        e_idx = None
        for i, d in enumerate(days):
            if d <= str(start_ymd):
                s_idx = i
            if d <= str(end_ymd2):
                e_idx = i
        if s_idx is None or e_idx is None:
            return None
        return max(0, int(e_idx) - int(s_idx))

    gap = None
    if rep_end_ymd and as_of_ymd:
        gap = _trading_day_gap(rep_end_ymd, as_of_ymd)
    out_diag["staleness_trading_days"] = gap
    if gap is None:
        out_diag["reason"] = "offline_eval_staleness_unknown"
        last = _load_last_weights()
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )
    if gap > int(cfg.offline_eval_max_staleness_trading_days):
        out_diag["reason"] = "offline_eval_stale"
        last = _load_last_weights()
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )

    results = payload.get("results") or {}
    if not isinstance(results, dict) or not results:
        out_diag["reason"] = "offline_eval_empty_results"
        last = _load_last_weights()
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )

    raw_scores: dict[str, float] = {}
    raw_meta: dict[str, Any] = {}

    # Long-term weights: blend multi-horizon evidence when available.
    # Rationale:
    # - 单一 horizon 容易被短期噪音/节假日扰动；
    # - 5/20/60 是项目当前正式约束的最小集合（README / PROJECT_CONTRACTS 已固化），做加权融合更稳。
    horizon_weights: dict[int, float] = {60: 0.5, 20: 0.3, 5: 0.2}
    try:
        preferred_h = int(cfg.offline_eval_horizon)
    except (TypeError, ValueError):
        preferred_h = 60
    if preferred_h not in horizon_weights:
        # 若用户配置了非标准 horizon（例如 90），也允许参与，但权重保持保守。
        horizon_weights[int(preferred_h)] = 0.5

    horizons_to_try: list[int] = []
    for h in [preferred_h, 60, 20, 5]:
        try:
            hh = int(h)
        except (TypeError, ValueError):
            continue
        if hh not in horizons_to_try:
            horizons_to_try.append(hh)
    out_diag["horizons_to_try"] = list(horizons_to_try)
    out_diag["horizon_weights"] = dict(horizon_weights)

    def _safe_metric(d: object, key: str) -> float | None:
        if not isinstance(d, dict):
            return None
        try:
            v = d.get(key)
            if v is None:
                return None
            return float(v)
        except (TypeError, ValueError):
            return None

    # MarketEnv suggestions are still recorded for explainability.
    # NOTE: applying any MarketEnv->weight bias must be evidence-driven and gated.
    me_status = str((market_env_trader_suggestions or {}).get("status") or "").lower()
    out_diag["market_env_suggestions"] = {
        "status": me_status or "skipped",
        "mapping_version": (market_env_trader_suggestions or {}).get("mapping_version")
        if isinstance(market_env_trader_suggestions, dict)
        else None,
        "environment": (market_env_trader_suggestions or {}).get("environment")
        if isinstance(market_env_trader_suggestions, dict)
        else None,
        "confidence": (market_env_trader_suggestions or {}).get("confidence")
        if isinstance(market_env_trader_suggestions, dict)
        else None,
    }

    # Evidence quality baseline (赚钱语义优先):
    # - 缺少某个 horizon 的 report entry 视为“未尝试/未产出证据”并计入 attempted，
    #   否则会出现“只有 5d 有数据，20/60 缺失但 evidence_quality=1.0”的错误抬权。
    # - 但若本次 report 根本没有任何 trader 的该 horizon entry，则不应惩罚（视为未提供）。
    available_horizons: list[int] = []
    for h in horizons_to_try:
        try:
            hh = int(h)
        except (TypeError, ValueError):
            continue
        if hh not in horizon_weights:
            continue
        if any(
            isinstance(results.get(f"{tr}__{hh}"), dict) and bool(results.get(f"{tr}__{hh}"))
            for tr in trader_types
        ):
            available_horizons.append(hh)
    out_diag["available_horizons"] = list(available_horizons)
    # Evidence quality baseline is computed per-trader (below). Keep a global baseline for diagnostics.
    out_diag["attempted_weight_baseline"] = float(
        sum(float(horizon_weights.get(int(h), 0.0)) for h in available_horizons)
    )

    for tr in trader_types:
        per_horizon: dict[str, Any] = {}
        score_sum = 0.0
        weight_sum = 0.0
        # Evidence quality attempted weight (per-trader):
        # - Count horizons where the trader has an entry (even if metrics fail), OR the preferred horizon.
        # - This prevents penalizing a "stable" trader just because another trader has extra horizons (5/20)
        #   while still penalizing a trader that lacks the preferred horizon evidence.
        attempted_weight_sum = 0.0
        for h in available_horizons:
            if int(h) not in horizon_weights:
                continue
            k0 = f"{tr}__{h}"
            has_entry = isinstance(results.get(k0), dict) and bool(results.get(k0))
            if has_entry or int(h) == int(preferred_h):
                attempted_weight_sum += float(horizon_weights.get(int(h), 0.0))
        success_weight_sum = 0.0
        data_quality_sum = 0.0
        data_quality_weight_sum = 0.0
        coverage_quality_sum = 0.0
        coverage_quality_weight_sum = 0.0

        for h in available_horizons:
            if int(h) not in horizon_weights:
                continue
            k = f"{tr}__{h}"
            per = results.get(k)
            if not isinstance(per, dict) or not per:
                per_horizon[str(int(h))] = {
                    "used_key": k,
                    "included_in_weighting": False,
                    "reason": "missing_entry",
                }
                continue

            cand_metrics = (
                ((per.get("candidate") or {}).get("metrics") or {})
                if isinstance(per.get("candidate"), dict)
                else {}
            )
            eq_metrics = (
                (((per.get("baselines") or {}).get("equal_weight") or {}).get("metrics") or {})
                if isinstance(per.get("baselines"), dict)
                else {}
            )
            cand_ok = bool(isinstance(cand_metrics, dict) and cand_metrics.get("success") is True)
            eq_ok = bool(isinstance(eq_metrics, dict) and eq_metrics.get("success") is True)

            cand_ret = _safe_metric(cand_metrics, "total_return") if cand_ok else None
            eq_ret = _safe_metric(eq_metrics, "total_return") if eq_ok else None
            cand_dd = _safe_metric(cand_metrics, "max_drawdown") if cand_ok else None
            eq_dd = _safe_metric(eq_metrics, "max_drawdown") if eq_ok else None

            w_h = float(horizon_weights.get(int(h), 0.0))

            # Do NOT synthesize "neutral" evidence when metrics are missing. Missing evidence
            # must not silently boost a trader weight.
            if cand_ret is None or eq_ret is None:
                per_horizon[str(int(h))] = {
                    "used_key": k,
                    "included_in_weighting": False,
                    "reason": "missing_metrics",
                    "candidate_success": bool(cand_ok),
                    "equal_weight_success": bool(eq_ok),
                    "candidate_reason": cand_metrics.get("reason") if isinstance(cand_metrics, dict) else None,
                    "equal_weight_reason": eq_metrics.get("reason") if isinstance(eq_metrics, dict) else None,
                }
                continue

            delta_ret = float(cand_ret - eq_ret)
            raw = 0.5 + max(-0.5, min(0.5, delta_ret))

            if cand_dd is not None and eq_dd is not None:
                delta_dd = abs(float(cand_dd)) - abs(float(eq_dd))
                raw = float(raw) - 0.25 * max(-0.5, min(0.5, float(delta_dd)))
            else:
                delta_dd = None

            raw = float(max(0.05, min(1.0, raw)))
            score_sum += float(raw) * w_h
            weight_sum += w_h
            success_weight_sum += w_h

            # Prefer report-provided data quality (if present); otherwise assume 1.0.
            try:
                drop_ratio = float(per.get("universe_drop_ratio") or 0.0)
            except (AttributeError, TypeError, ValueError, OverflowError):
                drop_ratio = 0.0
            dq = float(max(0.0, min(1.0, 1.0 - drop_ratio)))
            data_quality_sum += dq * w_h
            data_quality_weight_sum += w_h

            # Plan coverage penalty: report.missing_days represents missing *plan files*,
            # which implies many days in the window are effectively "no-trade" (0 return)
            # and should not be treated as fully evidenced performance.
            try:
                cov = float(per.get("plan_coverage_ratio"))
            except (AttributeError, TypeError, ValueError, OverflowError):
                cov = 1.0
            cov = float(max(0.0, min(1.0, cov)))
            coverage_quality_sum += cov * w_h
            coverage_quality_weight_sum += w_h
            per_horizon[str(int(h))] = {
                "used_key": k,
                "included_in_weighting": True,
                "delta_return_vs_equal_weight": delta_ret,
                "delta_drawdown_vs_equal_weight": delta_dd,
                "candidate_success": bool(cand_ok),
                "equal_weight_success": bool(eq_ok),
                "universe_drop_ratio": float(drop_ratio),
                "plan_coverage_ratio": float(cov),
            }

        if weight_sum <= 0.0:
            base_raw = 0.5
            raw_meta[tr] = {
                "reason": "offline_eval_missing_trader_key" if not per_horizon else "offline_eval_no_successful_horizons",
                "per_horizon": per_horizon,
            }
        else:
            base_raw = float(score_sum) / float(weight_sum)
            raw_meta[tr] = {"reason": "ok", "per_horizon": per_horizon}

        # Evidence quality penalty:
        # - If only short horizons (e.g., 5d) succeed while 20/60 fail, shrink hard.
        if attempted_weight_sum > 0.0:
            evidence_quality = float(success_weight_sum) / float(attempted_weight_sum)
        else:
            evidence_quality = 0.0

        # Data quality penalty: reflect partial-data filtering ratio.
        if data_quality_weight_sum > 0.0:
            data_quality = float(data_quality_sum) / float(data_quality_weight_sum)
        else:
            data_quality = 1.0

        # Plan coverage penalty: reflect missing plan days within a horizon window.
        if coverage_quality_weight_sum > 0.0:
            plan_coverage = float(coverage_quality_sum) / float(coverage_quality_weight_sum)
        else:
            plan_coverage = 1.0

        final_raw = (
            float(base_raw)
            * float(evidence_quality)
            * float(data_quality)
            * float(plan_coverage)
        )
        raw_scores[tr] = float(max(0.01, final_raw))
        raw_meta[tr]["evidence_quality"] = float(evidence_quality)
        raw_meta[tr]["data_quality"] = float(data_quality)
        raw_meta[tr]["plan_coverage"] = float(plan_coverage)
        raw_meta[tr]["market_env_multiplier"] = 1.0

    missing = [
        t for t, meta in raw_meta.items() if (meta or {}).get("reason") == "offline_eval_missing_trader_key"
    ]
    if missing:
        out_diag["missing_trader_keys"] = list(missing)
        if len(missing) >= len(trader_types):
            out_diag["reason"] = "offline_eval_all_trader_keys_missing"
        else:
            out_diag["reason"] = "offline_eval_partial_trader_keys_missing"

    if not raw_scores:
        out_diag["reason"] = "offline_eval_no_trader_keys"
        return {}, out_diag

    # Evidence-quality gate (赚钱语义优先):
    # - If offline-eval exists but provides weak/partial evidence, do NOT overwrite last weights.
    # - Carry-forward last weights instead (bounded by cfg.offline_eval_carry_forward_max_staleness_trading_days).
    try:
        def _f(d: dict[str, Any] | None, key: str, default: float) -> float:
            try:
                if not isinstance(d, dict):
                    return float(default)
                v = d.get(key)
                if v is None:
                    return float(default)
                return float(v)
            except (TypeError, ValueError, OverflowError):
                return float(default)

        per_trader_quality: dict[str, dict[str, float]] = {}
        low_quality: list[str] = []
        for tr in trader_types:
            meta = raw_meta.get(tr) if isinstance(raw_meta, dict) else None
            ev = _f(meta if isinstance(meta, dict) else None, "evidence_quality", 0.0)
            dq = _f(meta if isinstance(meta, dict) else None, "data_quality", 1.0)
            pc = _f(meta if isinstance(meta, dict) else None, "plan_coverage", 1.0)
            per_trader_quality[str(tr)] = {
                "evidence_quality": float(ev),
                "data_quality": float(dq),
                "plan_coverage": float(pc),
            }
            if (
                ev < float(cfg.offline_eval_min_evidence_quality)
                or dq < float(cfg.offline_eval_min_data_quality)
                or pc < float(cfg.offline_eval_min_plan_coverage)
            ):
                low_quality.append(str(tr))

        min_ev_q = (
            min(v["evidence_quality"] for v in per_trader_quality.values())
            if per_trader_quality
            else 0.0
        )
        min_dq = (
            min(v["data_quality"] for v in per_trader_quality.values())
            if per_trader_quality
            else 1.0
        )
        min_pc = (
            min(v["plan_coverage"] for v in per_trader_quality.values())
            if per_trader_quality
            else 1.0
        )
        out_diag["evidence_quality_min"] = float(min_ev_q)
        out_diag["data_quality_min"] = float(min_dq)
        out_diag["plan_coverage_min"] = float(min_pc)
        out_diag["per_trader_quality"] = dict(per_trader_quality)
        out_diag["low_quality_traders"] = list(low_quality)
        out_diag["max_low_quality_traders"] = int(cfg.offline_eval_max_low_quality_traders)
        if (
            str(out_diag.get("reason") or "") == "offline_eval_all_trader_keys_missing"
            or len(low_quality) > int(cfg.offline_eval_max_low_quality_traders)
        ):
            out_diag["reason"] = "offline_eval_quality_insufficient"
            last = _load_last_weights()
            return _try_carry_forward_last_weights(
                cfg=cfg,
                trader_types=trader_types,
                as_of_date=as_of_date,
                out_diag=out_diag,
                last=last,
                weights_last_path=WEIGHTS_LAST,
            )
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
        # Be conservative if we cannot assess evidence quality.
        out_diag["reason"] = f"offline_eval_quality_gate_error:{exc}"
        last = _load_last_weights()
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )

    total = float(sum(raw_scores.values()))
    if total <= 0.0:
        out_diag["reason"] = "offline_eval_invalid_weights"
        last = _load_last_weights()
        return _try_carry_forward_last_weights(
            cfg=cfg,
            trader_types=trader_types,
            as_of_date=as_of_date,
            out_diag=out_diag,
            last=last,
            weights_last_path=WEIGHTS_LAST,
        )

    weights_new = {k: float(v) / total for k, v in raw_scores.items()}

    # Smoothing + bounded update (赚钱语义优先): reduce churn and transaction cost.
    last_payload = _load_last_weights()
    prev_raw = (
        (last_payload.get("weights") if isinstance(last_payload, dict) else None)
        if last_payload is not None
        else None
    )
    prev_norm = (
        _normalize_weights_for_traders(prev_raw, traders=trader_types)
        if isinstance(prev_raw, dict) and trader_types
        else {}
    )
    if prev_norm:
        alpha = float(cfg.offline_eval_weight_ema_alpha)
        alpha = float(max(0.0, min(1.0, alpha)))
        new_norm = _normalize_weights_for_traders(weights_new, traders=trader_types)
        blended = {
            tr: float(alpha * new_norm.get(tr, 0.0) + (1.0 - alpha) * prev_norm.get(tr, 0.0))
            for tr in trader_types
        }
        capped = _clip_delta(
            prev=prev_norm,
            target=blended,
            max_delta=float(cfg.offline_eval_weight_max_delta_per_update),
        )
        weights = _normalize_weights_for_traders(capped, traders=trader_types)
        out_diag["smoothing_applied"] = True
        out_diag["prev_weights_source"] = str(WEIGHTS_LAST).replace("\\", "/")
    else:
        weights = dict(weights_new)
        out_diag["smoothing_applied"] = False

    # Optional: apply calibrated MarketEnv->trader multipliers (shadow/apply/off).
    try:
        env_key = None
        if isinstance(market_env_trader_suggestions, dict):
            env_key = market_env_trader_suggestions.get("environment")
        weights2, me_diag = _apply_market_env_weight_policy(
            weights,
            trader_types2=trader_types,
            env_key=(str(env_key) if env_key is not None else None),
            market_env_trader_suggestions2=(
                dict(market_env_trader_suggestions)
                if isinstance(market_env_trader_suggestions, dict)
                else None
            ),
        )
        out_diag["market_env_bias"] = dict(me_diag)
        weights = dict(weights2)
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:  # pragma: no cover
        out_diag["market_env_bias"] = {"mode": "error", "status": "error", "reason": f"apply_error:{exc}"}

    out_diag["weights"] = dict(weights)
    out_diag["raw"] = dict(raw_meta)

    # Persist applied weights as SSOT (for bounded carry-forward).
    try:
        mode = "offline_eval_applied"
        try:
            me = out_diag.get("market_env_bias")
            if isinstance(me, dict) and str(me.get("mode") or "").lower() == "apply" and str(me.get("status") or "") == "ok":
                mode = "offline_eval_applied_market_env_policy"
        except AttributeError:
            mode = "offline_eval_applied"
        artifacts = _persist_weights(
            mode=str(mode),
            window_end=str(rep_end or ""),
            weights=weights,
            meta={
                "report_path": str(path).replace("\\", "/"),
                "staleness_trading_days": gap,
                "trader_types": list(trader_types),
            },
        )
        out_diag["artifacts"] = dict(artifacts)
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
        out_diag["weights_persist_error"] = str(exc)

    out_diag["mode"] = str(mode)
    return weights, out_diag


def _try_carry_forward_last_weights(
    *,
    cfg: TradingPlanGenerationConfig,
    trader_types: list[str],
    as_of_date: str,
    out_diag: dict[str, Any],
    last: dict[str, Any] | None,
    weights_last_path: Path,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Carry-forward last applied arbitration weights (bounded), else fall back to equal-weight.

    This function is facts-only: it never invents performance; it only reuses previously applied
    weights within a bounded trading-day window.
    """
    def _read_local_open_days_upto(end_ymd: str) -> list[str]:
        try:
            from config.path_manager import PathManager

            pm = PathManager()
            p = pm.get_data_dir() / "trading_calendar.csv"
            if not p.exists():
                return []
            df = pd.read_csv(p, dtype=str)
            if df.empty:
                return []
            col = None
            for c in ("cal_date", "trade_date", "date"):
                if c in df.columns:
                    col = c
                    break
            if col is None:
                return []
            if "is_open" in df.columns:
                try:
                    df = df[df["is_open"].astype(int) == 1]
                except (TypeError, ValueError, OverflowError):
                    pass
            s = df[col].astype(str).str.replace("-", "", regex=False)
            s = s[s.str.len() >= 8]
            days = sorted({str(x)[:8] for x in s.tolist() if str(x)[:8].isdigit()})
            return [d for d in days if d <= str(end_ymd)[:8]]
        except (ImportError, OSError, KeyError, TypeError, ValueError):
            return []

    def _trading_day_gap(start_ymd: str, end_ymd2: str) -> int | None:
        if not start_ymd or not end_ymd2:
            return None
        if str(end_ymd2) <= str(start_ymd):
            return 0
        days = _read_local_open_days_upto(end_ymd2)
        if not days:
            return None
        s_idx = None
        e_idx = None
        for i, d in enumerate(days):
            if d <= str(start_ymd):
                s_idx = i
            if d <= str(end_ymd2):
                e_idx = i
        if s_idx is None or e_idx is None:
            return None
        return max(0, int(e_idx) - int(s_idx))

    def _normalize(weights_raw: dict[str, Any]) -> dict[str, float]:
        base: dict[str, float] = {}
        for tr in trader_types:
            try:
                base[str(tr)] = float(weights_raw.get(str(tr), 0.0) or 0.0)
            except (AttributeError, TypeError, ValueError, OverflowError):
                base[str(tr)] = 0.0
        total = float(sum(base.values()))
        if total <= 0.0:
            n = int(len(trader_types))
            if n <= 0:
                return {}
            return {str(tr): 1.0 / float(n) for tr in trader_types}
        return {k: float(v) / total for k, v in base.items()}

    weights_raw = (last or {}).get("weights") if isinstance(last, dict) else None
    if not isinstance(weights_raw, dict) or not weights_raw:
        out_diag["mode"] = "blocked_missing_arbitration_weights"
        out_diag["carry_forward"] = {"applied": False, "reason": "weights_last_missing_or_empty"}
        return {}, out_diag

    # Determine staleness for bounded carry-forward.
    last_end = (last or {}).get("window_end") or (last or {}).get("as_of_date")
    last_end_ymd = _as_yyyymmdd(last_end)
    as_of_ymd = _as_yyyymmdd(as_of_date)
    gap = _trading_day_gap(last_end_ymd, as_of_ymd) if last_end_ymd and as_of_ymd else None
    out_diag["carry_forward"] = {
        "available": True,
        "last_path": str(weights_last_path).replace("\\", "/"),
        "last_window_end": str(last_end or ""),
        "last_generated_at": str((last or {}).get("generated_at") or ""),
        "last_mode": str((last or {}).get("mode") or ""),
        "staleness_trading_days": gap,
    }
    if last_end_ymd and as_of_ymd and last_end_ymd > as_of_ymd:
        out_diag["mode"] = "blocked_missing_arbitration_weights"
        out_diag["carry_forward"]["applied"] = False
        out_diag["carry_forward"]["reason"] = "weights_future_window_end"
        return {}, out_diag
    if gap is None:
        out_diag["mode"] = "blocked_missing_arbitration_weights"
        out_diag["carry_forward"]["applied"] = False
        out_diag["carry_forward"]["reason"] = "weights_staleness_unknown"
        return {}, out_diag

    max_gap = int(cfg.offline_eval_carry_forward_max_staleness_trading_days)
    if gap > max_gap:
        out_diag["mode"] = "blocked_missing_arbitration_weights"
        out_diag["carry_forward"]["applied"] = False
        out_diag["carry_forward"]["reason"] = "weights_expired"
        out_diag["carry_forward"]["max_staleness_trading_days"] = int(max_gap)
        return {}, out_diag

    weights = _normalize(weights_raw)
    out_diag["mode"] = "carry_forward_last_weights"
    out_diag["carry_forward"]["applied"] = True
    out_diag["weights"] = dict(weights)
    return weights, out_diag
