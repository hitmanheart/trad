"""
文件路径：zservices/trading/stock_selection_snapshot_replay_service.py
文件名：stock_selection_snapshot_replay_service.py
文件职责：
- 使用本地历史数据按交易日重放正式选股快照。
- 校验快照的时间对齐、股票池来源和正式 top-k 契约。

设计约束（防脑裂/语义优先）：
- 全程本地离线：禁止隐式下载；
- 只写调用方显式传入的 snapshot 目录，不写正式计划、账户或模型产物。
- 复用正式 selector、股票池和候选生成契约，不实现第二套选股算法。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, SupportsFloat, SupportsIndex, cast
from zoneinfo import ZoneInfo

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK
from share.contracts.unified_storage_layout import get_daily_snapshot_path_spec
from share.types import DataType
from share.utils.runtime_parse_utils import _TRADER_CANONICAL
from zinfra.logging import get_logger
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zservices.trading.selector_score_return_blend_service import (
    SCORE_RETURN_BLEND_VERSION,
    apply_score_return_blend_to_by_trader,
)

if TYPE_CHECKING:
    from pandas import DataFrame

    from share.contracts.symbol_service_contracts import IUnifiedSymbolService
    from trad_data.stock_pool_factory import StockPoolManagerFactoryLike

logger = get_logger(__name__)

JsonDict = dict[str, object]
JsonList = list[object]


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class _MarketDataManager(Protocol):
    def load_equity_market_data(self, *, as_of_date: str, universe: list[str]) -> object: ...


class _HistoricalStockPoolManager(Protocol):
    is_initialized: bool

    def initialize(self) -> None: ...

    def build_stock_pool(self, *, as_of_date: str | None = None) -> DataFrame: ...

    def _get_unified_stock_daily_dir(self) -> Path: ...

    def _list_snapshot_files(
        self,
        *,
        directory: Path,
        suffix: str,
        end_yyyymmdd: str,
    ) -> list[Path]: ...

    def _compute_local_market_features(
        self,
        *,
        symbols: list[str],
        as_of_yyyymmdd: str,
    ) -> DataFrame: ...


RECOVERABLE_TEAM_GATE_COMPARE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _to_int(value: object, default: int = 0) -> int:
    if not isinstance(value, (str, int, float)):
        return int(default)
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _safe_write_json(path: Path, payload: JsonDict) -> None:
    AtomicFileWriter.write_text(
        path,
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _json_dumps_stable(payload: JsonDict) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def calculate_stock_selection_replay_fingerprint(payload: JsonDict) -> str:
    raw = _json_dumps_stable(payload).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _file_content_identity(path: Path, *, root: Path | None = None) -> JsonDict:
    if not path.is_file():
        raise ValueError(f"replay_identity_file_missing:{path.as_posix()}")
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    relative_path = (
        path.resolve().relative_to(root.resolve()).as_posix()
        if root is not None
        else path.as_posix()
    )
    return {
        "relative_path": relative_path,
        "size_bytes": int(path.stat().st_size),
        "sha256": digest.hexdigest(),
    }


def _runtime_file_set_identity(
    *,
    root: Path,
    paths: list[Path],
    source_kind: str,
) -> JsonDict:
    unique_paths = sorted({path.resolve() for path in paths if path.is_file()})
    files = [
        _file_content_identity(path, root=root)
        for path in unique_paths
    ]
    stable: JsonDict = {
        "schema_version": "replay_runtime_file_set_identity_v1",
        "source_kind": str(source_kind),
        "files": files,
    }
    return {
        **stable,
        "status": "ready" if files else "not_available",
        "file_count": int(len(files)),
        "content_digest": calculate_stock_selection_replay_fingerprint(stable),
        "facts_only": True,
    }


def _request_content_file_issues(identity: Mapping[str, object]) -> list[str]:
    """Re-hash explicit model/manifest identities while excluding separately checked roots."""
    issues: list[str] = []

    def _visit(value: object, *, location: str) -> None:
        if isinstance(value, Mapping):
            expected_sha = str(value.get("sha256") or "").strip()
            path_text = str(
                value.get("path") or value.get("relative_path") or ""
            ).strip()
            if expected_sha and path_text:
                path = Path(path_text)
                if not path.is_file():
                    issues.append(f"{location}:missing")
                    return
                try:
                    actual = str(_file_content_identity(path).get("sha256") or "")
                except (OSError, ValueError):
                    issues.append(f"{location}:unreadable")
                    return
                if actual != expected_sha:
                    issues.append(f"{location}:content_changed")
                return
            for key, child in value.items():
                if str(key) in {"trad_data_input_receipt", "runtime_inputs"}:
                    continue
                _visit(child, location=f"{location}.{key}")
            return
        if isinstance(value, list):
            for index, child in enumerate(value):
                _visit(child, location=f"{location}[{index}]")

    _visit(identity, location="request_identity")
    return issues


def _completed_selection_task(
    history_root: Path, decision_day: str,
) -> tuple[str, datetime, datetime, JsonDict] | None:
    workflow_id = f"daily_workflow_{decision_day.replace('-', '')}"
    task_id = f"{workflow_id}_selection"
    task = _load_json(history_root / f"{task_id}.json") or {}
    metadata = _dict_or_empty(task.get("metadata"))
    if (
        task.get("task_id") != task_id
        or task.get("task_type") != "stock_selection"
        or task.get("status") != "completed"
        or metadata.get("workflow_id") != workflow_id
        or metadata.get("as_of_date") != decision_day
    ):
        return None
    zone = ZoneInfo("Asia/Shanghai")
    try:
        started = datetime.fromisoformat(str(task.get("started_at")))
        completed = datetime.fromisoformat(str(task.get("completed_at")))
    except ValueError:
        return None
    # The formal scheduler serializes its local clock in a Shanghai-TZ container.
    started = started.replace(tzinfo=zone) if started.tzinfo is None else started.astimezone(zone)
    completed = completed.replace(tzinfo=zone) if completed.tzinfo is None else completed.astimezone(zone)
    if started.date().isoformat() != decision_day or completed < started:
        return None
    return task_id, started, completed, metadata


def _formal_margin_read_evidence(
    *,
    snapshot_root: Path,
    day: str,
    file_days: Sequence[str],
    task: tuple[str, datetime, datetime, JsonDict],
) -> JsonDict:
    """Resolve common margin read evidence from the original decision's snapshot."""
    task_id, started, completed, metadata = task
    path = snapshot_root / f"{day}_stock_selection_by_trader.json"
    paths = _dict_or_empty(metadata.get("stock_selection_snapshot_paths"))
    history_path = paths.get("runtime_history")
    if not isinstance(history_path, str) or Path(history_path).resolve() != path.resolve():
        return {}
    if paths.get("latest_updated") != "true":
        return {}
    archive = _load_json(path) or {}
    by_trader = _dict_or_empty(archive.get("stock_selection_by_trader"))
    traders = {seat: _dict_or_empty(by_trader.get(seat)) for seat in _TRADER_CANONICAL}
    reads_by_trader = {
        seat: _list_or_empty(_dict_or_empty(row.get("diagnostics")).get("margin_input_reads"))
        for seat, row in traders.items()
    }
    if not any(reads_by_trader.values()):
        return {}

    trace = archive.get("trace_id")
    unavailable = {"status": "unavailable", "reason": "formal_read_evidence_unavailable"}
    evidence: JsonDict = dict.fromkeys(file_days, unavailable)
    if (
        archive.get("as_of_date") != day
        or archive.get("snapshot_schema_version") != "v2"
        or not isinstance(trace, str)
        or not trace.strip()
        or trace.startswith("startup_gap_repair_")
        or any(row.get("trace_id") != trace for row in traders.values())
    ):
        return evidence

    observed: dict[tuple[str, str, str], tuple[str, str]] = {}
    for seat, raw_reads in reads_by_trader.items():
        for value in raw_reads:
            row = _dict_or_empty(value)
            ymd, purpose = str(row.get("file_trade_date") or ""), str(row.get("purpose") or "")
            if ymd not in file_days:
                continue
            key = seat, ymd, purpose
            try:
                read_at = datetime.fromisoformat(str(row.get("read_at_utc")))
            except ValueError:
                continue
            if (
                key in observed
                or read_at.tzinfo is None
                or not started <= read_at <= completed
                or read_at.astimezone(started.tzinfo).date() != started.date()
            ):
                return evidence
            observed[key] = str(row.get("status") or ""), str(row.get("sha256") or "")

    for ymd in file_days:
        purposes = ("balance", "buy_history") if ymd == day.replace("-", "") else ("buy_history",)
        reads = {observed.get((seat, ymd, purpose)) for seat in traders for purpose in purposes}
        if len(reads) != 1 or None in reads:
            continue
        read = next(iter(reads))
        if read is None:
            continue
        status, digest = read
        provenance = {"selection_task_id": task_id, "selection_trace_id": trace}
        if status == "missing" and not digest:
            evidence[ymd] = {"status": "observed_missing", **provenance}
        elif status == "read" and digest:
            evidence[ymd] = {"status": "available", "sha256": digest, **provenance}
    return evidence


def _margin_replay_inputs(
    *,
    unified_root: Path,
    decision_day_history: Mapping[str, Sequence[str]],
    frozen_bytes: dict[str, dict[str, bytes | None]] | None,
    snapshot_root: Path = Path("runtime_data/stock_selection_history"),
) -> JsonDict:
    from zservices.jobs.data_update_scheduler.defaults import resolve_history_dir

    history_root = Path(resolve_history_dir())
    index = _load_json(unified_root / "metadata/margin.meta.json") or {}
    date_index = _dict_or_empty(index.get("date_index"))
    layout = get_daily_snapshot_path_spec(DataType.MARGIN)
    if layout is None:
        raise ValueError("selector_replay_margin_layout_missing")
    directory, filename = layout
    contents_by_file_day: dict[str, tuple[bytes | None, str]] = {}

    def _read_file(ymd: str, relative_path: str) -> tuple[bytes | None, str]:
        if ymd not in contents_by_file_day:
            try:
                data = (unified_root / "raw" / relative_path).read_bytes()
                contents_by_file_day[ymd] = (data, hashlib.sha256(data).hexdigest())
            except OSError:
                contents_by_file_day[ymd] = (None, "")
        return contents_by_file_day[ymd]

    def _resolve_file(
        ymd: str, cutoff: datetime | None, read_evidence: JsonDict,
    ) -> tuple[JsonDict, bytes | None]:
        def unavailable(reason: str) -> tuple[JsonDict, None]:
            return {"status": "unavailable", "reason": reason}, None

        if cutoff is None:
            return unavailable("cutoff_unavailable")
        relative_path = f"{directory}/{filename.format(trade_date=ymd)}"
        if read_evidence:
            if read_evidence.get("status") != "available":
                return read_evidence, None
            data, digest = _read_file(ymd, relative_path)
            if not data or digest != read_evidence.get("sha256"):
                return unavailable("formal_read_content_unavailable")
            return read_evidence, data
        entry = _dict_or_empty(date_index.get(ymd))
        publication = _dict_or_empty(entry.get("snapshot_publication"))
        claimed_digest = publication.get("sha256")
        if entry.get("file_path") != relative_path or not isinstance(claimed_digest, str) or not claimed_digest:
            return unavailable("publication_unavailable")
        try:
            committed = datetime.fromisoformat(str(publication.get("committed_at_utc")))
        except ValueError:
            return unavailable("publication_unavailable")
        if committed.tzinfo is None:
            return unavailable("publication_unavailable")
        if committed >= cutoff:
            return unavailable("publication_after_cutoff")
        data, digest = _read_file(ymd, relative_path)
        if not data or digest != claimed_digest:
            return unavailable("publication_content_unavailable")
        return {
            "status": "available",
            "sha256": digest,
            "committed_at_utc": committed.astimezone(UTC).isoformat(),
        }, data

    decisions: JsonDict = {}
    for day, file_days in decision_day_history.items():
        task = _completed_selection_task(history_root, day)
        cutoff = task[1].astimezone(UTC) if task else None
        observed = (
            _formal_margin_read_evidence(
                snapshot_root=snapshot_root, day=day, file_days=file_days, task=task,
            )
            if task else {}
        )
        files: JsonDict = {}
        usable_bytes: dict[str, bytes | None] = {}
        for ymd in file_days:
            entry, contents = _resolve_file(ymd, cutoff, _dict_or_empty(observed.get(ymd)))
            usable_bytes[ymd] = contents
            files[ymd] = entry
        decisions[day] = {"cutoff_utc": cutoff.isoformat() if cutoff else None, "files": files}
        if frozen_bytes is not None:
            frozen_bytes[day.replace("-", "")] = usable_bytes
    return decisions


