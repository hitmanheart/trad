"""
文件路径：zservices/trading/style_fit_supervised_paired_replay_service.py
文件名：style_fit_supervised_paired_replay_service.py
文件职责：
- 生成监督式 style_fit 的最小配对回放研究证据；
- 只在隔离目录改写实验 stock_selection 快照，不改正式 registry / 正式 selector / 正式历史快照；
- 复用 production_aligned_replay、offline_eval、promotion_evidence、profit_path_diagnostics 的正式证据链。
"""

from __future__ import annotations

import json
import pickle
import shutil
import uuid
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from share.utils.stock_selection_supervised_features import build_supervised_features
from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
from zservices.trading.calendar_service import get_calendar_service

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "style_fit_supervised_paired_replay_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "style_fit_supervised_paired_replay_history"
SNAPSHOT_ROOT_BASE = RUNTIME_DIR / "style_fit_supervised_paired_replay_snapshots"
PLAN_ROOT_BASE = RUNTIME_DIR / "style_fit_supervised_paired_replay_generated_plans"
DIAG_ROOT_BASE = RUNTIME_DIR / "style_fit_supervised_paired_replay_diagnostics"
DEFAULT_TRADERS = ("default", "stable", "trend", "opportunistic", "explorer")
FORMAL_TRADERS = ("stable", "trend", "opportunistic", "explorer")


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _read_json_dict(path: Path) -> dict[str, Any]:
    try:
        if not path.exists() or not path.is_file():
            return {}
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _split_csv(raw: str | list[str] | tuple[str, ...] | None, *, default: tuple[str, ...]) -> list[str]:
    if isinstance(raw, (list, tuple)):
        items = raw
    else:
        items = str(raw or ",".join(default)).split(",")
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        value = str(item).strip()
        if not value or value in seen:
            continue
        seen.add(value)
        out.append(value)
    return out or list(default)


def _split_int_csv(raw: str | list[int] | tuple[int, ...] | None, *, default: tuple[int, ...]) -> list[int]:
    if isinstance(raw, (list, tuple)):
        items = raw
    else:
        items = str(raw or ",".join(str(x) for x in default)).split(",")
    out: list[int] = []
    seen: set[int] = set()
    for item in items:
        try:
            value = int(item)
        except Exception:
            continue
        if value <= 0 or value in seen:
            continue
        seen.add(value)
        out.append(value)
    return sorted(out) or list(default)


def _resolve_path(raw: str | Path | None, *, base_dir: Path | None = None) -> Path | None:
    text = str(raw or "").strip()
    if not text:
        return None
    path = Path(text)
    if path.is_absolute():
        return path
    if text.startswith("runtime_data/") or text.startswith("runtime_data\\"):
        return Path(text)
    if base_dir is not None:
        candidate = base_dir / path
        if candidate.exists():
            return candidate
    return path


def _existing_path_from_candidates(candidates: list[dict[str, Any]]) -> tuple[Path | None, list[dict[str, Any]]]:
    enriched: list[dict[str, Any]] = []
    first_path: Path | None = None
    for item in candidates:
        if not isinstance(item, dict):
            continue
        path = item.get("path") if isinstance(item.get("path"), Path) else None
        if path is None:
            continue
        if first_path is None:
            first_path = path
        row = {
            "source": str(item.get("source") or ""),
            "raw": str(item.get("raw") or ""),
            "resolved_path": path.as_posix(),
            "exists": bool(path.exists()),
        }
        enriched.append(row)
        if path.exists():
            return path, enriched
    return first_path, enriched


def _append_manifest_candidate(
    candidates: list[dict[str, Any]],
    *,
    raw: Any,
    source: str,
    base_dir: Path | None = None,
) -> None:
    text = str(raw or "").strip()
    if not text:
        return
    path = _resolve_path(text, base_dir=base_dir)
    if path is None:
        return
    candidates.append({"source": str(source), "raw": text, "path": path})


def _load_trading_days(*, start_date: str, end_date: str) -> list[str]:
    result = get_calendar_service().get_trading_days(start_date=str(start_date), end_date=str(end_date))
    return [str(item).strip() for item in (result.trading_days or []) if str(item).strip()]


def _snapshot_path_for(root: Path, day: str) -> Path:
    return root / f"{day}_stock_selection_by_trader.json"


def _minmax(values: list[float | None]) -> list[float | None]:
    valid = [float(v) for v in values if v is not None and np.isfinite(float(v))]
    if not valid:
        return [None for _ in values]
    lo = float(min(valid))
    hi = float(max(valid))
    if hi - lo <= 1e-12:
        return [0.5 if v is not None and np.isfinite(float(v)) else None for v in values]
    out: list[float | None] = []
    for value in values:
        if value is None or not np.isfinite(float(value)):
            out.append(None)
        else:
            out.append(float((float(value) - lo) / (hi - lo)))
    return out


