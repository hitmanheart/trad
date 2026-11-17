"""
文件路径：share/utils/fina_indicator_pit.py
文件名：fina_indicator_pit.py
文件职责：
- 为 `fina_indicator`（季报财务指标）提供 Point-in-Time (PIT) 对齐快照生成与读取；
- 业务语义：截止某个 as_of_date（交易日）只能使用 ann_date <= as_of_date 已公告的数据，避免未来信息泄露；
- 当前产物落盘到 cache/fina_indicator_pit，历史 raw/stock/fina_indicator/pit 只作兼容读取；
- 新结果和缓存均须满足请求日契约；不合格缓存拒绝返回，不自动覆盖历史文件。

注意：
- 该模块不负责下载原始季报文件；下载由 UnifiedDataDownloadCore + TushareDownloadHandler 完成。
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

import pandas as pd

from config.path_manager import PathManager
from share.validation import append_pandera_readonly_alert, validate_dataframe_contract

logger = logging.getLogger(__name__)
JsonDict = dict[str, object]


class _PathManagerLike(Protocol):
    def get_data_dir(self, subdir: str | None = None) -> Path: ...

    def get_cache_dir(self, subdir: str | None = None) -> Path: ...


def _path_manager() -> _PathManagerLike:
    return cast(type[_PathManagerLike], PathManager)()


def _log_pandera_validation_result(data: pd.DataFrame, *, enabled: bool | None = None) -> None:
    report = validate_dataframe_contract(
        data,
        "fina_indicator_pit",
        enabled=enabled,
    )
    if report is None or report.is_valid:
        return
    report_path = append_pandera_readonly_alert(
        source="share.utils.fina_indicator_pit",
        data_type="fina_indicator_pit",
        contract_name="fina_indicator_pit",
        report=report,
        extra={"module": "fina_indicator_pit"},
    )
    messages = [str(getattr(issue, "message", "")).strip() for issue in report.issues[:5]]
    preview = "; ".join(msg for msg in messages if msg) or "unknown validation error"
    logger.warning(
        "fina_indicator PIT Pandera 契约校验发现问题，但当前保持只读告警 [errors=%s, preview=%s, report_path=%s]",
        int(report.error_files),
        preview,
        str(report_path or ""),
    )


def _to_yyyymmdd(s: str) -> str:
    t = str(s).strip()
    if not t:
        raise ValueError("date is empty")
    if len(t) == 8 and t.isdigit():
        return t
    # Accept YYYY-MM-DD (and similar) via pandas parser.
    ts = pd.Timestamp(t).normalize()
    return ts.strftime("%Y%m%d")


def _is_yyyymmdd(s: object) -> bool:
    if not isinstance(s, str):
        return False
    return len(s) == 8 and s.isdigit()


def _normalize_yyyymmdd_series(x: pd.Series) -> pd.Series:
    """将日期列归一为严格的 YYYYMMDD 字符串（处理 float 写盘导致的 '20230425.0'）。"""
    s = pd.to_numeric(x, errors="coerce").astype("Int64")
    return s.map(lambda v: f"{int(v):08d}" if pd.notna(v) else "")


@dataclass(frozen=True)
class FinaIndicatorPitSpec:
    quarterly_rel_dir: str = "stock/fina_indicator/quarterly"
    pit_rel_dir: str = "stock/fina_indicator/pit"
    pit_filename_template: str = "{as_of_yyyymmdd}_fina_pit.csv"
    quarterly_glob: str = "*_fina_indicator.csv"


_FINA_PIT_KEEP_COLS: tuple[str, ...] = (
    "symbol",
    "ann_date",
    "end_date",
    "roe",
    "gross_margin",
    "debt_to_assets",
    "ocf_to_or",
    "current_ratio",
)


def _get_legacy_pit_path(*, as_of_date: str, data_root: Path | None = None) -> Path:
    spec = FinaIndicatorPitSpec()
    as_of_yyyymmdd = _to_yyyymmdd(as_of_date)
    root = data_root or _path_manager().get_data_dir("raw")
    return root / spec.pit_rel_dir / spec.pit_filename_template.format(as_of_yyyymmdd=as_of_yyyymmdd)


def get_fina_indicator_pit_path(*, as_of_date: str, data_root: Path | None = None) -> Path:
    spec = FinaIndicatorPitSpec()
    as_of_yyyymmdd = _to_yyyymmdd(as_of_date)
    if data_root is not None:
        return _get_legacy_pit_path(as_of_date=as_of_yyyymmdd, data_root=data_root)
    cache_root = _path_manager().get_cache_dir("fina_indicator_pit")
    return cache_root / spec.pit_filename_template.format(as_of_yyyymmdd=as_of_yyyymmdd)


def load_fina_indicator_quarterly_frame(*, data_root: Path | None = None) -> pd.DataFrame:
    """一次性加载并规范化季度财务原始表，供 PIT provider / builder 复用。"""
    frame, identity = _load_fina_indicator_quarterly_source(data_root=data_root)
    frame.attrs["fina_indicator_pit_source_identity"] = identity
    return frame


def _load_fina_indicator_quarterly_source(*, data_root: Path | None = None) -> tuple[pd.DataFrame, JsonDict]:
    """Parse and identify the exact bytes used for the in-memory PIT source."""
    spec = FinaIndicatorPitSpec()
    root = data_root or _path_manager().get_data_dir("raw")
    quarterly_dir = root / spec.quarterly_rel_dir
    files = sorted(quarterly_dir.glob(spec.quarterly_glob))
    parts: list[pd.DataFrame] = []
    file_identities: list[JsonDict] = []
    for fp in files:
        try:
            raw = fp.read_bytes()
        except OSError:
            file_identities.append({"name": fp.name, "status": "unreadable"})
            continue
        file_identity: JsonDict = {
            "name": fp.name,
            "size_bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
        try:
            df = pd.read_csv(io.BytesIO(raw))
        except pd.errors.EmptyDataError:
            file_identity["status"] = "empty"
            file_identities.append(file_identity)
            continue
        except (UnicodeDecodeError, pd.errors.ParserError, ValueError):
            file_identity["status"] = "invalid"
            file_identities.append(file_identity)
            continue
        file_identity["status"] = "parsed" if not df.empty else "empty"
        file_identities.append(file_identity)
        if isinstance(df, pd.DataFrame) and not df.empty:
            parts.append(df)

    failed_files = any(str(item.get("status")) in {"unreadable", "invalid"} for item in file_identities)
    status = "partial" if failed_files else "available" if parts else "missing" if not files else "empty"
    identity_body: JsonDict = {
        "identity_scope": "fina_indicator_quarterly_source_bytes_v1",
        "status": status,
        "file_count": len(files),
        "files": file_identities,
    }
    identity_body["digest"] = hashlib.sha256(
        json.dumps(identity_body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    if not parts:
        return pd.DataFrame(), identity_body

    all_df = pd.concat(parts, ignore_index=True)
    if all_df.empty:
        return pd.DataFrame(), identity_body

    if "symbol" not in all_df.columns and "ts_code" in all_df.columns:
        all_df = all_df.rename(columns={"ts_code": "symbol"})
    if "symbol" not in all_df.columns:
        return pd.DataFrame(), identity_body

    all_df["symbol"] = all_df["symbol"].astype(str)
    for c in ("ann_date", "end_date"):
        if c in all_df.columns:
            all_df[c] = _normalize_yyyymmdd_series(all_df[c])

    if "ann_date" not in all_df.columns or "end_date" not in all_df.columns:
        return pd.DataFrame(), identity_body

    ok_ann = all_df["ann_date"].astype(str).map(_is_yyyymmdd)
    ok_end = all_df["end_date"].astype(str).map(_is_yyyymmdd)
    all_df = all_df.loc[ok_ann & ok_end].copy()
    if all_df.empty:
        return pd.DataFrame(), identity_body

    keep_cols = [c for c in _FINA_PIT_KEEP_COLS if c in all_df.columns]
    if "symbol" not in keep_cols or "ann_date" not in keep_cols or "end_date" not in keep_cols:
        return pd.DataFrame(), identity_body
    return all_df[keep_cols].sort_values(by=["ann_date", "end_date", "symbol"], kind="mergesort").reset_index(drop=True), identity_body


class FinaIndicatorPitProvider:
    """按递增日期增量维护 PIT 快照，避免训练中每天反复全量重建。"""

    def __init__(
        self,
        *,
        data_root: Path | None = None,
        quarterly_df: pd.DataFrame | None = None,
    ) -> None:
        if isinstance(quarterly_df, pd.DataFrame):
            base = quarterly_df
            self.source_identity: JsonDict = {"status": "unavailable", "reason": "injected_frame"}
        else:
            base = load_fina_indicator_quarterly_frame(data_root=data_root)
            identity = base.attrs.get("fina_indicator_pit_source_identity")
            self.source_identity = (
                dict(identity)
                if isinstance(identity, Mapping)
                else {"status": "unavailable", "reason": "source_identity_missing"}
            )
        self._base = base if isinstance(base, pd.DataFrame) else pd.DataFrame()
        self._rows: list[JsonDict] = (
            [{str(key): value for key, value in row.items()} for row in self._base.to_dict(orient="records")]
            if isinstance(self._base, pd.DataFrame) and not self._base.empty
            else []
        )
        self._cursor = 0
        self._last_as_of_yyyymmdd = ""
        self._best_key_by_symbol: dict[str, tuple[str, str]] = {}
        self._snapshot_by_symbol: dict[str, JsonDict] = {}

    def reset(self) -> None:
        self._cursor = 0
        self._last_as_of_yyyymmdd = ""
        self._best_key_by_symbol = {}
        self._snapshot_by_symbol = {}

    def get_snapshot_map(self, *, as_of_date: str) -> dict[str, JsonDict]:
        target = _to_yyyymmdd(as_of_date)
        if not self._rows:
            return {}
        if self._last_as_of_yyyymmdd and target < self._last_as_of_yyyymmdd:
            self.reset()

        n = len(self._rows)
        while self._cursor < n:
            row = self._rows[self._cursor]
            ann_date = str(row.get("ann_date") or "")
            if not ann_date or ann_date > target:
                break
            symbol = str(row.get("symbol") or "").strip()
            end_date = str(row.get("end_date") or "")
            if symbol and end_date:
                current_key = (end_date, ann_date)
                prev_key = self._best_key_by_symbol.get(symbol)
                if prev_key is None or current_key >= prev_key:
                    self._best_key_by_symbol[symbol] = current_key
                    self._snapshot_by_symbol[symbol] = {str(key): value for key, value in row.items()}
            self._cursor += 1

        self._last_as_of_yyyymmdd = target
        return self._snapshot_by_symbol

    def build_snapshot_frame(self, *, as_of_date: str) -> pd.DataFrame:
        snapshot = self.get_snapshot_map(as_of_date=as_of_date)
        if not snapshot:
            return pd.DataFrame()
        out = pd.DataFrame(list(snapshot.values()))
        if out.empty:
            return pd.DataFrame()
        as_of_yyyymmdd = _to_yyyymmdd(as_of_date)
        out = out.copy()
        if "pit_date" in out.columns:
            out["pit_date"] = as_of_yyyymmdd
        else:
            out.insert(1, "pit_date", as_of_yyyymmdd)
        keep_cols = ["symbol", "pit_date", "ann_date", "end_date", "roe", "gross_margin", "debt_to_assets", "ocf_to_or", "current_ratio"]
        return out[[c for c in keep_cols if c in out.columns]].copy()


_FROZEN_FINA_PIT_PROVIDER: ContextVar[tuple[Path, FinaIndicatorPitProvider] | None] = ContextVar(
    "frozen_fina_indicator_pit_provider", default=None,
)


@contextmanager
def freeze_fina_indicator_pit_provider(*, data_root: Path) -> Iterator[None]:
    """Use one in-memory quarterly source inside an existing snapshot read lease."""
    root = data_root.resolve()
    existing = _FROZEN_FINA_PIT_PROVIDER.get()
    if existing is not None:
        if existing[0] != root:
            raise ValueError("fina_indicator_frozen_source_root_mismatch")
        yield
        return
    provider = FinaIndicatorPitProvider(data_root=root)
    token = _FROZEN_FINA_PIT_PROVIDER.set((root, provider))
    try:
        yield
    finally:
        _FROZEN_FINA_PIT_PROVIDER.reset(token)


def _validate_pit_snapshot(data: pd.DataFrame, *, as_of_yyyymmdd: str) -> None:
    required = {"symbol", "pit_date", "ann_date", "end_date"}
    if not required.issubset(data.columns):
        raise ValueError("fina_indicator_pit_missing_identity_columns")
    symbols = data["symbol"].astype("string")
    if symbols.isna().any() or symbols.str.strip().eq("").any() or symbols.duplicated().any():
        raise ValueError("fina_indicator_pit_invalid_symbol_identity")
    for column in ("pit_date", "ann_date", "end_date"):
        dates = data[column].astype("string")
        valid = dates.str.fullmatch(r"[0-9]{8}", na=False)
        parsed = pd.to_datetime(dates, format="%Y%m%d", errors="coerce")
        if not valid.all() or parsed.isna().any():
            raise ValueError(f"fina_indicator_pit_invalid_date:{column}")
        if column == "pit_date":
            if not dates.eq(as_of_yyyymmdd).all():
                raise ValueError("fina_indicator_pit_request_date_mismatch")
        elif dates.gt(as_of_yyyymmdd).any():
            raise ValueError(f"fina_indicator_pit_future_date:{column}")


def build_fina_indicator_pit_snapshot(
    *,
    as_of_date: str,
    data_root: Path | None = None,
    force: bool = False,
    pandera_enabled: bool | None = None,
) -> pd.DataFrame:
    """构建/读取 PIT 快照。

    选择逻辑（核心语义）：
    - 仅使用 ann_date <= as_of_date 的行；
    - 每个 symbol 取 end_date 最大；若 end_date 相同取 ann_date 最大（应对同一期修订/补充披露）。
    """
    as_of_yyyymmdd = _to_yyyymmdd(as_of_date)
    frozen = _FROZEN_FINA_PIT_PROVIDER.get()
    if frozen is not None:
        if data_root is not None and data_root.resolve() != frozen[0]:
            raise ValueError("fina_indicator_frozen_source_root_mismatch")
        out = frozen[1].build_snapshot_frame(as_of_date=as_of_yyyymmdd)
        if not out.empty:
            _validate_pit_snapshot(out, as_of_yyyymmdd=as_of_yyyymmdd)
        return out
    root = data_root or _path_manager().get_data_dir("raw")

    pit_path = get_fina_indicator_pit_path(as_of_date=as_of_yyyymmdd, data_root=data_root)
    cache_candidates = [pit_path]
    legacy_pit_path = _get_legacy_pit_path(as_of_date=as_of_yyyymmdd, data_root=data_root)
    if legacy_pit_path != pit_path:
        cache_candidates.append(legacy_pit_path)
    if not force:
        for existing in cache_candidates:
            if existing.exists() and existing.stat().st_size > 0:
                cached = pd.read_csv(existing)
                _validate_pit_snapshot(cached, as_of_yyyymmdd=as_of_yyyymmdd)
                return cached

    provider = FinaIndicatorPitProvider(data_root=root)
    out = provider.build_snapshot_frame(as_of_date=as_of_yyyymmdd)
    if out.empty:
        return pd.DataFrame()

    _validate_pit_snapshot(out, as_of_yyyymmdd=as_of_yyyymmdd)
    _log_pandera_validation_result(out, enabled=pandera_enabled)

    try:
        pit_path.parent.mkdir(parents=True, exist_ok=True)
        out.to_csv(pit_path, index=False, encoding="utf-8")
    except OSError as exc:
        logger.warning(
            "fina_indicator PIT 缓存写盘失败，改用内存结果继续返回 [as_of_date=%s, path=%s, error=%s]",
            as_of_yyyymmdd,
            str(pit_path).replace("\\", "/"),
            exc,
        )
    return out


__all__ = [
    "build_fina_indicator_pit_snapshot",
    "load_fina_indicator_quarterly_frame",
    "FinaIndicatorPitProvider",
    "freeze_fina_indicator_pit_provider",
    "get_fina_indicator_pit_path",
    "FinaIndicatorPitSpec",
]