def build_stock_selection_replay_input_receipt(
    *,
    unified_root: Path,
    trading_days: list[str],
    runtime_root: Path = Path("runtime_data"),
    _frozen_margin_bytes: dict[str, dict[str, bytes | None]] | None = None,
) -> JsonDict:
    """Bind the frozen snapshot generation and selector replay readiness inputs."""
    from zservices.data.stock_behavior_runtime import (
        STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS,
        STOCK_BEHAVIOR_FEATURE_VERSION,
        STOCK_BEHAVIOR_SCHEMA_VERSION,
    )
    from zservices.data.trad_data_snapshot_runtime import (
        SNAPSHOT_GENERATION_MARKER_NAME,
        SnapshotInputFileRequirement,
        build_snapshot_input_receipt,
        published_snapshot_covers,
        read_snapshot_generation_marker,
    )

    days = sorted({str(day).strip() for day in trading_days if str(day).strip()})
    if not days:
        raise ValueError("stock_selection_replay_trading_days_empty")
    normalized_days = [date.fromisoformat(day).isoformat() for day in days]
    day_ymds = [day.replace("-", "") for day in normalized_days]
    requirements: list[SnapshotInputFileRequirement] = [
        SnapshotInputFileRequirement(
            family="snapshot_generation",
            relative_path=SNAPSHOT_GENERATION_MARKER_NAME,
            expected_json_values=(
                ("schema_version", "trad_data_snapshot_generation_v1"),
                ("status", "ready"),
            ),
        ),
        SnapshotInputFileRequirement(
            family="trading_calendar",
            relative_path="trading_calendar.csv",
            required_columns=("cal_date", "is_open"),
        )
    ]

    stock_daily_dir = unified_root / "raw" / "stock" / "stock_daily" / "daily"
    available_stock_days = sorted(
        path
        for path in stock_daily_dir.glob("*_stock_daily.csv")
        if path.is_file() and path.name[:8].isdigit()
    )
    historical_stock_paths: set[Path] = set()
    margin_history: dict[str, list[str]] = {}
    for day, ymd in zip(normalized_days, day_ymds, strict=True):
        eligible = [path for path in available_stock_days if path.name[:8] <= ymd]
        historical_stock_paths.update(eligible[-60:])
        margin_days = {path.name[:8] for path in eligible}
        margin_days.add(ymd)
        margin_history[day] = sorted(margin_days)[-6:]
    for path in sorted(historical_stock_paths, key=lambda item: item.name):
        ymd = path.name[:8]
        requirements.append(
            SnapshotInputFileRequirement(
                family=("stock_daily" if ymd in set(day_ymds) else "stock_daily_history"),
                relative_path=path.resolve().relative_to(unified_root.resolve()).as_posix(),
                trade_date=ymd,
                required_columns=(
                    (
                        "trade_date",
                        "symbol",
                        "open",
                        "high",
                        "low",
                        "close",
                        "volume",
                        "amount",
                    )
                    if ymd in set(day_ymds)
                    else ("trade_date", "symbol", "close", "amount")
                ),
            )
        )
    present_stock_days = {path.name[:8] for path in historical_stock_paths}
    for day, ymd in zip(normalized_days, day_ymds, strict=True):
        if ymd not in present_stock_days:
            requirements.append(
                SnapshotInputFileRequirement(
                    family="stock_daily",
                    relative_path=f"raw/stock/stock_daily/daily/{ymd}_stock_daily.csv",
                    trade_date=day,
                    required_columns=(
                        "trade_date",
                        "symbol",
                        "open",
                        "high",
                        "low",
                        "close",
                        "volume",
                        "amount",
                    ),
                )
            )

    share_capital_dir = unified_root / "raw" / "stock" / "share_capital" / "daily"
    share_capital_paths = sorted(
        path
        for path in share_capital_dir.glob("*_share_capital.csv")
        if path.is_file() and path.name[:8].isdigit()
    )
    selected_share_capital: set[Path] = set()
    for ymd in day_ymds:
        eligible = [path for path in share_capital_paths if path.name[:8] <= ymd]
        if eligible:
            selected_share_capital.add(eligible[-1])
    for path in sorted(selected_share_capital, key=lambda item: item.name):
        requirements.append(
            SnapshotInputFileRequirement(
                family="share_capital",
                relative_path=path.resolve().relative_to(unified_root.resolve()).as_posix(),
                trade_date=path.name[:8],
                required_columns=("symbol", "float_market_value"),
            )
        )

    for day, ymd in zip(normalized_days, day_ymds, strict=True):
        requirements.extend(
            [
                SnapshotInputFileRequirement(
                    family="index_daily",
                    relative_path=f"raw/index/daily/{ymd}_index_daily.csv",
                    trade_date=day,
                    required_columns=(
                        "trade_date",
                        "symbol",
                        "open",
                        "high",
                        "low",
                        "close",
                    ),
                ),
                SnapshotInputFileRequirement(
                    family="adj_factor",
                    relative_path=f"raw/stock/adj_factor/daily/{ymd}_adj_factor.csv",
                    trade_date=day,
                    required_columns=("symbol", "date", "adj_factor"),
                ),
                SnapshotInputFileRequirement(
                    family="stock_behavior",
                    relative_path=f"derived/stock_behavior/daily/{ymd}_stock_behavior.csv",
                    trade_date=day,
                    required_columns=(
                        "trade_date",
                        "symbol",
                        "feature_version",
                        *STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS,
                    ),
                ),
                SnapshotInputFileRequirement(
                    family="stock_behavior_manifest",
                    relative_path=(
                        f"derived/stock_behavior/manifest/{ymd}_stock_behavior_manifest.json"
                    ),
                    trade_date=day,
                    expected_json_values=(
                        ("status", "ready"),
                        ("schema_version", STOCK_BEHAVIOR_SCHEMA_VERSION),
                        ("feature_version", STOCK_BEHAVIOR_FEATURE_VERSION),
                        ("trade_date", ymd),
                    ),
                ),
                SnapshotInputFileRequirement(
                    family="stk_limit",
                    relative_path=f"raw/stock/stk_limit/daily/{ymd}_stk_limit.csv",
                    trade_date=day,
                    required_columns=("symbol", "date", "up_limit", "down_limit"),
                ),
                SnapshotInputFileRequirement(
                    family="suspend",
                    relative_path=f"raw/stock/suspend/daily/{ymd}_suspend.csv",
                    trade_date=day,
                    required_columns=("symbol", "date", "suspend_timing"),
                ),
            ]
        )

    from zinfra.persistence.unified_data_manager_load_fund_index_mixin import (
        resolve_global_versioned_file,
    )

    ths_index_path = resolve_global_versioned_file(
        unified_root / "raw" / "sector" / "ths_index",
        prefix="ths_index",
    )
    ths_paths: set[tuple[str, Path]] = set()
    if ths_index_path is not None:
        ths_paths.add(("ths_index", ths_index_path))
    ths_member_root = unified_root / "raw" / "sector" / "ths_member"
    for ymd in day_ymds:
        ths_member_path = resolve_global_versioned_file(
            ths_member_root,
            prefix="ths_member",
            date_upper=ymd,
        )
        if ths_member_path is not None:
            ths_paths.add(("ths_member", ths_member_path))
    for family, path in sorted(ths_paths, key=lambda item: (item[0], item[1].name)):
        requirements.append(
            SnapshotInputFileRequirement(
                family=family,
                relative_path=path.resolve().relative_to(unified_root.resolve()).as_posix(),
                trade_date=path.stem.rsplit("_", 1)[-1],
            )
        )

    quarterly_root = unified_root / "raw" / "stock" / "fina_indicator" / "quarterly"
    for path in sorted(quarterly_root.glob("*_fina_indicator.csv")):
        if path.is_file():
            requirements.append(
                SnapshotInputFileRequirement(
                    family="fina_indicator_quarterly",
                    relative_path=path.resolve().relative_to(unified_root.resolve()).as_posix(),
                )
            )

    receipt = build_snapshot_input_receipt(
        unified_root=unified_root,
        requirements=requirements,
        coverage_start_date=normalized_days[0],
        coverage_end_date=normalized_days[-1],
    )
    margin_inputs = _margin_replay_inputs(
        unified_root=unified_root,
        decision_day_history=margin_history,
        frozen_bytes=_frozen_margin_bytes,
        snapshot_root=runtime_root / "stock_selection_history",
    )
    receipt["margin_point_in_time"] = margin_inputs
    receipt["content_digest"] = calculate_stock_selection_replay_fingerprint({
        "snapshot_content_digest": receipt["content_digest"],
        "margin_point_in_time": margin_inputs,
    })
    required_end_ymd = day_ymds[-1]
    if not published_snapshot_covers(
        snapshot_root=unified_root,
        status={"snapshot_ready": True, "required_end_ymd": required_end_ymd},
    ):
        marker = read_snapshot_generation_marker(unified_root=unified_root)
        marker_end_ymd = str(marker.get("required_end_ymd") or "")
        reason = (
            "snapshot_generation_coverage_before_replay_end"
            if marker_end_ymd and marker_end_ymd < required_end_ymd
            else "snapshot_generation_marker_invalid"
        )
        issues = _list_or_empty(receipt.get("issues"))
        issues.append(
            {
                "family": "snapshot_generation",
                "relative_path": SNAPSHOT_GENERATION_MARKER_NAME,
                "reason": reason,
                "required_end_ymd": required_end_ymd,
                "actual_end_ymd": marker_end_ymd,
            }
        )
        receipt["issues"] = issues
        receipt["status"] = "not_ready"
    return receipt


def _resolve_replay_configs_for_identity(
    *,
    request_identity: Mapping[str, object],
    selector_config_override: Mapping[str, object] | None,
    selector_version_id_override: str | None,
    candidate_generation_config_override: Mapping[str, object] | None,
) -> tuple[JsonDict | None, str | None, JsonDict | None]:
    """Resolve once, validate against the request, then freeze configs for the batch."""
    expected_selector_digest = str(
        request_identity.get("selector_config_digest") or ""
    )
    expected_selector_version = str(
        request_identity.get("selector_version_id") or ""
    ).strip()
    selector_config = (
        dict(selector_config_override)
        if isinstance(selector_config_override, Mapping)
        else None
    )
    selector_version = str(selector_version_id_override or "").strip()
    if expected_selector_digest and selector_config is None:
        from config import get_config_value
        from zservices.trading.stock_selector_config_registry import (
            load_effective_stock_selector_config,
        )

        base_config = get_config_value("stock_selector", {})
        selector_config, resolved_version = load_effective_stock_selector_config(
            dict(base_config) if isinstance(base_config, dict) else {},
            env_tag="global",
            bootstrap=False,
        )
        selector_config = dict(selector_config)
        selector_version = str(resolved_version or "").strip()
    if expected_selector_digest and (
        selector_config is None
        or calculate_stock_selection_replay_fingerprint(selector_config) != expected_selector_digest
    ):
        raise ValueError("replay_selector_config_identity_mismatch")
    if expected_selector_version and selector_version != expected_selector_version:
        raise ValueError("replay_selector_version_identity_mismatch")

    expected_candidate_digest = str(
        request_identity.get("candidate_generation_config_digest") or ""
    )
    candidate_config = (
        dict(candidate_generation_config_override)
        if isinstance(candidate_generation_config_override, Mapping)
        else None
    )
    if expected_candidate_digest and candidate_config is None:
        from zservices.trading.candidate_generation_config.index_service import (
            load_effective_candidate_generation_config_readonly,
        )

        candidate_config, candidate_version = load_effective_candidate_generation_config_readonly(
            {},
            env_tag="global",
        )
        candidate_config = dict(candidate_config)
        if candidate_version:
            candidate_config["config_version_id"] = str(candidate_version)
    if expected_candidate_digest and (
        candidate_config is None
        or calculate_stock_selection_replay_fingerprint(candidate_config) != expected_candidate_digest
    ):
        raise ValueError("replay_candidate_generation_config_identity_mismatch")
    return selector_config, selector_version or None, candidate_config


def build_formal_current_replay_request_identity(
    *,
    trading_days: list[str],
    trader_types: list[str],
    unified_root: Path,
    runtime_root: Path = Path("runtime_data"),
    execution_short_history_filter_enabled: bool = True,
    execution_short_history_calendar_lookback_days: int | None = None,
    selector_replay_identity: Mapping[str, object] | None = None,
) -> JsonDict:
    """Build one content-bound identity shared by formal-current replay callers."""
    if str(os.environ.get("SCHEDULER_EXECUTION_LANE") or "").strip() != (
        "research_iofast"
    ):
        raise ValueError(
            "formal_current_replay_requires_scheduler_iofast_frozen_snapshot:"
            "execution_lane_mismatch"
        )
    from config import get_config_value
    from zservices.trading.candidate_generation_config.index_service import (
        load_effective_candidate_generation_config_readonly,
    )
    from zservices.trading.stock_selection_service import (
        build_execution_short_history_gate_policy,
    )
    from zservices.trading.stock_selector_config_registry import (
        get_stock_selector_config_registry,
        load_effective_stock_selector_config,
    )

    trad_data_receipt = build_stock_selection_replay_input_receipt(
        unified_root=unified_root,
        trading_days=trading_days,
        runtime_root=runtime_root,
    )
    if str(trad_data_receipt.get("status") or "") != "ready":
        issue_rows = [
            _dict_or_empty(issue)
            for issue in _list_or_empty(trad_data_receipt.get("issues"))
        ]
        generation_reasons = {
            str(issue.get("reason") or "")
            for issue in issue_rows
            if str(issue.get("family") or "") == "snapshot_generation"
        }
        if "snapshot_input_file_missing" in generation_reasons:
            raise ValueError(
                "formal_current_replay_requires_scheduler_iofast_frozen_snapshot:"
                "snapshot_generation_marker_missing"
            )
        if "snapshot_generation_coverage_before_replay_end" in generation_reasons:
            raise ValueError(
                "formal_current_replay_frozen_snapshot_stale_for_requested_window"
            )
        if generation_reasons:
            raise ValueError(
                "formal_current_replay_frozen_snapshot_generation_not_ready:"
                + ",".join(sorted(generation_reasons)[:10])
            )
        reasons = {
            str(issue.get("reason") or "unknown") for issue in issue_rows
        }
        raise ValueError(
            "formal_current_trad_data_not_ready:"
            + ",".join(sorted(reasons)[:10])
        )

    frozen = dict(selector_replay_identity or {})
    if frozen:
        if str(frozen.get("status") or "").strip().lower() != "ready":
            raise ValueError("formal_current_selector_replay_identity_not_ready")
        selector_config = _dict_or_empty(frozen.get("selector_config"))
        selector_version_id: str | None = str(frozen.get("selector_version_id") or "").strip()
        candidate_config = _dict_or_empty(frozen.get("candidate_generation_config"))
        candidate_version_id: str | None = str(frozen.get("candidate_generation_version_id") or "")
        lgbm_models = _dict_or_empty(frozen.get("model_content_identities_by_trader"))
        selector_manifest: JsonDict | None = _dict_or_empty(frozen.get("selector_manifest_content_identity"))
        if (not selector_config or not selector_version_id or not candidate_config or not selector_manifest
            or not str(selector_manifest.get("sha256") or "")
            or any(not _dict_or_empty(lgbm_models.get(trader)).get("sha256") for trader in trader_types)
            or not frozen.get("selector_config_digest") or not frozen.get("candidate_generation_config_digest")):
            raise ValueError("formal_current_selector_replay_identity_incomplete")
        _resolve_replay_configs_for_identity(
            request_identity=frozen, selector_config_override=selector_config,
            selector_version_id_override=selector_version_id,
            candidate_generation_config_override=candidate_config,
        )
    else:
        base_config = get_config_value("stock_selector", {})
        selector_config, selector_version_id = load_effective_stock_selector_config(
            dict(base_config) if isinstance(base_config, dict) else {},
            env_tag="global",
            bootstrap=False,
        )
        if not selector_version_id:
            raise ValueError("formal_current_selector_registry_entry_missing")
        model_paths = _dict_or_empty(selector_config.get("lgbm_ranker_model_paths"))
        lgbm_models = {
            str(trader): _file_content_identity(Path(str(model_paths.get(trader) or "")))
            for trader in trader_types
        }
        candidate_config, candidate_version_id = load_effective_candidate_generation_config_readonly({}, env_tag="global")
        candidate_config = dict(candidate_config) if isinstance(candidate_config, dict) else {}
        if candidate_version_id:
            candidate_config["config_version_id"] = str(candidate_version_id)
        current = _dict_or_empty(get_stock_selector_config_registry(bootstrap=False).get_current("global"))
        metadata = _dict_or_empty(current.get("metadata"))
        manifest_raw = str(metadata.get("manifest_path") or "").strip()
        selector_manifest = _file_content_identity(Path(manifest_raw)) if manifest_raw else None
        selector_version_id = str(selector_version_id or current.get("version_id") or "")
    market_env_bindings = {
        str(trader): str(version_id or "")
        for trader, version_id in _dict_or_empty(
            selector_config.get("lgbm_ranker_market_env_model_version_ids")
        ).items()
        if str(trader) in set(trader_types) and str(version_id or "")
    }
    runtime_inputs = build_stock_selection_replay_runtime_inputs_identity(
        trading_days=trading_days,
        market_env_bindings=market_env_bindings,
        runtime_root=runtime_root,
        apply_formal_score_return_blend=True,
        require_dated_structure_history=True,
    )
    runtime_inputs_digest = calculate_stock_selection_replay_fingerprint(runtime_inputs)
    if execution_short_history_calendar_lookback_days is None:
        from zservices.trading.trading_plan_generation_service import (
            try_build_trading_plan_generation_config_from_ssot,
        )

        configured_history_days = int(
            try_build_trading_plan_generation_config_from_ssot().candidate_ohlcv_lookback_days
        )
    else:
        configured_history_days = int(
            execution_short_history_calendar_lookback_days
        )
    execution_history_gate_policy = build_execution_short_history_gate_policy(
        enabled=bool(execution_short_history_filter_enabled),
        calendar_lookback_days=configured_history_days,
    )
    return {
        "schema_version": "formal_current_selector_replay_identity_v2",
        "alignment_mode": "formal-current",
        "trading_days": sorted({str(day) for day in trading_days}),
        "trader_types": list(trader_types),
        "selector_version_id": str(selector_version_id or ""),
        **({"selector_identity_source": "training_manifest_selector_replay_identity"} if frozen else {}),
        "selector_config_digest": calculate_stock_selection_replay_fingerprint(dict(selector_config)),
        "selector_manifest": selector_manifest,
        "lgbm_models": lgbm_models,
        "selector_market_env_model_version_ids": market_env_bindings,
        "candidate_generation_config_digest": calculate_stock_selection_replay_fingerprint(candidate_config),
        "candidate_generation_version_id": str(candidate_version_id or ""),
        "score_return_blend_version": SCORE_RETURN_BLEND_VERSION,
        "apply_formal_score_return_blend": True,
        "execution_short_history_gate": execution_history_gate_policy,
        "trad_data_input_receipt": trad_data_receipt,
        "runtime_inputs": runtime_inputs,
        "runtime_inputs_digest": runtime_inputs_digest,
    }