class _SupervisedStyleFitScorer:
    def __init__(self, *, manifest_path: Path, lookback_days: int = 90) -> None:
        self.manifest_path = Path(manifest_path)
        self.manifest = _read_json_dict(self.manifest_path)
        self.lookback_days = int(lookback_days)
        self.models: dict[str, dict[str, Any]] = {}
        self._feature_cache: dict[tuple[str, str], dict[str, float] | None] = {}
        self._load_models()

    def _load_models(self) -> None:
        raw_models = self.manifest.get("models")
        if not isinstance(raw_models, list):
            raise ValueError(f"style_fit_shadow_manifest_missing_models:{self.manifest_path.as_posix()}")
        for item in raw_models:
            if not isinstance(item, dict) or not bool(item.get("success")):
                continue
            trader_type = str(item.get("trader_type") or "").strip().lower()
            model_path = _resolve_path(item.get("model_path"), base_dir=self.manifest_path.parent)
            if not trader_type or model_path is None or not model_path.exists():
                continue
            with model_path.open("rb") as f:
                payload = pickle.load(f)
            if not isinstance(payload, dict):
                continue
            pipeline = payload.get("pipeline")
            feature_cols = list(payload.get("feature_cols") or item.get("feature_cols") or [])
            if pipeline is None or not feature_cols:
                continue
            self.models[trader_type] = {
                "pipeline": pipeline,
                "feature_cols": [str(x) for x in feature_cols if str(x)],
                "model_path": model_path.as_posix(),
            }
        if not self.models:
            raise ValueError(f"style_fit_shadow_models_empty:{self.manifest_path.as_posix()}")

    def _build_features(self, *, symbol: str, as_of_date: str) -> dict[str, float] | None:
        key = (str(symbol), str(as_of_date))
        if key in self._feature_cache:
            return self._feature_cache[key]
        base_dt = datetime.strptime(str(as_of_date), "%Y-%m-%d").date()
        start = (base_dt - timedelta(days=self.lookback_days + 20)).isoformat()
        end = base_dt.isoformat()
        try:
            raw = get_local_unified_data_manager().get_stock_data(symbol=str(symbol), start_date=start, end_date=end)
            feats = build_supervised_features(ohlcv_df=raw, as_of_date=str(as_of_date))
        except Exception:
            feats = None
        self._feature_cache[key] = feats
        return feats

    def score(self, *, trader_type: str, symbol: str, as_of_date: str) -> float | None:
        model = self.models.get(str(trader_type).strip().lower())
        if not isinstance(model, dict):
            return None
        feats = self._build_features(symbol=str(symbol), as_of_date=str(as_of_date))
        if not isinstance(feats, dict):
            return None
        feature_cols = list(model.get("feature_cols") or [])
        row = {col: float(feats.get(col)) for col in feature_cols if feats.get(col) is not None}
        if len(row) != len(feature_cols):
            return None
        X = pd.DataFrame([row], columns=feature_cols).to_numpy(dtype=float)
        try:
            pred = model["pipeline"].predict(X)
        except Exception:
            return None
        if len(pred) <= 0:
            return None
        value = float(pred[0])
        return value if np.isfinite(value) else None


def _resolve_shadow_manifest_path(
    *,
    runtime_dir: Path,
    shadow_manifest_path: str | None,
    shadow_summary_path: str | None,
) -> tuple[Path | None, dict[str, Any]]:
    if str(shadow_manifest_path or "").strip():
        path = _resolve_path(shadow_manifest_path)
        chosen, candidates = _existing_path_from_candidates(
            [{"source": "explicit_shadow_manifest_path", "raw": str(shadow_manifest_path or ""), "path": path}]
            if path is not None
            else []
        )
        return chosen, {"source": "explicit_shadow_manifest_path", "candidates": candidates}

    if str(shadow_summary_path or "").strip():
        summary_path = _resolve_path(shadow_summary_path)
        summary = _read_json_dict(summary_path or Path(""))
        candidates: list[dict[str, Any]] = []
        summary_base = summary_path.parent if summary_path is not None else None
        smoke_root = _resolve_path(summary.get("smoke_root"))
        _append_manifest_candidate(
            candidates,
            raw=summary.get("shadow_manifest_resolved_path"),
            source="summary.shadow_manifest_resolved_path",
        )
        _append_manifest_candidate(
            candidates,
            raw=summary.get("style_fit_shadow_artifact_path"),
            source="summary.style_fit_shadow_artifact_path",
            base_dir=summary_base,
        )
        for prefix, node in (
            ("summary.manifest_shadow_fields", summary.get("manifest_shadow_fields")),
            ("summary.registry_shadow_fields", summary.get("registry_shadow_fields")),
            ("summary.weekly_meta.style_fit_shadow_maintenance", (summary.get("weekly_meta") or {}).get("style_fit_shadow_maintenance")),
            ("summary.weekly_meta.auto_promotion.current_after.metadata", (((summary.get("weekly_meta") or {}).get("auto_promotion") or {}).get("current_after") or {}).get("metadata")),
        ):
            if isinstance(node, dict):
                raw_path = node.get("style_fit_shadow_artifact_path")
                _append_manifest_candidate(
                    candidates,
                    raw=raw_path,
                    source=f"{prefix}.style_fit_shadow_artifact_path",
                    base_dir=summary_base,
                )
                if smoke_root is not None and str(raw_path or "").strip():
                    _append_manifest_candidate(
                        candidates,
                        raw=(smoke_root / str(raw_path)).as_posix(),
                        source=f"{prefix}.style_fit_shadow_artifact_path@smoke_root",
                    )
        path, candidate_facts = _existing_path_from_candidates(candidates)
        return path, {
            "source": "explicit_shadow_summary_path",
            "shadow_summary_path": str(summary_path.as_posix()) if summary_path is not None else "",
            "shadow_summary_exists": bool(summary_path.exists()) if summary_path is not None else False,
            "candidates": candidate_facts,
        }

    registry = _read_json_dict(runtime_dir / "stock_selector_registry__global.json")
    current = registry.get("current") if isinstance(registry.get("current"), dict) else {}
    meta = current.get("metadata") if isinstance(current.get("metadata"), dict) else {}
    if str(meta.get("style_fit_source_mode") or "").strip() != "supervised":
        return None, {
            "source": "registry_current",
            "reason": "current_registry_not_supervised",
            "style_fit_source_mode": str(meta.get("style_fit_source_mode") or ""),
        }
    raw_path = str(meta.get("style_fit_shadow_artifact_path") or "").strip()
    path = _resolve_path(raw_path)
    return path, {
        "source": "registry_current",
        "selector_version_id": str(current.get("version_id") or ""),
        "style_fit_shadow_version_id": str(meta.get("style_fit_shadow_version_id") or ""),
    }


