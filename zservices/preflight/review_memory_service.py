"""
文件路径：zservices/preflight/review_memory_service.py
文件名：review_memory_service.py
文件职责：
- 只读聚合 `review_case_pack` 历史案卷，生成长期记忆快照；
- 输出 `runtime_data/review/review_memory_last.json`（+ history）；
- 仅作为提醒与经验积累输入，不直接改变正式交易行为。
"""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict, cast

from zservices.preflight.review_case_pack_service import (
    resolve_cognitive_evidence_mode,
    resolve_cognitive_issue_contract,
)

SCHEMA_VERSION = "review_memory_v1"
_RUNTIME_ROOT = Path("runtime_data")
_RUNTIME_TEST_DIR = "test"
_LANE_PRIORITY = {"real": 4, "paper": 3, "backfill": 2, "replay": 1}
_RESEARCH_ONLY_LANES = {"backfill", "replay"}
_CODE_SUMMARY = {
    "trade_gate_blocked": "风控或门禁阻断较多，先确认是否属于该出手环境。",
    "risk_hard_limits_blocked_no_order": "不是模型没想法，而是硬风控先把可下单空间卡住了，应先看回撤/资金硬限制。",
    "low_conviction_or_no_valid_order": "计划层信号偏弱，说明当前更像观望而不是强行出手。",
    "edge_not_proven_by_offline_eval": "离线评估对优势支持不足，说明打法可能还没真正跑出边际。",
    "paper_execution_gap": "纸面执行与预期存在落差，说明想法到执行之间仍有断层。",
    "similar_history_probability_market_high_confidence": "历史相似概率市场较明确，说明这类盘面需要优先看历史表现和风控边界。",
}
JsonDict = dict[str, object]
JsonReader = Callable[[Path], JsonDict | None]


class _LessonRow(TypedDict):
    code: str
    summary: str
    confidence: str
    evidence: list[str]
    scope: str
    source_lane: str
    case_id: str
    as_of_date: str


class _PatternAccumulator(TypedDict):
    code: str
    summary: str
    hit_count: int
    weighted_hit_score: int
    source_lanes: set[str]
    real_hit_count: int
    paper_hit_count: int
    research_hit_count: int
    scopes: set[str]
    first_hit_date: str
    last_hit_date: str
    recent_case_ids: list[str]
    recent_evidence: list[str]


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _default_output_root() -> Path:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return _RUNTIME_ROOT / _RUNTIME_TEST_DIR
    return _RUNTIME_ROOT


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_last_and_history(*, out_last: Path, out_hist_dir: Path, payload: Mapping[str, object], as_of_date: str) -> None:
    _safe_write_json(out_last, payload)
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    _safe_write_json(out_hist_dir / f"{as_of_date or 'unknown'}__{stamp}.json", payload)


def _try_read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        obj: object = json.loads(path.read_text(encoding="utf-8"))
        return cast(JsonDict, obj) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _as_dict(value: object) -> JsonDict:
    return cast(JsonDict, value) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _string_list(value: object) -> list[str]:
    return [str(item) for item in _as_list(value) if str(item)]


def _int_or_zero(value: object) -> int:
    try:
        if value is None or (isinstance(value, str) and value == ""):
            return 0
        if not isinstance(value, (str, bytes, int, float)):
            return 0
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def _summary_for_code(code: str) -> str:
    if code in _CODE_SUMMARY:
        return _CODE_SUMMARY[code]
    return f"需要持续观察 `{code}` 是否反复出现。"


def _lane_priority_order() -> list[str]:
    return sorted(_LANE_PRIORITY.keys(), key=lambda lane: (-int(_LANE_PRIORITY.get(lane, 0)), lane))


def _is_research_candidate_lane(lane: str) -> bool:
    return str(lane or "").strip() in _RESEARCH_ONLY_LANES


def _is_research_candidate_lanes(lanes: list[str]) -> bool:
    normalized = [str(lane or "").strip() for lane in lanes if str(lane or "").strip()]
    return bool(normalized) and all(_is_research_candidate_lane(lane) for lane in normalized)