def build_stock_selection_replay_runtime_inputs_identity(
    *,
    trading_days: list[str],
    market_env_bindings: Mapping[str, object],
    runtime_root: Path = Path("runtime_data"),
    apply_formal_score_return_blend: bool = False,
    score_return_blend_calibration_snapshot_root: Path | None = None,
    require_dated_structure_history: bool = False,
) -> JsonDict:
    """Bind runtime files using the same resolver semantics as replay loaders."""
    market_env_paths: list[Path] = []
    market_env_root = runtime_root / "market_env_daily_facts"
    for version_id in sorted({str(value) for value in market_env_bindings.values()}):
        market_env_paths.extend(
            sorted(market_env_root.glob(f"market_env_daily_facts__*__{version_id}.csv"))
        )
    market_env_identity = _runtime_file_set_identity(
        root=runtime_root,
        paths=market_env_paths,
        source_kind="market_env_daily_facts",
    )
    if market_env_bindings and str(market_env_identity.get("status") or "") != "ready":
        raise ValueError("formal_current_market_env_identity_not_ready")

    from trad_data.stock_pool_manager import resolve_structure_intent_window

    structure_root = runtime_root / "tmp" / "structure_intent_fullscope"
    structure_paths: list[Path] = []
    structure_path_by_trade_date: dict[str, str] = {}
    for day in sorted({str(item) for item in trading_days}):
        path, _window = resolve_structure_intent_window(
            root=structure_root,
            trade_date=day,
            require_dated_history=require_dated_structure_history,
        )
        if path is None:
            structure_path_by_trade_date[day] = ""
            continue
        structure_paths.append(path)
        structure_path_by_trade_date[day] = path.resolve().relative_to(
            runtime_root.resolve()
        ).as_posix()
    structure_identity = _runtime_file_set_identity(
        root=runtime_root,
        paths=structure_paths,
        source_kind="structure_intent_fullscope",
    )
    structure_identity["resolved_path_by_trade_date"] = structure_path_by_trade_date
    structure_identity["content_digest"] = calculate_stock_selection_replay_fingerprint(
        {
            "source_kind": "structure_intent_fullscope",
            "files": _list_or_empty(structure_identity.get("files")),
            "resolved_path_by_trade_date": structure_path_by_trade_date,
        }
    )
    if require_dated_structure_history:
        missing_days = [
            day
            for day, path in structure_path_by_trade_date.items()
            if not path
        ]
        if missing_days:
            raise ValueError(
                "formal_current_structure_intent_dated_history_missing:"
                + ",".join(sorted(missing_days))
            )
    calibration_root = (
        score_return_blend_calibration_snapshot_root
        or runtime_root / "stock_selection_history"
    )
    max_replay_day = max(
        (str(day).replace("-", "") for day in trading_days),
        default="",
    )
    calibration_paths = [
        path
        for path in sorted(
            calibration_root.glob("*_stock_selection_by_trader.json")
        )
        if path.name.split("_stock_selection_by_trader.json", 1)[0].replace(
            "-", ""
        )
        < max_replay_day
    ]
    score_return_blend_identity = _runtime_file_set_identity(
        root=calibration_root,
        paths=calibration_paths if apply_formal_score_return_blend else [],
        source_kind="selector_score_return_blend_calibration",
    )
    score_return_blend_identity["enabled"] = bool(
        apply_formal_score_return_blend
    )
    score_return_blend_identity["content_digest"] = calculate_stock_selection_replay_fingerprint(
        {
            "enabled": bool(apply_formal_score_return_blend),
            "files": _list_or_empty(score_return_blend_identity.get("files")),
            "source_kind": "selector_score_return_blend_calibration",
        }
    )
    return {
        "market_env_daily_facts": market_env_identity,
        "structure_intent_fullscope": structure_identity,
        "score_return_blend_calibration": score_return_blend_identity,
    }


def _replay_request_qualification(
    request_identity: Mapping[str, object],
) -> JsonDict:
    missing: list[str] = []
    for field in (
        "alignment_mode",
        "trading_days",
        "trader_types",
        "selector_config_digest",
        "candidate_generation_config_digest",
        "execution_short_history_gate",
        "runtime_inputs_digest",
        "lgbm_models",
    ):
        value = request_identity.get(field)
        if value in (None, "", [], {}):
            missing.append(field)
    receipt = _dict_or_empty(request_identity.get("trad_data_input_receipt"))
    if str(receipt.get("status") or "") != "ready" or not str(
        receipt.get("content_digest") or ""
    ):
        missing.append("trad_data_input_receipt")
    margin_inputs = _dict_or_empty(receipt.get("margin_point_in_time"))
    if any(
        _dict_or_empty(row).get("status") not in {"available", "observed_missing"}
        for decision in margin_inputs.values()
        for row in _dict_or_empty(_dict_or_empty(decision).get("files")).values()
    ):
        missing.append("margin_point_in_time_unavailable")
    return {
        "status": "qualified" if not missing else "do_not_attribute",
        "missing_fields": sorted(set(missing)),
        "facts_only": True,
    }


def _pit_feature_input_issues(
    *,
    as_of_date: str,
    trader_type: str,
    diagnostics: Mapping[str, object],
) -> list[JsonDict]:
    """Find missing point-in-time inputs that can change selector features.

    A selector replay may still be useful as a research diagnostic when an
    optional snapshot is unavailable, but it must not be presented as a
    complete same-input attribution.  ``industry_code`` is currently backed
    by ``stock_basic``; an absent snapshot makes every industry value fall
    back to ``unknown`` in the serving path.
    """
    feature_cols = {
        str(item).strip()
        for item in _list_or_empty(diagnostics.get("feature_cols"))
        if str(item).strip()
    }
    if "industry_code" not in feature_cols:
        return []
    stock_basic = _dict_or_empty(diagnostics.get("stock_basic_snapshot"))
    if str(stock_basic.get("status") or "").strip() == "ok":
        return []
    return [
        {
            "as_of_date": str(as_of_date),
            "trader_type": str(trader_type),
            "reason": "stock_basic_snapshot_missing_for_industry_code",
            "stock_basic_status": str(stock_basic.get("status") or "missing"),
            "stock_basic_path": str(stock_basic.get("path") or ""),
            "facts_only": True,
        }
    ]


def build_stock_selection_replay_layer_identity(snapshot: Mapping[str, object]) -> JsonDict:
    """Summarize the data -> CandidateGeneration -> selector replay layers."""
    replay = _dict_or_empty(snapshot.get("replay"))
    request_identity = _dict_or_empty(replay.get("request_identity"))
    trad_data_receipt = _dict_or_empty(request_identity.get("trad_data_input_receipt"))
    request_qualification = _replay_request_qualification(request_identity)
    by_trader = _dict_or_empty(snapshot.get("stock_selection_by_trader"))
    candidate_rows: JsonDict = {}
    selector_rows: JsonDict = {}
    for trader, raw_row in sorted(by_trader.items()):
        row = _dict_or_empty(raw_row)
        candidate_rows[str(trader)] = {
            "candidate_universe": _list_or_empty(row.get("candidate_universe")),
            "candidate_universe_tradable": _list_or_empty(
                row.get("candidate_universe_tradable")
            ),
        }
        diagnostics = _dict_or_empty(row.get("diagnostics"))
        selector_rows[str(trader)] = {
            "selected_symbols": _list_or_empty(row.get("selected_symbols")),
            "scores": _list_or_empty(row.get("scores")),
            "execution_history_gate": _dict_or_empty(
                diagnostics.get("execution_history_gate")
            ),
        }
    layers = {
        "data": {
            "trad_data_content_digest": str(
                trad_data_receipt.get("content_digest") or ""
            ),
            "runtime_inputs_digest": str(
                request_identity.get("runtime_inputs_digest") or ""
            ),
        },
        "candidate_generation": {
            "config_digest": str(
                request_identity.get("candidate_generation_config_digest") or ""
            ),
            "version_ids": _list_or_empty(
                snapshot.get("candidate_generation_version_ids")
            ),
            "rows": candidate_rows,
        },
        "selector": {
            "config_digest": str(
                request_identity.get("selector_config_digest") or ""
            ),
            "model_identities": _dict_or_empty(
                request_identity.get("lgbm_models")
            ),
            "selector_version_id": str(
                snapshot.get("stock_selector_version_id") or ""
            ),
            "score_policy_version": str(snapshot.get("score_policy_version") or ""),
            "apply_formal_score_return_blend": bool(
                request_identity.get("apply_formal_score_return_blend")
            ),
            "execution_short_history_gate": _dict_or_empty(
                request_identity.get("execution_short_history_gate")
            ),
            "rows": selector_rows,
        },
    }
    return {
        "schema_version": "stock_selection_replay_layer_identity_v1",
        "qualification": request_qualification,
        "data_digest": calculate_stock_selection_replay_fingerprint(_dict_or_empty(layers["data"])),
        "candidate_generation_digest": calculate_stock_selection_replay_fingerprint(
            _dict_or_empty(layers["candidate_generation"])
        ),
        "selector_digest": calculate_stock_selection_replay_fingerprint(
            _dict_or_empty(layers["selector"])
        ),
        "facts_only": True,
    }


def compare_stock_selection_replay_layers(
    *,
    reference: Mapping[str, object],
    candidate: Mapping[str, object],
) -> JsonDict:
    """Locate the first replay layer whose deterministic identity diverges."""
    left = build_stock_selection_replay_layer_identity(reference)
    right = build_stock_selection_replay_layer_identity(candidate)
    left_qualification = _dict_or_empty(left.get("qualification"))
    right_qualification = _dict_or_empty(right.get("qualification"))
    if (
        str(left_qualification.get("status") or "") != "qualified"
        or str(right_qualification.get("status") or "") != "qualified"
    ):
        return {
            "status": "not_comparable",
            "first_divergence_layer": "",
            "reference": left,
            "candidate": right,
            "facts_only": True,
        }
    first = ""
    for layer, field in (
        ("data", "data_digest"),
        ("candidate_generation", "candidate_generation_digest"),
        ("selector", "selector_digest"),
    ):
        if str(left.get(field) or "") != str(right.get(field) or ""):
            first = layer
            break
    return {
        "status": "same" if not first else "diverged",
        "first_divergence_layer": first,
        "reference": left,
        "candidate": right,
        "facts_only": True,
    }


def _write_stage_progress(
    path: Path,
    *,
    stage: str,
    status: str,
    result: JsonDict,
    stage_input_fingerprint: str | None = None,
    artifact_summary: JsonDict | None = None,
) -> None:
    payload: JsonDict = {
        "stage": str(stage),
        "status": str(status),
        "result": dict(result or {}),
        "generated_at": utc_now_iso(),
    }
    if stage_input_fingerprint:
        payload["stage_input_fingerprint"] = str(stage_input_fingerprint)
    if isinstance(artifact_summary, dict) and artifact_summary:
        payload["artifact_summary"] = dict(artifact_summary)
    _safe_write_json(path, payload)


def _load_stage_progress(path: Path) -> JsonDict | None:
    payload = _load_json(path)
    return payload if isinstance(payload, dict) else None


def _replay_staging_root(
    *,
    snapshot_out_dir: Path,
    request_fingerprint: str,
) -> Path:
    return snapshot_out_dir / ".replay_staging" / request_fingerprint


def _promote_staged_replay_snapshots(
    *,
    snapshot_out_dir: Path,
    request_fingerprint: str,
    trading_days: list[str],
) -> None:
    staging_root = _replay_staging_root(
        snapshot_out_dir=snapshot_out_dir,
        request_fingerprint=request_fingerprint,
    )
    for day in trading_days:
        staged = staging_root / f"{day}_stock_selection_by_trader.json"
        if not staged.is_file():
            continue
        target = snapshot_out_dir / staged.name
        target.parent.mkdir(parents=True, exist_ok=True)
        staged.replace(target)


def _replay_snapshot_set_identity(
    *,
    snapshot_out_dir: Path,
    trading_days: list[str],
) -> JsonDict:
    files: list[JsonDict] = []
    for day in trading_days:
        path = snapshot_out_dir / f"{day}_stock_selection_by_trader.json"
        if not path.is_file():
            continue
        files.append(_file_content_identity(path, root=snapshot_out_dir))
    stable: JsonDict = {
        "schema_version": "stock_selection_replay_snapshot_set_v1",
        "files": files,
    }
    return {
        **stable,
        "file_count": len(files),
        "content_digest": calculate_stock_selection_replay_fingerprint(stable),
    }


def _completed_replay_batch_issue(
    *,
    snapshot_out_dir: Path,
    trading_days: list[str],
    trader_types: list[str],
    request_fingerprint: str,
    progress: Mapping[str, object],
) -> str:
    result = _dict_or_empty(progress.get("result"))
    if not bool(result.get("success")) or _to_int(result.get("failed_days")) != 0:
        return "completed_progress_result_invalid"
    for day in trading_days:
        path = snapshot_out_dir / f"{day}_stock_selection_by_trader.json"
        payload = _load_json(path)
        day_issue = _replay_snapshot_day_issue(
            payload=payload,
            day=day,
            trader_types=trader_types,
            request_fingerprint=request_fingerprint,
        )
        if day_issue:
            return day_issue
    expected_summary = _dict_or_empty(progress.get("artifact_summary"))
    expected_digest = str(expected_summary.get("snapshot_content_digest") or "")
    actual_identity = _replay_snapshot_set_identity(
        snapshot_out_dir=snapshot_out_dir,
        trading_days=trading_days,
    )
    if not expected_digest:
        return "completed_snapshot_content_identity_missing"
    if str(actual_identity.get("content_digest") or "") != expected_digest:
        return "completed_snapshot_content_changed"
    if _to_int(actual_identity.get("file_count")) != len(trading_days):
        return "completed_snapshot_count_mismatch"
    return ""