def _rerank_trader_payload(
    *,
    payload: dict[str, Any],
    trader_type: str,
    as_of_date: str,
    scorer: Any,
    blend_alpha: float,
) -> tuple[dict[str, Any], dict[str, Any]]:
    symbols = [str(x) for x in list(payload.get("selected_symbols") or []) if str(x)]
    raw_scores = list(payload.get("scores") or [])
    scores: list[float | None] = []
    for idx, _symbol in enumerate(symbols):
        try:
            scores.append(float(raw_scores[idx]))
        except Exception:
            scores.append(None)

    baseline_norm = _minmax(scores)
    style_raw: list[float | None] = [
        scorer.score(trader_type=str(trader_type), symbol=symbol, as_of_date=str(as_of_date))
        for symbol in symbols
    ]
    style_norm = _minmax(style_raw)
    rows: list[dict[str, Any]] = []
    missing_style = 0
    alpha = float(min(1.0, max(0.0, float(blend_alpha))))
    for idx, symbol in enumerate(symbols):
        base = baseline_norm[idx]
        style = style_norm[idx]
        if base is None:
            base = 0.5
        if style is None:
            missing_style += 1
            style = base
        blended = float((1.0 - alpha) * float(base) + alpha * float(style))
        rows.append(
            {
                "symbol": symbol,
                "baseline_score_raw": scores[idx],
                "baseline_score_norm": float(base),
                "style_fit_score_raw": style_raw[idx],
                "style_fit_score_norm": float(style),
                "blended_score": blended,
                "original_rank": int(idx + 1),
            }
        )

    rows.sort(key=lambda row: (float(row.get("blended_score") or 0.0), -int(row.get("original_rank") or 0)), reverse=True)
    new_payload = dict(payload)
    new_payload["selected_symbols"] = [str(row["symbol"]) for row in rows]
    new_payload["scores"] = [float(row["blended_score"]) for row in rows]
    diagnostics = dict(new_payload.get("diagnostics") or {}) if isinstance(new_payload.get("diagnostics"), dict) else {}
    diagnostics["style_fit_supervised_paired_replay"] = {
        "status": "ok" if rows else "empty",
        "rerank_scope": "selected_symbols_only",
        "blend_alpha": float(alpha),
        "input_symbol_count": int(len(symbols)),
        "missing_style_fit_score_count": int(missing_style),
        "top_preview": rows[:10],
        "formal_use_allowed": False,
    }
    new_payload["diagnostics"] = diagnostics
    return new_payload, {
        "trader_type": str(trader_type),
        "input_symbol_count": int(len(symbols)),
        "missing_style_fit_score_count": int(missing_style),
        "changed_order": [str(row["symbol"]) for row in rows] != symbols,
        "top_before": symbols[:5],
        "top_after": [str(row["symbol"]) for row in rows[:5]],
    }


