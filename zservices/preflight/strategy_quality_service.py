"""
文件路径：zservices/preflight/strategy_quality_service.py
文件名：strategy_quality_service.py
文件职责：
- 只读聚合 `review_case_pack` 历史案卷，生成滚动策略质量摘要；
- 输出 `runtime_data/review/strategy_quality_last.json`（+ history）；
- 用于回答"最近窗口最该优先修的错误类型是什么"。
"""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

from zservices.preflight.review_case_pack_service import (
    resolve_cognitive_evidence_mode,
    resolve_cognitive_issue_contract,
)

SCHEMA_VERSION = "strategy_quality_v1"
_RUNTIME_ROOT = Path("runtime_data")
_RUNTIME_TEST_DIR = "test"
_LANE_PRIORITY = {"real": 4, "paper": 3, "backfill": 2, "replay": 1}
_RESEARCH_ONLY_LANES = {"backfill", "replay"}
_CODE_SUMMARY = {
    "trade_gate_blocked": "近期门禁阻断偏多，应先核对是不是该放宽，还是市场本来就不适合出手。",
    "risk_hard_limits_blocked_no_order": "近期高频问题是硬风控先卡住了下单空间，应先看回撤/资金硬限制，不要误判成模型没信号。",
    "low_conviction_or_no_valid_order": "近期高频问题是有效订单不足，应优先看信号强度和候选质量。",
    "edge_not_proven_by_offline_eval": "近期高频问题是优势证据不足，应优先看离线评估是否真的支持当前打法。",
    "paper_execution_gap": "近期高频问题是执行链路落差，应优先看计划到成交的断层。",
    "similar_history_probability_market_high_confidence": "近期高频问题是相似概率市场较明确，应先看历史表现和风控边界，不要急着加大出手。",
}
JsonReader = Callable[[Path], dict[str, object] | None]


class StrategyQualityInputSources(TypedDict):
    review_case_pack_last: str
    review_case_pack_history_dir: str


class StrategyQualitySummary(TypedDict, total=False):
    case_count: int
    issue_type_count: int
    source_lane_counts: dict[str, int]
    source_lane_priority_order: list[str]
    research_candidate_issue_count: int
    primary_focus_code: str
    primary_focus_summary: str


class StrategyQualityTopIssueCode(TypedDict):
    code: str
    summary: str
    hit_count: int
    weighted_hit_score: int
    last_hit_date: str
    source_lanes: list[str]
    dominant_source_lane: str
    research_candidate: bool
    responsibility_layer: str
    owner_module: str
    evidence_mode: str


class StrategyQualityLaneQuality(TypedDict):
    case_count: int
    issue_hits: int


class StrategyQualityRecentCaseDigest(TypedDict):
    case_id: str
    as_of_date: str
    source_lane: str
    is_research_candidate: bool
    issue_codes: list[str]


class StrategyQualityReport(TypedDict):
    schema_version: str
    generated_at: str
    status: str
    as_of_date: str
    input_sources: StrategyQualityInputSources
    summary: StrategyQualitySummary
    top_issue_codes: list[StrategyQualityTopIssueCode]
    source_lane_quality: dict[str, StrategyQualityLaneQuality]
    recent_case_digest: list[StrategyQualityRecentCaseDigest]


class StrategyQualityIssueRow(TypedDict):
    code: str
    source_lane: str
    case_id: str
    as_of_date: str


class StrategyQualityIssueAccumulator(TypedDict):
    code: str
    summary: str
    hit_count: int
    weighted_hit_score: int
    last_hit_date: str
    source_lanes: set[str]


def _lane_priority_order() -> list[str]:
    return sorted(_LANE_PRIORITY.keys(), key=lambda lane: (-int(_LANE_PRIORITY.get(lane, 0)), lane))


def _is_research_candidate_lanes(lanes: list[str]) -> bool:
    normalized = [str(lane or "").strip() for lane in lanes if str(lane or "").strip()]
    return bool(normalized) and all(str(lane) in _RESEARCH_ONLY_LANES for lane in normalized)


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _default_output_root() -> Path:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return _RUNTIME_ROOT / _RUNTIME_TEST_DIR
    return _RUNTIME_ROOT


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_last_and_history(
    *,
    out_last: Path,
    out_hist_dir: Path,
    payload: StrategyQualityReport,
    as_of_date: str,
) -> None:
    _safe_write_json(out_last, payload)
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    _safe_write_json(out_hist_dir / f"{as_of_date or 'unknown'}__{stamp}.json", payload)