def _replay_snapshot_day_issue(
    *,
    payload: Mapping[str, object] | None,
    day: str,
    trader_types: list[str],
    request_fingerprint: str,
) -> str:
    if not isinstance(payload, Mapping):
        return f"snapshot_missing_or_invalid:{day}"
    if str(payload.get("as_of_date") or "") != str(day):
        return f"snapshot_day_mismatch:{day}"
    replay = _dict_or_empty(payload.get("replay"))
    if str(replay.get("request_fingerprint") or "") != request_fingerprint:
        return f"snapshot_fingerprint_mismatch:{day}"
    stored_identity = _dict_or_empty(replay.get("request_identity"))
    if not stored_identity or calculate_stock_selection_replay_fingerprint(stored_identity) != request_fingerprint:
        return f"snapshot_request_identity_mismatch:{day}"
    by_trader = _dict_or_empty(payload.get("stock_selection_by_trader"))
    if any(str(trader) not in by_trader for trader in trader_types):
        return f"snapshot_traders_missing:{day}"
    if not _dict_or_empty(payload.get("replay_layer_identity")):
        return f"snapshot_layer_identity_missing:{day}"
    return ""


def _ymd(d: date) -> str:
    return d.isoformat()


def _load_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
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
        if isinstance(value, SupportsFloat):
            return float(value.__float__())
        if isinstance(value, SupportsIndex):
            return float(value.__index__())
    except (TypeError, ValueError, OverflowError):
        return None
    return None


@dataclass
class _SelectionRunnerContext:
    """仅为 Team Gate sandbox 回放复用重对象，避免长窗阶段重复初始化。"""

    data_manager: _MarketDataManager
    stock_pool_manager: _HistoricalStockPoolManager | None
    stock_pool_by_as_of: dict[str, DataFrame]
    stock_pool_source_by_as_of: dict[str, str]
    selector_cache: JsonDict
    selector_config: JsonDict
    selector_version_id: str
    candidate_generation_config_override: JsonDict | None
    lgbm_ranker_runtime_adapters: object | None


def _selector_lineage_from_context(runner_ctx: _SelectionRunnerContext) -> JsonDict:
    """Expose the selector identity already loaded by the formal registry."""
    config = dict(getattr(runner_ctx, "selector_config", {}) or {})
    registry_metadata: JsonDict = {}
    current_registry = _load_json(Path("runtime_data") / "stock_selector_registry__global.json")
    if isinstance(current_registry, dict):
        registry_metadata = _dict_or_empty(
            _dict_or_empty(current_registry.get("current")).get("metadata")
        )

    config_key_aliases = {
        "feature_set_version": "lgbm_ranker_feature_set_version",
        "feature_set_version_by_trader": "lgbm_ranker_feature_set_version_by_trader",
        "price_adjustment_semantics_by_trader": "lgbm_ranker_price_adjustment_semantics_by_trader",
        "price_input_identity_by_trader": "lgbm_ranker_price_input_identity_by_trader",
    }

    def _first_value(key: str) -> object:
        for source in (config, registry_metadata):
            for candidate_key in (key, config_key_aliases.get(key, "")):
                if not candidate_key:
                    continue
                value = source.get(candidate_key)
                if value not in (None, "", {}, []):
                    return value
        return None

    feature_set_by_trader = _dict_or_empty(_first_value("feature_set_version_by_trader"))
    price_semantics_by_trader = _dict_or_empty(
        _first_value("price_adjustment_semantics_by_trader")
    )
    price_identity_by_trader = _dict_or_empty(_first_value("price_input_identity_by_trader"))
    feature_scope_by_trader = _dict_or_empty(_first_value("feature_scope_by_trader"))
    manifest_path_by_trader = _dict_or_empty(_first_value("manifest_path_by_trader"))
    selector_version_id = str(getattr(runner_ctx, "selector_version_id", "") or "").strip()
    candidate_generation_config = _dict_or_empty(
        getattr(runner_ctx, "candidate_generation_config_override", None)
    )
    candidate_generation_version_id = str(
        candidate_generation_config.get("config_version_id") or ""
    ).strip()
    model_paths = {
        str(key).strip().lower(): str(value).strip().replace("\\", "/")
        for key, value in _dict_or_empty(config.get("lgbm_ranker_model_paths")).items()
        if str(key).strip() and str(value).strip()
    }
    model_identities: JsonDict = {}
    selector_identity_missing: list[str] = []
    required_traders = {"stable", "trend", "opportunistic", "explorer"}
    selector_identity_missing.extend(
        f"{trader}:model_path_missing"
        for trader in sorted(required_traders - set(model_paths))
    )
    for trader, raw_path in model_paths.items():
        try:
            model_identities[trader] = {
                "status": "ok",
                **_file_content_identity(Path(raw_path)),
            }
        except (OSError, ValueError):
            selector_identity_missing.append(f"{trader}:model_missing")
    manifest_path = str(_first_value("manifest_path") or "").strip().replace("\\", "/")
    manifest_identity: JsonDict = {}
    if manifest_path:
        try:
            manifest_identity = {
                "status": "ok",
                **_file_content_identity(Path(manifest_path)),
            }
        except (OSError, ValueError):
            selector_identity_missing.append("selector_manifest:missing")
    else:
        selector_identity_missing.append("selector_manifest:path_missing")
    if not candidate_generation_config:
        selector_identity_missing.append("candidate_generation_config:missing")
    if not candidate_generation_version_id:
        selector_identity_missing.append("candidate_generation_config:version_missing")
    selector_replay_identity: JsonDict = {
        "schema_version": "selector_replay_identity_v1",
        "status": "ready" if selector_version_id and not selector_identity_missing else "blocked",
        "selector_version_id": selector_version_id,
        "selector_config": dict(config),
        "selector_config_digest": calculate_stock_selection_replay_fingerprint(dict(config)),
        "model_path_by_trader": dict(model_paths),
        "model_content_identities_by_trader": dict(model_identities),
        "selector_manifest_path": manifest_path,
        "selector_manifest_content_identity": dict(manifest_identity),
        "candidate_generation_version_id": candidate_generation_version_id,
        "candidate_generation_config": dict(candidate_generation_config),
        "candidate_generation_config_digest": calculate_stock_selection_replay_fingerprint(
            dict(candidate_generation_config)
        ),
        "missing": list(selector_identity_missing),
        "facts_only": True,
    }
    return {
        "feature_set_version": str(_first_value("feature_set_version") or ""),
        "feature_set_version_by_trader": dict(feature_set_by_trader),
        "price_adjustment_semantics_by_trader": dict(price_semantics_by_trader),
        "price_input_identity_by_trader": dict(price_identity_by_trader),
        "feature_scope_by_trader": dict(feature_scope_by_trader),
        # Mixed formal registries intentionally have one model per seat; keep
        # the per-seat manifest lineage explicit so a single legacy path cannot
        # be mistaken for the identity of all four traders.
        "stock_selector_manifest_path_by_trader": dict(manifest_path_by_trader),
        "stock_selector_manifest_path": str(_first_value("manifest_path") or ""),
        "selector_replay_identity": selector_replay_identity,
    }


def _symbols_from_stock_pool(stock_pool: object | None) -> list[str]:
    """Extract ordered symbols from the canonical stock pool object."""
    raw: JsonList = []
    if stock_pool is None:
        return []

    if hasattr(stock_pool, "columns"):
        try:
            cols = {str(c) for c in list(getattr(stock_pool, "columns", []))}
            for col in ("ts_code", "symbol"):
                if col in cols:
                    column_getter = getattr(stock_pool, "__getitem__", None)
                    column = column_getter(col) if callable(column_getter) else None
                    tolist = getattr(column, "tolist", None)
                    raw = list(tolist()) if callable(tolist) else []
                    break
        except (TypeError, ValueError, AttributeError, KeyError):
            raw = []
    elif isinstance(stock_pool, dict):
        raw = list(stock_pool.keys())
    elif isinstance(stock_pool, list):
        raw = list(stock_pool)

    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        value: object = item
        if isinstance(item, dict):
            value = item.get("ts_code") or item.get("symbol") or item.get("code")
        sym = str(value or "").strip()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        out.append(sym)
    return out


def _get_stock_pool_factory(
    stock_pool_factory: StockPoolManagerFactoryLike | None = None,
) -> StockPoolManagerFactoryLike:
    from trad_data.stock_pool_factory import resolve_stock_pool_manager_factory

    return resolve_stock_pool_manager_factory(stock_pool_factory)


def _build_selection_runner_context(
    *,
    trace_id: str,
    symbol_service_provider: Callable[[], IUnifiedSymbolService],
    stock_pool_factory: StockPoolManagerFactoryLike | None = None,
    selector_config_override: Mapping[str, object] | None = None,
    selector_version_id_override: str | None = None,
    candidate_generation_config_override: Mapping[str, object] | None = None,
    style_fit_shadow_metadata_override: Mapping[str, object] | None = None,
    style_fit_formal_blend_weight_override: float | None = None,
) -> _SelectionRunnerContext:
    from config import get_config_value
    from zinfra.persistence.unified_data_manager import get_local_unified_data_manager

    # Keep the provider argument for existing replay callers. Actual universes
    # come from the dated pool; querying the live symbol service refreshes it.
    data_manager = get_local_unified_data_manager()
    stock_pool_manager: _HistoricalStockPoolManager | None = None
    try:
        factory = _get_stock_pool_factory(stock_pool_factory)
        spm = factory.get_stock_pool_manager(config_manager=None)
        stock_pool_manager = cast(_HistoricalStockPoolManager, spm)
        if not spm.is_initialized:
            spm.initialize()
    except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as exc:  # pragma: no cover
        logger.warning("Replay dated stock pool initialization failed: %s [trace_id=%s]", exc, trace_id)

    selector_config = get_config_value("stock_selector", {})
    if not isinstance(selector_config, dict):
        selector_config = {}
    selector_version_id = str(selector_version_id_override or "").strip()
    if isinstance(selector_config_override, Mapping) and selector_config_override:
        selector_config = dict(selector_config_override)
    else:
        try:
            from zservices.trading.stock_selector_config_registry import load_effective_stock_selector_config

            selector_config, resolved_version_id = load_effective_stock_selector_config(
                selector_config,
                env_tag="global",
            )
            selector_version_id = str(resolved_version_id or "")
        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as exc:
            logger.warning(
                "Team Gate replay 加载 StockSelector 配置版本失败，将继续使用基础配置: %s [trace_id=%s]",
                exc,
                trace_id,
            )

    lgbm_ranker_runtime_adapters: object | None = None
    if (
        isinstance(style_fit_shadow_metadata_override, Mapping)
        or style_fit_formal_blend_weight_override is not None
    ):
        from zservices.trading.lgbm_ranker_runtime_adapters import (
            create_zservices_lgbm_ranker_runtime_adapters,
        )

        lgbm_ranker_runtime_adapters = create_zservices_lgbm_ranker_runtime_adapters(
            style_fit_shadow_metadata_override=style_fit_shadow_metadata_override,
            style_fit_formal_blend_weight_override=style_fit_formal_blend_weight_override,
        )

    return _SelectionRunnerContext(
        data_manager=data_manager,
        stock_pool_manager=stock_pool_manager,
        stock_pool_by_as_of={},
        stock_pool_source_by_as_of={},
        selector_cache={},
        selector_config=dict(selector_config),
        selector_version_id=str(selector_version_id),
        candidate_generation_config_override=(
            dict(candidate_generation_config_override)
            if isinstance(candidate_generation_config_override, Mapping) and candidate_generation_config_override
            else None
        ),
        lgbm_ranker_runtime_adapters=lgbm_ranker_runtime_adapters,
    )


def _resolve_stock_pool_for_as_of(
    *,
    runner_ctx: _SelectionRunnerContext,
    as_of_date: str,
) -> DataFrame | None:
    """Build one point-in-time Layer-1 pool per replay day, then reuse it per seat."""
    key = str(as_of_date)
    cached = runner_ctx.stock_pool_by_as_of.get(key)
    if cached is not None:
        return cached
    build_pool = getattr(runner_ctx.stock_pool_manager, "build_stock_pool", None)
    if not callable(build_pool):
        return None
    stock_pool = cast("DataFrame", build_pool(as_of_date=key))
    runner_ctx.stock_pool_by_as_of[key] = stock_pool
    source_by_as_of = getattr(runner_ctx, "stock_pool_source_by_as_of", None)
    if isinstance(source_by_as_of, dict):
        source_by_as_of[key] = "stock_pool_manager.build_stock_pool(as_of_date)"
    return stock_pool


