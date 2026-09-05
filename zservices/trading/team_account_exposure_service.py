"""
文件路径：zservices/trading/team_account_exposure_service.py
文件名：team_account_exposure_service.py
文件职责：Phase B v1 团队席位管理器总账户聚合暴露事实服务；负责输出同票/行业/主题的 facts-only 暴露快照并落盘，禁止直接改写 canonical signals/orders。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from config.path_manager import PathManager
from share.utils.stock_basic_snapshot import load_latest_stock_basic_snapshot
from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
from zinfra.utils.process_lock import ProcessLock, ProcessLockBusy, acquire_process_lock

JsonDict = dict[str, object]


def _safe_dict(raw: object) -> JsonDict:
    return dict(raw) if isinstance(raw, dict) else {}


def _safe_list(raw: object) -> list[object]:
    return list(raw) if isinstance(raw, list) else []


def _int_or_zero(value: object) -> int:
    try:
        if not isinstance(value, int | float | str):
            return 0
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def _append_str_list_value(node: JsonDict, key: str, value: str) -> None:
    current = [str(item) for item in _safe_list(node.get(key)) if str(item)]
    current.append(str(value))
    node[key] = current


@dataclass(frozen=True)
class TeamAccountExposurePaths:
    base_dir: Path

    @staticmethod
    def default() -> TeamAccountExposurePaths:
        return TeamAccountExposurePaths(base_dir=Path("runtime_data"))

    @property
    def last_path(self) -> Path:
        return self.base_dir / "team_account_exposure_last.json"

    @property
    def history_dir(self) -> Path:
        return self.base_dir / "team_account_exposure_history"

    def history_path(self, *, as_of_date: str) -> Path:
        return self.history_dir / f"{as_of_date}_team_account_exposure.json"


def _resolve_paths_from_account_config(account_config: object | None) -> TeamAccountExposurePaths:
    research_root = _resolve_research_output_root(account_config)
    if research_root is None:
        return TeamAccountExposurePaths.default()
    return TeamAccountExposurePaths(base_dir=research_root / "reports" / "team_account_exposure")


def _resolve_research_output_root(account_config: object | None) -> Path | None:
    """Resolve an explicitly bound research output root; formal configs use the default root."""
    if not isinstance(account_config, Mapping):
        return None
    if not _is_isolated_research_account(account_config):
        source = str(account_config.get("source") or "").strip().replace("\\", "/")
        if source.startswith("ssot(") and source.endswith(")"):
            source = source[5:-1].strip()
        if source.strip("/").lower() in {"runtime_data/accounting", "app/runtime_data/accounting"}:
            return None
        if source:
            raise RuntimeError("unclassified_account_requires_explicit_team_snapshot_paths")
        return None
    research_root = str(account_config.get("research_root") or "").strip()
    if not research_root:
        raise RuntimeError("research_account_requires_explicit_team_snapshot_root")
    return Path(research_root)


def _resolve_replay_root_from_account_config(account_config: object | None) -> Path | None:
    """Legacy source parser retained only for read-only compatibility tests."""
    if not isinstance(account_config, Mapping):
        return None
    source = str(account_config.get("source") or "").strip().replace("\\", "/")
    if source.startswith("ssot(") and source.endswith(")"):
        source = source[5:-1].strip()
    normalized = source.strip("/").lower()
    account_marker = "/ai_trading/runtime/accounts/"
    if account_marker in f"/{normalized}/":
        account_root = Path(source)
        if account_root.name not in {"A", "R", "F"} or account_root.parent.name != "accounts":
            raise RuntimeError("research_account_root_invalid")
        return account_root
    marker = "/ai_trading/runtime/replay/runs/"
    if marker not in f"/{normalized}/":
        source_path = Path(source)
        if source_path.name == "account_snapshot_history":
            return source_path.parent
        if source_path.name == "research_accounting":
            return source_path
        if source.startswith("isolated_account_snapshot_root(") and source.endswith(")"):
            inner = Path(source[len("isolated_account_snapshot_root(") : -1].strip())
            if inner.name == "account_snapshot_history":
                return inner.parent
        return None
    account_root = Path(source)
    if account_root.name not in {"A", "R", "F"} or account_root.parent.name != "accounts":
        raise RuntimeError("research_replay_account_root_invalid")
    replay_root = account_root.parent.parent
    if replay_root.name == "" or replay_root == account_root:
        raise RuntimeError("research_replay_root_invalid")
    return replay_root


def _is_isolated_research_account(account_config: object | None) -> bool:
    if not isinstance(account_config, Mapping):
        return False
    # An explicit research output root is itself an isolation boundary.  Do
    # not require callers to also repeat research_only/identity flags: older
    # replay builders may provide only this root.
    if str(account_config.get("research_root") or "").strip():
        return True
    identity = account_config.get("research_account_identity")
    if isinstance(identity, Mapping) and identity:
        return True
    if bool(account_config.get("research_only")):
        return True
    source = str(account_config.get("source") or "").strip().replace("\\", "/").lower()
    if not source:
        return False
    unwrapped = source[5:-1].strip() if source.startswith("ssot(") and source.endswith(")") else source
    if not unwrapped.rstrip("/").endswith("/runtime_data/accounting") and unwrapped.strip("/") != "runtime_data/accounting":
        return True
    return any(
        marker in source
        for marker in ("research", "replay", "runs", "temp", "tmp", "experiments", "shadow_runs")
    )


def _assert_research_output_paths_are_isolated(
    *, account_config: object | None, paths: TeamAccountExposurePaths
) -> None:
    """Never allow a research account to write the formal runtime snapshot path."""
    if not _is_isolated_research_account(account_config):
        return
    try:
        formal_runtime = TeamAccountExposurePaths.default().base_dir.resolve(strict=False)
        output_base = paths.base_dir.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise RuntimeError("research_team_account_exposure_path_unresolvable") from exc
    if output_base == formal_runtime:
        raise RuntimeError("research_account_requires_isolated_team_account_exposure_paths")
    if formal_runtime in output_base.parents:
        raise RuntimeError("research_account_formal_team_account_exposure_path_forbidden")


def _write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def _read_json_dict(path: Path | None) -> JsonDict | None:
    if path is None:
        return None
    try:
        with path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return None
    return dict(raw) if isinstance(raw, dict) else None


def _snapshot_as_of_date(payload: Mapping[str, object] | None) -> date | None:
    if not isinstance(payload, Mapping):
        return None
    value = str(payload.get("as_of_date") or "").strip()
    for fmt in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _should_update_last(*, last_path: Path, candidate: Mapping[str, object]) -> bool:
    """Keep the latest pointer monotonic while preserving every history row."""
    candidate_day = _snapshot_as_of_date(candidate)
    if candidate_day is None:
        return False
    current_day = _snapshot_as_of_date(_read_json_dict(last_path))
    return current_day is None or candidate_day >= current_day


def _acquire_snapshot_write_lock(last_path: Path) -> ProcessLock:
    """Serialize last/history writes for this snapshot root across workers."""
    lock_path = last_path.with_name(f"{last_path.name}.lock")
    try:
        return acquire_process_lock(path=str(lock_path), timeout_seconds=5.0)
    except ProcessLockBusy as exc:
        raise RuntimeError("team_account_exposure_snapshot_write_busy") from exc


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _normalize_yyyymmdd(value: str | None) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        s = s.replace("-", "")
    if len(s) == 8 and s.isdigit():
        return s
    return None


def _load_account_seats(account_config: object) -> JsonDict:
    if not isinstance(account_config, dict):
        return {}
    return _safe_dict(account_config.get("seats"))


def _collect_used_symbols(
    account_config: object,
    signals_list: Sequence[Mapping[str, object]] | None,
) -> tuple[list[str], list[str], list[str]]:
    current_symbols = []
    if isinstance(account_config, dict):
        positions = _safe_dict(account_config.get("positions"))
        current_symbols = [str(sym) for sym in positions.keys() if str(sym)]
    signal_symbols = []
    for row in signals_list or []:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if symbol:
            signal_symbols.append(symbol)
    current_symbols = sorted(list(dict.fromkeys(current_symbols)))
    signal_symbols = sorted(list(dict.fromkeys(signal_symbols)))
    used_symbols = sorted(list(dict.fromkeys(current_symbols + signal_symbols)))
    return current_symbols, signal_symbols, used_symbols


def _load_latest_stock_basic_snapshot(*, as_of_yyyymmdd: str) -> tuple[pd.DataFrame, JsonDict]:
    pm = PathManager()
    basic_dir = pm.get_data_dir("raw") / "stock" / "basic"
    df, diag = load_latest_stock_basic_snapshot(as_of_yyyymmdd=str(as_of_yyyymmdd), basic_dir=basic_dir)
    return df, _safe_dict(diag)


def _load_theme_membership_snapshot(*, as_of_yyyymmdd: str) -> tuple[pd.DataFrame, JsonDict]:
    diag: JsonDict = {
        "status": "missing",
        "as_of_yyyymmdd": str(as_of_yyyymmdd),
        "source": "local_ssot(ths_member)",
    }
    try:
        udm = get_local_unified_data_manager(force_new=False)
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
        diag["reason"] = f"udm_error:{exc}"
        return pd.DataFrame(), diag

    try:
        member = udm.load_sector_member(date=str(as_of_yyyymmdd))
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
        member = pd.DataFrame()
        diag["reason"] = f"load_member_error:{exc}"

    if member is None or member.empty or not {"con_code", "ts_code"}.issubset(set(member.columns)):
        diag.setdefault("reason", "sector_member_snapshot_missing_for_date")
        return pd.DataFrame(), diag

    member = member[["con_code", "ts_code"]].dropna().copy()
    member["con_code"] = member["con_code"].astype(str)
    member["ts_code"] = member["ts_code"].astype(str)
    diag["status"] = "ok"
    diag["row_count"] = int(len(member))
    return member, diag


def _build_same_symbol_exposure(
    *,
    account_seats: Mapping[str, object],
    signals_list: Sequence[Mapping[str, object]] | None,
) -> JsonDict:
    symbol_ownership: dict[str, JsonDict] = {}
    for seat_id, raw_seat in account_seats.items():
        positions = _safe_dict(_safe_dict(raw_seat).get("positions"))
        for symbol, raw_position in positions.items():
            owner_map = symbol_ownership.setdefault(str(symbol), {})
            owner_map[str(seat_id)] = _safe_dict(raw_position)
    by_symbol: JsonDict = {}
    multi_seat_symbols: list[str] = []
    for symbol, owner_map_raw in symbol_ownership.items():
        owner_map = owner_map_raw if isinstance(owner_map_raw, dict) else {}
        seats = [str(k) for k in owner_map.keys() if str(k)]
        if not seats:
            continue
        shares_total = 0.0
        for row in owner_map.values():
            if isinstance(row, dict):
                try:
                    shares_total += float(row.get("shares_total") or 0.0)
                except (TypeError, ValueError, OverflowError):
                    pass
        by_symbol[str(symbol)] = {
            "seat_count": int(len(seats)),
            "seats": list(sorted(seats)),
            "shares_total": float(shares_total),
        }
        if len(seats) >= 2:
            multi_seat_symbols.append(str(symbol))

    shared_signal_symbols: list[str] = []
    signal_owner_map: dict[str, list[str]] = {}
    for row in signals_list or []:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        owners: list[str] = []
        owner = str(row.get("owner_trader") or row.get("seat_id") or "").strip()
        if owner:
            owners.append(owner)
        supporting = _safe_list(row.get("supporting_traders"))
        for seat in supporting:
            seat_id = str(seat or "").strip()
            if seat_id:
                owners.append(seat_id)
        signal_owner_map[symbol] = sorted(list(dict.fromkeys(owners)))
        if len(signal_owner_map[symbol]) >= 2:
            shared_signal_symbols.append(symbol)

    return {
        "status": "ok",
        "multi_seat_symbol_count": int(len(multi_seat_symbols)),
        "multi_seat_symbols": list(sorted(multi_seat_symbols))[:20],
        "shared_signal_symbol_count": int(len(shared_signal_symbols)),
        "shared_signal_symbols": list(sorted(shared_signal_symbols))[:20],
        "by_symbol": dict(by_symbol),
        "signal_owner_map": dict(signal_owner_map),
    }


def _aggregate_category_exposure(
    *,
    category_name: str,
    mapping_by_symbol: dict[str, list[str]],
    current_symbols: list[str],
    signal_symbols: list[str],
) -> JsonDict:
    current_set = set(str(x) for x in current_symbols if str(x))
    signal_set = set(str(x) for x in signal_symbols if str(x))
    symbols_union = sorted(list(dict.fromkeys(list(current_set) + list(signal_set))))

    by_category: dict[str, JsonDict] = {}
    symbol_index: dict[str, list[str]] = {}
    missing_symbols: list[str] = []
    for symbol in symbols_union:
        cats = [str(x) for x in (mapping_by_symbol.get(str(symbol)) or []) if str(x)]
        if not cats:
            missing_symbols.append(str(symbol))
            continue
        symbol_index[str(symbol)] = list(cats)
        for cat in cats:
            row = by_category.setdefault(
                str(cat),
                {
                    "symbols": [],
                    "current_position_symbols": [],
                    "signal_symbols": [],
                },
            )
            _append_str_list_value(row, "symbols", str(symbol))
            if symbol in current_set:
                _append_str_list_value(row, "current_position_symbols", str(symbol))
            if symbol in signal_set:
                _append_str_list_value(row, "signal_symbols", str(symbol))

    top: list[JsonDict] = []
    for category, row in by_category.items():
        all_symbols = sorted(list(dict.fromkeys(str(item) for item in _safe_list(row.get("symbols")) if str(item))))
        held_symbols = sorted(list(dict.fromkeys(str(item) for item in _safe_list(row.get("current_position_symbols")) if str(item))))
        sig_symbols = sorted(list(dict.fromkeys(str(item) for item in _safe_list(row.get("signal_symbols")) if str(item))))
        top.append(
            {
                category_name: str(category),
                "symbol_count": int(len(all_symbols)),
                "current_position_count": int(len(held_symbols)),
                "signal_count": int(len(sig_symbols)),
                "symbols_preview": list(all_symbols[:10]),
            }
        )
    top.sort(key=lambda row: (_int_or_zero(row.get("symbol_count")), _int_or_zero(row.get("signal_count"))), reverse=True)
    crowded = [str(row.get(category_name) or "") for row in top if _int_or_zero(row.get("symbol_count")) >= 2 and str(row.get(category_name) or "")]
    return {
        "status": "ok",
        "mapped_symbol_count": int(len(symbol_index)),
        "missing_symbol_count": int(len(missing_symbols)),
        "missing_symbols_preview": list(sorted(missing_symbols)[:10]),
        "top": list(top[:10]),
        "crowded": list(crowded[:10]),
        "symbol_index": dict(symbol_index),
    }


def build_team_account_exposure_snapshot(
    *,
    as_of_date: str,
    account_config: object | None,
    signals_list: Sequence[Mapping[str, object]] | None,
) -> JsonDict:
    as_of_yyyymmdd = _normalize_yyyymmdd(str(as_of_date)) or str(as_of_date).replace("-", "")
    account_seats = _load_account_seats(account_config)
    current_symbols, signal_symbols, used_symbols = _collect_used_symbols(account_config, signals_list)

    account_source = None
    if isinstance(account_config, dict):
        account_source = str(account_config.get("source") or "").strip() or None

    same_symbol = _build_same_symbol_exposure(account_seats=account_seats, signals_list=signals_list)

    stock_basic_df, stock_basic_diag = _load_latest_stock_basic_snapshot(as_of_yyyymmdd=str(as_of_yyyymmdd))
    industry_map: dict[str, list[str]] = {}
    if isinstance(stock_basic_df, pd.DataFrame) and not stock_basic_df.empty:
        for row in stock_basic_df.itertuples(index=False):
            symbol = str(getattr(row, "ts_code", "") or "").strip()
            industry = str(getattr(row, "industry", "") or "").strip()
            if symbol and industry:
                industry_map[symbol] = [industry]
    industry_exposure = _aggregate_category_exposure(
        category_name="industry",
        mapping_by_symbol=dict(industry_map),
        current_symbols=list(current_symbols),
        signal_symbols=list(signal_symbols),
    )
    industry_exposure["source"] = dict(stock_basic_diag)
    if str(stock_basic_diag.get("status") or "") != "ok":
        industry_exposure["status"] = "missing"

    theme_member_df, theme_diag = _load_theme_membership_snapshot(as_of_yyyymmdd=str(as_of_yyyymmdd))
    theme_map: dict[str, list[str]] = {}
    if isinstance(theme_member_df, pd.DataFrame) and not theme_member_df.empty:
        grouped = theme_member_df.groupby("con_code")["ts_code"].apply(list)
        theme_map = {
            str(k): sorted(list(dict.fromkeys([str(x) for x in v if str(x)]))) for k, v in grouped.items()
        }
    theme_exposure = _aggregate_category_exposure(
        category_name="theme",
        mapping_by_symbol=dict(theme_map),
        current_symbols=list(current_symbols),
        signal_symbols=list(signal_symbols),
    )
    theme_exposure["source"] = dict(theme_diag)
    if str(theme_diag.get("status") or "") != "ok":
        theme_exposure["status"] = "missing"

    snapshot = {
        "schema_version": 1,
        "exposure_version": "team_account_exposure_v1",
        "facts_only": True,
        "status": "success",
        "reason": "ok",
        "as_of_date": str(as_of_date),
        "generated_at": _utc_now_iso(),
        "inputs": {
            "account_source": account_source,
            "account_snapshot_path": str(
                _safe_dict(account_config.get("account_snapshot")).get("path")
                if isinstance(account_config, dict)
                else ""
            ) or None,
            "current_position_symbol_count": int(len(current_symbols)),
            "signal_symbol_count": int(len(signal_symbols)),
            "used_symbol_count": int(len(used_symbols)),
            "used_symbols_preview": list(used_symbols[:15]),
        },
        "same_symbol": dict(same_symbol),
        "industry_exposure": dict(industry_exposure),
        "theme_exposure": dict(theme_exposure),
        "summary": {
            "same_symbol_multi_seat_count": _int_or_zero(same_symbol.get("multi_seat_symbol_count")),
            "same_symbol_shared_signal_count": _int_or_zero(same_symbol.get("shared_signal_symbol_count")),
            "crowded_industry_count": int(len(_safe_list(industry_exposure.get("crowded")))),
            "crowded_theme_count": int(len(_safe_list(theme_exposure.get("crowded")))),
        },
    }
    return snapshot


def build_and_persist_team_account_exposure_snapshot(
    *,
    as_of_date: str,
    account_config: object | None,
    signals_list: Sequence[Mapping[str, object]] | None,
    paths: TeamAccountExposurePaths | None = None,
) -> JsonDict:
    exposure_paths = paths or _resolve_paths_from_account_config(account_config)
    _assert_research_output_paths_are_isolated(
        account_config=account_config, paths=exposure_paths
    )
    out = build_team_account_exposure_snapshot(
        as_of_date=str(as_of_date),
        account_config=account_config,
        signals_list=list(signals_list) if isinstance(signals_list, list) else None,
    )
    out = dict(out)
    out["artifacts"] = {
        "last_path": str(exposure_paths.last_path.as_posix()),
        "history_path": str(exposure_paths.history_path(as_of_date=str(as_of_date)).as_posix()),
    }
    lock = _acquire_snapshot_write_lock(exposure_paths.last_path)
    try:
        if _should_update_last(last_path=exposure_paths.last_path, candidate=out):
            _write_json_atomic(exposure_paths.last_path, out)
        _write_json_atomic(exposure_paths.history_path(as_of_date=str(as_of_date)), out)
    finally:
        lock.release()
    return out


__all__ = [
    "TeamAccountExposurePaths",
    "build_team_account_exposure_snapshot",
    "build_and_persist_team_account_exposure_snapshot",
]
