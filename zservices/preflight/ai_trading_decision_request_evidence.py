"""
文件路径：zservices/preflight/ai_trading_decision_request_evidence.py
文件名：ai_trading_decision_request_evidence.py
文件职责：
- 为 AI compact request 提供 funding 与 symbol-sector 的只读、PIT 安全证据投影。
- 集中维护该 evidence plane 的字段白名单与 CSV 日期选择逻辑。
- 不创建数据、不写运行时产物、不发布 request，不形成第二条 AI 链。
"""

from __future__ import annotations

import csv
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

JsonDict = dict[str, object]

FUNDING_KEYS = frozenset(
    {
        "trade_date",
        "net_mf_amount",
        "net_mf_vol",
        "large_net_mf_amount",
        "medium_net_mf_amount",
        "small_net_mf_amount",
    }
)
SECTOR_MEMBERSHIP_KEYS = frozenset(
    {
        "industry",
        "industry_source_date",
        "ths_source_date",
        "ths_member_count",
        "ths_membership_preview",
        "ths_membership_preview_truncated",
    }
)
SECTOR_MEMBERSHIP_PREVIEW_KEYS = frozenset({"code", "name", "type"})


class _IdentityForFile(Protocol):
    def __call__(self, path: Path | None, *, project_root: Path) -> JsonDict: ...


class _IdentityNotAfter(Protocol):
    def __call__(self, identity: Mapping[str, object], decision_cutoff: datetime | None) -> bool: ...


class _EvidenceSourceIdentity(Protocol):
    def __call__(
        self,
        *,
        path: Path | None,
        project_root: Path,
        status: str,
        source_date: str = "",
        generated_at: str = "",
        cutoff_valid: bool = False,
        projected_symbol_count: int | None = None,
    ) -> JsonDict: ...


class _PathLabel(Protocol):
    def __call__(self, path: Path, *, project_root: Path) -> str: ...


class _FiniteNumber(Protocol):
    def __call__(self, value: object) -> float | None: ...


class _CsvScalar(Protocol):
    def __call__(self, value: object) -> object: ...


class _ContentDigest(Protocol):
    def __call__(self, value: object) -> str: ...


@dataclass(frozen=True)
class EvidenceSupport:
    identity_for_file: _IdentityForFile
    identity_not_after: _IdentityNotAfter
    evidence_source_identity: _EvidenceSourceIdentity
    path_label: _PathLabel
    finite_number: _FiniteNumber
    csv_scalar: _CsvScalar
    content_digest: _ContentDigest


def _select_dated_snapshot_file(
    directory: Path,
    *,
    prefix: str,
    as_of_date: str,
    suffix: str = ".csv",
) -> tuple[str, Path | None]:
    candidates: list[tuple[str, Path]] = []
    for path in directory.glob(f"{prefix}*{suffix}"):
        stem = path.name.removesuffix(suffix)
        if not stem.startswith(prefix):
            continue
        snapshot_date = stem.removeprefix(prefix)
        if len(snapshot_date) == 8 and snapshot_date.isdigit() and snapshot_date <= as_of_date.replace("-", ""):
            candidates.append((snapshot_date, path))
    if not candidates:
        return "", None
    return sorted(candidates)[-1]


