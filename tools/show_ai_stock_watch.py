"""
文件路径：tools/show_ai_stock_watch.py
文件名：show_ai_stock_watch.py
文件职责：在 Docker 内生成 research-only 关注股历史条件概率和价格线报告。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zservices.preflight.ai_stock_watch_service import (
    MIN_ANALOG_SAMPLES,
    build_ai_stock_watch_report,
)


def _load_json(path: str | Path) -> object:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _load_watchlist(path: str | Path) -> list[str]:
    payload = _load_json(path)
    values: object = payload.get("symbols") if isinstance(payload, Mapping) else payload
    if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
        raise ValueError("ai_stock_watch_watchlist_invalid")
    return list(values)


def _load_event_states(path: str | Path) -> dict[str, object]:
    payload = _load_json(path)
    if not isinstance(payload, Mapping) or any(not isinstance(key, str) for key in payload):
        raise ValueError("ai_stock_watch_event_states_invalid")
    return {str(key).strip().upper(): value for key, value in payload.items()}


def _resolve_output(project: Path, value: str | Path) -> Path:
    candidate = Path(value)
    resolved = (candidate if candidate.is_absolute() else project / candidate).resolve()
    allowed_roots = (
        (project / "ai_trading" / "runtime" / "watchlist" / "adhoc").resolve(),
        (project / "ai_trading" / "test").resolve(),
    )
    if not any(resolved.is_relative_to(root) for root in allowed_roots):
        raise ValueError("ai_stock_watch_output_path_not_allowed")
    return resolved


def _write_report(path: Path, content: str) -> None:
    if path.exists():
        if not path.is_file() or path.read_text(encoding="utf-8") != content:
            raise ValueError("ai_stock_watch_output_conflict")
        return
    AtomicFileWriter.write_text(path, content, encoding="utf-8", backup=False)


def run(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Show research-only stock watch evidence")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--as-of-date", required=True)
    parser.add_argument("--symbol", action="append", default=[])
    parser.add_argument("--watchlist-json")
    parser.add_argument("--account-path")
    parser.add_argument("--event-state-json")
    parser.add_argument("--output")
    parser.add_argument("--min-samples", type=int, default=MIN_ANALOG_SAMPLES)
    args = parser.parse_args(argv)

    project = Path(args.project_root).resolve()
    symbols = list(args.symbol)
    if args.watchlist_json:
        symbols.extend(_load_watchlist(args.watchlist_json))
    if not symbols:
        raise ValueError("ai_stock_watch_symbols_required")
    event_states = _load_event_states(args.event_state_json) if args.event_state_json else None
    payload = build_ai_stock_watch_report(
        project_root=project,
        symbols=symbols,
        as_of_date=args.as_of_date,
        account_path=args.account_path,
        event_states=event_states,
        min_samples=args.min_samples,
    )
    content = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        _write_report(_resolve_output(project, args.output), content)
    sys.stdout.write(content)
    return 0 if str(payload.get("status") or "") == "ready" else 2


def main() -> int:
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
