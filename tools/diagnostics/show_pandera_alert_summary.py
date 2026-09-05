"""
文件路径：tools/diagnostics/show_pandera_alert_summary.py
文件名：show_pandera_alert_summary.py
文件职责：
- 汇总 Pandera 只读告警 jsonl 的最近告警概况；
- 为新人或新 AI 窗口提供固定入口，快速判断哪些 DataFrame 契约在报问题；
- 只读读取 runtime_data/tmp/pandera_readonly_alerts.jsonl，不写正式 latest/history/manifest。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, deque
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from share.validation.pandera_observability import get_pandera_readonly_alerts_path

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _as_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _safe_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _truncate(text: str, *, limit: int = 120) -> str:
    raw = str(text or "").strip()
    if len(raw) <= limit:
        return raw
    return raw[: max(0, limit - 3)] + "..."


def _normalize_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def _build_recent_entry(payload: JsonDict) -> JsonDict:
    issues = _as_list(payload.get("issues"))
    first_issue = _as_dict(issues[0]) if issues else {}
    return {
        "created_at_utc": str(payload.get("created_at_utc") or ""),
        "source": str(payload.get("source") or ""),
        "data_type": str(payload.get("data_type") or ""),
        "contract_name": str(payload.get("contract_name") or ""),
        "issue_count": _safe_int(payload.get("issue_count")),
        "first_issue_message": _truncate(str(first_issue.get("message") or "")),
    }


def summarize_pandera_alerts(
    *,
    path: str | Path | None = None,
    limit: int = 50,
    recent_limit: int = 5,
) -> JsonDict:
    resolved_path = Path(path) if path is not None else get_pandera_readonly_alerts_path()
    effective_limit = max(1, int(limit))
    effective_recent_limit = max(1, int(recent_limit))
    if not resolved_path.exists():
        return {
            "status": "missing",
            "path": _normalize_path(resolved_path),
            "entry_count": 0,
            "invalid_json_lines": 0,
            "counts": {},
            "recent_entries": [],
            "guidance": "还没有 Pandera 只读告警；先跑带 Pandera readonly 校验的入口，再回来看这个文件。",
        }

    recent_payloads: deque[JsonDict] = deque(maxlen=effective_limit)
    invalid_json_lines = 0
    total_lines = 0
    for raw_line in resolved_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        total_lines += 1
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            invalid_json_lines += 1
            continue
        if isinstance(payload, dict):
            recent_payloads.append(payload)

    source_counter: Counter[str] = Counter()
    data_type_counter: Counter[str] = Counter()
    contract_counter: Counter[str] = Counter()
    issue_message_counter: Counter[str] = Counter()
    recent_entries: JsonRows = []
    latest_created_at_utc = ""
    for payload in reversed(recent_payloads):
        recent_entries.append(_build_recent_entry(payload))
        if len(recent_entries) >= effective_recent_limit:
            break
    recent_entries.reverse()

    for payload in recent_payloads:
        source = str(payload.get("source") or "").strip() or "<unknown>"
        data_type = str(payload.get("data_type") or "").strip() or "<unknown>"
        contract_name = str(payload.get("contract_name") or "").strip() or "<unknown>"
        created_at = str(payload.get("created_at_utc") or "").strip()
        if created_at:
            latest_created_at_utc = created_at
        source_counter[source] += 1
        data_type_counter[data_type] += 1
        contract_counter[contract_name] += 1
        for issue in _as_list(payload.get("issues")):
            issue_node = _as_dict(issue)
            message = str(issue_node.get("message") or "").strip()
            if message:
                issue_message_counter[message] += 1

    return {
        "status": "ok",
        "path": _normalize_path(resolved_path),
        "line_count": int(total_lines),
        "entry_count": int(len(recent_payloads)),
        "invalid_json_lines": int(invalid_json_lines),
        "limit": int(effective_limit),
        "recent_limit": int(effective_recent_limit),
        "latest_created_at_utc": latest_created_at_utc,
        "counts": {
            "by_source": dict(source_counter.most_common()),
            "by_data_type": dict(data_type_counter.most_common()),
            "by_contract_name": dict(contract_counter.most_common()),
            "top_issue_messages": [
                {"message": message, "count": int(count)}
                for message, count in issue_message_counter.most_common(10)
            ],
        },
        "recent_entries": recent_entries,
    }


def _print_human_summary(summary: JsonDict) -> None:
    status = str(summary.get("status") or "")
    print(f"status: {status}")
    print(f"path: {summary.get('path')}")
    if status != "ok":
        guidance = str(summary.get("guidance") or "").strip()
        if guidance:
            print(f"guidance: {guidance}")
        return

    print(
        "entries: "
        f"{_safe_int(summary.get('entry_count'))} "
        f"(recent limit={_safe_int(summary.get('limit'))}, invalid_json_lines={_safe_int(summary.get('invalid_json_lines'))})"
    )
    latest_created_at = str(summary.get("latest_created_at_utc") or "").strip()
    if latest_created_at:
        print(f"latest_created_at_utc: {latest_created_at}")
    counts = _as_dict(summary.get("counts"))
    for label, node in (
        ("by_source", counts.get("by_source")),
        ("by_data_type", counts.get("by_data_type")),
        ("by_contract_name", counts.get("by_contract_name")),
    ):
        print(label + ":")
        for key, count in _as_dict(node).items():
            print(f"  - {key}: {_safe_int(count)}")
    print("top_issue_messages:")
    for row in _as_list(counts.get("top_issue_messages")):
        item = _as_dict(row)
        print(f"  - {item.get('message')}: {_safe_int(item.get('count'))}")
    print("recent_entries:")
    for row in _as_list(summary.get("recent_entries")):
        item = _as_dict(row)
        print(
            "  - "
            f"{item.get('created_at_utc')} | {item.get('source')} | {item.get('data_type')} | "
            f"issues={_safe_int(item.get('issue_count'))} | {item.get('first_issue_message')}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="汇总 Pandera 只读告警 jsonl")
    parser.add_argument("--path", default="", help="默认读取 runtime_data/tmp/pandera_readonly_alerts.jsonl")
    parser.add_argument("--limit", type=int, default=50, help="最多读取最近多少条有效告警")
    parser.add_argument("--recent-limit", type=int, default=5, help="输出最近多少条摘要")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    summary = summarize_pandera_alerts(
        path=str(args.path).strip() or None,
        limit=int(args.limit),
        recent_limit=int(args.recent_limit),
    )
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        _print_human_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