def load_funding_evidence(
    *,
    project_root: Path,
    as_of_date: str,
    decision_cutoff: datetime | None,
    eligible_symbols: set[str],
    support: EvidenceSupport,
) -> tuple[dict[str, JsonDict], JsonDict, list[str], str]:
    path = project_root / "trad_data" / "unified" / "raw" / "fund" / "flow" / f"fund_flow_{as_of_date.replace('-', '')}.csv"
    file_identity = support.identity_for_file(path, project_root=project_root)
    cutoff_valid = support.identity_not_after(file_identity, decision_cutoff)
    if str(file_identity.get("status") or "") != "ok":
        identity = support.evidence_source_identity(
            path=path,
            project_root=project_root,
            status="missing",
            source_date=as_of_date,
            cutoff_valid=False,
        )
        identity.update({"eligible_symbol_count": len(eligible_symbols), "ready_symbol_count": 0})
        return {}, identity, ["funding_evidence_missing"], support.path_label(path, project_root=project_root)
    if not cutoff_valid:
        identity = support.evidence_source_identity(
            path=path,
            project_root=project_root,
            status="late",
            source_date=as_of_date,
            cutoff_valid=False,
        )
        identity.update({"eligible_symbol_count": len(eligible_symbols), "ready_symbol_count": 0})
        return {}, identity, ["funding_evidence_missing"], support.path_label(path, project_root=project_root)

    required_columns = {
        "ts_code",
        "trade_date",
        "net_mf_amount",
        "net_mf_vol",
        "buy_lg_amount",
        "sell_lg_amount",
        "buy_elg_amount",
        "sell_elg_amount",
        "buy_md_amount",
        "sell_md_amount",
        "buy_sm_amount",
        "sell_sm_amount",
    }
    rows: dict[str, JsonDict] = {}
    fieldnames: set[str] = set()
    observed_dates: set[str] = set()
    duplicate_symbols: set[str] = set()
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            fieldnames = {str(item) for item in (reader.fieldnames or [])}
            for raw in reader:
                row_date = str(raw.get("trade_date") or "").strip()
                observed_dates.add(row_date)
                symbol = str(raw.get("ts_code") or "").strip()
                if symbol not in eligible_symbols:
                    continue
                if symbol in rows:
                    duplicate_symbols.add(symbol)
                    continue
                numeric = {
                    field: support.finite_number(support.csv_scalar(raw.get(field)))
                    for field in required_columns - {"ts_code", "trade_date"}
                }
                if any(value is None for value in numeric.values()):
                    continue
                numeric_values = {field: value for field, value in numeric.items() if value is not None}
                rows[symbol] = {
                    "trade_date": row_date,
                    "net_mf_amount": numeric_values["net_mf_amount"],
                    "net_mf_vol": numeric_values["net_mf_vol"],
                    "large_net_mf_amount": float(
                        numeric_values["buy_lg_amount"]
                        + numeric_values["buy_elg_amount"]
                        - numeric_values["sell_lg_amount"]
                        - numeric_values["sell_elg_amount"]
                    ),
                    "medium_net_mf_amount": float(
                        numeric_values["buy_md_amount"] - numeric_values["sell_md_amount"]
                    ),
                    "small_net_mf_amount": float(
                        numeric_values["buy_sm_amount"] - numeric_values["sell_sm_amount"]
                    ),
                }
    except (OSError, csv.Error, UnicodeError):
        rows = {}
    source_ready = (
        required_columns.issubset(fieldnames)
        and observed_dates == {as_of_date.replace("-", "")}
        and not duplicate_symbols
    )
    if not source_ready:
        rows = {}
    ready_count = len(rows)
    identity = support.evidence_source_identity(
        path=path,
        project_root=project_root,
        status="ready" if source_ready else "invalid",
        source_date=as_of_date,
        cutoff_valid=True,
        projected_symbol_count=ready_count,
    )
    identity.update({"eligible_symbol_count": len(eligible_symbols), "ready_symbol_count": ready_count})
    gaps = [] if source_ready and ready_count == len(eligible_symbols) else [
        "funding_evidence_partial" if source_ready else "funding_evidence_missing"
    ]
    return rows, identity, gaps, support.path_label(path, project_root=project_root)