def _build_historical_replay_stock_pool(
    *,
    runner_ctx: _SelectionRunnerContext,
    as_of_date: str,
) -> tuple[DataFrame | None, JsonDict]:
    """Rebuild a missing historical Layer-1 pool from date-aligned raw facts only."""
    try:
        import pandas as pd

        from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
            SSOTRankerDatasetConfig,
            _build_historical_stock_pool_evaluator,
        )
    except ImportError as exc:  # pragma: no cover
        return None, {"status": "rejected", "reason": f"historical_pool_import_error:{exc}"}

    manager = runner_ctx.stock_pool_manager
    yyyymmdd = str(as_of_date).replace("-", "")[:8]
    if manager is None or len(yyyymmdd) != 8:
        return None, {"status": "rejected", "reason": "historical_pool_context_unavailable"}
    try:
        daily_dir = manager._get_unified_stock_daily_dir()
        paths = manager._list_snapshot_files(
            directory=daily_dir,
            suffix="stock_daily",
            end_yyyymmdd=yyyymmdd,
        )
        current = next((path for path in reversed(paths) if path.name[:8] == yyyymmdd), None)
        if current is None:
            return None, {"status": "rejected", "reason": "historical_pool_daily_snapshot_missing"}
        evaluator, readiness = _build_historical_stock_pool_evaluator(
            cfg=SSOTRankerDatasetConfig(
                end_yyyymmdd=yyyymmdd,
                universe_policy_id="historical_stock_pool_v1",
            ),
            daily_paths_before_window=[path for path in paths if path.name < current.name],
            daily_paths_in_window=[current],
        )
        if evaluator is None:
            return None, {"status": "rejected", "reason": str(readiness.get("reason") or "historical_pool_not_ready")}
        day_frame = pd.read_csv(current, usecols=["symbol", "amount", "close"])
        eligible_symbols, membership = evaluator.eligible_symbols(
            df_day=day_frame,
            as_of_yyyymmdd=yyyymmdd,
        )
        if not eligible_symbols:
            return None, {"status": "rejected", "reason": "historical_pool_empty", "membership": membership}
        features = manager._compute_local_market_features(
            symbols=sorted(eligible_symbols),
            as_of_yyyymmdd=yyyymmdd,
        )
        if features is None or features.empty or "symbol" not in features.columns:
            return None, {"status": "rejected", "reason": "historical_pool_features_unavailable", "membership": membership}
        pool = features[features["symbol"].astype(str).isin(eligible_symbols)].copy()
        if pool.empty:
            return None, {"status": "rejected", "reason": "historical_pool_features_empty", "membership": membership}
        stock_behavior_diag: JsonDict = {"status": "not_available"}
        try:
            from zservices.data.stock_behavior_runtime import (
                STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS,
                load_stock_behavior_daily_frame,
            )

            behavior_frame, stock_behavior_diag = load_stock_behavior_daily_frame(trade_date=yyyymmdd)
            if isinstance(behavior_frame, pd.DataFrame) and not behavior_frame.empty and "symbol" in behavior_frame.columns:
                behavior = behavior_frame.copy()
                behavior["symbol"] = behavior["symbol"].astype(str)
                missing_columns = [
                    column
                    for column in STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS
                    if column not in pool.columns and column in behavior.columns
                ]
                keep_cols = [
                    column
                    for column in ("symbol", *missing_columns)
                    if column in behavior.columns
                ]
                if len(keep_cols) > 1:
                    pool = pool.merge(behavior.loc[:, keep_cols], on="symbol", how="left")
        except (ImportError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
            stock_behavior_diag = {
                "status": "unavailable",
                "reason": f"{type(exc).__name__}:{exc}",
            }
        return pool, {
            "status": "ok",
            "source": "historical_stock_pool_v1_replay_adapter",
            "policy_version": "historical_stock_pool_v1",
            "membership": membership,
            "readiness": readiness,
            "stock_behavior": stock_behavior_diag,
        }
    except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
        return None, {"status": "rejected", "reason": f"historical_pool_build_error:{type(exc).__name__}"}


def _run_sl_selection(
    *,
    as_of_date: str,
    trader_type: str,
    trace_id: str,
    runner_ctx: _SelectionRunnerContext | None = None,
    symbol_service_provider: Callable[[], IUnifiedSymbolService] | None = None,
    max_candidates_by_trader: Mapping[str, object] | None = None,
    execution_history_gate_policy: Mapping[str, object] | None = None,
) -> JsonDict:
    """复用正式 SL 选股链生成可回放快照，避免 Team Gate 继续依赖退役 MOE service。"""
    try:
        from share.contracts.candidate_generation_contracts import CandidateGenerationRequest
        from strategies.stock_selector import create_stock_selector
        from zservices.trading.candidate_generation_config.index_service import (
            load_effective_candidate_generation_config_readonly,
        )
        from zservices.trading.candidate_generation_service import generate_candidates_by_trader
        from zservices.trading.stock_selection_service import (
            apply_execution_short_history_gate_to_ranked_symbols,
            build_execution_short_history_gate_policy,
            build_stock_selection_request,
            coerce_market_snapshot_df,
            filter_execution_short_history_gate_universe,
            filter_universe_tradable_as_of_snapshot,
            normalize_execution_short_history_gate_policy,
            run_stock_selection,
        )
    except ImportError as exc:  # pragma: no cover
        return {"success": False, "error": f"import_error:{exc}", "selected_symbols": []}

    if runner_ctx is None:
        if symbol_service_provider is None:
            return {"success": False, "error": "symbol_service_provider_required", "selected_symbols": []}
        ctx = _build_selection_runner_context(
            trace_id=str(trace_id),
            symbol_service_provider=symbol_service_provider,
        )
    else:
        ctx = runner_ctx
    candidate_universe: list[str] = []
    stock_pool_source = "stock_pool_manager.build_stock_pool(as_of_date)"
    try:
        stock_pool = _resolve_stock_pool_for_as_of(
            runner_ctx=ctx,
            as_of_date=str(as_of_date),
        )
        if stock_pool is None or bool(getattr(stock_pool, "empty", False)):
            stock_pool, historical_pool_diag = _build_historical_replay_stock_pool(
                runner_ctx=ctx,
                as_of_date=str(as_of_date),
            )
            if str(historical_pool_diag.get("status") or "") != "ok":
                return {
                    "success": False,
                    "error": str(historical_pool_diag.get("reason") or "historical_pool_unavailable"),
                    "selected_symbols": [],
                }
            if stock_pool is None:
                return {
                    "success": False,
                    "error": "historical_pool_missing_after_ok",
                    "selected_symbols": [],
                }
            stock_pool_source = str(historical_pool_diag.get("source") or stock_pool_source)
            ctx.stock_pool_by_as_of[str(as_of_date)] = stock_pool
            source_by_as_of = getattr(ctx, "stock_pool_source_by_as_of", None)
            if isinstance(source_by_as_of, dict):
                source_by_as_of[str(as_of_date)] = stock_pool_source
        else:
            source_by_as_of = getattr(ctx, "stock_pool_source_by_as_of", {})
            if isinstance(source_by_as_of, dict):
                stock_pool_source = str(source_by_as_of.get(str(as_of_date)) or stock_pool_source)
        if stock_pool is None:
            return {
                "success": False,
                "error": "stock_pool_as_of_build_unavailable",
                "selected_symbols": [],
            }
        point_in_time_universe = _symbols_from_stock_pool(stock_pool)
        if not point_in_time_universe:
            return {
                "success": False,
                "error": "stock_pool_as_of_universe_empty",
                "selected_symbols": [],
            }
        candidate_limit = 200
        if isinstance(max_candidates_by_trader, Mapping) and str(trader_type) in max_candidates_by_trader:
            raw_candidate_limit = max_candidates_by_trader[str(trader_type)]
            if isinstance(raw_candidate_limit, bool) or not isinstance(raw_candidate_limit, (str, int, float)):
                raise ValueError(f"invalid_replay_candidate_limit:{trader_type}")
            try:
                candidate_limit = int(raw_candidate_limit)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"invalid_replay_candidate_limit:{trader_type}") from exc
            if candidate_limit <= 0 or candidate_limit > 1200:
                raise ValueError(f"invalid_replay_candidate_limit:{trader_type}")
        req_cg = CandidateGenerationRequest(
            as_of_date=str(as_of_date),
            universe_symbols=point_in_time_universe,
            trader_types=[str(trader_type)],
            max_candidates_by_trader={str(trader_type): int(candidate_limit)},
            market_env=None,
            trace_id=str(trace_id),
        )
        candidate_config_override = getattr(ctx, "candidate_generation_config_override", None)
        if isinstance(candidate_config_override, Mapping) and candidate_config_override:
            candidate_config = dict(candidate_config_override)
        else:
            candidate_config, candidate_config_version_id = load_effective_candidate_generation_config_readonly(
                {},
                env_tag="global",
            )
            if candidate_config_version_id:
                candidate_config = dict(candidate_config)
                candidate_config["config_version_id"] = str(candidate_config_version_id)
        cg_res = generate_candidates_by_trader(req_cg, stock_pool=stock_pool, config=candidate_config)
        candidate_generation_diagnostics = (
            dict(cg_res.diagnostics) if cg_res is not None and isinstance(cg_res.diagnostics, dict) else {}
        )
        by_tt = cg_res.candidate_symbols_by_trader if cg_res is not None else None
        if isinstance(by_tt, dict):
            cand = by_tt.get(str(trader_type)) or by_tt.get(str(trader_type).lower())
            if isinstance(cand, list):
                candidate_universe = [str(x) for x in cand if str(x).strip()]
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
        return {
            "success": False,
            "error": f"candidate_generation_failed:{exc}",
            "selected_symbols": [],
        }

    if not candidate_universe:
        return {
            "success": False,
            "error": "candidate_generation_empty_as_of_pool",
            "selected_symbols": [],
        }

    try:
        market_data = ctx.data_manager.load_equity_market_data(
            as_of_date=str(as_of_date),
            universe=list(candidate_universe),
        )
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
        return {"success": False, "error": f"load_market_data_failed:{exc}", "selected_symbols": []}

    candidate_universe_raw = [str(x) for x in list(candidate_universe or []) if str(x).strip()]
    raw_universe_size = int(len(candidate_universe))
    universe_exclusions: JsonDict | None = None

    try:
        snap = coerce_market_snapshot_df(market_data)
        from share.utils.tradability_snapshot_loaders import load_stk_limit_snapshot, load_suspend_snapshot

        yyyymmdd = str(as_of_date).replace("-", "")
        kept, excl_diag = filter_universe_tradable_as_of_snapshot(
            as_of_date=str(as_of_date),
            universe=list(candidate_universe),
            market_snapshot=snap,
            stk_limit=load_stk_limit_snapshot(yyyymmdd),
            suspended=load_suspend_snapshot(yyyymmdd),
            side="buy",
            price_field="open",
        )
        candidate_universe = list(kept)
        universe_exclusions = dict(excl_diag)
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:  # pragma: no cover
        universe_exclusions = {
            "status": "error",
            "as_of_date": str(as_of_date),
            "reason": f"tradability_filter_error:{exc}",
            "facts_only": True,
            "source": "zservices.trading.stock_selection_snapshot_replay_service",
        }

    candidate_universe_tradable = [str(x) for x in list(candidate_universe or []) if str(x).strip()]

    if isinstance(execution_history_gate_policy, Mapping):
        resolved_execution_history_gate_policy = (
            normalize_execution_short_history_gate_policy(
                execution_history_gate_policy
            )
        )
    else:
        from zservices.trading.trading_plan_generation_service import (
            try_build_trading_plan_generation_config_from_ssot,
        )

        resolved_execution_history_gate_policy = (
            build_execution_short_history_gate_policy(
                enabled=True,
                calendar_lookback_days=int(
                    try_build_trading_plan_generation_config_from_ssot().candidate_ohlcv_lookback_days
                ),
            )
        )
    history_classifier = None
    if bool(resolved_execution_history_gate_policy["enabled"]):
        from zservices.preflight.local_data_coverage_service import (
            classify_symbols_by_local_stock_daily_history_window,
        )

        history_classifier = classify_symbols_by_local_stock_daily_history_window

    (
        candidate_universe,
        excluded_short_history_universe,
        execution_history_gate_diag_universe,
    ) = filter_execution_short_history_gate_universe(
        symbols=candidate_universe,
        as_of_date=as_of_date,
        policy=resolved_execution_history_gate_policy,
        classify_history_window=history_classifier,
    )

    selector = ctx.selector_cache.get("sl")
    if selector is None:
        selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})
        selector = create_stock_selector(
            selector_cfg,
            data_manager=ctx.data_manager,
            lgbm_ranker_runtime_adapters=getattr(
                ctx,
                "lgbm_ranker_runtime_adapters",
                None,
            ),
        )
        ctx.selector_cache["sl"] = selector

    req = build_stock_selection_request(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        risk_profile="neutral",
        universe=list(candidate_universe),
        trace_id=str(trace_id),
    )
    try:
        res = run_stock_selection(selector, req, market_data)
    except RECOVERABLE_TEAM_GATE_COMPARE_EXCEPTIONS as exc:  # noqa: BLE001
        return {"success": False, "error": f"run_stock_selection_failed:{exc}", "selected_symbols": []}

    # ``selected_symbols/scores`` are execution TopK values.  The replay
    # evidence must retain the complete serving order from the same selector
    # call so selector-only attribution can compare TopK with the candidate
    # pool without reconstructing or guessing the tail.
    selected_syms = list(getattr(res, "selected_symbols", None) or [])
    selected_scores = list(getattr(res, "scores", None) or [])
    full_syms = list(getattr(res, "ranked_symbols", None) or [])
    full_scores = list(getattr(res, "ranked_scores", None) or [])
    if not full_syms or len(full_syms) != len(full_scores):
        result_diag = dict(res.diagnostics or {}) if isinstance(getattr(res, "diagnostics", None), dict) else {}
        is_lgbm = str(result_diag.get("mode") or "").strip() == "lgbm_ranker"
        candidate_count = _to_int(result_diag.get("candidate_count"), 0)
        if is_lgbm and candidate_count > len(selected_syms):
            return {
                "success": False,
                "error": (
                    "lgbm_complete_rank_trace_missing:"
                    f"candidate_count={candidate_count},selected_count={len(selected_syms)}"
                ),
                "selected_symbols": [],
            }
        full_syms = selected_syms
        full_scores = selected_scores
    requested_topk = int(STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK)
    ranked_scores: list[float] = []
    if full_scores and len(full_scores) == len(full_syms):
        try:
            ranked_scores = [float(x) for x in full_scores]
        except (TypeError, ValueError, OverflowError):
            ranked_scores = []

    selected, scores, execution_history_gate = (
        apply_execution_short_history_gate_to_ranked_symbols(
        ranked_symbols=full_syms,
        ranked_scores=ranked_scores,
        top_k=requested_topk,
        as_of_date=str(as_of_date),
        policy=resolved_execution_history_gate_policy,
        classify_history_window=history_classifier,
        )
    )
    effective_topk = len(selected)

    diagnostics = dict(res.diagnostics or {})
    diagnostics.setdefault(
        "topk_policy",
        {
            "source": "model_version_contracts.STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK",
            "topk": requested_topk,
            "effective_topk": effective_topk,
            "selected_full": int(len(full_syms)),
        },
    )
    diagnostics["candidate_generation"] = candidate_generation_diagnostics
    execution_history_gate["universe"] = execution_history_gate_diag_universe or None
    execution_history_gate["universe_excluded_short_history"] = int(
        excluded_short_history_universe
    )
    diagnostics["execution_history_gate"] = execution_history_gate

    return {
        "success": True,
        "as_of_date": str(as_of_date),
        "trader_type": str(trader_type),
        "mode": "sl",
        "candidate_pool_source": stock_pool_source,
        "candidate_universe_source": "stock_pool_as_of_symbols",
        "candidate_limit_requested": int(candidate_limit),
        "universe_size_raw": int(raw_universe_size),
        "universe_excluded_not_tradable": int(max(0, raw_universe_size - len(candidate_universe_tradable))),
        "universe_excluded_short_history": int(excluded_short_history_universe),
        "universe_exclusions": dict(universe_exclusions or {}),
        "candidate_universe": list(candidate_universe_raw),
        "candidate_universe_tradable": list(candidate_universe_tradable),
        "selected_symbols": list(selected),
        "scores": list(scores),
        "ranked_symbols": list(full_syms),
        "ranked_scores": list(ranked_scores),
        "ranked_score_schema_version": "v1_float_aligned",
        "used_moe": bool(getattr(res, "used_moe", False)),
        "trace_id": str(trace_id),
        "diagnostics": diagnostics,
    }