def _try_read_json(path: Path) -> dict[str, object] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _as_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _as_str_list(value: object) -> list[str]:
    if isinstance(value, str) or isinstance(value, dict) or not isinstance(value, Iterable):
        return []
    return [str(item) for item in value if str(item)]


def _load_case_packs(
    *,
    review_root: Path,
    as_of_date: str | None,
    read_json: JsonReader = _try_read_json,
) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    hist_dir = review_root / "review_case_pack_history"
    last_path = review_root / "review_case_pack_last.json"
    seen_case_ids: set[str] = set()
    for path in sorted(hist_dir.glob("*.json")) if hist_dir.exists() else []:
        payload = read_json(path)
        if not isinstance(payload, dict):
            continue
        meta = _as_dict(payload.get("case_meta"))
        case_id = str(meta.get("case_id") or "")
        case_as_of = str(meta.get("as_of_date") or "")
        if not case_id:
            continue
        if as_of_date and case_as_of and case_as_of > str(as_of_date):
            continue
        seen_case_ids.add(case_id)
        out.append(payload)
    last_payload = read_json(last_path)
    if isinstance(last_payload, dict):
        meta = _as_dict(last_payload.get("case_meta"))
        case_id = str(meta.get("case_id") or "")
        case_as_of = str(meta.get("as_of_date") or "")
        if case_id and case_id not in seen_case_ids:
            if not as_of_date or not case_as_of or case_as_of <= str(as_of_date):
                out.append(last_payload)
    out.sort(
        key=lambda item: (
            str(_as_dict(item.get("case_meta")).get("as_of_date") or ""),
            str(item.get("generated_at") or ""),
        )
    )
    return out


def _iter_issue_rows(
    case_packs: list[dict[str, object]],
) -> tuple[list[StrategyQualityIssueRow], list[StrategyQualityRecentCaseDigest]]:
    issue_rows: list[StrategyQualityIssueRow] = []
    recent_cases: list[StrategyQualityRecentCaseDigest] = []
    for case_pack in case_packs:
        meta = _as_dict(case_pack.get("case_meta"))
        source_lane = str(meta.get("source_lane") or "real")
        case_id = str(meta.get("case_id") or "")
        as_of_date = str(meta.get("as_of_date") or "")
        issue_codes: list[str] = []
        hypotheses = case_pack.get("local_hypothesis_candidates")
        if not isinstance(hypotheses, list):
            hypotheses = []
        for item in hypotheses:
            if not isinstance(item, dict):
                continue
            code = str(item.get("code") or "").strip()
            if not code:
                continue
            issue_codes.append(code)
            issue_rows.append(
                {
                    "code": code,
                    "source_lane": source_lane,
                    "case_id": case_id,
                    "as_of_date": as_of_date,
                }
            )
        recent_cases.append(
            {
                "case_id": case_id,
                "as_of_date": as_of_date,
                "source_lane": source_lane,
                "is_research_candidate": bool(source_lane in _RESEARCH_ONLY_LANES),
                "issue_codes": issue_codes,
            }
        )
    return issue_rows, recent_cases