def _evidence_strength(*, real_hit_count: int, paper_hit_count: int) -> str:
    if int(real_hit_count) > 0:
        return "real_supported"
    if int(paper_hit_count) > 0:
        return "paper_supported"
    return "research_only"


def _promotion_status(*, hit_count: int, real_hit_count: int, paper_hit_count: int) -> str:
    if int(real_hit_count) > 0 and int(hit_count) >= 2:
        return "promoted_warning"
    if int(real_hit_count) > 0:
        return "real_validated"
    if int(paper_hit_count) > 0:
        return "paper_validated"
    return "candidate"


def _resolve_review_inputs(review_root: Path) -> tuple[Path, Path]:
    return review_root / "review_case_pack_last.json", review_root / "review_case_pack_history"


def _load_case_packs(
    *,
    review_root: Path,
    as_of_date: str | None,
    read_json: JsonReader = _try_read_json,
) -> list[JsonDict]:
    out: list[JsonDict] = []
    last_path, hist_dir = _resolve_review_inputs(review_root)
    seen_case_ids: set[str] = set()
    hist_files = sorted(hist_dir.glob("*.json")) if hist_dir.exists() else []
    for path in hist_files:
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


def _extract_case_lessons(case_pack: Mapping[str, object]) -> tuple[JsonDict, list[_LessonRow]]:
    meta = _as_dict(case_pack.get("case_meta"))
    market_plan_summary = _as_dict(case_pack.get("market_plan_summary"))
    market_env = _as_dict(market_plan_summary.get("market_env"))
    probability_market_top1 = str(
        market_env.get("probability_market_top1")
        or market_env.get("probability_top1")
        or "probability_distribution_missing"
    )
    probability_market_top1_probability = market_env.get("probability_market_top1_probability")
    source_lane = str(meta.get("source_lane") or "real")
    hypotheses = _as_list(case_pack.get("local_hypothesis_candidates"))
    lessons: list[_LessonRow] = []
    for item in hypotheses:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip()
        if not code:
            continue
        evidence = _as_list(item.get("evidence"))
        lessons.append(
            {
                "code": code,
                "summary": _summary_for_code(code),
                "confidence": str(item.get("confidence") or "unknown"),
                "evidence": [str(x) for x in evidence if str(x)],
                "scope": f"probability_market_top1={probability_market_top1}",
                "source_lane": source_lane,
                "case_id": str(meta.get("case_id") or ""),
                "as_of_date": str(meta.get("as_of_date") or ""),
            }
        )
    case_digest = {
        "case_id": str(meta.get("case_id") or ""),
        "as_of_date": str(meta.get("as_of_date") or ""),
        "source_lane": source_lane,
        "is_research_candidate": bool(_is_research_candidate_lane(source_lane)),
        "probability_market_top1": probability_market_top1,
        "probability_market_top1_probability": probability_market_top1_probability,
        "lesson_codes": [str(item.get("code") or "") for item in lessons],
    }
    return case_digest, lessons