def replay_stock_selection_history_for_days(
    *,
    trading_days: list[str],
    trader_types: list[str],
    snapshot_out_dir: Path,
    overwrite: bool,
    progress_path: Path | None,
    symbol_service_provider: Callable[[], IUnifiedSymbolService],
    stage_input_fingerprint: str | None = None,
    selector_config_override: Mapping[str, object] | None = None,
    selector_version_id_override: str | None = None,
    candidate_generation_config_override: Mapping[str, object] | None = None,
    max_candidates_by_trader: Mapping[str, object] | None = None,
    style_fit_shadow_metadata_override: Mapping[str, object] | None = None,
    style_fit_formal_blend_weight_override: float | None = None,
    replay_request_identity: Mapping[str, object] | None = None,
    apply_formal_score_return_blend: bool = False,
    score_return_blend_calibration_snapshot_root: Path | None = None,
    score_return_blend_stock_daily_symbol_root: Path | None = None,
    replay_unified_root: Path | None = None,
    replay_runtime_root: Path = Path("runtime_data"),
    _snapshot_reader_lease_held: bool = False,
    _defer_final_progress: bool = False,
) -> JsonDict:
    """复用正式选股链，将指定交易日写入调用方隔离的历史快照目录。"""
    t0 = time.perf_counter()
    trace_id = f"stock_selection_snapshot_replay:{utc_now_iso()}"
    style_fit_override_requested = bool(
        isinstance(style_fit_shadow_metadata_override, Mapping)
        or style_fit_formal_blend_weight_override is not None
    )
    request_identity = (
        dict(replay_request_identity)
        if isinstance(replay_request_identity, Mapping)
        else {}
    )
    alignment_mode = str(request_identity.get("alignment_mode") or "")
    if alignment_mode == "formal-current" and request_identity.get("schema_version") != "formal_current_selector_replay_identity_v2":
        raise ValueError("formal_current_replay_source_contract_changed_use_new_identity")
    raw_execution_history_gate_policy = request_identity.get(
        "execution_short_history_gate"
    )
    resolved_execution_history_gate_policy: Mapping[str, object] | None = None
    if isinstance(raw_execution_history_gate_policy, Mapping):
        from zservices.trading.stock_selection_service import (
            normalize_execution_short_history_gate_policy,
        )

        resolved_execution_history_gate_policy = (
            normalize_execution_short_history_gate_policy(
                raw_execution_history_gate_policy
            )
        )
    elif alignment_mode == "formal-current":
        raise ValueError("formal_current_replay_execution_history_gate_missing")
    identity_days = sorted(
        {str(day) for day in _list_or_empty(request_identity.get("trading_days"))}
    )
    requested_days = sorted({str(day) for day in trading_days})
    if identity_days and identity_days != requested_days:
        raise ValueError("replay_request_trading_days_mismatch")
    identity_traders = [
        str(trader)
        for trader in _list_or_empty(request_identity.get("trader_types"))
    ]
    if identity_traders and identity_traders != list(trader_types):
        raise ValueError("replay_request_trader_types_mismatch")
    identity_candidate_limits = _dict_or_empty(
        request_identity.get("max_candidates_by_trader")
    )
    requested_candidate_limits = (
        {str(key): _to_int(value) for key, value in max_candidates_by_trader.items()}
        if isinstance(max_candidates_by_trader, Mapping)
        else {}
    )
    if (
        "max_candidates_by_trader" in request_identity
        or requested_candidate_limits
    ) and identity_candidate_limits != requested_candidate_limits:
        raise ValueError("replay_request_candidate_limits_mismatch")
    identity_blend_mode = request_identity.get(
        "apply_formal_score_return_blend"
    )
    if alignment_mode == "formal-current":
        effective_apply_formal_score_return_blend = True
    elif isinstance(identity_blend_mode, bool):
        if bool(apply_formal_score_return_blend) != identity_blend_mode:
            raise ValueError("replay_request_score_return_blend_mode_mismatch")
        effective_apply_formal_score_return_blend = identity_blend_mode
    else:
        effective_apply_formal_score_return_blend = bool(
            apply_formal_score_return_blend
        )
    input_receipt = _dict_or_empty(
        request_identity.get("trad_data_input_receipt")
    )
    if input_receipt and str(
        os.environ.get("SCHEDULER_EXECUTION_LANE") or ""
    ).strip() != "research_iofast":
        raise ValueError(
            "selector_replay_receipt_requires_scheduler_iofast_frozen_snapshot:"
            "execution_lane_mismatch"
        )
    raw_expected_market_env_bindings = request_identity.get(
        "selector_market_env_model_version_ids"
    )
    expected_market_env_bindings = (
        {
            str(trader).strip().lower(): str(version_id or "").strip()
            for trader, version_id in raw_expected_market_env_bindings.items()
            if str(trader).strip() and str(version_id or "").strip()
        }
        if isinstance(raw_expected_market_env_bindings, Mapping)
        else {}
    )
    if expected_market_env_bindings:
        missing_expected_bindings = sorted(
            set(trader_types).difference(expected_market_env_bindings)
        )
        if missing_expected_bindings:
            raise ValueError(
                "selector_research_market_env_identity_missing_traders:"
                + ",".join(missing_expected_bindings)
            )
        raw_config_bindings = (
            selector_config_override.get(
                "lgbm_ranker_market_env_model_version_ids"
            )
            if isinstance(selector_config_override, Mapping)
            else None
        )
        config_market_env_bindings = (
            {
                str(trader).strip().lower(): str(version_id or "").strip()
                for trader, version_id in raw_config_bindings.items()
                if str(trader).strip() and str(version_id or "").strip()
            }
            if isinstance(raw_config_bindings, Mapping)
            else {}
        )
        if (
            not isinstance(selector_config_override, Mapping)
            and (_snapshot_reader_lease_held or not input_receipt)
        ):
            raise ValueError(
                "selector_research_market_env_identity_requires_resolved_config"
            )
        if (
            isinstance(selector_config_override, Mapping)
            and config_market_env_bindings != expected_market_env_bindings
        ):
            raise ValueError("selector_research_market_env_identity_config_mismatch")
    if (
        alignment_mode == "research-compare"
        and snapshot_out_dir.resolve()
        == Path("runtime_data/stock_selection_history").resolve()
    ):
        raise ValueError("research_compare_requires_isolated_snapshot_root")
    if style_fit_override_requested:
        if snapshot_out_dir.resolve() == Path("runtime_data/stock_selection_history").resolve():
            raise ValueError("style_fit_research_override_requires_isolated_snapshot_root")
        if alignment_mode != "research-compare":
            raise ValueError("style_fit_research_override_requires_research_compare_identity")
        if not isinstance(style_fit_shadow_metadata_override, Mapping):
            raise ValueError("style_fit_research_override_requires_frozen_metadata")
        if style_fit_formal_blend_weight_override is None:
            raise ValueError("style_fit_research_override_requires_blend_weight")
        if isinstance(style_fit_formal_blend_weight_override, bool):
            raise ValueError("style_fit_research_override_blend_weight_invalid")
        blend_weight = float(style_fit_formal_blend_weight_override)
        if not 0.0 <= blend_weight <= 0.25:
            raise ValueError("style_fit_research_override_blend_weight_invalid")
        required_metadata = (
            "style_fit_source_mode",
            "style_fit_shadow_version_id",
            "style_fit_shadow_label_version",
            "style_fit_shadow_artifact_path",
            "style_fit_shadow_trained_at",
            "style_fit_shadow_status",
        )
        missing_metadata = [
            key
            for key in required_metadata
            if not str(style_fit_shadow_metadata_override.get(key) or "").strip()
        ]
        if missing_metadata:
            raise ValueError(
                "style_fit_research_override_metadata_missing:" + ",".join(missing_metadata)
            )
        expected_metadata_digest = str(
            request_identity.get("style_fit_shadow_metadata_digest") or ""
        )
        if not expected_metadata_digest or expected_metadata_digest != calculate_stock_selection_replay_fingerprint(
            dict(style_fit_shadow_metadata_override)
        ):
            raise ValueError("style_fit_research_override_metadata_identity_mismatch")
        expected_blend_weight = request_identity.get(
            "style_fit_formal_blend_weight"
        )
        if not isinstance(expected_blend_weight, (int, float)) or isinstance(
            expected_blend_weight, bool
        ):
            raise ValueError("style_fit_research_override_blend_identity_missing")
        if float(expected_blend_weight) != blend_weight:
            raise ValueError("style_fit_research_override_blend_identity_mismatch")
    request_fingerprint = (
        calculate_stock_selection_replay_fingerprint(request_identity)
        if request_identity
        else str(stage_input_fingerprint or "")
    )
    if (
        request_identity
        and stage_input_fingerprint
        and stage_input_fingerprint != request_fingerprint
    ):
        raise ValueError("replay_request_fingerprint_mismatch")

    canonical_snapshot_root = Path("runtime_data/stock_selection_history").resolve()
    isolated_snapshot_root = snapshot_out_dir.resolve() != canonical_snapshot_root
    if input_receipt and not _snapshot_reader_lease_held:
        if replay_unified_root is None:
            raise ValueError("replay_input_receipt_requires_unified_root")
        from share.utils.fina_indicator_pit import freeze_fina_indicator_pit_provider
        from strategies.stock_selector_lgbm_ranker import freeze_selector_margin_inputs
        from zservices.data.trad_data_snapshot_runtime import (
            hold_unified_snapshot_read_lease,
        )

        def _write_failed_progress(reason: str) -> None:
            if progress_path is None:
                return
            if isolated_snapshot_root:
                existing_progress = _load_stage_progress(progress_path)
                if existing_progress and existing_progress.get("status") == "completed":
                    return
            _write_stage_progress(
                progress_path,
                stage="replay_stock_selection_history",
                status="failed",
                result={
                    "success": False,
                    "status": "failed",
                    "reason": str(reason),
                    "snapshot_out_dir": str(snapshot_out_dir).replace("\\", "/"),
                },
                stage_input_fingerprint=request_fingerprint,
            )

        expected_receipt_digest = str(input_receipt.get("content_digest") or "")
        if str(input_receipt.get("status") or "") != "ready" or not expected_receipt_digest:
            _write_failed_progress("replay_input_receipt_not_ready")
            raise ValueError("replay_input_receipt_not_ready")
        with hold_unified_snapshot_read_lease(
            purpose=f"selector_replay_{request_fingerprint[:16] or 'unbound'}"
        ):
            try:
                (
                    frozen_selector_config,
                    frozen_selector_version,
                    frozen_candidate_config,
                ) = _resolve_replay_configs_for_identity(
                    request_identity=request_identity,
                    selector_config_override=selector_config_override,
                    selector_version_id_override=selector_version_id_override,
                    candidate_generation_config_override=(
                        candidate_generation_config_override
                    ),
                )
            except (ImportError, OSError, RuntimeError, TypeError, ValueError) as exc:
                _write_failed_progress(str(exc))
                raise
            expected_runtime_digest = str(
                request_identity.get("runtime_inputs_digest") or ""
            )
            runtime_bindings = _dict_or_empty(
                request_identity.get("selector_market_env_model_version_ids")
            )
            pre_run_runtime_inputs = (
                build_stock_selection_replay_runtime_inputs_identity(
                    trading_days=trading_days,
                    market_env_bindings=runtime_bindings,
                    runtime_root=replay_runtime_root,
                    apply_formal_score_return_blend=(
                        effective_apply_formal_score_return_blend
                    ),
                    score_return_blend_calibration_snapshot_root=(
                        score_return_blend_calibration_snapshot_root
                    ),
                )
                if expected_runtime_digest
                else {}
            )
            if expected_runtime_digest and (
                calculate_stock_selection_replay_fingerprint(pre_run_runtime_inputs)
                != expected_runtime_digest
            ):
                _write_failed_progress("replay_runtime_inputs_changed_before_run")
                raise ValueError("replay_runtime_inputs_changed_before_run")
            pre_run_content_issues = _request_content_file_issues(request_identity)
            if pre_run_content_issues:
                _write_failed_progress("replay_artifacts_changed_before_run")
                raise ValueError(
                    "replay_artifacts_changed_before_run:"
                    + ",".join(pre_run_content_issues[:10])
                )
            margin_bytes: dict[str, dict[str, bytes | None]] = {}
            pre_run_receipt = build_stock_selection_replay_input_receipt(
                unified_root=replay_unified_root,
                trading_days=trading_days,
                runtime_root=replay_runtime_root,
                _frozen_margin_bytes=margin_bytes,
            )
            if (
                str(pre_run_receipt.get("status") or "") != "ready"
                or str(pre_run_receipt.get("content_digest") or "")
                != expected_receipt_digest
            ):
                _write_failed_progress("replay_inputs_changed_before_run")
                raise ValueError("replay_inputs_changed_before_run")
            try:
                with (
                    freeze_fina_indicator_pit_provider(data_root=replay_unified_root / "raw"),
                    freeze_selector_margin_inputs(margin_bytes),
                ):
                    result = replay_stock_selection_history_for_days(
                        trading_days=trading_days,
                        trader_types=trader_types,
                        snapshot_out_dir=snapshot_out_dir,
                        overwrite=overwrite,
                        progress_path=progress_path,
                        symbol_service_provider=symbol_service_provider,
                        stage_input_fingerprint=stage_input_fingerprint,
                        selector_config_override=frozen_selector_config,
                        selector_version_id_override=frozen_selector_version,
                        candidate_generation_config_override=frozen_candidate_config,
                        max_candidates_by_trader=max_candidates_by_trader,
                        style_fit_shadow_metadata_override=style_fit_shadow_metadata_override,
                        style_fit_formal_blend_weight_override=style_fit_formal_blend_weight_override,
                        replay_request_identity=request_identity,
                        apply_formal_score_return_blend=(
                            effective_apply_formal_score_return_blend
                        ),
                        score_return_blend_calibration_snapshot_root=(
                            score_return_blend_calibration_snapshot_root
                        ),
                        score_return_blend_stock_daily_symbol_root=(
                            score_return_blend_stock_daily_symbol_root
                        ),
                        replay_unified_root=replay_unified_root,
                        replay_runtime_root=replay_runtime_root,
                        _snapshot_reader_lease_held=True,
                        _defer_final_progress=True,
                    )
            except RECOVERABLE_TEAM_GATE_COMPARE_EXCEPTIONS as exc:
                _write_failed_progress(
                    f"replay_failed:{type(exc).__name__}:{exc}"
                )
                raise
            post_run_receipt = build_stock_selection_replay_input_receipt(
                unified_root=replay_unified_root,
                trading_days=trading_days,
                runtime_root=replay_runtime_root,
            )
            if (
                str(post_run_receipt.get("status") or "") != "ready"
                or str(post_run_receipt.get("content_digest") or "")
                != expected_receipt_digest
            ):
                _write_failed_progress("replay_inputs_changed_during_run")
                raise ValueError("replay_inputs_changed_during_run")
            post_run_runtime_inputs = (
                build_stock_selection_replay_runtime_inputs_identity(
                    trading_days=trading_days,
                    market_env_bindings=runtime_bindings,
                    runtime_root=replay_runtime_root,
                    apply_formal_score_return_blend=(
                        effective_apply_formal_score_return_blend
                    ),
                    score_return_blend_calibration_snapshot_root=(
                        score_return_blend_calibration_snapshot_root
                    ),
                )
                if expected_runtime_digest
                else {}
            )
            if expected_runtime_digest and (
                calculate_stock_selection_replay_fingerprint(post_run_runtime_inputs)
                != expected_runtime_digest
            ):
                _write_failed_progress("replay_runtime_inputs_changed_during_run")
                raise ValueError("replay_runtime_inputs_changed_during_run")
            post_run_content_issues = _request_content_file_issues(request_identity)
            if post_run_content_issues:
                _write_failed_progress("replay_artifacts_changed_during_run")
                raise ValueError(
                    "replay_artifacts_changed_during_run:"
                    + ",".join(post_run_content_issues[:10])
                )
            if str(result.get("resume_status") or "") != "completed_batch_reused":
                failed_days = _to_int(result.get("failed_days"))
                completed = bool(result.get("success")) and failed_days == 0
                if completed:
                    _promote_staged_replay_snapshots(
                        snapshot_out_dir=snapshot_out_dir,
                        request_fingerprint=request_fingerprint,
                        trading_days=trading_days,
                    )
                if progress_path is not None:
                    snapshot_set_identity = _replay_snapshot_set_identity(
                        snapshot_out_dir=snapshot_out_dir,
                        trading_days=trading_days,
                    )
                    _write_stage_progress(
                        progress_path,
                        stage="replay_stock_selection_history",
                        status="completed" if completed else "failed",
                        result=result,
                        stage_input_fingerprint=request_fingerprint,
                        artifact_summary={
                            "snapshot_count": _to_int(
                                snapshot_set_identity.get("file_count")
                            ),
                            "snapshot_content_digest": str(
                                snapshot_set_identity.get("content_digest") or ""
                            ),
                            "snapshot_out_dir": str(snapshot_out_dir).replace(
                                "\\", "/"
                            ),
                        },
                    )
            return result

    if request_identity:
        if progress_path is None:
            raise ValueError("replay_request_identity_requires_progress_path")
        if str(request_identity.get("alignment_mode") or "") == "formal-current":
            input_receipt = _dict_or_empty(
                request_identity.get("trad_data_input_receipt")
            )
            if str(input_receipt.get("status") or "") != "ready" or not str(
                input_receipt.get("content_digest") or ""
            ):
                raise ValueError("formal_current_replay_input_receipt_not_ready")
        if isolated_snapshot_root and snapshot_out_dir.is_dir():
            existing_items = list(snapshot_out_dir.iterdir())
            if existing_items:
                existing_progress = _load_stage_progress(progress_path)
                existing_fingerprint = str(
                    _dict_or_empty(existing_progress).get("stage_input_fingerprint")
                    or ""
                )
                if not existing_fingerprint:
                    raise ValueError(
                        "isolated_replay_output_identity_missing_use_new_root"
                    )
                if existing_fingerprint != request_fingerprint:
                    raise ValueError(
                        "isolated_replay_output_fingerprint_mismatch_use_new_root"
                    )
                existing_status = str(
                    _dict_or_empty(existing_progress).get("status") or ""
                )
                if existing_status == "completed":
                    if overwrite:
                        raise ValueError(
                            "isolated_replay_completed_batch_immutable_use_new_root"
                        )
                    previous_result = _dict_or_empty(
                        _dict_or_empty(existing_progress).get("result")
                    )
                    if previous_result:
                        completed_issue = _completed_replay_batch_issue(
                            snapshot_out_dir=snapshot_out_dir,
                            trading_days=trading_days,
                            trader_types=trader_types,
                            request_fingerprint=request_fingerprint,
                            progress=_dict_or_empty(existing_progress),
                        )
                        if completed_issue:
                            raise ValueError(
                                "isolated_replay_completed_batch_invalid_use_new_root:"
                                + completed_issue
                            )
                        return {
                            **previous_result,
                            "resume_status": "completed_batch_reused",
                        }
    snapshot_out_dir.mkdir(parents=True, exist_ok=True)
    if request_identity and progress_path is not None:
        _write_stage_progress(
            progress_path,
            stage="replay_stock_selection_history",
            status="running",
            result={
                "success": False,
                "status": "running",
                "snapshot_out_dir": str(snapshot_out_dir).replace("\\", "/"),
                "trading_days": list(trading_days),
                "trader_types": list(trader_types),
            },
            stage_input_fingerprint=request_fingerprint,
        )
    runner_ctx = _build_selection_runner_context(
        trace_id=trace_id,
        symbol_service_provider=symbol_service_provider,
        selector_config_override=selector_config_override,
        selector_version_id_override=selector_version_id_override,
        candidate_generation_config_override=candidate_generation_config_override,
        style_fit_shadow_metadata_override=style_fit_shadow_metadata_override,
        style_fit_formal_blend_weight_override=style_fit_formal_blend_weight_override,
    )
    selector_version_id = str(getattr(runner_ctx, "selector_version_id", "") or "")
    selector_lineage = _selector_lineage_from_context(runner_ctx)
    errors: list[JsonDict] = []
    legacy_identity_skipped_days: list[str] = []
    pit_feature_input_issues: list[JsonDict] = []
    res: JsonDict = {
        "success": True,
        "generated_at": utc_now_iso(),
        "trace_id": str(trace_id),
        "trading_days": {"count": int(len(trading_days))},
        "trader_types": list(trader_types),
        "overwrite": bool(overwrite),
        "include_moe_shadow": False,
        "written": {"sl": 0, "moe_shadow": 0},
        "skipped": {"sl": 0, "moe_shadow": 0},
        "failed_days": 0,
        "errors": errors,
        "stage": "replay_stock_selection_history",
        "snapshot_out_dir": str(snapshot_out_dir).replace("\\", "/"),
        **(
            {
                "replay_request_identity": request_identity,
                "replay_request_fingerprint": request_fingerprint,
            }
            if request_identity
            else {}
        ),
    }

    def _dedup_keep_order(items: list[str], *, cap: int | None = None) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in [str(x).strip() for x in (items or []) if str(x).strip()]:
            if item in seen:
                continue
            seen.add(item)
            out.append(item)
            if cap is not None and len(out) >= int(cap):
                break
        return out

    for day in [str(x) for x in trading_days if str(x).strip()]:
        sl_path = snapshot_out_dir / f"{day}_stock_selection_by_trader.json"
        if sl_path.exists() and request_identity:
            existing_snapshot = _load_json(sl_path) or {}
            existing_replay = _dict_or_empty(existing_snapshot.get("replay"))
            existing_fingerprint = str(
                existing_replay.get("request_fingerprint") or ""
            )
            if isolated_snapshot_root and existing_fingerprint != request_fingerprint:
                raise ValueError(
                    f"isolated_replay_snapshot_fingerprint_mismatch:{day}"
                )
            if isolated_snapshot_root:
                existing_issue = _replay_snapshot_day_issue(
                    payload=existing_snapshot,
                    day=day,
                    trader_types=trader_types,
                    request_fingerprint=request_fingerprint,
                )
                if existing_issue:
                    raise ValueError(
                        "isolated_replay_existing_snapshot_invalid_use_new_root:"
                        + existing_issue
                    )
            if overwrite and existing_fingerprint != request_fingerprint:
                raise ValueError(
                    f"replay_overwrite_requires_matching_day_fingerprint:{day}"
                )
        if sl_path.exists() and not overwrite:
            if request_identity:
                existing_snapshot = _load_json(sl_path) or {}
                existing_replay = _dict_or_empty(existing_snapshot.get("replay"))
                existing_fingerprint = str(
                    existing_replay.get("request_fingerprint") or ""
                )
                if existing_fingerprint != request_fingerprint:
                    legacy_identity_skipped_days.append(str(day))
            skipped = _dict_or_empty(res.get("skipped"))
            skipped["sl"] = _to_int(skipped.get("sl")) + 1
            res["skipped"] = skipped
            continue

        by_trader_sl: JsonDict = {}
        cand_union_raw: list[str] = []
        cand_union_tradable: list[str] = []
        candidate_generation_version_ids: set[str] = set()
        candidate_pool_sources: set[str] = set()
        candidate_universe_sources: set[str] = set()
        day_ok = True
        market_env_binding_mismatch = False

        for trader_type in trader_types:
            try:
                trader_res = _run_sl_selection(
                    as_of_date=str(day),
                    trader_type=str(trader_type),
                    trace_id=f"{trace_id}:{day}:{trader_type}:sl",
                    runner_ctx=runner_ctx,
                    max_candidates_by_trader=max_candidates_by_trader,
                    execution_history_gate_policy=(
                        resolved_execution_history_gate_policy
                    ),
                )
            except RECOVERABLE_TEAM_GATE_COMPARE_EXCEPTIONS as exc:  # noqa: BLE001
                trader_res = {"success": False, "error": f"runner_exception:{exc}", "selected_symbols": []}

            if not isinstance(trader_res, dict) or not bool(trader_res.get("success", False)):
                day_ok = False
                errors.append(
                    {
                        "as_of_date": str(day),
                        "trader_type": str(trader_type),
                        "mode": "sl",
                        "error": str((trader_res or {}).get("error") if isinstance(trader_res, dict) else "runner_failed"),
                    }
                )
                continue

            selected_raw = trader_res.get("selected_symbols")
            selected = [str(x) for x in selected_raw if str(x).strip()] if isinstance(selected_raw, list) else []
            raw_scores = trader_res.get("scores") or []
            scores = [float(x) for x in raw_scores] if isinstance(raw_scores, list) else []
            aligned_scores = scores[: len(selected)]
            if len(aligned_scores) < len(selected):
                aligned_scores.extend([0.0] * (len(selected) - len(aligned_scores)))
            # The replay row must preserve the complete serving order returned
            # by the same selector call.  Do not silently serialize TopK as a
            # full ranking: selector-only attribution needs the untouched tail.
            ranked_raw = trader_res.get("ranked_symbols")
            ranked_scores_raw = trader_res.get("ranked_scores")
            ranked_fields_present = (
                "ranked_symbols" in trader_res or "ranked_scores" in trader_res
            )
            ranked_symbols: list[str] = []
            ranked_scores: list[float] = []
            ranked_trace_valid = (
                isinstance(ranked_raw, list) and isinstance(ranked_scores_raw, list)
            )
            diagnostics_for_rank = _dict_or_empty(trader_res.get("diagnostics"))
            expected_rank_count = _to_int(
                diagnostics_for_rank.get("candidate_count"), 0
            )
            if ranked_trace_valid:
                ranked_raw_list = cast(list[object], ranked_raw)
                ranked_scores_raw_list = cast(list[object], ranked_scores_raw)
                ranked_symbols = [str(item).strip() for item in ranked_raw_list if str(item).strip()]
                try:
                    ranked_scores = []
                    for item in ranked_scores_raw_list:
                        score = _coerce_float(item)
                        if score is None:
                            raise ValueError("ranked_score_not_numeric")
                        ranked_scores.append(float(score))
                except (TypeError, ValueError, OverflowError):
                    ranked_trace_valid = False
                if ranked_trace_valid:
                    ranked_trace_valid = (
                        len(ranked_symbols) == len(ranked_scores)
                        and len(set(ranked_symbols)) == len(ranked_symbols)
                        and all(math.isfinite(value) for value in ranked_scores)
                    )
                if (
                    ranked_trace_valid
                    and expected_rank_count > 0
                    and len(ranked_symbols) != expected_rank_count
                ):
                    ranked_trace_valid = False
            elif not ranked_fields_present:
                # Legacy non-LGBM test/diagnostic runners may not expose the
                # optional trace.  Keep their prior TopK-only compatibility;
                # the production replay runner always returns both fields.
                ranked_symbols = list(selected)
                ranked_scores = list(aligned_scores)
                is_lgbm = str(diagnostics_for_rank.get("mode") or "").strip() == "lgbm_ranker"
                ranked_trace_valid = not (
                    is_lgbm and expected_rank_count > len(selected)
                )

            if not ranked_trace_valid:
                day_ok = False
                errors.append(
                    {
                        "as_of_date": str(day),
                        "trader_type": str(trader_type),
                        "mode": "sl",
                        "error": "invalid_complete_rank_trace",
                        "ranked_symbol_count": int(len(ranked_symbols)),
                        "ranked_score_count": int(len(ranked_scores)),
                    }
                )
                continue
            diagnostics = _dict_or_empty(trader_res.get("diagnostics"))
            pit_feature_input_issues.extend(
                _pit_feature_input_issues(
                    as_of_date=str(day),
                    trader_type=str(trader_type),
                    diagnostics=diagnostics,
                )
            )
            candidate_generation_diag = _dict_or_empty(diagnostics.get("candidate_generation"))
            candidate_generation_by_trader = _dict_or_empty(
                candidate_generation_diag.get("per_trader")
            )
            candidate_generation_trader_diag = _dict_or_empty(
                candidate_generation_by_trader.get(str(trader_type))
            )
            candidate_generation_policy = _dict_or_empty(
                candidate_generation_trader_diag.get("policy")
            )
            if bool(candidate_generation_policy.get("degraded")):
                day_ok = False
                errors.append(
                    {
                        "as_of_date": str(day),
                        "trader_type": str(trader_type),
                        "mode": "sl",
                        "error": "candidate_generation_degraded_for_replay",
                        "degrade_reason": str(
                            candidate_generation_policy.get("degrade_reason") or ""
                        ),
                    }
                )
            candidate_generation_config = _dict_or_empty(candidate_generation_diag.get("config"))
            candidate_generation_version = str(
                candidate_generation_config.get("config_version_id") or ""
            ).strip()
            if candidate_generation_version:
                candidate_generation_version_ids.add(candidate_generation_version)
            expected_market_env_version = expected_market_env_bindings.get(
                str(trader_type).strip().lower(), ""
            )
            if expected_market_env_version:
                market_env_diagnostics = _dict_or_empty(
                    diagnostics.get("market_env_daily_facts")
                )
                actual_market_env_version = str(
                    market_env_diagnostics.get("model_version_id") or ""
                ).strip()
                if (
                    str(market_env_diagnostics.get("status") or "") != "ready"
                    or actual_market_env_version != expected_market_env_version
                ):
                    day_ok = False
                    market_env_binding_mismatch = True
                    errors.append(
                        {
                            "as_of_date": str(day),
                            "trader_type": str(trader_type),
                            "mode": "sl",
                            "error": "selector_research_market_env_runtime_binding_mismatch",
                            "expected_model_version_id": expected_market_env_version,
                            "actual_model_version_id": actual_market_env_version,
                            "market_env_status": str(
                                market_env_diagnostics.get("status") or "missing"
                            ),
                        }
                    )
                    continue
            row: JsonDict = {
                "trader_type": str(trader_type),
                "selection_count": int(len(selected)),
                "selected_symbols": selected,
                "scores": aligned_scores,
                "score_schema_version": "v2_float_aligned",
                "ranked_symbols": ranked_symbols,
                "ranked_scores": ranked_scores,
                "ranked_score_schema_version": "v1_float_aligned",
                "diagnostics": diagnostics,
                "used_moe": bool(trader_res.get("used_moe", False)),
                "trace_id": str(trader_res.get("trace_id") or f"{trace_id}:{day}:{trader_type}"),
            }
            trader_key = str(trader_type)
            feature_set_by_trader = _dict_or_empty(
                selector_lineage.get("feature_set_version_by_trader")
            )
            feature_scope_by_trader = _dict_or_empty(selector_lineage.get("feature_scope_by_trader"))
            price_semantics_by_trader = _dict_or_empty(
                selector_lineage.get("price_adjustment_semantics_by_trader")
            )
            price_identity_by_trader = _dict_or_empty(
                selector_lineage.get("price_input_identity_by_trader")
            )
            row_feature_set = str(
                feature_set_by_trader.get(trader_key)
                or selector_lineage.get("feature_set_version")
                or ""
            )
            row_scope = str(feature_scope_by_trader.get(trader_key) or "").strip()
            row_price_semantics = str(price_semantics_by_trader.get(trader_key) or "").strip()
            row_price_identity = _dict_or_empty(price_identity_by_trader.get(trader_key))
            if row_feature_set:
                row["feature_set_version"] = row_feature_set
            if row_scope:
                row["feature_scope_id"] = row_scope
                row["feature_scope_signature"] = row_scope
            if row_price_semantics:
                row["price_adjustment_semantics"] = row_price_semantics
            if row_price_identity:
                row["price_input_identity"] = row_price_identity
            candidate_pool_sources.add(
                str(
                    trader_res.get("candidate_pool_source")
                    or "stock_pool_manager.build_stock_pool(as_of_date)"
                )
            )
            candidate_universe_sources.add(str(trader_res.get("candidate_universe_source") or ""))
            candidate_universe = trader_res.get("candidate_universe")
            if isinstance(candidate_universe, list):
                cand = [str(x) for x in candidate_universe if str(x).strip()]
                row["candidate_universe"] = cand
                cand_union_raw.extend(cand)
            candidate_universe_tradable = trader_res.get("candidate_universe_tradable")
            if isinstance(candidate_universe_tradable, list):
                kept = [str(x) for x in candidate_universe_tradable if str(x).strip()]
                row["candidate_universe_tradable"] = kept
                cand_union_tradable.extend(kept)
            if "universe_size_raw" in trader_res:
                row["universe_size_raw"] = _to_int(trader_res.get("universe_size_raw"))
            if "universe_excluded_not_tradable" in trader_res:
                row["universe_excluded_not_tradable"] = _to_int(trader_res.get("universe_excluded_not_tradable"))
            if "universe_exclusions" in trader_res and isinstance(trader_res.get("universe_exclusions"), dict):
                row["universe_exclusions"] = _dict_or_empty(trader_res.get("universe_exclusions"))
            if "candidate_limit_requested" in trader_res:
                row["candidate_limit_requested"] = _to_int(
                    trader_res.get("candidate_limit_requested")
                )

            by_trader_sl[str(trader_type)] = row

        if market_env_binding_mismatch:
            by_trader_sl = {}
        if not day_ok:
            # A replay day is an all-seat evidence unit. Never persist a partial
            # four-seat snapshot after an input, identity, or runner failure.
            by_trader_sl = {}

        if by_trader_sl:
            if len(candidate_pool_sources) != 1 or candidate_universe_sources != {"stock_pool_as_of_symbols"}:
                day_ok = False
                errors.append(
                    {
                        "as_of_date": str(day),
                        "mode": "sl",
                        "error": "candidate_pool_provenance_inconsistent",
                    }
                )
                continue
            score_return_blend_summary: JsonDict = {
                "status": "not_requested",
                "version": SCORE_RETURN_BLEND_VERSION,
            }
            if effective_apply_formal_score_return_blend:
                requested_canonical = {str(item).strip().lower() for item in trader_types}
                required_canonical = {str(item).strip().lower() for item in _TRADER_CANONICAL}
                if requested_canonical != required_canonical:
                    day_ok = False
                    errors.append(
                        {
                            "as_of_date": str(day),
                            "mode": "sl",
                            "error": "score_return_blend_requires_complete_canonical_traders",
                        }
                    )
                    continue
                try:
                    score_return_blend_summary = apply_score_return_blend_to_by_trader(
                        by_trader_sl,
                        calibration_snapshot_root=(
                            score_return_blend_calibration_snapshot_root
                            or Path("runtime_data") / "stock_selection_history"
                        ),
                        as_of_date=str(day),
                        requested_trader_types=list(trader_types),
                        update_latest=True,
                        latest_policy={"research_isolated": True},
                        stock_daily_symbol_root=(
                            score_return_blend_stock_daily_symbol_root
                            or (
                                replay_unified_root
                                / "raw"
                                / "stock"
                                / "stock_daily"
                                / "symbol"
                                if replay_unified_root is not None
                                else None
                            )
                        ),
                    )
                except RuntimeError as exc:
                    day_ok = False
                    errors.append(
                        {
                            "as_of_date": str(day),
                            "mode": "sl",
                            "error": str(exc),
                        }
                    )
                    continue

            payload: JsonDict = {
                "as_of_date": str(day),
                "generated_at": utc_now_iso(),
                "trace_id": str(trace_id),
                "snapshot_schema_version": "v2",
                "candidate_pool_time_alignment": {
                    "status": "ok",
                    "policy_version": "candidate_pool_point_in_time_v1",
                    "as_of_date": str(day),
                    "stock_pool_source": next(iter(candidate_pool_sources)),
                    "universe_source": "stock_pool_as_of_symbols",
                    "reuse_scope": "same_as_of_date_only",
                    "facts_only": True,
                },
                "stock_selector_version_id": selector_version_id,
                **selector_lineage,
                "candidate_generation_version_id": (
                    next(iter(candidate_generation_version_ids))
                    if len(candidate_generation_version_ids) == 1
                    else ""
                ),
                "candidate_generation_version_ids": sorted(candidate_generation_version_ids),
                "score_policy_version": (
                    SCORE_RETURN_BLEND_VERSION
                    if str(score_return_blend_summary.get("status") or "") == "applied"
                    else "v2_float_aligned"
                ),
                "score_return_blend": score_return_blend_summary,
                "candidate_universe": _dedup_keep_order(cand_union_raw, cap=600),
                "candidate_universe_tradable": _dedup_keep_order(cand_union_tradable, cap=600),
                "stock_selection_by_trader": by_trader_sl,
                "replay": {
                    "mode": "sl",
                    "trader_types": list(trader_types),
                    **(
                        {
                            "request_identity": request_identity,
                            "request_fingerprint": request_fingerprint,
                        }
                        if request_identity
                        else {}
                    ),
                    **(
                        {
                            "max_candidates_by_trader": {
                                trader: _to_int(
                                    _dict_or_empty(by_trader_sl.get(trader)).get(
                                        "candidate_limit_requested"
                                    )
                                )
                                for trader in trader_types
                            }
                        }
                        if isinstance(max_candidates_by_trader, Mapping)
                        else {}
                    ),
                },
            }
            try:
                ue_by_trader: JsonDict = {}
                for trader_type, trader_row in dict(by_trader_sl).items():
                    if not isinstance(trader_row, dict):
                        continue
                    universe_exclusions = trader_row.get("universe_exclusions")
                    if isinstance(universe_exclusions, dict) and universe_exclusions:
                        ue_by_trader[str(trader_type)] = dict(universe_exclusions)
                if ue_by_trader:
                    payload["universe_exclusions"] = {
                        "status": "by_trader",
                        "facts_only": True,
                        "by_trader": ue_by_trader,
                        "source": "zservices.trading.stock_selection_snapshot_replay_service",
                    }
            except (TypeError, ValueError):
                pass
            payload["replay_layer_identity"] = (
                build_stock_selection_replay_layer_identity(payload)
            )
            write_path = (
                _replay_staging_root(
                    snapshot_out_dir=snapshot_out_dir,
                    request_fingerprint=request_fingerprint,
                )
                / sl_path.name
                if _defer_final_progress
                else sl_path
            )
            _safe_write_json(write_path, payload)
            written = _dict_or_empty(res.get("written"))
            written["sl"] = _to_int(written.get("sl")) + 1
            res["written"] = written
        else:
            day_ok = False

        if not day_ok:
            res["failed_days"] = _to_int(res.get("failed_days")) + 1

    res["elapsed_sec"] = float(time.perf_counter() - t0)
    res["success"] = _to_int(res.get("failed_days")) == 0
    request_qualification = _replay_request_qualification(request_identity)
    qualification_reasons = list(
        _list_or_empty(request_qualification.get("missing_fields"))
    )
    if legacy_identity_skipped_days:
        qualification_reasons.append("legacy_identity_skipped_days")
    if pit_feature_input_issues:
        qualification_reasons.append("pit_feature_input_missing")
    res["attribution_qualification"] = {
        "status": (
            "do_not_attribute"
            if qualification_reasons
            else "same_source_identity_bound"
        ),
        "legacy_identity_skipped_days": legacy_identity_skipped_days,
        "reasons": sorted({str(reason) for reason in qualification_reasons}),
        "pit_feature_input_issues": pit_feature_input_issues[:100],
        "facts_only": True,
    }
    if progress_path is not None and not _defer_final_progress:
        completed = bool(res.get("success")) and _to_int(res.get("failed_days")) == 0
        snapshot_set_identity = _replay_snapshot_set_identity(
            snapshot_out_dir=snapshot_out_dir,
            trading_days=trading_days,
        )
        _write_stage_progress(
            progress_path,
            stage="replay_stock_selection_history",
            status="completed" if completed else "failed",
            result=res,
            stage_input_fingerprint=request_fingerprint or stage_input_fingerprint,
            artifact_summary={
                "snapshot_count": _to_int(
                    snapshot_set_identity.get("file_count")
                ),
                "snapshot_content_digest": str(
                    snapshot_set_identity.get("content_digest") or ""
                ),
                "snapshot_out_dir": str(snapshot_out_dir).replace("\\", "/"),
            },
        )
    return res


