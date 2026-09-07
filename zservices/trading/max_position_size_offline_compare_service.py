#!/usr/bin/env python3
"""
文件路径：zservices/trading/max_position_size_offline_compare_service.py
文件名：max_position_size_offline_compare_service.py
文件职责：
- 单票仓位上限多档离线对照 canonical service（facts-only）：在统一正式离线评估口径下，对比多组 `max_position_size` 的收益/回撤/换手差异。

我们想做什么（目标）：
- 用同一份本地 SSOT，把 `0.10 / 0.15 / 0.20 / 0.25 / 0.30` 这类单票仓位上限的长期表现数字化落盘，
  避免因为“感觉 20% 可能更猛”就直接放大 live 仓位。

为什么要做（贴近炒股赚钱）：
- 单票仓位上限调大，既可能提高收益，也可能只是把回撤和集中度放大；必须用统一 offline_eval 口径做多窗口对照，
  才知道它到底是在帮你赚钱，还是只是让你更容易大亏。

做完如何判断有没有用（验收）：
- 报告里必须给出：每个窗口、每个仓位上限的 `total_return / max_drawdown / turnover / trade_count`，
  以及相对基线档位（默认第一档）的差值；还要写清 window_end 当天计划里最高单票目标仓位是否真的跟着变化。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
import time
import uuid
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path
from typing import TypeAlias

from zinfra.logging import get_logger
from zservices.trading.calendar_service import TradingCalendarService, get_calendar_service
from zservices.trading.research_evidence_resolver import (
    build_offline_compare_evidence_preflight,
    calibration_evidence_for_offline_compare,
    posterior_evidence_for_offline_compare,
    research_evidence_file_sha256,
    resolve_calibration_for_window,
    resolve_posterior_for_window,
)
from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    build_trading_plan_generation_config_with_overrides,
    generate_trading_plan_for_date,
)
from zservices.trading.trading_plan_offline_evaluation_service import generate_trading_plan_offline_evaluation_report

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "max_position_size_offline_compare_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "max_position_size_offline_compare_history"
OUT_BATCH_LAST = RUNTIME_DIR / "max_position_size_offline_compare_batch_last.json"
OUT_BATCH_HIST_DIR = RUNTIME_DIR / "max_position_size_offline_compare_batch_history"
OFF_EVAL_CACHE_ROOT_ENV = "MAX_POSITION_SIZE_OFFLINE_COMPARE_OFF_EVAL_CACHE_ROOT"
OFF_EVAL_CACHE_DIR = RUNTIME_DIR / "max_position_size_offline_compare_off_eval_cache"

get_logger("trad_data.sources.local.local_loader").setLevel(logging.WARNING)
LOGGER = get_logger(__name__)
JsonDict: TypeAlias = dict[str, object]
JsonList: TypeAlias = list[object]
MetricsByPositionSize: TypeAlias = dict[str, JsonDict]


def _compare_usage_contract(*, compare_name: str) -> JsonDict:
    return {
        "result_usage_scope": "historical_attribution_only",
        "current_promote_guidance": "not_valid_for_current_promote_without_formal_current_pair",
        "usage_note": (
            f"{compare_name} 默认只回答历史归因/反事实对照，不直接构成当前生产更优证据；"
            "若后续要用于当前实施判断，必须附 formal-current 或 current-aligned replay 结果。"
        ),
        "facts_only": True,
    }


def _off_eval_cache_dir() -> Path:
    override_root = str(os.getenv(OFF_EVAL_CACHE_ROOT_ENV, "") or "").strip()
    root = Path(override_root) if override_root else OFF_EVAL_CACHE_DIR
    root.mkdir(parents=True, exist_ok=True)
    return root


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _utc_now_ts() -> float:
    return time.time()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return None


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> JsonList:
    return list(value) if isinstance(value, list) else []


def _coerce_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, str | bytes | bytearray):
            return float(value)
        if hasattr(value, "__float__"):
            return float(value)
        if hasattr(value, "__index__"):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def _to_float(value: object, default: float = 0.0) -> float:
    coerced = _coerce_float(value)
    return float(default) if coerced is None else float(coerced)


def _to_int(value: object, default: int = 0) -> int:
    try:
        if isinstance(value, str | bytes | bytearray):
            return int(value)
        if isinstance(value, int):
            return int(value)
        if isinstance(value, float):
            return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)
    return int(default)


def _sha1_12(payload: Mapping[str, object]) -> str:
    raw = json.dumps(payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


def _position_size_label(value: float) -> str:
    return format(float(value), ".4f").rstrip("0").rstrip(".")


def _position_size_tag(value: float) -> str:
    return _position_size_label(value).replace(".", "p")


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--window-end", help="YYYY-MM-DD（必须有 stock_selection_history 快照）")
    g.add_argument("--window-ends", help="批量：用逗号或空格分隔多个 YYYY-MM-DD")
    g.add_argument("--window-ends-file", help="批量：文件路径；每行一个 YYYY-MM-DD（支持 # 注释）")
    ap.add_argument("--eval-horizon-trading-days", type=int, default=60, help="offline-eval 窗口长度（交易日）")
    ap.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    ap.add_argument("--calibration-path", default=None, help="显式隔离 score-return calibration 报告路径")
    ap.add_argument("--posterior-path", default=None, help="显式隔离 position-sizing posterior 报告路径")
    ap.add_argument(
        "--account-snapshot-root",
        default=None,
        help="研究 compare 可选：隔离账户快照根目录（accounting 或 account_snapshot_history）；默认读正式 runtime_data/accounting",
    )
    ap.add_argument(
        "--research-initial-cash",
        type=float,
        default=None,
        help="研究 compare 可选：为历史窗口自动生成隔离现金账户快照；不得与 --account-snapshot-root 同时使用",
    )
    ap.add_argument("--plan-root-prefix", default="reports/max_position_size_compare")
    ap.add_argument(
        "--position-sizes",
        nargs="+",
        default=["0.10", "0.15", "0.20", "0.25", "0.30"],
        help="多个单票仓位上限（按顺序；第一档视为基线）",
    )
    ap.add_argument("--position-sizing-mode-requested", default="auto", help="off|auto|kelly_cap_only|bayes_kelly")
    ap.add_argument("--apply-mode", default="enforce", help="shadow|enforce")
    ap.add_argument("--overwrite-plans", action="store_true", help="覆盖已存在的 plan 文件")
    ap.add_argument("--skip-plan-generation", action="store_true", help="跳过计划生成，仅复用已有隔离 plan root")
    ap.add_argument("--resume", action="store_true", help="批量：若已存在同 fingerprint 的 history 结果则跳过")
    ap.add_argument("--continue-on-error", action="store_true", help="批量：单窗失败时继续跑下一个")
    ap.add_argument("--max-trade-fraction-per-day", type=float, default=0.5, help="RebalanceScheduler 每日最多推进比例（0~1）")
    ap.add_argument(
        "--plan-generation-workers",
        type=int,
        default=1,
        help="研究加速：批量预生成计划的并行 worker 数；默认 1 保持旧串行语义",
    )
    ap.add_argument("--require-evidence", action="store_true", help="若 position sizing 关键证据缺失/不就绪则直接失败")
    ap.add_argument("--print-json", action="store_true", help="打印完整 JSON（默认只打一行摘要）")
    return ap.parse_args()


def _parse_window_ends(args: argparse.Namespace) -> list[str]:
    if getattr(args, "window_end", None):
        return [str(args.window_end).strip()]
    if getattr(args, "window_ends", None):
        raw = str(args.window_ends).strip().replace(",", " ")
        parts = [p.strip() for p in raw.split() if p.strip()]
        seen: set[str] = set()
        out: list[str] = []
        for p in parts:
            if p not in seen:
                seen.add(p)
                out.append(p)
        return out
    if getattr(args, "window_ends_file", None):
        path = Path(str(args.window_ends_file))
        if not path.exists():
            raise FileNotFoundError(f"window_ends_file_not_found:{path}")
        seen_file: set[str] = set()
        out_file: list[str] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            token = s.split()[0].strip()
            if token and token not in seen_file:
                seen_file.add(token)
                out_file.append(token)
        return out_file
    raise RuntimeError("window_end_not_provided")


def _parse_position_sizes(raw_values: Sequence[object] | None) -> list[float]:
    vals = list(raw_values or [])
    if not vals:
        raise RuntimeError("position_sizes_empty")
    seen: set[str] = set()
    out: list[float] = []
    for raw in vals:
        token = str(raw).strip()
        if not token:
            continue
        try:
            value = float(token)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"invalid_position_size:{token}") from exc
        if value <= 0.0:
            raise ValueError(f"invalid_position_size_non_positive:{token}")
        key = format(value, ".8f")
        if key in seen:
            continue
        seen.add(key)
        out.append(float(value))
    if not out:
        raise RuntimeError("position_sizes_empty_after_parse")
    return out


def _plan_path_for(plan_root: Path, *, day: str) -> Path:
    from zservices.trading.trading_plan_generation_shared import plan_path_for

    return Path(plan_path_for((plan_root / str(day)).as_posix(), None))


def _snapshot_path_for(snapshot_root: Path, *, day: str) -> Path:
    return snapshot_root / f"{str(day)}_stock_selection_by_trader.json"


def _resolve_account_snapshot_history_dir(account_snapshot_root: str | Path | None) -> Path | None:
    text = str(account_snapshot_root or "").strip()
    if not text:
        return None
    root = Path(text)
    if root.name == "account_snapshot_history":
        return root
    if root.name == "accounting":
        return root / "account_snapshot_history"
    candidate = root / "account_snapshot_history"
    return candidate if candidate.exists() else root


def snapshot_has_effective_account_context(snapshot: Mapping[str, object]) -> bool:
    cash = _to_float(snapshot.get("cash"))
    total_value = _to_float(snapshot.get("current_portfolio_value"))
    positions = _dict_or_empty(snapshot.get("positions"))
    has_position = False
    for row in positions.values():
        try:
            if isinstance(row, dict):
                row_payload = _dict_or_empty(row)
                qty = max(
                    _to_float(row_payload.get("shares")),
                    _to_float(row_payload.get("shares_total")),
                )
            else:
                qty = _to_float(row)
        except (TypeError, ValueError, OverflowError):
            qty = 0.0
        if qty > 0.0:
            has_position = True
            break
    return bool(cash > 0.0 or total_value > 0.0 or has_position)


def _build_compare_account_config_from_snapshot(
    *, snapshot: Mapping[str, object], source: str, research_root: str | Path | None = None
) -> JsonDict:
    cash = _to_float(snapshot.get("cash"))
    total_value = _to_float(snapshot.get("current_portfolio_value"))
    positions = _dict_or_empty(snapshot.get("positions"))
    out: JsonDict = {
        "as_of_date": str(snapshot.get("as_of_date") or ""),
        "timezone": str(snapshot.get("timezone") or "Asia/Shanghai"),
        "source": str(source),
        # Offline compare accounts are research inputs.  Keep the identity
        # explicit so team-fact writers never have to infer isolation from a
        # source-path spelling.
        "research_only": True,
        "research_root": str(research_root or "").replace("\\", "/"),
        "research_account_identity": {
            "source": "offline_compare_account_snapshot",
            "lane_id": "compare",
            "epoch_id": f"offline_compare:{source}",
            "as_of_date": str(snapshot.get("as_of_date") or ""),
            "research_only": True,
        },
        "positions_schema_version": "account_positions_v1",
        "total_value": float(total_value),
        "cash": float(cash),
        "available_cash": float(cash),
        "positions": dict(positions),
        "seats": _dict_or_empty(snapshot.get("seats")),
        "risk_inputs": {
            "current_portfolio_value": _to_float(snapshot.get("current_portfolio_value")),
            "peak_portfolio_value": _to_float(snapshot.get("peak_portfolio_value")),
            "day_start_portfolio_value": _to_float(snapshot.get("day_start_portfolio_value")),
            "intraday_peak_portfolio_value": _to_float(snapshot.get("intraday_peak_portfolio_value")),
        },
    }
    return out


def _list_formal_named_seats() -> list[str]:
    try:
        from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES

        return [str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES if str(item)]
    except (ImportError, OSError, TypeError, ValueError, AttributeError):
        return []


def _build_research_formal_named_seat_cash_map(*, total_cash: float) -> tuple[dict[str, float], JsonDict]:
    formal_seats = _list_formal_named_seats()
    if not formal_seats:
        raise RuntimeError("formal_named_seats_missing_for_max_position_size_compare")

    normalized_cash = float(max(0.0, float(total_cash)))
    if normalized_cash <= 0.0:
        return (
            {seat_id: 0.0 for seat_id in formal_seats},
            {
                "source": "research_named_seat_cash_seed",
                "mode": "zero_cash_named_seats_v1",
                "trader_types": list(formal_seats),
                "seed_total_cash": 0.0,
            },
        )

    from zservices.accounting.account_snapshot_service import _build_reset_formal_seat_cash_seed

    seat_cash_by_id, evidence = _build_reset_formal_seat_cash_seed(total_value=normalized_cash)

    if seat_cash_by_id:
        normalized = {
            seat_id: float(max(0.0, float((seat_cash_by_id or {}).get(seat_id) or 0.0)))
            for seat_id in formal_seats
        }
        evidence_out = dict(evidence or {})
        evidence_out["source"] = "research_named_seat_cash_seed"
        evidence_out["upstream_source"] = str((evidence or {}).get("source") or "")
        evidence_out["seed_total_cash"] = float(normalized_cash)
        return normalized, evidence_out

    raise RuntimeError("formal_named_seat_cash_seed_missing_for_max_position_size_compare")


def _build_research_single_owner_seat_cash_map(
    *,
    total_cash: float,
    owner_trader: str,
) -> tuple[dict[str, float], JsonDict]:
    formal_seats = _list_formal_named_seats()
    owner = str(owner_trader or "").strip()
    if owner not in formal_seats:
        raise ValueError("research_single_owner_trader_must_be_formal_seat")

    normalized_cash = float(max(0.0, float(total_cash)))
    seat_cash_by_id = {seat_id: 0.0 for seat_id in formal_seats}
    seat_cash_by_id[owner] = normalized_cash
    return (
        seat_cash_by_id,
        {
            "source": "research_named_seat_cash_seed",
            "mode": "single_named_owner_full_cash_v1",
            "trader_types": list(formal_seats),
            "owner_trader": owner,
            "seed_total_cash": normalized_cash,
        },
    )


def _build_research_account_snapshot(
    *,
    day: str,
    initial_cash: float,
    source: str,
    single_owner_trader: str = "",
) -> JsonDict:
    cash = float(initial_cash)
    if str(single_owner_trader or "").strip():
        seat_cash_by_id, seat_seed_evidence = _build_research_single_owner_seat_cash_map(
            total_cash=float(cash),
            owner_trader=str(single_owner_trader),
        )
    else:
        seat_cash_by_id, seat_seed_evidence = _build_research_formal_named_seat_cash_map(total_cash=float(cash))
    reserved_cash_by_id = {seat_id: 0.0 for seat_id in seat_cash_by_id}
    deployable_cash_by_id = {seat_id: float(value) for seat_id, value in seat_cash_by_id.items()}
    return {
        "schema_version": 1,
        "as_of_date": str(day),
        "timezone": "Asia/Shanghai",
        "status": "ok",
        "positions_schema_version": "account_positions_v1",
        "cash": float(cash),
        "positions": {},
        "seats": {
            seat_id: {"cash": float(value), "positions": {}}
            for seat_id, value in seat_cash_by_id.items()
        },
        "seat_cash_by_id": dict(seat_cash_by_id),
        "seat_reserved_cash_by_id": dict(reserved_cash_by_id),
        "seat_deployable_cash_by_id": dict(deployable_cash_by_id),
        "current_portfolio_value": float(cash),
        "peak_portfolio_value": float(cash),
        "day_start_portfolio_value": float(cash),
        "intraday_peak_portfolio_value": float(cash),
        "evidence": {
            "source": str(source),
            "research_only": True,
            "not_governed_safe": True,
            "formal_named_seat_cash_seed": dict(seat_seed_evidence or {}),
        },
    }


def build_research_account_snapshots(
    *,
    days: list[str],
    initial_cash: float | None,
    fp_sha12: str,
    base_dir: str | Path | None = None,
    single_owner_trader: str = "",
) -> JsonDict:
    if initial_cash is None:
        return {
            "enabled": False,
            "account_snapshot_root": "",
            "account_snapshot_history_dir": "",
            "snapshot_count": 0,
        }
    cash = float(initial_cash)
    if cash <= 0.0:
        raise ValueError("research_initial_cash_must_be_positive")
    unique_days = sorted({str(x).strip() for x in days if str(x).strip()})
    if not unique_days:
        raise RuntimeError("research_account_snapshot_days_empty")

    account_root_base = (
        Path(str(base_dir))
        if base_dir is not None and str(base_dir).strip()
        else RUNTIME_DIR / "max_position_size_compare_research_accounts"
    )
    account_root = account_root_base / f"cash_{int(round(cash))}_{str(fp_sha12)}"
    hist_dir = account_root / "account_snapshot_history"
    hist_dir.mkdir(parents=True, exist_ok=True)

    owner_trader = str(single_owner_trader or "").strip()
    effective_cash = float(cash)
    reference_cash = float(cash)
    allocation_mode = "formal_named_equal_seat_v1"
    if owner_trader:
        reference_seat_cash, reference_evidence = _build_research_formal_named_seat_cash_map(
            total_cash=float(reference_cash)
        )
        effective_cash = float(reference_seat_cash.get(owner_trader) or 0.0)
        if effective_cash <= 0.0:
            raise RuntimeError("research_single_owner_equal_seat_cash_missing")
        allocation_mode = "single_trader_equal_seat_v1"

    written = 0
    first_day: str | None = None
    last_day: str | None = None
    for day in unique_days:
        payload = _build_research_account_snapshot(
            day=str(day),
            initial_cash=float(effective_cash),
            source="max_position_size_offline_compare.research_initial_cash",
            single_owner_trader=owner_trader,
        )
        if owner_trader:
            evidence = _dict_or_empty(payload.get("evidence"))
            evidence["single_trader_equal_seat"] = {
                "reference_initial_cash": float(reference_cash),
                "effective_initial_cash": float(effective_cash),
                "owner_trader": owner_trader,
                "reference_seat_seed": dict(reference_evidence),
            }
            payload["evidence"] = evidence
        _safe_write_json(hist_dir / f"{day}_account_snapshot.json", payload)
        written += 1
        first_day = first_day or str(day)
        last_day = str(day)

    return {
        "enabled": True,
        "research_only": True,
        "not_governed_safe": True,
        "initial_cash": float(effective_cash),
        "reference_initial_cash": float(reference_cash),
        "single_owner_trader": owner_trader,
        "account_allocation_mode": allocation_mode,
        "account_snapshot_root": str(account_root).replace("\\", "/"),
        "account_snapshot_history_dir": str(hist_dir).replace("\\", "/"),
        "snapshot_count": int(written),
        "first_day": first_day,
        "last_day": last_day,
    }


def try_build_compare_account_config(
    *, day: str, account_snapshot_root: str | Path | None = None,
    research_root: str | Path | None = None,
) -> JsonDict:
    hist_dir = _resolve_account_snapshot_history_dir(account_snapshot_root)
    if hist_dir is not None:
        snap = _try_read_json(hist_dir / f"{str(day)}_account_snapshot.json")
        if not isinstance(snap, dict):
            return {}
        if str(snap.get("status") or "").lower() != "ok":
            return {}
        if not snapshot_has_effective_account_context(snap):
            return {}
        return _build_compare_account_config_from_snapshot(
            snapshot=snap,
            source=f"isolated_account_snapshot_root({hist_dir.as_posix()})",
            research_root=research_root,
        )
    try:
        from zservices.accounting.account_snapshot_service import AccountSnapshotService

        snapshot_service = AccountSnapshotService()
        history_path = snapshot_service.paths.snapshot_history_path(as_of_date=str(day))
        snap = _try_read_json(history_path)
        if not isinstance(snap, dict):
            return {}
        if str(snap.get("status") or "").lower() != "ok":
            return {}
        if not snapshot_has_effective_account_context(snap):
            return {}
        provenance_failure = snapshot_service.validate_snapshot_provenance(
            snapshot=snap,
            as_of_date=str(day),
            require_provenance=True,
        )
        if provenance_failure:
            return {}
        return _build_compare_account_config_from_snapshot(
            snapshot=snap,
            source=f"formal_account_snapshot_history_readonly({history_path.as_posix()})",
            research_root=research_root,
        )
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
        return {}


def _build_plan_root(plan_root_prefix: Path, *, position_size: float) -> Path:
    return plan_root_prefix / f"cap_{_position_size_tag(position_size)}"


def _is_path_equal_or_under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _validate_max_position_size_compare_plan_root_prefix(*, plan_root_prefix: Path) -> JsonDict:
    protected_roots = {
        "formal_trading_plan_root": Path("reports/trader_plans").resolve(),
        "formal_accounting_root": Path("runtime_data/accounting").resolve(),
    }
    resolved_prefix = plan_root_prefix.resolve()
    for root_name, root in protected_roots.items():
        if _is_path_equal_or_under(resolved_prefix, root):
            return {
                "ok": False,
                "status": "error",
                "reason": "max_position_size_compare_plan_root_prefix_points_to_formal_root",
                "parameter": "plan_root_prefix",
                "protected_root": root_name,
                "plan_root_prefix": str(resolved_prefix).replace("\\", "/"),
                "formal_root": str(root).replace("\\", "/"),
                "facts_only": True,
            }
    return {"ok": True, "facts_only": True}


def _extract_metrics(rep: Mapping[str, object], *, trader_key: str) -> JsonDict:
    res = _dict_or_empty(rep.get("results"))
    blk = _dict_or_empty(res.get(trader_key))
    cand = _dict_or_empty(blk.get("candidate"))
    m = _dict_or_empty(cand.get("metrics"))
    exec_diag = _dict_or_empty(cand.get("execution_diagnostics"))
    cost = _dict_or_empty(exec_diag.get("cost"))
    turnover = cost.get("turnover")
    return {
        "success": bool(m.get("success")),
        "total_return": m.get("total_return"),
        "max_drawdown": m.get("max_drawdown"),
        "sharpe_ratio": m.get("sharpe_ratio"),
        "volatility": m.get("volatility"),
        "trade_count": m.get("trade_count"),
        "win_rate": m.get("win_rate"),
        "profit_factor": m.get("profit_factor"),
        "turnover": turnover,
        "plan_coverage_ratio": blk.get("plan_coverage_ratio"),
        "window_start": blk.get("window_start"),
        "window_end": blk.get("window_end"),
        "plan_missing_days_count": blk.get("plan_missing_days_count"),
        "cost": cost,
    }


def _delta(a: object, b: object) -> float | None:
    a_f = _coerce_float(a)
    b_f = _coerce_float(b)
    if a_f is None or b_f is None:
        return None
    return float(b_f) - float(a_f)


def _mean(values: Sequence[object]) -> float | None:
    nums: list[float] = []
    for v in values:
        coerced = _coerce_float(v)
        if coerced is None:
            continue
        nums.append(float(coerced))
    if not nums:
        return None
    return float(sum(nums) / len(nums))


def _sorted_valid_metric_pairs(
    metric_map: Mapping[str, Mapping[str, object]],
    metric_name: str,
    *,
    reverse: bool,
) -> list[tuple[str, float]]:
    vals: list[tuple[str, float]] = []
    for cap_label, metrics in metric_map.items():
        try:
            raw = metrics.get(metric_name)
            if raw is None:
                continue
            value = _coerce_float(raw)
            if value is None:
                continue
            vals.append((str(cap_label), float(value)))
        except (TypeError, ValueError, OverflowError):
            continue
    vals.sort(key=lambda x: x[1], reverse=bool(reverse))
    return vals


def _is_effective_metric_sample(metrics: Mapping[str, object]) -> bool:
    if not isinstance(metrics, dict):
        return False
    if not bool(metrics.get("success")):
        return False
    required = ("total_return", "max_drawdown", "trade_count", "turnover")
    for key in required:
        if metrics.get(key) is None:
            return False
    trade_count = _coerce_float(metrics.get("trade_count"))
    return bool(trade_count is not None and trade_count > 0.0)


def _build_effective_sample_summary(metrics_by_position_size: Mapping[str, Mapping[str, object]]) -> JsonDict:
    by_position_size: dict[str, JsonDict] = {}
    valid_labels: list[str] = []
    for label, metrics in metrics_by_position_size.items():
        is_valid = _is_effective_metric_sample(metrics)
        if is_valid:
            valid_labels.append(str(label))
        by_position_size[str(label)] = {
            "is_effective": bool(is_valid),
            "success": bool(metrics.get("success")),
            "has_total_return": metrics.get("total_return") is not None,
            "has_max_drawdown": metrics.get("max_drawdown") is not None,
            "has_trade_count": metrics.get("trade_count") is not None,
            "has_turnover": metrics.get("turnover") is not None,
            "trade_count": metrics.get("trade_count"),
            "plan_coverage_ratio": metrics.get("plan_coverage_ratio"),
            "plan_missing_days_count": metrics.get("plan_missing_days_count"),
        }
    return {
        "valid_position_sizes": list(valid_labels),
        "effective_position_size_count": int(len(valid_labels)),
        "required_position_size_count": int(len(metrics_by_position_size)),
        "all_position_sizes_effective": int(len(valid_labels)) == int(len(metrics_by_position_size)),
        "by_position_size": by_position_size,
    }


def _summarize_plan_effects_on_day(plan_path: Path) -> JsonDict | None:
    plan = _try_read_json(plan_path)
    if not isinstance(plan, dict):
        return None
    signals = _list_or_empty(plan.get("signals"))
    rows: list[JsonDict] = []
    positive_count = 0
    max_target_position = 0.0
    for row in signals:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or "").strip()
        try:
            row_payload = _dict_or_empty(row)
            target_position = _to_float(row_payload.get("target_position"))
        except (TypeError, ValueError, OverflowError):
            target_position = 0.0
        if target_position > 0.0:
            positive_count += 1
        if target_position > max_target_position:
            max_target_position = float(target_position)
        rows.append(
            {
                "symbol": sym,
                "target_position": float(target_position),
                "signal_strength": row_payload.get("signal_strength"),
                "confidence": row_payload.get("confidence"),
            }
        )
    rows.sort(key=lambda x: _to_float(x.get("target_position")), reverse=True)
    diag = _dict_or_empty(plan.get("diagnostics"))
    pos_budget = _dict_or_empty(diag.get("position_budget"))
    position_sizing = _dict_or_empty(diag.get("position_sizing"))
    return {
        "window_end_day": str(plan_path.parent.name),
        "signal_count": int(len(rows)),
        "positive_target_count": int(positive_count),
        "max_target_position": float(max_target_position),
        "top_target_positions": list(rows[:5]),
        "position_budget": {
            "target_gross_exposure": pos_budget.get("target_gross_exposure"),
            "effective_target_gross_exposure": pos_budget.get("effective_target_gross_exposure"),
            "max_position_size": pos_budget.get("max_position_size"),
        },
        "position_sizing_diag": {
            "mode_requested": position_sizing.get("mode_requested"),
            "mode_effective": position_sizing.get("mode_effective"),
            "apply_mode_requested": position_sizing.get("apply_mode_requested"),
            "apply_mode_effective": position_sizing.get("apply_mode_effective"),
            "status": position_sizing.get("status"),
            "reason": position_sizing.get("reason"),
        },
    }


_preflight_evidence = build_offline_compare_evidence_preflight


def _load_or_build_offline_eval_report(
    *,
    cache_key: Mapping[str, object] | None,
    plan_root: Path,
    window_end: str,
    hz: int,
) -> JsonDict:
    cache_path: Path | None = None
    if isinstance(cache_key, dict):
        cache_sha12 = _sha1_12(cache_key)
        cache_path = _off_eval_cache_dir() / f"{window_end}_{cache_sha12}_trading_plan_offline_eval.json"
        cached = _try_read_json(cache_path)
        if isinstance(cached, dict):
            return cached

    rep = generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root).replace("\\", "/"),
        window_end=str(window_end),
        trader_types=["default"],
        horizons=[int(hz)],
        write=False,
        evidence_mode="backfill",
    )
    payload = _dict_or_empty(rep) if isinstance(rep, dict) else {"error": "offline_eval_report_not_dict"}
    notes = payload.get("notes")
    notes_list: list[object] = notes if isinstance(notes, list) else []
    payload["notes"] = notes_list
    notes_list.append("generated_for=max_position_size_offline_compare_service off-eval cache (facts-only)")
    if cache_path is not None:
        _safe_write_json(cache_path, payload)
    return payload


def normalize_plan_generation_workers(value: object) -> int:
    return max(1, min(8, _to_int(value, default=1)))


def _inputs_fingerprint_sha1_12(*, args: argparse.Namespace) -> tuple[str, JsonDict]:
    sizes = [_position_size_label(x) for x in _parse_position_sizes(getattr(args, "position_sizes", None))]
    fp = {
        "schema_version": 2,
        "eval_horizon_trading_days": int(args.eval_horizon_trading_days),
        "snapshot_root": str(args.snapshot_root),
        "calibration_path": str(getattr(args, "calibration_path", "") or ""),
        "calibration_sha256": research_evidence_file_sha256(getattr(args, "calibration_path", None)),
        "posterior_path": str(getattr(args, "posterior_path", "") or ""),
        "posterior_sha256": research_evidence_file_sha256(getattr(args, "posterior_path", None)),
        "account_snapshot_root": str(getattr(args, "account_snapshot_root", "") or ""),
        "research_initial_cash": getattr(args, "research_initial_cash", None),
        "plan_root_prefix": str(args.plan_root_prefix),
        "position_sizes": list(sizes),
        "position_sizing_mode_requested": str(args.position_sizing_mode_requested),
        "apply_mode": str(args.apply_mode),
        "max_trade_fraction_per_day": _to_float(args.max_trade_fraction_per_day),
        "require_evidence": bool(args.require_evidence),
        "skip_plan_generation": bool(getattr(args, "skip_plan_generation", False)),
        "apply_mode_note": "facts-only compare; ExitPolicy fixed off; RebalanceScheduler fixed static_urgency_v1(enforce)",
    }
    raw = json.dumps(fp, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12], fp


def _find_latest_history_for_window_end(window_end: str) -> Path | None:
    if not OUT_HIST_DIR.exists():
        return None
    cands = list(OUT_HIST_DIR.glob(f"{window_end}_*_max_position_size_offline_compare.json"))
    if not cands:
        return None
    cands.sort(key=lambda p: p.stat().st_mtime)
    return cands[-1]


def _maybe_resume_skip(*, window_end: str, fp_sha12: str, fp_obj: Mapping[str, object]) -> JsonDict | None:
    p = _find_latest_history_for_window_end(window_end)
    if p is None:
        return None
    prev = _try_read_json(p)
    if not isinstance(prev, dict):
        return None
    prev_status = str(prev.get("status") or "")
    if prev_status not in {"ok", "invalid_no_effective_trades"}:
        return None
    fp_prev = _dict_or_empty(prev.get("inputs_fingerprint"))
    sha_prev = str(fp_prev.get("sha1_12") or "").strip()
    if sha_prev:
        if sha_prev != str(fp_sha12):
            return None
    else:
        inp = _dict_or_empty(prev.get("inputs"))

        def _norm_path(x: object) -> str:
            return str(x or "").strip().replace("\\", "/")

        def _norm_str(x: object) -> str:
            return str(x or "").strip()

        def _norm_f(x: object) -> float:
            coerced = _coerce_float(x)
            return float("nan") if coerced is None else float(coerced)

        same = True
        same = same and (_norm_str(inp.get("eval_horizon_trading_days")) == _norm_str(fp_obj.get("eval_horizon_trading_days")))
        same = same and (_norm_path(inp.get("snapshot_root")) == _norm_path(fp_obj.get("snapshot_root")))
        same = same and (_norm_path(inp.get("account_snapshot_root")) == _norm_path(fp_obj.get("account_snapshot_root")))
        same = same and (_norm_str(inp.get("research_initial_cash")) == _norm_str(fp_obj.get("research_initial_cash")))
        same = same and (_norm_path(inp.get("plan_root_prefix")) == _norm_path(fp_obj.get("plan_root_prefix")))
        same = same and (_norm_str(inp.get("position_sizing_mode_requested")) == _norm_str(fp_obj.get("position_sizing_mode_requested")))
        same = same and (_norm_str(inp.get("apply_mode")) == _norm_str(fp_obj.get("apply_mode")))
        same = same and (_norm_f(inp.get("max_trade_fraction_per_day")) == _norm_f(fp_obj.get("max_trade_fraction_per_day")))
        same = same and (bool(inp.get("require_evidence")) == bool(fp_obj.get("require_evidence")))
        same = same and (bool(inp.get("skip_plan_generation")) == bool(fp_obj.get("skip_plan_generation")))
        same = same and (_list_or_empty(inp.get("position_sizes")) == _list_or_empty(fp_obj.get("position_sizes")))
        if not same:
            return None
    if prev_status != "ok":
        prev = dict(prev)
        prev["notes"] = _list_or_empty(prev.get("notes")) + [
            f"resume_ignored_invalid_history={p.as_posix()}:status={prev_status}"
        ]
        return None
    prev = dict(prev)
    prev["notes"] = _list_or_empty(prev.get("notes")) + [f"resume_hit:history={p.as_posix()}"]
    return prev


def _build_off_eval_cache_keys(
    *,
    fp_sha12: str,
    args: argparse.Namespace,
    position_sizes: list[float],
) -> dict[str, JsonDict]:
    out: dict[str, JsonDict] = {}
    for position_size in position_sizes:
        label = _position_size_label(position_size)
        plan_root = _build_plan_root(Path(str(args.plan_root_prefix)), position_size=position_size)
        out[label] = {
            "schema_version": 2,
            "compare_inputs_sha1_12": str(fp_sha12),
            "position_size": str(label),
            "plan_root": str(plan_root).replace("\\", "/"),
            "account_snapshot_root": str(getattr(args, "account_snapshot_root", "") or ""),
            "calibration_path": str(getattr(args, "calibration_path", "") or ""),
            "posterior_path": str(getattr(args, "posterior_path", "") or ""),
            "calibration_sha256": research_evidence_file_sha256(getattr(args, "calibration_path", None)),
            "posterior_sha256": research_evidence_file_sha256(getattr(args, "posterior_path", None)),
            "evidence_bridge_version": "paper_to_governed_in_memory_v1",
            "research_initial_cash": getattr(args, "research_initial_cash", None),
            "position_sizing_mode_requested": str(args.position_sizing_mode_requested),
            "apply_mode": str(args.apply_mode),
            "evidence_mode": "backfill",
            "eval_horizon_trading_days": int(args.eval_horizon_trading_days),
            "skip_plan_generation": bool(getattr(args, "skip_plan_generation", False)),
        }
    return out


def generate_plan_root_for_days(
    *,
    snapshot_root: Path,
    plan_root: Path,
    days_to_build: list[str],
    cfg: TradingPlanGenerationConfig,
    overwrite: bool,
    position_sizing_mode_requested: str,
    apply_mode: str,
    rebalance_scheduler_mode_requested: str,
    rebalance_scheduler_apply_mode_requested: str,
    rebalance_scheduler_max_trade_fraction_per_day: float,
    calibration_path: str | Path | None = None,
    posterior_path: str | Path | None = None,
    account_snapshot_root: str | Path | None = None,
    plan_generation_workers: int = 1,
) -> None:
    plan_root.mkdir(parents=True, exist_ok=True)
    cfg_for_compare = TradingPlanGenerationConfig(
        **{
            **cfg.__dict__,
            "position_sizing_mode_requested_override": str(position_sizing_mode_requested),
            "position_sizing_apply_mode_requested_override": str(apply_mode),
            "position_sizing_calibration_path_override": str(calibration_path) if calibration_path else None,
            "position_sizing_posterior_path_override": str(posterior_path) if posterior_path else None,
            "position_sizing_candidate_behavior_allowed_override": True,
            "rebalance_scheduler_mode_requested_override": str(rebalance_scheduler_mode_requested),
            "rebalance_scheduler_apply_mode_requested_override": str(rebalance_scheduler_apply_mode_requested),
            "rebalance_scheduler_candidate_behavior_allowed_override": True,
            "rebalance_scheduler_max_trade_fraction_per_day_override": float(
                rebalance_scheduler_max_trade_fraction_per_day
            ),
            "exit_policy_apply_mode_requested_override": "off",
        }
    )
    workers = normalize_plan_generation_workers(plan_generation_workers)

    def _generate_one(d: str) -> None:
        out_dir = plan_root / str(d)
        out_dir.mkdir(parents=True, exist_ok=True)
        plan_path = _plan_path_for(plan_root, day=str(d))
        if plan_path.exists() and not overwrite:
            return
        snap = _snapshot_path_for(snapshot_root, day=str(d))
        if not snap.exists():
            return
        day_cal = resolve_calibration_for_window(window_end=str(d), explicit_path=calibration_path)
        day_post = resolve_posterior_for_window(window_end=str(d), explicit_path=posterior_path)
        cfg_for_day = TradingPlanGenerationConfig(
            **{
                **cfg_for_compare.__dict__,
                "position_sizing_calibration_path_override": str(day_cal.get("path") or "").strip() or None,
                "position_sizing_posterior_path_override": str(day_post.get("path") or "").strip() or None,
            }
        )
        plan_inputs = {
            "default": {
                "as_of_date": str(d),
                "trader_type": None,
                "candidate_pool": {
                    "stock_selection_snapshot_paths": {
                        "runtime_history": str(snap).replace("\\", "/"),
                        "runtime_latest": str(snap).replace("\\", "/"),
                    }
                },
            }
        }
        generate_trading_plan_for_date(
            as_of_date=str(d),
            trader_types=None,
            account_config=try_build_compare_account_config(
                day=str(d),
                account_snapshot_root=account_snapshot_root,
                research_root=out_dir.parent,
            ),
            output_dir=str(out_dir).replace("\\", "/"),
            plan_inputs=plan_inputs,
            config=cfg_for_day,
            prefer_governed_output=False,
            position_sizing_calibration_evidence=calibration_evidence_for_offline_compare(
                str(day_cal.get("path") or "").strip() or None
            ),
            position_sizing_posterior_evidence=posterior_evidence_for_offline_compare(
                str(day_post.get("path") or "").strip() or None
            ),
        )

    if workers <= 1 or len(days_to_build) <= 1:
        for d in days_to_build:
            _generate_one(str(d))
        return

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(_generate_one, str(d)) for d in days_to_build]
        for fut in as_completed(futures):
            fut.result()


def run_one(
    *,
    args: argparse.Namespace,
    window_end: str,
    fp_sha12: str,
    fp_obj: Mapping[str, object],
    cal_svc: TradingCalendarService,
    preflight: Mapping[str, object],
    position_sizes: list[float],
    off_eval_cache_keys: Mapping[str, Mapping[str, object]],
    window_days_override: list[str] | None = None,
    skip_plan_generation: bool = False,
) -> JsonDict:
    hz = int(args.eval_horizon_trading_days)
    overwrite = bool(args.overwrite_plans)
    max_frac = _to_float(args.max_trade_fraction_per_day)
    plan_generation_workers = normalize_plan_generation_workers(getattr(args, "plan_generation_workers", 1))
    snapshot_root = Path(str(args.snapshot_root))
    plan_root_prefix = Path(str(args.plan_root_prefix))
    account_snapshot_root = getattr(args, "account_snapshot_root", None)
    research_account_snapshots = getattr(args, "research_account_snapshots", None)
    if isinstance(research_account_snapshots, dict) and research_account_snapshots.get("account_snapshot_root"):
        account_snapshot_root = str(research_account_snapshots.get("account_snapshot_root"))
    position_sizing_mode_requested = str(args.position_sizing_mode_requested).strip()
    apply_mode = str(args.apply_mode).strip()

    calibration_resolution = resolve_calibration_for_window(
        window_end=str(window_end), explicit_path=getattr(args, "calibration_path", None)
    )
    posterior_resolution = resolve_posterior_for_window(
        window_end=str(window_end), explicit_path=getattr(args, "posterior_path", None)
    )
    effective_calibration_path = str(calibration_resolution.get("path") or "").strip() or None
    effective_posterior_path = str(posterior_resolution.get("path") or "").strip() or None
    pre = _preflight_evidence(
        calibration_path=effective_calibration_path,
        posterior_path=effective_posterior_path,
    )
    pre["resolution"] = {
        "calibration": dict(calibration_resolution),
        "posterior": dict(posterior_resolution),
        "policy": "research_evidence_asof_window_end_v1",
    }
    calibration_preflight = _dict_or_empty(pre.get("calibration"))
    posterior_preflight = _dict_or_empty(pre.get("posterior"))
    if str(args.position_sizing_mode_requested).strip().lower() in {
        "bayes_kelly",
        "bayes_kelly_sizing_overlay_v0",
    }:
        if not bool(calibration_preflight.get("ready_for_offline_compare")):
            raise RuntimeError(
                "calibration_not_ready:"
                f"{calibration_preflight.get('status')}:{calibration_preflight.get('reason')}"
            )
        if not bool(posterior_preflight.get("ready_for_offline_compare")):
            raise RuntimeError(
                "posterior_not_ready:"
                f"{posterior_preflight.get('status')}:{posterior_preflight.get('reason')}"
            )

    if window_days_override is not None:
        window_days = [str(x) for x in window_days_override if str(x)]
    else:
        from datetime import timedelta

        start_guess = (date.fromisoformat(str(window_end)) - timedelta(days=400)).isoformat()
        res = cal_svc.get_trading_days(start_date=str(start_guess), end_date=str(window_end))
        days = [str(x) for x in (res.trading_days or []) if str(x) and str(x) <= str(window_end)]
        if not days:
            raise RuntimeError("calendar_empty_for_window_end")
        window_days = days[-hz:] if len(days) > hz else list(days)

    if not bool(skip_plan_generation):
        for position_size in position_sizes:
            cfg = build_trading_plan_generation_config_with_overrides(
                max_position_size=float(position_size),
                local_market_data_max_behind_symbols=10,
            )
            generate_plan_root_for_days(
                snapshot_root=snapshot_root,
                plan_root=_build_plan_root(plan_root_prefix, position_size=position_size),
                days_to_build=list(window_days),
                cfg=cfg,
                overwrite=overwrite,
                position_sizing_mode_requested=str(position_sizing_mode_requested),
                apply_mode=str(apply_mode),
                rebalance_scheduler_mode_requested="static_urgency_v1",
                rebalance_scheduler_apply_mode_requested="enforce",
                rebalance_scheduler_max_trade_fraction_per_day=float(max_frac),
                calibration_path=getattr(args, "calibration_path", None),
                posterior_path=getattr(args, "posterior_path", None),
                account_snapshot_root=account_snapshot_root,
                plan_generation_workers=plan_generation_workers,
            )

    trader_key = f"default__{int(hz)}"
    baseline_label = _position_size_label(position_sizes[0])
    metrics_by_position_size: MetricsByPositionSize = {}
    plan_effects_by_position_size: JsonDict = {}

    for position_size in position_sizes:
        label = _position_size_label(position_size)
        plan_root = _build_plan_root(plan_root_prefix, position_size=position_size)
        rep = _load_or_build_offline_eval_report(
            cache_key=dict(off_eval_cache_keys.get(label) or {}),
            plan_root=plan_root,
            window_end=str(window_end),
            hz=int(hz),
        )
        metrics_by_position_size[label] = _extract_metrics(rep, trader_key=trader_key)
        plan_effects_by_position_size[label] = _summarize_plan_effects_on_day(_plan_path_for(plan_root, day=str(window_end)))

    baseline_metrics = dict(metrics_by_position_size.get(baseline_label) or {})
    for _label, metrics in metrics_by_position_size.items():
        metrics["delta_vs_baseline"] = {
            "total_return": _delta(baseline_metrics.get("total_return"), metrics.get("total_return")),
            "max_drawdown": _delta(baseline_metrics.get("max_drawdown"), metrics.get("max_drawdown")),
            "sharpe_ratio": _delta(baseline_metrics.get("sharpe_ratio"), metrics.get("sharpe_ratio")),
            "volatility": _delta(baseline_metrics.get("volatility"), metrics.get("volatility")),
            "trade_count": _delta(baseline_metrics.get("trade_count"), metrics.get("trade_count")),
            "turnover": _delta(baseline_metrics.get("turnover"), metrics.get("turnover")),
        }

    total_return_rank = _sorted_valid_metric_pairs(metrics_by_position_size, "total_return", reverse=True)
    sharpe_rank = _sorted_valid_metric_pairs(metrics_by_position_size, "sharpe_ratio", reverse=True)
    drawdown_rank = _sorted_valid_metric_pairs(metrics_by_position_size, "max_drawdown", reverse=False)
    turnover_rank = _sorted_valid_metric_pairs(metrics_by_position_size, "turnover", reverse=False)
    window_td = int(len(window_days))
    effective_sample_summary = _build_effective_sample_summary(metrics_by_position_size)
    has_effective_samples = bool(effective_sample_summary.get("all_position_sizes_effective"))
    output_status = "ok" if has_effective_samples else "invalid_no_effective_trades"

    reason_metrics = {
        "window_trading_days": window_td,
        "window_start": (str(window_days[0]) if window_days else None),
        "window_end": (str(window_days[-1]) if window_days else None),
        "baseline_position_size": str(baseline_label),
        "position_sizes": [_position_size_label(x) for x in position_sizes],
        "best_total_return_position_size": total_return_rank[0][0] if total_return_rank else None,
        "best_sharpe_position_size": sharpe_rank[0][0] if sharpe_rank else None,
        "lowest_max_drawdown_position_size": drawdown_rank[0][0] if drawdown_rank else None,
        "lowest_turnover_position_size": turnover_rank[0][0] if turnover_rank else None,
        "effective_position_size_count": effective_sample_summary.get("effective_position_size_count"),
        "required_position_size_count": effective_sample_summary.get("required_position_size_count"),
        "all_position_sizes_effective": effective_sample_summary.get("all_position_sizes_effective"),
    }
    if has_effective_samples:
        reason = (
            f"window={reason_metrics['window_start']}→{reason_metrics['window_end']}({window_td} trading_days); "
            f"baseline_cap={baseline_label}; best_total_return={reason_metrics['best_total_return_position_size']}; "
            f"best_sharpe={reason_metrics['best_sharpe_position_size']}; lowest_max_drawdown={reason_metrics['lowest_max_drawdown_position_size']}"
        )
    else:
        reason = (
            f"invalid_no_effective_trades: window={reason_metrics['window_start']}→{reason_metrics['window_end']}"
            f"({window_td} trading_days); effective_position_sizes="
            f"{reason_metrics['effective_position_size_count']}/{reason_metrics['required_position_size_count']}; "
            "需要每个仓位档位都有真实交易且 total_return/max_drawdown/trade_count/turnover 非空后才允许排名"
        )

    run_id = uuid.uuid4().hex[:8]
    generated_at = _utc_now_iso()
    artifacts: JsonDict = {
        "window_days_count": int(window_td),
        "window_start": (str(window_days[0]) if window_days else None),
        "window_end": (str(window_days[-1]) if window_days else None),
        "plan_effects_on_window_end_plan": dict(plan_effects_by_position_size),
    }
    out: JsonDict = {
        "schema_version": 1,
        "run_id": str(run_id),
        "generated_at": str(generated_at),
        "status": str(output_status),
        "reason": str(reason),
        "reason_metrics": dict(reason_metrics),
        "inputs_fingerprint": {"sha1_12": str(fp_sha12), "inputs": dict(fp_obj)},
        "inputs": {
            "window_end": str(window_end),
            "eval_horizon_trading_days": int(hz),
            "snapshot_root": str(snapshot_root).replace("\\", "/"),
            "account_snapshot_root": str(account_snapshot_root or ""),
            "research_account_snapshots": dict(research_account_snapshots or {}),
            "plan_root_prefix": str(plan_root_prefix).replace("\\", "/"),
            "position_sizes": [_position_size_label(x) for x in position_sizes],
            "position_sizing_mode_requested": str(position_sizing_mode_requested),
            "apply_mode": str(apply_mode),
            "overwrite_plans": bool(overwrite),
            "skip_plan_generation": bool(skip_plan_generation),
            "max_trade_fraction_per_day": float(max_frac),
            "require_evidence": bool(args.require_evidence),
            "evidence_resolution": {
                "calibration": dict(calibration_resolution),
                "posterior": dict(posterior_resolution),
                "policy": "research_evidence_asof_window_end_v1",
            },
        },
        "preflight": dict(pre),
        "metrics": {
            "baseline_position_size": str(baseline_label),
            "by_position_size": dict(metrics_by_position_size),
            "effective_sample_summary": dict(effective_sample_summary),
            "rankings": {
                "total_return_desc": [{"position_size": k, "value": v} for (k, v) in total_return_rank],
                "sharpe_desc": [{"position_size": k, "value": v} for (k, v) in sharpe_rank],
                "max_drawdown_asc": [{"position_size": k, "value": v} for (k, v) in drawdown_rank],
                "turnover_asc": [{"position_size": k, "value": v} for (k, v) in turnover_rank],
            },
        },
        "artifacts": artifacts,
        "notes": [
            "本报告为 facts-only 离线对照：不触发下单、不改写生产配置。",
            "本工具固定 ExitPolicy=off、RebalanceScheduler=static_urgency_v1(enforce)，并固定 PositionSizing mode 为显式请求值，避免把别的变量混进仓位上限对照。",
        ],
        "usage_contract": _compare_usage_contract(compare_name="max_position_size_offline_compare"),
    }

    OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
    out_hist = OUT_HIST_DIR / f"{window_end}_{run_id}_max_position_size_offline_compare.json"
    _safe_write_json(OUT_LAST, out)
    _safe_write_json(out_hist, out)
    artifacts["out_last_path"] = str(OUT_LAST).replace("\\", "/")
    artifacts["out_hist_path"] = str(out_hist).replace("\\", "/")
    return out


def build_batch_summary(
    *,
    reports: Sequence[Mapping[str, object]],
    baseline_label: str,
    position_sizes: list[float],
) -> JsonDict:
    labels = [_position_size_label(x) for x in position_sizes]
    by_position_size: dict[str, JsonDict] = {}
    effective_reports: list[Mapping[str, object]] = []
    for report in reports:
        reason_metrics = _dict_or_empty(report.get("reason_metrics"))
        if str(report.get("status") or "") == "ok" and bool(reason_metrics.get("all_position_sizes_effective")):
            effective_reports.append(report)
    for label in labels:
        samples = []
        delta_samples = []
        best_total_return_win_count = 0
        best_sharpe_win_count = 0
        lowest_max_drawdown_win_count = 0
        lowest_turnover_win_count = 0
        success_count = 0
        for report in effective_reports:
            metrics_root = _dict_or_empty(report.get("metrics"))
            by_position_size_metrics = _dict_or_empty(metrics_root.get("by_position_size"))
            metrics = _dict_or_empty(by_position_size_metrics.get(label))
            if not metrics:
                continue
            samples.append(metrics)
            if bool(metrics.get("success")):
                success_count += 1
            delta_samples.append(metrics.get("delta_vs_baseline") if isinstance(metrics.get("delta_vs_baseline"), dict) else {})
            reason_metrics = _dict_or_empty(report.get("reason_metrics"))
            if str(reason_metrics.get("best_total_return_position_size") or "") == label:
                best_total_return_win_count += 1
            if str(reason_metrics.get("best_sharpe_position_size") or "") == label:
                best_sharpe_win_count += 1
            if str(reason_metrics.get("lowest_max_drawdown_position_size") or "") == label:
                lowest_max_drawdown_win_count += 1
            if str(reason_metrics.get("lowest_turnover_position_size") or "") == label:
                lowest_turnover_win_count += 1

        by_position_size[label] = {
            "position_size": str(label),
            "n_windows": int(len(samples)),
            "success_count": int(success_count),
            "avg_total_return": _mean([x.get("total_return") for x in samples]),
            "avg_max_drawdown": _mean([x.get("max_drawdown") for x in samples]),
            "avg_sharpe_ratio": _mean([x.get("sharpe_ratio") for x in samples]),
            "avg_trade_count": _mean([x.get("trade_count") for x in samples]),
            "avg_turnover": _mean([x.get("turnover") for x in samples]),
            "mean_delta_total_return_vs_baseline": _mean([_dict_or_empty(x).get("total_return") for x in delta_samples]),
            "mean_delta_max_drawdown_vs_baseline": _mean([_dict_or_empty(x).get("max_drawdown") for x in delta_samples]),
            "mean_delta_sharpe_ratio_vs_baseline": _mean([_dict_or_empty(x).get("sharpe_ratio") for x in delta_samples]),
            "mean_delta_trade_count_vs_baseline": _mean([_dict_or_empty(x).get("trade_count") for x in delta_samples]),
            "mean_delta_turnover_vs_baseline": _mean([_dict_or_empty(x).get("turnover") for x in delta_samples]),
            "best_total_return_win_count": int(best_total_return_win_count),
            "best_sharpe_win_count": int(best_sharpe_win_count),
            "lowest_max_drawdown_win_count": int(lowest_max_drawdown_win_count),
            "lowest_turnover_win_count": int(lowest_turnover_win_count),
        }

    total_return_rank = sorted(
        [
            {"position_size": k, "avg_total_return": v.get("avg_total_return")}
            for k, v in by_position_size.items()
            if v.get("avg_total_return") is not None
        ],
        key=lambda x: _to_float(x.get("avg_total_return")),
        reverse=True,
    )
    drawdown_rank = sorted(
        [
            {"position_size": k, "avg_max_drawdown": v.get("avg_max_drawdown")}
            for k, v in by_position_size.items()
            if v.get("avg_max_drawdown") is not None
        ],
        key=lambda x: _to_float(x.get("avg_max_drawdown")),
    )
    sharpe_rank = sorted(
        [
            {"position_size": k, "avg_sharpe_ratio": v.get("avg_sharpe_ratio")}
            for k, v in by_position_size.items()
            if v.get("avg_sharpe_ratio") is not None
        ],
        key=lambda x: _to_float(x.get("avg_sharpe_ratio")),
        reverse=True,
    )
    return {
        "baseline_position_size": str(baseline_label),
        "n_reports": int(len([x for x in reports if isinstance(x, dict)])),
        "effective_report_count": int(len(effective_reports)),
        "invalid_report_count": int(len([x for x in reports if isinstance(x, dict)]) - len(effective_reports)),
        "effective_sample_gate": {
            "required": "每个仓位档位必须 success=true，且 total_return/max_drawdown/trade_count/turnover 非空，trade_count>0",
            "can_rank_position_sizes": bool(effective_reports),
        },
        "by_position_size": by_position_size,
        "leaderboards": {
            "avg_total_return_desc": total_return_rank,
            "avg_max_drawdown_asc": drawdown_rank,
            "avg_sharpe_ratio_desc": sharpe_rank,
        },
    }


def run_compare_from_args(args: argparse.Namespace) -> JsonDict:
    window_ends = _parse_window_ends(args)
    if not window_ends:
        raise RuntimeError("window_ends_empty")
    if str(getattr(args, "account_snapshot_root", "") or "").strip() and getattr(args, "research_initial_cash", None) is not None:
        raise ValueError("account_snapshot_root_and_research_initial_cash_are_mutually_exclusive")
    if bool(getattr(args, "skip_plan_generation", False)) and bool(args.overwrite_plans):
        raise RuntimeError("skip_plan_generation_conflicts_with_overwrite_plans")

    root_validation = _validate_max_position_size_compare_plan_root_prefix(
        plan_root_prefix=Path(str(args.plan_root_prefix)),
    )
    if root_validation.get("ok") is not True:
        return {
            "schema_version": 1,
            "run_id": "",
            "generated_at": _utc_now_iso(),
            "status": "error",
            "reason": root_validation.get("reason"),
            "error": root_validation,
            "facts_only": True,
        }

    position_sizes = _parse_position_sizes(getattr(args, "position_sizes", None))
    fp_sha12, fp_obj = _inputs_fingerprint_sha1_12(args=args)
    off_eval_cache_keys = _build_off_eval_cache_keys(fp_sha12=fp_sha12, args=args, position_sizes=position_sizes)
    is_batch = len(window_ends) > 1
    preflight = _preflight_evidence()
    cal_svc = get_calendar_service()
    plan_generation_workers = normalize_plan_generation_workers(getattr(args, "plan_generation_workers", 1))

    if bool(args.overwrite_plans) and bool(args.resume):
        args.resume = False

    batch_started_at = _utc_now_iso()
    batch_t0 = _utc_now_ts()
    items: list[JsonDict] = []
    reports_for_summary: list[JsonDict] = []

    window_days_by_end: dict[str, list[str]] = {}
    all_days: list[str] | None = None
    if is_batch:
        from datetime import timedelta

        hz = int(args.eval_horizon_trading_days)
        for we in window_ends:
            we = str(we).strip()
            if not we:
                continue
            start_guess = (date.fromisoformat(str(we)) - timedelta(days=400)).isoformat()
            res = cal_svc.get_trading_days(start_date=str(start_guess), end_date=str(we))
            days = [str(x) for x in (res.trading_days or []) if str(x) and str(x) <= str(we)]
            if not days:
                continue
            window_days_by_end[str(we)] = days[-hz:] if len(days) > hz else list(days)

        union: set[str] = set()
        for dd in window_days_by_end.values():
            for d in dd:
                if str(d):
                    union.add(str(d))
        all_days = sorted(list(union))

        if all_days and getattr(args, "research_initial_cash", None) is not None:
            research_account_snapshots = build_research_account_snapshots(
                days=list(all_days),
                initial_cash=getattr(args, "research_initial_cash", None),
                fp_sha12=str(fp_sha12),
            )
            args.research_account_snapshots = dict(research_account_snapshots)
            args.account_snapshot_root = str(research_account_snapshots.get("account_snapshot_root") or "")

        if all_days and not bool(getattr(args, "skip_plan_generation", False)):
            snapshot_root = Path(str(args.snapshot_root))
            plan_root_prefix = Path(str(args.plan_root_prefix))
            overwrite = bool(args.overwrite_plans)
            for position_size in position_sizes:
                cfg = build_trading_plan_generation_config_with_overrides(
                    max_position_size=float(position_size),
                    local_market_data_max_behind_symbols=10,
                )
                generate_plan_root_for_days(
                    snapshot_root=snapshot_root,
                    plan_root=_build_plan_root(plan_root_prefix, position_size=position_size),
                    days_to_build=list(all_days),
                    cfg=cfg,
                    overwrite=overwrite,
                    position_sizing_mode_requested=str(args.position_sizing_mode_requested).strip(),
                    apply_mode=str(args.apply_mode).strip(),
                    rebalance_scheduler_mode_requested="static_urgency_v1",
                    rebalance_scheduler_apply_mode_requested="enforce",
                    rebalance_scheduler_max_trade_fraction_per_day=float(args.max_trade_fraction_per_day),
                    calibration_path=getattr(args, "calibration_path", None),
                    posterior_path=getattr(args, "posterior_path", None),
                    account_snapshot_root=getattr(args, "account_snapshot_root", None),
                    plan_generation_workers=plan_generation_workers,
                )

    if not is_batch and getattr(args, "research_initial_cash", None) is not None:
        hz = int(args.eval_horizon_trading_days)
        from datetime import timedelta

        we0 = str(window_ends[0]).strip()
        start_guess = (date.fromisoformat(str(we0)) - timedelta(days=400)).isoformat()
        res = cal_svc.get_trading_days(start_date=str(start_guess), end_date=str(we0))
        days = [str(x) for x in (res.trading_days or []) if str(x) and str(x) <= str(we0)]
        single_window_days = days[-hz:] if len(days) > hz else list(days)
        research_account_snapshots = build_research_account_snapshots(
            days=list(single_window_days),
            initial_cash=getattr(args, "research_initial_cash", None),
            fp_sha12=str(fp_sha12),
        )
        args.research_account_snapshots = dict(research_account_snapshots)
        args.account_snapshot_root = str(research_account_snapshots.get("account_snapshot_root") or "")

    for idx, we in enumerate(window_ends, start=1):
        we = str(we).strip()
        if not we:
            continue

        if is_batch and bool(args.resume):
            prev = _maybe_resume_skip(window_end=we, fp_sha12=fp_sha12, fp_obj=fp_obj)
            if prev is not None:
                reports_for_summary.append(prev)
                reason_metrics = _dict_or_empty(prev.get("reason_metrics"))
                notes = _list_or_empty(prev.get("notes"))
                items.append(
                    {
                        "window_end": we,
                        "status": "skipped",
                        "reason": "resume_skip_existing_ok",
                        "used_history_path": notes[-1] if notes else "",
                        "best_total_return_position_size": reason_metrics.get("best_total_return_position_size"),
                        "best_sharpe_position_size": reason_metrics.get("best_sharpe_position_size"),
                        "lowest_max_drawdown_position_size": reason_metrics.get("lowest_max_drawdown_position_size"),
                        "duration_sec": 0.0,
                    }
                )
                LOGGER.info(
                    "batch_progress %s/%s window_end=%s action=skip status=ok reason=resume_hit",
                    idx,
                    len(window_ends),
                    we,
                )
                continue

        t0 = _utc_now_ts()
        started_at = _utc_now_iso()
        try:
            out = run_one(
                args=args,
                window_end=we,
                fp_sha12=fp_sha12,
                fp_obj=fp_obj,
                cal_svc=cal_svc,
                preflight=preflight,
                position_sizes=position_sizes,
                off_eval_cache_keys=off_eval_cache_keys,
                window_days_override=(window_days_by_end.get(str(we)) if is_batch else None),
                skip_plan_generation=bool(getattr(args, "skip_plan_generation", False) or (is_batch and all_days)),
            )
            ended_at = _utc_now_iso()
            dur = float(_utc_now_ts() - t0)
            out["timing"] = {"started_at_utc": started_at, "ended_at_utc": ended_at, "duration_sec": dur}
            reports_for_summary.append(out)

            out_status = str(out.get("status") or "")
            if bool(args.print_json) and not is_batch:
                sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
            else:
                rm = _dict_or_empty(out.get("reason_metrics"))
                summary_line = " ".join(
                    [
                        "max_position_size_compare_done",
                        f"window_end={we}",
                        f"status={out_status}",
                        f"baseline_cap={rm.get('baseline_position_size')}",
                        f"best_total_return={rm.get('best_total_return_position_size')}",
                        f"best_sharpe={rm.get('best_sharpe_position_size')}",
                        f"lowest_max_drawdown={rm.get('lowest_max_drawdown_position_size')}",
                        (
                            "effective_position_sizes="
                            f"{rm.get('effective_position_size_count')}/{rm.get('required_position_size_count')}"
                        ),
                        f"duration_sec={dur:.2f}",
                        f"out_last={OUT_LAST.as_posix()}",
                    ]
                )
                if is_batch:
                    LOGGER.info("%s", summary_line)
                else:
                    sys.stdout.write(summary_line + "\n")

            out_reason_metrics = _dict_or_empty(out.get("reason_metrics"))
            out_artifacts = _dict_or_empty(out.get("artifacts"))
            items.append(
                {
                    "window_end": we,
                    "status": out_status,
                    "reason": str(out.get("reason") or ""),
                    "best_total_return_position_size": out_reason_metrics.get("best_total_return_position_size"),
                    "best_sharpe_position_size": out_reason_metrics.get("best_sharpe_position_size"),
                    "lowest_max_drawdown_position_size": out_reason_metrics.get("lowest_max_drawdown_position_size"),
                    "effective_position_size_count": out_reason_metrics.get("effective_position_size_count"),
                    "required_position_size_count": out_reason_metrics.get("required_position_size_count"),
                    "all_position_sizes_effective": out_reason_metrics.get("all_position_sizes_effective"),
                    "duration_sec": dur,
                    "out_hist_path": out_artifacts.get("out_hist_path"),
                }
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
            dur = float(_utc_now_ts() - t0)
            items.append({"window_end": we, "status": "error", "error": repr(exc), "duration_sec": dur})
            LOGGER.exception(
                "max_position_size_compare_error window_end=%s duration_sec=%.2f error=%r",
                we,
                dur,
                exc,
            )
            if not bool(args.continue_on_error):
                raise

        if is_batch:
            LOGGER.info(
                "batch_progress %s/%s window_end=%s action=run duration_sec=%.2f",
                idx,
                len(window_ends),
                we,
                dur,
            )

    if is_batch:
        batch_ended_at = _utc_now_iso()
        batch_dur = float(_utc_now_ts() - batch_t0)
        batch_id = uuid.uuid4().hex[:8]
        baseline_label = _position_size_label(position_sizes[0])
        batch: JsonDict = {
            "schema_version": 1,
            "batch_id": str(batch_id),
            "generated_at": _utc_now_iso(),
            "status": "ok" if all(x.get("status") in ("ok", "skipped") for x in items) else "partial",
            "timing": {"started_at_utc": batch_started_at, "ended_at_utc": batch_ended_at, "duration_sec": batch_dur},
            "inputs_fingerprint": {"sha1_12": str(fp_sha12), "inputs": dict(fp_obj)},
            "inputs": {
                "window_ends": list(window_ends),
                "eval_horizon_trading_days": int(args.eval_horizon_trading_days),
                "snapshot_root": str(Path(str(args.snapshot_root))).replace("\\", "/"),
                "account_snapshot_root": str(getattr(args, "account_snapshot_root", "") or ""),
                "research_account_snapshots": dict(getattr(args, "research_account_snapshots", {}) or {}),
                "plan_root_prefix": str(Path(str(args.plan_root_prefix))).replace("\\", "/"),
                "position_sizes": [_position_size_label(x) for x in position_sizes],
                "position_sizing_mode_requested": str(args.position_sizing_mode_requested).strip(),
                "apply_mode": str(args.apply_mode).strip(),
                "overwrite_plans": bool(args.overwrite_plans),
                "skip_plan_generation": bool(getattr(args, "skip_plan_generation", False)),
                "require_evidence": bool(args.require_evidence),
                "resume": bool(args.resume),
                "continue_on_error": bool(args.continue_on_error),
                "max_trade_fraction_per_day": _to_float(args.max_trade_fraction_per_day),
                "plan_generation_workers": int(plan_generation_workers),
            },
            "summary": build_batch_summary(reports=reports_for_summary, baseline_label=baseline_label, position_sizes=position_sizes),
            "items": list(items),
            "notes": [
                "batch 汇总仅用于提速与可观测性；单窗口事实口径以 history JSON 为准。",
                "若要断点续跑，建议同时使用 --resume，并保持相同参数（fingerprint 相同才会跳过）。",
            ],
            "usage_contract": _compare_usage_contract(compare_name="max_position_size_offline_compare_batch"),
        }
        OUT_BATCH_HIST_DIR.mkdir(parents=True, exist_ok=True)
        out_hist = OUT_BATCH_HIST_DIR / f"{batch_started_at.replace(':', '').replace('-', '')}_{batch_id}_max_position_size_offline_compare_batch.json"
        _safe_write_json(OUT_BATCH_LAST, batch)
        _safe_write_json(out_hist, batch)
        LOGGER.info(
            "max_position_size_compare_batch_done n=%s duration_sec=%.2f out_batch_last=%s",
            len(window_ends),
            batch_dur,
            OUT_BATCH_LAST.as_posix(),
        )
        return batch

    return reports_for_summary[-1] if reports_for_summary else {"status": "error", "reason": "compare_output_missing"}


def generate_max_position_size_offline_compare_report(
    *,
    window_end: str | None = None,
    window_ends: str | None = None,
    window_ends_file: str | None = None,
    eval_horizon_trading_days: int = 60,
    snapshot_root: str = "runtime_data/stock_selection_history",
    calibration_path: str | None = None,
    posterior_path: str | None = None,
    account_snapshot_root: str | None = None,
    research_initial_cash: float | None = None,
    plan_root_prefix: str = "reports/max_position_size_compare",
    position_sizes: list[float] | list[str] | None = None,
    position_sizing_mode_requested: str = "auto",
    apply_mode: str = "enforce",
    overwrite_plans: bool = False,
    skip_plan_generation: bool = False,
    resume: bool = False,
    continue_on_error: bool = False,
    max_trade_fraction_per_day: float = 0.5,
    require_evidence: bool = False,
    plan_generation_workers: int = 1,
    print_json: bool = False,
) -> JsonDict:
    args = argparse.Namespace(
        window_end=(str(window_end).strip() if window_end is not None and str(window_end).strip() else None),
        window_ends=(str(window_ends).strip() if window_ends is not None and str(window_ends).strip() else None),
        window_ends_file=(str(window_ends_file).strip() if window_ends_file is not None and str(window_ends_file).strip() else None),
        eval_horizon_trading_days=int(eval_horizon_trading_days),
        snapshot_root=str(snapshot_root),
        calibration_path=(str(calibration_path).strip() if calibration_path is not None else None),
        posterior_path=(str(posterior_path).strip() if posterior_path is not None else None),
        account_snapshot_root=(str(account_snapshot_root).strip() if account_snapshot_root is not None else None),
        research_initial_cash=(float(research_initial_cash) if research_initial_cash is not None else None),
        research_account_snapshots={},
        plan_root_prefix=str(plan_root_prefix),
        position_sizes=list(position_sizes or [0.10, 0.15, 0.20, 0.25, 0.30]),
        position_sizing_mode_requested=str(position_sizing_mode_requested),
        apply_mode=str(apply_mode),
        overwrite_plans=bool(overwrite_plans),
        skip_plan_generation=bool(skip_plan_generation),
        resume=bool(resume),
        continue_on_error=bool(continue_on_error),
        max_trade_fraction_per_day=float(max_trade_fraction_per_day),
        require_evidence=bool(require_evidence),
        plan_generation_workers=normalize_plan_generation_workers(plan_generation_workers),
        print_json=bool(print_json),
    )
    return run_compare_from_args(args)


def main() -> int:
    run_compare_from_args(_parse_args())
    return 0


__all__ = [
    "OUT_LAST",
    "OUT_HIST_DIR",
    "OUT_BATCH_LAST",
    "OUT_BATCH_HIST_DIR",
    "OFF_EVAL_CACHE_DIR",
    "_sha1_12",
    "_load_or_build_offline_eval_report",
    "generate_max_position_size_offline_compare_report",
]


if __name__ == "__main__":
    raise SystemExit(main())