def _build_pattern_memory(lessons: list[_LessonRow]) -> list[JsonDict]:
    grouped: dict[str, _PatternAccumulator] = {}
    for lesson in lessons:
        code = str(lesson.get("code") or "")
        if not code:
            continue
        current = grouped.setdefault(
            code,
            {
                "code": code,
                "summary": str(lesson.get("summary") or _summary_for_code(code)),
                "hit_count": 0,
                "weighted_hit_score": 0,
                "source_lanes": set(),
                "real_hit_count": 0,
                "paper_hit_count": 0,
                "research_hit_count": 0,
                "scopes": set(),
                "first_hit_date": "",
                "last_hit_date": "",
                "recent_case_ids": [],
                "recent_evidence": [],
            },
        )
        lane = str(lesson.get("source_lane") or "real")
        current["hit_count"] = current["hit_count"] + 1
        current["weighted_hit_score"] = current["weighted_hit_score"] + int(_LANE_PRIORITY.get(lane, 1))
        current["source_lanes"].add(lane)
        if lane == "real":
            current["real_hit_count"] = current["real_hit_count"] + 1
        elif lane == "paper":
            current["paper_hit_count"] = current["paper_hit_count"] + 1
        else:
            current["research_hit_count"] = current["research_hit_count"] + 1
        current["scopes"].add(str(lesson.get("scope") or ""))
        current["recent_case_ids"] = current["recent_case_ids"][:2] + [str(lesson.get("case_id") or "")]
        if lesson.get("evidence"):
            evidence_items = [str(x) for x in lesson.get("evidence")[:2] if str(x)]
            current["recent_evidence"] = current["recent_evidence"][:2] + evidence_items
        first_hit_date = str(lesson.get("as_of_date") or "")
        if first_hit_date and (not current["first_hit_date"] or first_hit_date <= current["first_hit_date"]):
            current["first_hit_date"] = first_hit_date
        last_hit_date = str(lesson.get("as_of_date") or "")
        if last_hit_date and last_hit_date >= current["last_hit_date"]:
            current["last_hit_date"] = last_hit_date
    rows: list[JsonDict] = []
    for item in grouped.values():
        source_lanes = sorted(
            [str(x) for x in item["source_lanes"] if str(x)],
            key=lambda x: (-int(_LANE_PRIORITY.get(x, 0)), x),
        )
        scopes = sorted([str(x) for x in item["scopes"] if str(x)])
        real_hit_count = item["real_hit_count"]
        paper_hit_count = item["paper_hit_count"]
        research_hit_count = item["research_hit_count"]
        hit_count = item["hit_count"]
        issue_contract = resolve_cognitive_issue_contract(str(item["code"] or ""))
        evidence_mode = resolve_cognitive_evidence_mode(source_lanes=source_lanes)
        rows.append(
            {
                "code": str(item["code"] or ""),
                "summary": str(item["summary"] or ""),
                "hit_count": hit_count,
                "weighted_hit_score": int(item["weighted_hit_score"]),
                "source_lanes": source_lanes,
                "dominant_source_lane": str(source_lanes[0] or "real") if source_lanes else "real",
                "research_candidate": bool(_is_research_candidate_lanes(source_lanes)),
                "first_hit_date": str(item["first_hit_date"] or ""),
                "last_hit_date": str(item["last_hit_date"] or ""),
                "real_hit_count": real_hit_count,
                "paper_hit_count": paper_hit_count,
                "research_hit_count": research_hit_count,
                "evidence_strength": _evidence_strength(
                    real_hit_count=real_hit_count,
                    paper_hit_count=paper_hit_count,
                ),
                "evidence_mode": evidence_mode,
                "promotion_status": _promotion_status(
                    hit_count=hit_count,
                    real_hit_count=real_hit_count,
                    paper_hit_count=paper_hit_count,
                ),
                "responsibility_layer": str(issue_contract.get("responsibility_layer") or "cognitive_review"),
                "owner_module": str(issue_contract.get("owner_module") or "zservices/preflight/review_case_pack_service.py"),
                "scope_preview": scopes[:3],
                "recent_case_ids": [str(x) for x in item["recent_case_ids"][-3:] if str(x)],
                "recent_evidence_preview": [str(x) for x in item["recent_evidence"][-3:] if str(x)],
            }
        )
    rows.sort(
        key=lambda item: (
            -_int_or_zero(item.get("weighted_hit_score")),
            -_int_or_zero(item.get("hit_count")),
            str(item.get("last_hit_date") or ""),
            str(item.get("code") or ""),
        ),
        reverse=False,
    )
    rows = sorted(
        rows,
        key=lambda item: (
            -_int_or_zero(item.get("weighted_hit_score")),
            -_int_or_zero(item.get("hit_count")),
            str(item.get("last_hit_date") or ""),
            str(item.get("code") or ""),
        ),
    )
    return rows


