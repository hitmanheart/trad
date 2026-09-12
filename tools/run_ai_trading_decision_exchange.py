"""
文件路径：tools/run_ai_trading_decision_exchange.py
文件名：run_ai_trading_decision_exchange.py
文件职责：在 Docker 内发布 AI research outbox 或校验主机 inbox，不调用云端模型。
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from pathlib import Path

from zinfra.di.bootstrap import initialize_services
from zservices.preflight.ai_trading_decision_exchange_service import (
    DEFAULT_POLICY_PATH,
    DEFAULT_RESEARCH_ROOT,
    publish_ai_trading_decision_outbox,
    validate_and_publish_ai_trading_decision_response,
)
from zservices.preflight.ai_trading_decision_request_service import (
    build_ai_trading_decision_request,
)


def _read_json(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, Mapping):
        raise ValueError("compact_request_must_be_object")
    return dict(value)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AI trading-decision research exchange")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--policy-path", default=str(DEFAULT_POLICY_PATH))
    parser.add_argument("--research-root", default=str(DEFAULT_RESEARCH_ROOT))
    subparsers = parser.add_subparsers(dest="command", required=True)

    publish = subparsers.add_parser("publish-outbox")
    source = publish.add_mutually_exclusive_group(required=True)
    source.add_argument("--as-of-date")
    source.add_argument("--compact-request")

    validate = subparsers.add_parser("validate-inbox")
    validate.add_argument("--request-id", required=True)
    return parser


def main() -> int:
    args = _parser().parse_args()
    project_root = Path(str(args.project_root))
    research_root = Path(str(args.research_root))
    policy_path = Path(str(args.policy_path))
    if args.command == "publish-outbox":
        compact_path = str(args.compact_request or "").strip()
        if compact_path:
            compact_request = _read_json(Path(compact_path))
        else:
            initialize_services()
            compact_request = build_ai_trading_decision_request(
                as_of_date=str(args.as_of_date),
                project_root=project_root,
                a_track_account_root=research_root / "accounts" / "A",
                a_track_account_snapshot_path=(
                    research_root
                    / "accounts"
                    / "A"
                    / "account_snapshot_history"
                    / f"{args.as_of_date}_account_snapshot.json"
                ),
            )
        result = publish_ai_trading_decision_outbox(
            compact_request=compact_request,
            project_root=project_root,
            policy_path=policy_path,
            research_root=research_root,
        )
    else:
        result = validate_and_publish_ai_trading_decision_response(
            request_id=str(args.request_id),
            project_root=project_root,
            policy_path=policy_path,
            research_root=research_root,
        )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result.get("status") in {"published", "exists", "validated"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
