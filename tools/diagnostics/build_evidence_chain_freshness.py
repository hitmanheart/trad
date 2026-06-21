#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_evidence_chain_freshness.py
文件名：build_evidence_chain_freshness.py
文件职责：生成赚钱证据链窗口新鲜度只读检查，避免用旧证据误判最新交易计划效果。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from zservices.preflight.readout.index_service import (
    EVIDENCE_CHAIN_FRESHNESS_DEFAULT_INPUT_ROOT as DEFAULT_INPUT_ROOT,
    EVIDENCE_CHAIN_FRESHNESS_DEFAULT_OUTPUT_ROOT as DEFAULT_OUTPUT_ROOT,
    EVIDENCE_CHAIN_FRESHNESS_DEFAULT_REPORTS_ROOT as DEFAULT_REPORTS_ROOT,
    generate_evidence_chain_freshness_report,
)


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list_or_empty(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="构造赚钱证据链窗口新鲜度只读检查")
    parser.add_argument("--input-root", default=str(DEFAULT_INPUT_ROOT), help="输入根目录（默认：runtime_data）")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="输出根目录（默认：runtime_data/test）")
    parser.add_argument("--reports-root", default=str(DEFAULT_REPORTS_ROOT), help="trader plans 根目录（默认：reports/trader_plans）")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = generate_evidence_chain_freshness_report(
        input_root=Path(args.input_root),
        output_root=Path(args.output_root),
        reports_root=Path(args.reports_root),
        write=True,
    )
    status = str(payload.get("status") or "")
    summary = _dict_or_empty(payload.get("summary"))
    next_action = _dict_or_empty(summary.get("next_refresh_action"))
    post_adopt = _dict_or_empty(payload.get("post_adopt_freshness"))
    artifacts = _dict_or_empty(payload.get("artifacts"))

    print(f"build_evidence_chain_freshness {status}")
    print(f"input_root {Path(args.input_root).as_posix()}")
    print(f"output_root {Path(args.output_root).as_posix()}")
    print(f"reports_root {Path(args.reports_root).as_posix()}")
    print(f"latest_plan_window_end {str(payload.get('latest_plan_window_end') or '')}")
    print(f"latest_stock_selection_window_end {str(payload.get('latest_stock_selection_window_end') or '')}")
    print(f"latest_stock_selector_registry_version_id {str(payload.get('latest_stock_selector_registry_version_id') or '')}")
    print(f"latest_plan_stock_selector_version_id {str(payload.get('latest_plan_stock_selector_version_id') or '')}")
    print(f"latest_stock_selection_version_id {str(payload.get('latest_stock_selection_version_id') or '')}")
    print(f"post_adopt_freshness_status {str(post_adopt.get('status') or '')}")
    print(f"post_adopt_required_actions {','.join(str(item) for item in _list_or_empty(post_adopt.get('required_actions')))}")
    refresh_plan = _dict_or_empty(post_adopt.get("refresh_plan"))
    print(f"post_adopt_preflight_command {str(refresh_plan.get('preflight_command') or '')}")
    print(
        "post_adopt_formal_refresh_requires_confirmation "
        f"{str(post_adopt.get('formal_refresh_requires_confirmation') or False)}"
    )
    for idx, command in enumerate(_list_or_empty(refresh_plan.get("formal_refresh_commands_require_confirmation")), start=1):
        print(f"post_adopt_formal_refresh_command_{idx} {str(command)}")
    print(f"post_adopt_validation_command {str(refresh_plan.get('validation_command') or '')}")
    print(f"next_refresh_action {str(next_action.get('action') or '')}")
    print(f"next_refresh_reason {str(next_action.get('reason') or '')}")
    print(f"wrote {str(artifacts.get('last_path') or '')}")
    print("只检查窗口新鲜度，不重算收益，不覆盖正式 latest。")

    assets = _list_or_empty(payload.get("assets"))
    for item in assets:
        if not isinstance(item, dict):
            continue
        print(
            "asset "
            f"{str(item.get('key') or '')} "
            f"status={str(item.get('status') or '')} "
            f"window_end={str(item.get('window_end') or '')} "
            f"target={str(item.get('target_window_end') or '')} "
            f"selector_version={str(item.get('stock_selector_version_id') or '')} "
            f"target_selector={str(item.get('target_stock_selector_version_id') or '')}"
        )
    return 0 if status in {"ok", "stale_required_evidence"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