def generate_strategy_quality_report(
    *,
    as_of_date: str | None = None,
    write: bool = False,
    output_root: str | Path | None = None,
    read_json: JsonReader = _try_read_json,
) -> StrategyQualityReport:
    out_root = Path(output_root) if output_root is not None else _default_output_root()
    review_root = out_root / "review"
    out_last = review_root / "strategy_quality_last.json"
    out_hist_dir = review_root / "strategy_quality_history"

    case_packs = _load_case_packs(review_root=review_root, as_of_date=as_of_date, read_json=read_json)
    if not case_packs:
        out: StrategyQualityReport = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": _utc_now_iso(),
            "status": "missing_review_case_pack",
            "as_of_date": str(as_of_date or ""),
            "input_sources": {
                "review_case_pack_last": (review_root / "review_case_pack_last.json").as_posix(),
                "review_case_pack_history_dir": (review_root / "review_case_pack_history").as_posix(),
            },
            "summary": {"case_count": 0, "issue_type_count": 0, "source_lane_counts": {}},
            "top_issue_codes": [],
            "source_lane_quality": {},
            "recent_case_digest": [],
        }
        if write:
            _write_last_and_history(out_last=out_last, out_hist_dir=out_hist_dir, payload=out, as_of_date=str(as_of_date or ""))
        return out

    issue_rows, recent_cases = _iter_issue_rows(case_packs)
    source_lane_counts = Counter(
        str(_as_dict(item.get("case_meta")).get("source_lane") or "real")
        for item in case_packs
    )
    grouped: dict[str, StrategyQualityIssueAccumulator] = {}
    for row in issue_rows:
        code = str(row.get("code") or "")
        current = grouped.setdefault(
            code,
            {
                "code": code,
                "summary": _CODE_SUMMARY.get(code, f"需要持续观察 `{code}` 的重复性。"),
                "hit_count": 0,
                "weighted_hit_score": 0,
                "last_hit_date": "",
                "source_lanes": set(),
            },
        )
        lane = str(row.get("source_lane") or "real")
        current["hit_count"] = int(current["hit_count"]) + 1
        current["weighted_hit_score"] = int(current["weighted_hit_score"]) + int(_LANE_PRIORITY.get(lane, 1))
        current["source_lanes"].add(lane)
        last_hit_date = str(row.get("as_of_date") or "")
        if last_hit_date and last_hit_date >= str(current.get("last_hit_date") or ""):
            current["last_hit_date"] = last_hit_date

    top_issue_codes: list[StrategyQualityTopIssueCode] = sorted(
        [
            {
                "code": item["code"],
                "summary": item["summary"],
                "hit_count": int(item["hit_count"]),
                "weighted_hit_score": int(item["weighted_hit_score"]),
                "last_hit_date": item["last_hit_date"],
                "source_lanes": sorted(
                    item["source_lanes"],
                    key=lambda x: (-int(_LANE_PRIORITY.get(x, 0)), x),
                ),
                "dominant_source_lane": "",
                "research_candidate": False,
                "responsibility_layer": "",
                "owner_module": "",
                "evidence_mode": "",
            }
            for item in grouped.values()
        ],
        key=lambda item: (
            -int(item.get("weighted_hit_score") or 0),
            -int(item.get("hit_count") or 0),
            str(item.get("last_hit_date") or ""),
            str(item.get("code") or ""),
        ),
    )
    for item in top_issue_codes:
        source_lanes = _as_str_list(item.get("source_lanes"))
        item["dominant_source_lane"] = str(source_lanes[0] or "real") if source_lanes else "real"
        item["research_candidate"] = bool(_is_research_candidate_lanes(source_lanes))
        issue_contract = resolve_cognitive_issue_contract(str(item.get("code") or ""))
        item["responsibility_layer"] = str(issue_contract.get("responsibility_layer") or "cognitive_review")
        item["owner_module"] = str(issue_contract.get("owner_module") or "zservices/preflight/review_case_pack_service.py")
        item["evidence_mode"] = resolve_cognitive_evidence_mode(source_lanes=source_lanes)

    lane_quality: dict[str, StrategyQualityLaneQuality] = {}
    for lane, count in source_lane_counts.items():
        lane_issue_hits = sum(1 for row in issue_rows if str(row.get("source_lane") or "") == str(lane))
        lane_quality[str(lane)] = {
            "case_count": int(count),
            "issue_hits": int(lane_issue_hits),
        }

    primary_focus_code = top_issue_codes[0]["code"] if top_issue_codes else ""
    primary_focus_summary = top_issue_codes[0]["summary"] if top_issue_codes else ""
    research_candidate_issue_count = sum(1 for item in top_issue_codes if bool(item.get("research_candidate")))
    last_case_meta = _as_dict(case_packs[-1].get("case_meta"))
    resolved_as_of = str(as_of_date or last_case_meta.get("as_of_date") or "")
    report: StrategyQualityReport = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok",
        "as_of_date": resolved_as_of,
        "input_sources": {
            "review_case_pack_last": (review_root / "review_case_pack_last.json").as_posix(),
            "review_case_pack_history_dir": (review_root / "review_case_pack_history").as_posix(),
        },
        "summary": {
            "case_count": int(len(case_packs)),
            "issue_type_count": int(len(top_issue_codes)),
            "source_lane_counts": {str(k): int(v) for k, v in source_lane_counts.items()},
            "source_lane_priority_order": _lane_priority_order(),
            "research_candidate_issue_count": int(research_candidate_issue_count),
            "primary_focus_code": primary_focus_code,
            "primary_focus_summary": primary_focus_summary,
        },
        "top_issue_codes": top_issue_codes,
        "source_lane_quality": lane_quality,
        "recent_case_digest": recent_cases[-10:],
    }
    if write:
        _write_last_and_history(out_last=out_last, out_hist_dir=out_hist_dir, payload=report, as_of_date=resolved_as_of)
    return report


__all__ = ["generate_strategy_quality_report"]