def _rerank_snapshot_payload(
    *,
    payload: dict[str, Any],
    scorer: Any,
    blend_alpha: float,
    trader_types: list[str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    as_of_date = str(payload.get("as_of_date") or "").strip()
    by_trader = payload.get("stock_selection_by_trader") if isinstance(payload.get("stock_selection_by_trader"), dict) else {}
    out = dict(payload)
    new_by_trader: dict[str, Any] = {}
    per_trader: dict[str, Any] = {}
    requested = {str(item).strip() for item in list(trader_types or []) if str(item).strip()} or set(FORMAL_TRADERS)
    for trader_type, trader_payload in by_trader.items():
        if str(trader_type) not in FORMAL_TRADERS or str(trader_type) not in requested or not isinstance(trader_payload, dict):
            new_by_trader[str(trader_type)] = trader_payload
            continue
        new_payload, diag = _rerank_trader_payload(
            payload=trader_payload,
            trader_type=str(trader_type),
            as_of_date=as_of_date,
            scorer=scorer,
            blend_alpha=float(blend_alpha),
        )
        new_by_trader[str(trader_type)] = new_payload
        per_trader[str(trader_type)] = diag
    out["stock_selection_by_trader"] = new_by_trader
    out["experiment"] = {
        "type": "style_fit_supervised_paired_replay_minimal",
        "rerank_scope": "selected_symbols_only",
        "blend_alpha": float(blend_alpha),
        "formal_use_allowed": False,
        "note": "研究快照：只在隔离目录重排 selected_symbols + scores，不代表正式 selector 已切换。",
    }
    return out, {"as_of_date": as_of_date, "per_trader": per_trader}


def build_style_fit_experiment_snapshots(
    *,
    source_snapshot_root: Path,
    output_snapshot_root: Path,
    start_date: str,
    end_date: str,
    blend_alpha: float,
    scorer: Any,
    trader_types: list[str] | None = None,
) -> dict[str, Any]:
    days = _load_trading_days(start_date=str(start_date), end_date=str(end_date))
    output_snapshot_root.mkdir(parents=True, exist_ok=True)
    written = 0
    missing: list[str] = []
    per_day: list[dict[str, Any]] = []
    for day in days:
        source_path = _snapshot_path_for(source_snapshot_root, day)
        if not source_path.exists():
            missing.append(str(day))
            continue
        payload = _read_json_dict(source_path)
        if not payload:
            missing.append(str(day))
            continue
        reranked, diag = _rerank_snapshot_payload(
            payload=payload,
            scorer=scorer,
            blend_alpha=float(blend_alpha),
            trader_types=list(trader_types or []),
        )
        reranked.setdefault("experiment", {})
        reranked["experiment"]["baseline_snapshot_path"] = source_path.as_posix()
        out_path = _snapshot_path_for(output_snapshot_root, day)
        _safe_write_json(out_path, reranked)
        written += 1
        per_day.append(diag)
    changed_days = 0
    for day_diag in per_day:
        traders = day_diag.get("per_trader") if isinstance(day_diag.get("per_trader"), dict) else {}
        if any(bool(row.get("changed_order")) for row in traders.values() if isinstance(row, dict)):
            changed_days += 1
    return {
        "status": "ok" if written > 0 else "error",
        "source_snapshot_root": source_snapshot_root.as_posix(),
        "output_snapshot_root": output_snapshot_root.as_posix(),
        "start_date": str(start_date),
        "end_date": str(end_date),
        "trading_days": int(len(days)),
        "snapshots_written": int(written),
        "missing_snapshot_days_count": int(len(missing)),
        "missing_snapshot_days_sample": list(missing[:10]),
        "changed_days": int(changed_days),
        "per_day_sample": per_day[:5],
        "rerank_scope": "selected_symbols_only",
        "blend_alpha": float(blend_alpha),
        "formal_use_allowed": False,
        "requested_trader_types": list(trader_types or []),
    }


def _latest_offline_eval_history_path(replay_report: dict[str, Any]) -> Path | None:
    replay = ((replay_report.get("results") or {}).get("offline_eval_replay") or {})
    items = replay.get("items") if isinstance(replay, dict) else []
    if not isinstance(items, list):
        return None
    for item in reversed(items):
        if not isinstance(item, dict):
            continue
        artifacts = item.get("artifacts") if isinstance(item.get("artifacts"), dict) else {}
        raw = str(artifacts.get("history") or "").strip()
        if raw:
            return Path(raw)
    return None


def _extract_scorecard(offline_eval: dict[str, Any]) -> dict[str, Any]:
    results = offline_eval.get("results") if isinstance(offline_eval.get("results"), dict) else {}
    rows: dict[str, Any] = {}
    for key, item in results.items():
        if not isinstance(item, dict):
            continue
        cand = item.get("candidate") if isinstance(item.get("candidate"), dict) else {}
        cand_metrics = cand.get("metrics") if isinstance(cand.get("metrics"), dict) else {}
        eq = (((item.get("baselines") or {}).get("equal_weight") or {}).get("metrics") or {})
        exec_diag = cand.get("execution_diagnostics") if isinstance(cand.get("execution_diagnostics"), dict) else {}
        cost = exec_diag.get("cost") if isinstance(exec_diag.get("cost"), dict) else {}
        rows[str(key)] = {
            "candidate_total_return": cand_metrics.get("total_return"),
            "candidate_max_drawdown": cand_metrics.get("max_drawdown"),
            "candidate_sharpe_ratio": cand_metrics.get("sharpe_ratio"),
            "equal_weight_total_return": eq.get("total_return") if isinstance(eq, dict) else None,
            "candidate_turnover": cost.get("turnover") if isinstance(cost, dict) else None,
        }
    return rows


def _safe_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        value_f = float(value)
        return value_f if np.isfinite(value_f) else None
    except Exception:
        return None


def _compare_scorecards(*, baseline: dict[str, Any], experiment: dict[str, Any]) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    improved_return = 0
    comparable = 0
    for key in sorted(set(baseline.keys()) & set(experiment.keys())):
        b = baseline.get(key) if isinstance(baseline.get(key), dict) else {}
        e = experiment.get(key) if isinstance(experiment.get(key), dict) else {}
        b_ret = _safe_float(b.get("candidate_total_return"))
        e_ret = _safe_float(e.get("candidate_total_return"))
        b_eq = _safe_float(b.get("equal_weight_total_return"))
        e_eq = _safe_float(e.get("equal_weight_total_return"))
        b_dd = _safe_float(b.get("candidate_max_drawdown"))
        e_dd = _safe_float(e.get("candidate_max_drawdown"))
        b_turn = _safe_float(b.get("candidate_turnover"))
        e_turn = _safe_float(e.get("candidate_turnover"))
        row = {
            "baseline": b,
            "experiment": e,
            "delta_candidate_total_return": (float(e_ret - b_ret) if e_ret is not None and b_ret is not None else None),
            "delta_candidate_minus_equal_weight": (
                float((e_ret - e_eq) - (b_ret - b_eq))
                if e_ret is not None and e_eq is not None and b_ret is not None and b_eq is not None
                else None
            ),
            "delta_max_drawdown": (float(e_dd - b_dd) if e_dd is not None and b_dd is not None else None),
            "delta_turnover": (float(e_turn - b_turn) if e_turn is not None and b_turn is not None else None),
        }
        if row["delta_candidate_total_return"] is not None:
            comparable += 1
            if float(row["delta_candidate_total_return"]) > 0:
                improved_return += 1
        rows[key] = row
    return {
        "comparable_items": int(comparable),
        "improved_return_items": int(improved_return),
        "rows": rows,
    }


def _plan_path_for_precheck(*, plan_root: Path, as_of_date: str, trader_type: str) -> Path:
    suffix = "default" if str(trader_type) == "default" else str(trader_type)
    return Path(plan_root) / str(as_of_date) / f"trading_plan_{suffix}.json"


def _extract_no_signal_reason(payload: dict[str, Any]) -> str:
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    trader = diagnostics.get("trader") if isinstance(diagnostics.get("trader"), dict) else {}
    trade_gate = diagnostics.get("trade_gate") if isinstance(diagnostics.get("trade_gate"), dict) else {}
    executable = diagnostics.get("executable_orders") if isinstance(diagnostics.get("executable_orders"), dict) else {}
    portfolio = diagnostics.get("portfolio") if isinstance(diagnostics.get("portfolio"), dict) else {}
    reasons = [
        f"trader:{str(trader.get('reason') or '').strip()}",
        f"plan:{str((((trade_gate.get('evidence') or {}).get('plan_summary') or {}).get('status') or '')).strip()}",
        f"exec:{str(executable.get('reason') or (((executable.get('summary') or {}).get('reason_code') or ''))).strip()}",
        f"portfolio:{str((((portfolio.get('risk_hard_limits') or {}).get('status') or '')).strip())}",
    ]
    parts = [item for item in reasons if not item.endswith(":")]
    return "|".join(parts) if parts else "no_signals_unspecified"


def _build_plan_comparability_row(
    *,
    plan_root: Path,
    trader_type: str,
    horizon: int,
    window_end: str,
) -> dict[str, Any]:
    from zservices.trading import trading_plan_offline_evaluation_service as offline_eval_svc

    end_day = date.fromisoformat(str(window_end))
    lookback_start = (end_day - timedelta(days=max(120, int(horizon) * 8))).isoformat()
    trading_days = _load_trading_days(start_date=str(lookback_start), end_date=str(window_end))
    window_days = trading_days[-int(horizon) :] if len(trading_days) > int(horizon) else list(trading_days)

    missing_days: list[str] = []
    nonempty_signal_days = 0
    total_signal_count = 0
    union_symbols: list[str] = []
    zero_reasons: Counter[str] = Counter()

    for day_str in window_days:
        payload = _read_json_dict(_plan_path_for_precheck(plan_root=plan_root, as_of_date=str(day_str), trader_type=str(trader_type)))
        if not payload:
            missing_days.append(str(day_str))
            zero_reasons["missing_plan_file"] += 1
            continue
        sig_list = offline_eval_svc._extract_signals_list(payload)
        engine_signals = offline_eval_svc._signals_to_engine_format(sig_list)
        signal_count = int(len(engine_signals))
        total_signal_count += signal_count
        if signal_count > 0:
            nonempty_signal_days += 1
            union_symbols.extend([str(row.get("symbol") or "") for row in engine_signals if str(row.get("symbol") or "")])
        else:
            zero_reasons[_extract_no_signal_reason(payload)] += 1

    universe_original = offline_eval_svc._dedup_keep_order([sym for sym in union_symbols if sym])
    window_start = window_days[0] if window_days else str(window_end)
    filtered_universe, dropped = offline_eval_svc._filter_universe_for_calendar_alignment(
        universe=universe_original,
        window_start=str(window_start),
        window_end=str(window_end),
        context={
            "service": "style_fit_supervised_paired_replay_precheck",
            "trader_type": str(trader_type),
            "horizon": int(horizon),
        },
    )
    expected_days = int(len(window_days))
    present_days = int(max(0, expected_days - len(missing_days)))
    filtered_size = int(len(filtered_universe))
    if filtered_size > 0 and present_days >= expected_days:
        status = "comparable_candidate"
    elif filtered_size > 0:
        status = "weak_candidate"
    else:
        status = "empty_universe_candidate"
    return {
        "status": str(status),
        "trader_type": str(trader_type),
        "horizon": int(horizon),
        "window_start": str(window_start),
        "window_end": str(window_end),
        "plan_days_expected": int(expected_days),
        "plan_days_present": int(present_days),
        "missing_days": list(missing_days),
        "nonempty_signal_days": int(nonempty_signal_days),
        "total_signal_count": int(total_signal_count),
        "universe_original_size": int(len(universe_original)),
        "filtered_universe_size": int(filtered_size),
        "filtered_universe_preview": list(filtered_universe[:10]),
        "dropped_universe_count": int(len([row for row in dropped if isinstance(row, dict)])),
        "zero_signal_reason_counts": dict(zero_reasons),
        "comparable": bool(filtered_size > 0),
    }


def _build_plan_comparability_precheck(
    *,
    replay_report: dict[str, Any],
    trader_types: list[str],
    horizons: list[int],
) -> dict[str, Any]:
    results = replay_report.get("results") if isinstance(replay_report.get("results"), dict) else {}
    raw_root = str(results.get("effective_plan_root") or "").strip()
    selected_window_ends = [str(item).strip() for item in list(results.get("selected_window_ends") or []) if str(item).strip()]
    if not raw_root or not selected_window_ends:
        return {
            "status": "missing_plan_root_or_window_ends",
            "effective_plan_root": raw_root,
            "selected_window_ends": list(selected_window_ends),
        }
    plan_root = Path(raw_root)
    rows_by_window_end: dict[str, Any] = {}
    comparable_candidate_count = 0
    weak_candidate_count = 0
    empty_candidate_count = 0
    recommended_window_ends: list[str] = []
    for window_end in selected_window_ends:
        item_rows: dict[str, Any] = {}
        window_has_comparable = False
        for trader_type in trader_types:
            if str(trader_type) == "default":
                continue
            for horizon in horizons:
                row = _build_plan_comparability_row(
                    plan_root=plan_root,
                    trader_type=str(trader_type),
                    horizon=int(horizon),
                    window_end=str(window_end),
                )
                key = f"{str(trader_type)}__{int(horizon)}"
                item_rows[key] = row
                if str(row.get("status") or "") == "comparable_candidate":
                    comparable_candidate_count += 1
                    window_has_comparable = True
                elif str(row.get("status") or "") == "weak_candidate":
                    weak_candidate_count += 1
                else:
                    empty_candidate_count += 1
        rows_by_window_end[str(window_end)] = item_rows
        if window_has_comparable:
            recommended_window_ends.append(str(window_end))
    return {
        "status": "ok",
        "effective_plan_root": plan_root.as_posix(),
        "selected_window_ends": list(selected_window_ends),
        "comparable_candidate_count": int(comparable_candidate_count),
        "weak_candidate_count": int(weak_candidate_count),
        "empty_candidate_count": int(empty_candidate_count),
        "recommended_window_ends": list(recommended_window_ends),
        "rows_by_window_end": rows_by_window_end,
        "facts_only": True,
    }


def _build_paired_precheck_summary(*, baseline: dict[str, Any], experiment: dict[str, Any]) -> dict[str, Any]:
    base_rows = baseline.get("rows_by_window_end") if isinstance(baseline.get("rows_by_window_end"), dict) else {}
    exp_rows = experiment.get("rows_by_window_end") if isinstance(experiment.get("rows_by_window_end"), dict) else {}
    paired_rows: dict[str, Any] = {}
    paired_comparable_items = 0
    recommended_window_ends: list[str] = []
    for window_end in sorted(set(base_rows.keys()) & set(exp_rows.keys())):
        base_window = base_rows.get(window_end) if isinstance(base_rows.get(window_end), dict) else {}
        exp_window = exp_rows.get(window_end) if isinstance(exp_rows.get(window_end), dict) else {}
        row_map: dict[str, Any] = {}
        window_ok = False
        for key in sorted(set(base_window.keys()) & set(exp_window.keys())):
            base_row = base_window.get(key) if isinstance(base_window.get(key), dict) else {}
            exp_row = exp_window.get(key) if isinstance(exp_window.get(key), dict) else {}
            comparable = bool(base_row.get("comparable")) and bool(exp_row.get("comparable"))
            if comparable:
                paired_comparable_items += 1
                window_ok = True
            row_map[key] = {
                "baseline_status": str(base_row.get("status") or ""),
                "experiment_status": str(exp_row.get("status") or ""),
                "baseline_filtered_universe_size": int(base_row.get("filtered_universe_size") or 0),
                "experiment_filtered_universe_size": int(exp_row.get("filtered_universe_size") or 0),
                "comparable": bool(comparable),
            }
        paired_rows[str(window_end)] = row_map
        if window_ok:
            recommended_window_ends.append(str(window_end))
    return {
        "status": "ok",
        "paired_comparable_items": int(paired_comparable_items),
        "recommended_window_ends": list(recommended_window_ends),
        "rows_by_window_end": paired_rows,
        "facts_only": True,
    }


def _has_ok_evidence(variant: dict[str, Any]) -> bool:
    if not isinstance(variant, dict):
        return False
    if str(variant.get("status") or "").lower() != "ok":
        return False
    evidence = variant.get("evidence") if isinstance(variant.get("evidence"), dict) else {}
    return str(evidence.get("status") or "").lower() == "ok"


def _copy_if_exists(src: Path, dst: Path) -> None:
    if src.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)


def _build_variant_evidence(
    *,
    run_id: str,
    variant: str,
    replay_report: dict[str, Any],
    preferred_horizon: int,
) -> dict[str, Any]:
    offline_eval_path = _latest_offline_eval_history_path(replay_report)
    if offline_eval_path is None or not offline_eval_path.exists():
        return {"status": "missing_offline_eval_history"}
    offline_eval = _read_json_dict(offline_eval_path)
    variant_root = DIAG_ROOT_BASE / run_id / variant
    _safe_write_json(variant_root / "production_aligned_replay_last.json", replay_report)

    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    promotion = generate_promotion_evidence_report(
        offline_eval_last_path=offline_eval_path,
        offline_eval_history_dir=offline_eval_path.parent,
        preferred_horizon=int(preferred_horizon),
        write=False,
    )
    _safe_write_json(variant_root / "promotion_evidence_last.json", promotion)
    _copy_if_exists(RUNTIME_DIR / "stock_selector_registry__global.json", variant_root / "stock_selector_registry__global.json")
    _copy_if_exists(RUNTIME_DIR / "stock_selection_quality_last.json", variant_root / "stock_selection_quality_last.json")
    _copy_if_exists(RUNTIME_DIR / "tmp" / "style_fit_shadow_report_last.json", variant_root / "tmp" / "style_fit_shadow_report_last.json")

    from zservices.preflight.profit_path_diagnostics_service import generate_profit_path_diagnostics

    profit_diag = generate_profit_path_diagnostics(
        scene_type="production_aligned_replay",
        input_root=variant_root,
        output_root=variant_root,
        scene_path=variant_root / "production_aligned_replay_last.json",
        write=True,
    )
    return {
        "status": "ok",
        "offline_eval_path": offline_eval_path.as_posix(),
        "promotion_evidence_path": (variant_root / "promotion_evidence_last.json").as_posix(),
        "profit_path_diagnostics_path": str(((profit_diag.get("artifacts") or {}).get("scene_last_path")) or ""),
        "scorecard": _extract_scorecard(offline_eval),
    }


@dataclass(frozen=True)
class StyleFitSupervisedPairedReplayRequest:
    start_date: str
    end_date: str
    trader_types: list[str] | None = None
    horizons: list[int] | None = None
    source_snapshot_root: str = "runtime_data/stock_selection_history"
    shadow_manifest_path: str = ""
    shadow_summary_path: str = ""
    blend_alpha: float = 0.05
    replay_mode: str = "rebuild_all_with_current_incumbents"
    window_sampling: str = "latest_only"
    write: bool = True
    run_replay: bool = True
    precheck_only: bool = False
    dry_run: bool = False


def generate_style_fit_supervised_paired_replay_report(
    **kwargs: Any,
) -> dict[str, Any]:
    request = StyleFitSupervisedPairedReplayRequest(**kwargs)
    started_at = _utc_now_iso()
    run_id = f"style_fit_pair_{uuid.uuid4().hex[:12]}"
    runtime_dir = RUNTIME_DIR
    trader_types = _split_csv(request.trader_types, default=DEFAULT_TRADERS)
    horizons = _split_int_csv(request.horizons, default=(5, 20, 60))
    source_root = Path(str(request.source_snapshot_root))
    experiment_snapshot_root = SNAPSHOT_ROOT_BASE / run_id

    shadow_manifest_path, shadow_resolution = _resolve_shadow_manifest_path(
        runtime_dir=runtime_dir,
        shadow_manifest_path=str(request.shadow_manifest_path or ""),
        shadow_summary_path=str(request.shadow_summary_path or ""),
    )

    out: dict[str, Any] = {
        "schema_version": "style_fit_supervised_paired_replay_v1",
        "run_id": run_id,
        "generated_at": started_at,
        "status": "ok",
        "facts_only": True,
        "request": {
            **asdict(request),
            "trader_types": list(trader_types),
            "horizons": list(horizons),
        },
        "shadow_manifest_resolution": shadow_resolution,
        "artifacts": {
            "experiment_snapshot_root": experiment_snapshot_root.as_posix(),
        },
        "formal_use_allowed": False,
    }

    if shadow_manifest_path is None or not shadow_manifest_path.exists():
        out["status"] = "error"
        out["reason"] = "supervised_style_fit_shadow_manifest_missing"
        if request.write:
            _safe_write_json(OUT_LAST, out)
        return out

    scorer = _SupervisedStyleFitScorer(manifest_path=shadow_manifest_path)
    out["shadow_manifest_path"] = shadow_manifest_path.as_posix()
    out["shadow_model_traders"] = sorted(scorer.models.keys())
    build_summary = build_style_fit_experiment_snapshots(
        source_snapshot_root=source_root,
        output_snapshot_root=experiment_snapshot_root,
        start_date=str(request.start_date),
        end_date=str(request.end_date),
        blend_alpha=float(request.blend_alpha),
        scorer=scorer,
        trader_types=list(trader_types),
    )
    out["snapshot_build"] = build_summary
    if str(build_summary.get("status") or "") != "ok":
        out["status"] = "error"
        out["reason"] = "experiment_snapshot_build_failed"
        if request.write:
            _safe_write_json(OUT_LAST, out)
        return out

    if request.run_replay and not request.dry_run:
        from zservices.trading.production_aligned_replay_service import generate_production_aligned_replay_report

        baseline_report = generate_production_aligned_replay_report(
            start_date=str(request.start_date),
            end_date=str(request.end_date),
            trader_types=list(trader_types),
            horizons=list(horizons),
            replay_mode=str(request.replay_mode),
            window_sampling=str(request.window_sampling),
            snapshot_root=source_root.as_posix(),
            generated_plan_root_base=(PLAN_ROOT_BASE / run_id / "baseline").as_posix(),
            write_reports=True,
            write_last=False,
            write_history=True,
            cleanup_history=False,
            refresh_derived=False,
            dry_run=False,
            prepare_only=bool(request.precheck_only),
            use_resume=False,
            request_source="style_fit_supervised_paired_replay_baseline",
        )
        experiment_report = generate_production_aligned_replay_report(
            start_date=str(request.start_date),
            end_date=str(request.end_date),
            trader_types=list(trader_types),
            horizons=list(horizons),
            replay_mode=str(request.replay_mode),
            window_sampling=str(request.window_sampling),
            snapshot_root=experiment_snapshot_root.as_posix(),
            generated_plan_root_base=(PLAN_ROOT_BASE / run_id / "experiment").as_posix(),
            write_reports=True,
            write_last=False,
            write_history=True,
            cleanup_history=False,
            refresh_derived=False,
            dry_run=False,
            prepare_only=bool(request.precheck_only),
            use_resume=False,
            request_source="style_fit_supervised_paired_replay_experiment",
        )
        baseline_precheck = _build_plan_comparability_precheck(
            replay_report=baseline_report,
            trader_types=list(trader_types),
            horizons=list(horizons),
        )
        experiment_precheck = _build_plan_comparability_precheck(
            replay_report=experiment_report,
            trader_types=list(trader_types),
            horizons=list(horizons),
        )
        paired_precheck = _build_paired_precheck_summary(baseline=baseline_precheck, experiment=experiment_precheck)
        out["precheck"] = {
            "baseline": baseline_precheck,
            "experiment": experiment_precheck,
            "paired": paired_precheck,
        }
        if bool(request.precheck_only):
            out["replay"] = {
                "baseline": {
                    "status": str(baseline_report.get("status") or ""),
                    "report_history_path": str(((baseline_report.get("artifacts") or {}).get("history")) or ""),
                    "effective_plan_root": str(((baseline_report.get("results") or {}).get("effective_plan_root")) or ""),
                },
                "experiment": {
                    "status": str(experiment_report.get("status") or ""),
                    "report_history_path": str(((experiment_report.get("artifacts") or {}).get("history")) or ""),
                    "effective_plan_root": str(((experiment_report.get("results") or {}).get("effective_plan_root")) or ""),
                },
            }
            out["business_acceptance"] = {
                "status": "ok",
                "reason": "paired_precheck_has_comparable_items",
                "comparable_items": int((paired_precheck.get("paired_comparable_items") or 0)),
                "formal_use_allowed": False,
            }
            if int(paired_precheck.get("paired_comparable_items") or 0) <= 0:
                out["status"] = "partial_error"
                out["reason"] = "no_comparable_precheck_items"
                out["business_acceptance"] = {
                    "status": "insufficient",
                    "reason": "plan_signals_do_not_form_comparable_universe_yet",
                    "comparable_items": 0,
                    "formal_use_allowed": False,
                }
        else:
            preferred_horizon = max(horizons) if horizons else 60
            baseline_evidence = _build_variant_evidence(
                run_id=run_id,
                variant="baseline",
                replay_report=baseline_report,
                preferred_horizon=int(preferred_horizon),
            )
            experiment_evidence = _build_variant_evidence(
                run_id=run_id,
                variant="experiment",
                replay_report=experiment_report,
                preferred_horizon=int(preferred_horizon),
            )
            out["replay"] = {
                "baseline": {
                    "status": str(baseline_report.get("status") or ""),
                    "report_history_path": str(((baseline_report.get("artifacts") or {}).get("history")) or ""),
                    "effective_plan_root": str(((baseline_report.get("results") or {}).get("effective_plan_root")) or ""),
                    "evidence": baseline_evidence,
                },
                "experiment": {
                    "status": str(experiment_report.get("status") or ""),
                    "report_history_path": str(((experiment_report.get("artifacts") or {}).get("history")) or ""),
                    "effective_plan_root": str(((experiment_report.get("results") or {}).get("effective_plan_root")) or ""),
                    "evidence": experiment_evidence,
                },
            }
            if str(baseline_report.get("status") or "").lower() in {"error", "partial_error"} or str(experiment_report.get("status") or "").lower() in {"error", "partial_error"}:
                out["status"] = "partial_error"
            b_score = baseline_evidence.get("scorecard") if isinstance(baseline_evidence.get("scorecard"), dict) else {}
            e_score = experiment_evidence.get("scorecard") if isinstance(experiment_evidence.get("scorecard"), dict) else {}
            out["compare_scorecard"] = _compare_scorecards(baseline=b_score, experiment=e_score)
            out["business_acceptance"] = {
                "status": "ok",
                "reason": "compare_scorecard_available",
                "comparable_items": int((out.get("compare_scorecard") or {}).get("comparable_items") or 0),
                "formal_use_allowed": False,
            }
            if not _has_ok_evidence((out.get("replay") or {}).get("baseline")) or not _has_ok_evidence((out.get("replay") or {}).get("experiment")):
                out["status"] = "partial_error"
                out["reason"] = "replay_evidence_incomplete"
                out["business_acceptance"] = {
                    "status": "insufficient",
                    "reason": "baseline_or_experiment_evidence_incomplete",
                    "comparable_items": int((out.get("compare_scorecard") or {}).get("comparable_items") or 0),
                    "formal_use_allowed": False,
                }
            elif int((out.get("compare_scorecard") or {}).get("comparable_items") or 0) <= 0:
                out["status"] = "partial_error"
                out["reason"] = "no_comparable_scorecard_items"
                out["business_acceptance"] = {
                    "status": "insufficient",
                    "reason": "scorecard_metrics_all_null_or_noncomparable",
                    "comparable_items": 0,
                    "formal_use_allowed": False,
                }
    else:
        out["replay"] = {
            "status": "skipped",
            "reason": "dry_run_or_run_replay_false",
        }

    if request.write:
        _safe_write_json(OUT_LAST, out)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        hist_path = OUT_HIST_DIR / f"{str(request.end_date)}_{run_id}.json"
        _safe_write_json(hist_path, out)
        out["artifacts"]["last"] = OUT_LAST.as_posix()
        out["artifacts"]["history"] = hist_path.as_posix()
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(hist_path, out)
    return out


__all__ = [
    "OUT_HIST_DIR",
    "OUT_LAST",
    "StyleFitSupervisedPairedReplayRequest",
    "build_style_fit_experiment_snapshots",
    "generate_style_fit_supervised_paired_replay_report",
]