def _build_active_warnings(pattern_memory: Sequence[Mapping[str, object]], *, top_n: int) -> list[JsonDict]:
    rows: list[JsonDict] = []
    for item in pattern_memory[: max(1, int(top_n))]:
        source_lanes = _string_list(item.get("source_lanes"))
        source_lane = str(source_lanes[0] or "real") if source_lanes else "real"
        scope_preview = _as_list(item.get("scope_preview"))
        rows.append(
            {
                "code": str(item.get("code") or ""),
                "summary": str(item.get("summary") or ""),
                "scope": str(scope_preview[0] if scope_preview else "probability_market_top1=probability_distribution_missing"),
                "source_lane": source_lane,
                "source_lanes": source_lanes,
                "research_candidate": bool(item.get("research_candidate")),
                "hit_count": _int_or_zero(item.get("hit_count")),
                "last_hit_date": str(item.get("last_hit_date") or ""),
                "responsibility_layer": str(item.get("responsibility_layer") or "cognitive_review"),
                "owner_module": str(item.get("owner_module") or "zservices/preflight/review_case_pack_service.py"),
                "evidence_mode": str(item.get("evidence_mode") or "diagnostic"),
            }
        )
    return rows


def generate_review_memory_report(
    *,
    as_of_date: str | None = None,
    write: bool = False,
    top_n: int = 3,
    output_root: str | Path | None = None,
    read_json: JsonReader = _try_read_json,
) -> JsonDict:
    out_root = Path(output_root) if output_root is not None else _default_output_root()
    review_root = out_root / "review"
    out_last = review_root / "review_memory_last.json"
    out_hist_dir = review_root / "review_memory_history"

    case_packs = _load_case_packs(review_root=review_root, as_of_date=as_of_date, read_json=read_json)
    if not case_packs:
        out: JsonDict = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": _utc_now_iso(),
            "status": "missing_review_case_pack",
            "as_of_date": str(as_of_date or ""),
            "input_sources": {
                "review_case_pack_last": (review_root / "review_case_pack_last.json").as_posix(),
                "review_case_pack_history_dir": (review_root / "review_case_pack_history").as_posix(),
            },
            "summary": {"case_count": 0, "pattern_count": 0, "source_lane_counts": {}},
            "case_memory_recent": [],
            "pattern_memory": [],
            "active_experience_warnings": [],
        }
        if write:
            _write_last_and_history(out_last=out_last, out_hist_dir=out_hist_dir, payload=out, as_of_date=str(as_of_date or ""))
        return out

    case_digests: list[JsonDict] = []
    lessons: list[_LessonRow] = []
    for item in case_packs:
        digest, extracted_lessons = _extract_case_lessons(item)
        case_digests.append(digest)
        lessons.extend(extracted_lessons)

    source_lane_counts = Counter(str(item.get("source_lane") or "real") for item in case_digests)
    pattern_memory = _build_pattern_memory(lessons)
    research_candidate_pattern_count = sum(1 for item in pattern_memory if bool(item.get("research_candidate")))
    resolved_as_of = str(as_of_date or case_digests[-1].get("as_of_date") or "")
    payload: JsonDict = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok",
        "as_of_date": resolved_as_of,
        "input_sources": {
            "review_case_pack_last": (review_root / "review_case_pack_last.json").as_posix(),
            "review_case_pack_history_dir": (review_root / "review_case_pack_history").as_posix(),
        },
        "summary": {
            "case_count": int(len(case_digests)),
            "pattern_count": int(len(pattern_memory)),
            "source_lane_counts": {str(k): int(v) for k, v in source_lane_counts.items()},
            "source_lane_priority_order": _lane_priority_order(),
            "research_candidate_pattern_count": int(research_candidate_pattern_count),
        },
        "case_memory_recent": case_digests[-10:],
        "pattern_memory": pattern_memory,
        "active_experience_warnings": _build_active_warnings(pattern_memory, top_n=top_n),
    }
    if write:
        _write_last_and_history(out_last=out_last, out_hist_dir=out_hist_dir, payload=payload, as_of_date=resolved_as_of)
    return payload


__all__ = ["generate_review_memory_report"]