def validate_stock_selection_snapshot_time_alignment(
    *,
    snapshot_root: Path,
    current_selector_activation: Mapping[str, object] | None = None,
    required_as_of_dates: Sequence[str] | None = None,
) -> JsonDict:
    """Accept PIT snapshots; an activation boundary applies only when explicit."""
    activation = _dict_or_empty(current_selector_activation)
    if current_selector_activation is not None and str(activation.get("status") or "") != "ok":
        return {
            "status": "rejected",
            "reason": "current_selector_registry_activation_unavailable",
        }
    expected_selector_version = str(activation.get("version_id") or "").strip()
    expected_model_paths = _dict_or_empty(activation.get("model_path_by_trader"))
    try:
        paths = sorted(snapshot_root.glob("*_stock_selection_by_trader.json"))
    except (OSError, ValueError) as exc:
        return {
            "status": "rejected",
            "reason": f"candidate_pool_time_alignment_read_error:{type(exc).__name__}",
        }
    if not paths:
        return {
            "status": "rejected",
            "reason": "candidate_pool_time_alignment_snapshots_missing",
        }
    required_dates = {
        str(item).strip()[:10]
        for item in (required_as_of_dates or ())
        if str(item).strip()[:10]
    }
    if required_dates:
        paths_by_date = {path.name[:10]: path for path in paths}
        missing_required_dates = sorted(required_dates - set(paths_by_date))
        if missing_required_dates:
            return {
                "status": "rejected",
                "reason": "candidate_pool_time_alignment_required_snapshots_missing",
                "missing_dates": missing_required_dates,
            }
        paths = [paths_by_date[item] for item in sorted(required_dates)]
    invalid_dates: list[str] = []
    invalid_topk_dates: list[str] = []
    selector_identity_mismatches: list[JsonDict] = []
    for path in paths:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            invalid_dates.append(path.name[:10])
            continue
        as_of_date = str(payload.get("as_of_date") or "") if isinstance(payload, dict) else ""
        alignment = _dict_or_empty(payload.get("candidate_pool_time_alignment")) if isinstance(payload, dict) else {}
        by_trader = _dict_or_empty(payload.get("stock_selection_by_trader")) if isinstance(payload, dict) else {}
        if expected_selector_version and (
            not isinstance(payload, dict)
            or str(payload.get("stock_selector_version_id") or "").strip() != expected_selector_version
        ):
            selector_identity_mismatches.append(
                {
                    "as_of_date": as_of_date or path.name[:10],
                    "trader_type": "",
                    "expected_version_id": expected_selector_version,
                    "actual_version_id": (
                        str(payload.get("stock_selector_version_id") or "").strip()
                        if isinstance(payload, dict)
                        else ""
                    ),
                }
            )
        for trader, expected_path_raw in expected_model_paths.items():
            trader_key = str(trader).strip()
            expected_path = str(expected_path_raw).strip().replace("\\", "/")
            trader_row = _dict_or_empty(by_trader.get(trader_key))
            diagnostics = _dict_or_empty(trader_row.get("diagnostics"))
            actual_path = str(diagnostics.get("model_path") or "").strip().replace("\\", "/")
            if trader_key and expected_path and actual_path != expected_path:
                selector_identity_mismatches.append(
                    {
                        "as_of_date": as_of_date or path.name[:10],
                        "trader_type": trader_key,
                        "expected_model_path": expected_path,
                        "actual_model_path": actual_path,
                    }
                )
        source = str(alignment.get("stock_pool_source") or "").strip()
        universe_source = str(alignment.get("universe_source") or "").strip()
        source_is_historical_adapter = source == "historical_stock_pool_v1_replay_adapter"
        source_is_standard_pool = source == "stock_pool_manager.build_stock_pool(as_of_date)"
        standard_pool_available = False
        if source_is_standard_pool:
            try:
                from share.utils.stock_basic_snapshot import load_latest_stock_basic_snapshot

                as_of_yyyymmdd = as_of_date.replace("-", "")[:8]
                stock_basic, _ = load_latest_stock_basic_snapshot(as_of_yyyymmdd=as_of_yyyymmdd)
                standard_pool_available = not stock_basic.empty
            except (ImportError, OSError, RuntimeError, TypeError, ValueError):
                standard_pool_available = False
        if (
            str(alignment.get("status") or "") != "ok"
            or str(alignment.get("policy_version") or "") != "candidate_pool_point_in_time_v1"
            or str(alignment.get("as_of_date") or "") != as_of_date
            or universe_source != "stock_pool_as_of_symbols"
            or not (source_is_historical_adapter or (source_is_standard_pool and standard_pool_available))
        ):
            invalid_dates.append(as_of_date or path.name[:10])
        topk_contract_ready = bool(by_trader)
        for row in by_trader.values():
            diagnostics = _dict_or_empty(_dict_or_empty(row).get("diagnostics"))
            topk_policy = _dict_or_empty(diagnostics.get("topk_policy"))
            if (
                str(topk_policy.get("source") or "")
                != "model_version_contracts.STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK"
                or _to_int(topk_policy.get("topk")) != int(STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK)
            ):
                topk_contract_ready = False
                break
        if not topk_contract_ready:
            invalid_topk_dates.append(as_of_date or path.name[:10])
    if selector_identity_mismatches:
        return {
            "status": "rejected",
            "reason": "selector_snapshot_current_identity_mismatch",
            "mismatch_count": int(len(selector_identity_mismatches)),
            "mismatch_samples": selector_identity_mismatches[:20],
        }
    if invalid_dates:
        return {
            "status": "rejected",
            "reason": "candidate_pool_time_alignment_invalid",
            "invalid_snapshot_count": int(len(invalid_dates)),
            "invalid_dates": invalid_dates[:20],
        }
    if invalid_topk_dates:
        return {
            "status": "rejected",
            "reason": "formal_selection_topk_invalid",
            "invalid_snapshot_count": int(len(invalid_topk_dates)),
            "invalid_dates": invalid_topk_dates[:20],
            "required_topk": int(STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK),
        }
    return {
        "status": "ok",
        "policy_version": "candidate_pool_point_in_time_v1",
        "formal_selection_topk": int(STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK),
        "snapshot_count": int(len(paths)),
        "selector_activation": activation,
        "facts_only": True,
    }