def load_symbol_sector_evidence(
    *,
    project_root: Path,
    as_of_date: str,
    decision_cutoff: datetime | None,
    eligible_symbols: set[str],
    support: EvidenceSupport,
) -> tuple[dict[str, JsonDict], JsonDict, list[str], str]:
    basic_dir = project_root / "trad_data" / "unified" / "raw" / "stock" / "basic"
    basic_date, basic_path = _select_dated_snapshot_file(basic_dir, prefix="stock_basic_", as_of_date=as_of_date)
    member_dir = project_root / "trad_data" / "unified" / "raw" / "sector" / "ths_member"
    member_date, member_path = _select_dated_snapshot_file(member_dir, prefix="ths_member_", as_of_date=as_of_date)
    index_dir = project_root / "trad_data" / "unified" / "raw" / "sector" / "ths_index"
    index_date, index_path = _select_dated_snapshot_file(index_dir, prefix="ths_index_", as_of_date=as_of_date)
    basic_file_identity = support.identity_for_file(basic_path, project_root=project_root)
    member_file_identity = support.identity_for_file(member_path, project_root=project_root)
    index_file_identity = support.identity_for_file(index_path, project_root=project_root)
    basic_identity = support.evidence_source_identity(
        path=basic_path,
        project_root=project_root,
        status="missing" if basic_path is None else "ready",
        source_date=(f"{basic_date[:4]}-{basic_date[4:6]}-{basic_date[6:8]}" if basic_date else ""),
        cutoff_valid=False,
    )
    basic_identity["modified_at"] = str(basic_file_identity.get("modified_at") or "")
    member_identity = support.evidence_source_identity(
        path=member_path,
        project_root=project_root,
        status="missing" if member_path is None else "ready",
        source_date=(f"{member_date[:4]}-{member_date[4:6]}-{member_date[6:8]}" if member_date else ""),
        cutoff_valid=False,
    )
    member_identity["modified_at"] = str(member_file_identity.get("modified_at") or "")
    index_identity = support.evidence_source_identity(
        path=index_path,
        project_root=project_root,
        status="missing" if index_path is None else "ready",
        source_date=(f"{index_date[:4]}-{index_date[4:6]}-{index_date[6:8]}" if index_date else ""),
        cutoff_valid=False,
    )
    index_identity["modified_at"] = str(index_file_identity.get("modified_at") or "")
    basic_cutoff_valid = basic_path is not None and support.identity_not_after(basic_identity, decision_cutoff)
    member_cutoff_valid = member_path is not None and support.identity_not_after(member_identity, decision_cutoff)
    index_cutoff_valid = index_path is not None and support.identity_not_after(index_identity, decision_cutoff)
    basic_identity["cutoff_valid"] = basic_cutoff_valid
    member_identity["cutoff_valid"] = member_cutoff_valid
    index_identity["cutoff_valid"] = index_cutoff_valid
    industries: dict[str, str] = {}
    basic_valid = False
    if basic_path is not None and basic_cutoff_valid:
        try:
            with basic_path.open("r", encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                fields = {str(item) for item in (reader.fieldnames or [])}
                basic_valid = {"ts_code", "industry"}.issubset(fields)
                if basic_valid:
                    for raw in reader:
                        symbol = str(raw.get("ts_code") or "").strip()
                        if symbol in eligible_symbols and symbol not in industries:
                            industries[symbol] = str(raw.get("industry") or "").strip()
        except (OSError, csv.Error, UnicodeError):
            basic_valid = False
    index_details: dict[str, tuple[str, str, float]] = {}
    index_valid = False
    if index_path is not None and index_cutoff_valid:
        try:
            with index_path.open("r", encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                index_valid = {"ts_code", "name", "type"}.issubset(set(reader.fieldnames or []))
                if index_valid:
                    for raw in reader:
                        code = str(raw.get("ts_code") or "").strip()
                        name = str(raw.get("name") or "").strip()
                        index_type = str(raw.get("type") or "").strip()
                        size = support.finite_number(support.csv_scalar(raw.get("count")))
                        if code and name and index_type:
                            index_details[code] = (
                                name,
                                index_type,
                                size if size is not None and size > 0 else float("inf"),
                            )
        except (OSError, csv.Error, UnicodeError):
            index_valid = False
    members: dict[str, dict[str, JsonDict]] = {symbol: {} for symbol in eligible_symbols}
    member_valid = False
    unmatched_member_codes = False
    if member_path is not None and member_cutoff_valid:
        try:
            with member_path.open("r", encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                fields = {str(item) for item in (reader.fieldnames or [])}
                member_valid = {"ts_code", "con_code"}.issubset(fields)
                if member_valid:
                    for raw in reader:
                        symbol = str(raw.get("con_code") or "").strip()
                        code = str(raw.get("ts_code") or "").strip()
                        if symbol not in members or not code:
                            continue
                        detail = index_details.get(code) if index_valid else None
                        if detail is None:
                            unmatched_member_codes = True
                        elif detail[1] in {"I", "N"} and not (
                            detail[1] == "N" and detail[0].endswith(("样本股", "成份股"))
                        ):
                            members[symbol][code] = {
                                "code": code,
                                "name": detail[0],
                                "type": detail[1],
                            }
        except (OSError, csv.Error, UnicodeError):
            member_valid = False
    rows: dict[str, JsonDict] = {}
    for symbol in sorted(eligible_symbols):
        sector_rows = sorted(
            members[symbol].values(),
            key=lambda row: (
                index_details[str(row["code"])][2],
                str(row["code"]),
            ),
        )
        preview = [row for row in sector_rows if row["type"] == "I"][:3]
        preview.extend([row for row in sector_rows if row["type"] == "N"][:3])
        if len(preview) < 6:
            preview_codes = {str(row["code"]) for row in preview}
            preview.extend(
                row for row in sector_rows
                if str(row["code"]) not in preview_codes
            )
        preview = preview[:6]
        industry = industries.get(symbol, "")
        if not industry and not sector_rows:
            continue
        rows[symbol] = {
            "industry": industry,
            "industry_source_date": basic_identity.get("source_date") if basic_valid else "",
            "ths_source_date": member_identity.get("source_date") if member_valid else "",
            "ths_member_count": len(sector_rows),
            "ths_membership_preview": preview,
            "ths_membership_preview_truncated": len(sector_rows) > len(preview),
        }
    complete_count = 0
    for symbol in eligible_symbols:
        row = rows.get(symbol)
        if row is None or not str(row.get("industry") or "").strip():
            continue
        member_count = support.finite_number(row.get("ths_member_count"))
        if member_count is not None and member_count > 0:
            complete_count += 1
    source_status = "ready" if basic_valid and member_valid and index_valid and not unmatched_member_codes else "partial" if basic_valid or member_valid else "invalid"
    identity: JsonDict = {
        "status": source_status,
        "path": support.path_label(member_path or basic_path or member_dir, project_root=project_root),
        "content_digest": support.content_digest(
            {
                "stock_basic": basic_identity.get("content_digest"),
                "ths_member": member_identity.get("content_digest"),
                "ths_index": index_identity.get("content_digest"),
            }
        ) if rows else "",
        "source_date": str(member_identity.get("source_date") or basic_identity.get("source_date") or ""),
        "generated_at": "",
        "cutoff_valid": bool(basic_cutoff_valid and member_cutoff_valid and index_cutoff_valid),
        "eligible_symbol_count": len(eligible_symbols),
        "ready_symbol_count": complete_count,
        "stock_basic": basic_identity,
        "ths_member": member_identity,
        "ths_index": index_identity,
    }
    gaps = [] if source_status == "ready" and complete_count == len(eligible_symbols) else [
        "symbol_sector_evidence_partial" if rows else "symbol_sector_evidence_missing"
    ]
    source_path = support.path_label(member_path or basic_path or member_dir, project_root=project_root)
    return rows, identity, gaps, source_path


def validate_optional_symbol_evidence(symbol_value: Mapping[str, object], *, symbol_prefix: str) -> list[str]:
    findings: list[str] = []
    funding = symbol_value.get("funding")
    if funding is not None:
        if not isinstance(funding, Mapping):
            findings.append(f"{symbol_prefix}.funding:expected_mapping")
        else:
            findings.extend(
                f"{symbol_prefix}.funding.{key}"
                for key in sorted(str(item) for item in funding)
                if key not in FUNDING_KEYS
            )
    sector_membership = symbol_value.get("sector_membership")
    if sector_membership is not None:
        if not isinstance(sector_membership, Mapping):
            return [f"{symbol_prefix}.sector_membership:expected_mapping"]
        findings.extend(
            f"{symbol_prefix}.sector_membership.{key}:unexpected"
            for key in sorted(str(item) for item in sector_membership)
            if key not in SECTOR_MEMBERSHIP_KEYS
        )
        preview = sector_membership.get("ths_membership_preview")
        if not isinstance(preview, list):
            findings.append(f"{symbol_prefix}.sector_membership.ths_membership_preview:expected_list")
        else:
            for index, row in enumerate(preview):
                if not isinstance(row, Mapping):
                    findings.append(
                        f"{symbol_prefix}.sector_membership.ths_membership_preview[{index}]:expected_mapping"
                    )
                    continue
                findings.extend(
                    f"{symbol_prefix}.sector_membership.ths_membership_preview[{index}].{key}"
                    for key in sorted(str(item) for item in row)
                    if key not in SECTOR_MEMBERSHIP_PREVIEW_KEYS
                )
    return findings


__all__ = [
    "EvidenceSupport",
    "FUNDING_KEYS",
    "SECTOR_MEMBERSHIP_KEYS",
    "SECTOR_MEMBERSHIP_PREVIEW_KEYS",
    "load_funding_evidence",
    "load_symbol_sector_evidence",
    "validate_optional_symbol_evidence",
]
