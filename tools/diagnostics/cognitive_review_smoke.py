#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/cognitive_review_smoke.py
文件名：cognitive_review_smoke.py
文件职责：提供认知层临时验证统一入口，默认只写 `runtime_data/test/*`，
供人和 AI 安全生成复盘案卷、长期记忆、策略质量与可选简报，不污染正式 latest 指针。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from zservices.market_env.regime_similarity_service import generate_market_env_regime_similarity_report
from zservices.preflight.review_case_pack_service import generate_review_case_pack_report
from zservices.preflight.review_memory_service import generate_review_memory_report
from zservices.preflight.strategy_quality_service import generate_strategy_quality_report
from zservices.preflight.trading_plan_briefing_service import generate_trading_plan_briefing_report


DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "test"
_VALID_SOURCE_LANES = ("real", "paper", "backfill", "replay")


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="认知层安全 smoke：默认只写 runtime_data/test/*，不覆盖正式 latest"
    )
    parser.add_argument(
        "--as-of-date",
        default="",
        help="显式指定 YYYY-MM-DD；不传则按计划目录自动解析最新日期",
    )
    parser.add_argument(
        "--plan-root",
        default="reports/trader_plans",
        help="交易计划根目录（默认：reports/trader_plans）",
    )
    parser.add_argument(
        "--output-root",
        default=str(DEFAULT_OUTPUT_ROOT),
        help="输出根目录（默认：runtime_data/test）",
    )
    parser.add_argument(
        "--skip-regime",
        action="store_true",
        help="跳过相似环境产物，仅生成 review/memory/quality/brief",
    )
    parser.add_argument(
        "--skip-brief",
        action="store_true",
        help="跳过简报产物，仅生成 review/memory/quality",
    )
    parser.add_argument(
        "--source-lane",
        choices=_VALID_SOURCE_LANES,
        default="real",
        help="生成测试态 review_case_pack 时使用的来源层（默认：real）",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    output_root = Path(args.output_root)
    as_of_date = str(args.as_of_date or "").strip() or None
    plan_root = str(args.plan_root)

    outputs: list[tuple[str, str, str]] = []

    if not bool(args.skip_regime):
        regime = generate_market_env_regime_similarity_report(
            as_of_date=as_of_date,
            write=True,
            output_root=output_root,
        )
        outputs.append(
            (
                "market_env_regime_similarity",
                str(regime.get("status") or "unknown"),
                (output_root / "market_env_regime_similarity_last.json").as_posix(),
            )
        )

    case_pack = generate_review_case_pack_report(
        as_of_date=as_of_date,
        write=True,
        plan_root=plan_root,
        output_root=output_root,
        source_lane=str(args.source_lane),
    )
    outputs.append(
        (
            "review_case_pack",
            str(case_pack.get("status") or "unknown"),
            (output_root / "review" / "review_case_pack_last.json").as_posix(),
        )
    )

    review_memory = generate_review_memory_report(
        as_of_date=as_of_date,
        write=True,
        output_root=output_root,
    )
    outputs.append(
        (
            "review_memory",
            str(review_memory.get("status") or "unknown"),
            (output_root / "review" / "review_memory_last.json").as_posix(),
        )
    )

    strategy_quality = generate_strategy_quality_report(
        as_of_date=as_of_date,
        write=True,
        output_root=output_root,
    )
    outputs.append(
        (
            "strategy_quality",
            str(strategy_quality.get("status") or "unknown"),
            (output_root / "review" / "strategy_quality_last.json").as_posix(),
        )
    )

    if not bool(args.skip_brief):
        brief = generate_trading_plan_briefing_report(
            as_of_date=as_of_date,
            write=True,
            plan_root=plan_root,
            output_root=output_root,
        )
        outputs.append(
            (
                "trading_plan_brief",
                str(brief.get("status") or "unknown"),
                (output_root / "trading_plan_brief_last.json").as_posix(),
            )
        )

    resolved_as_of = ""
    for payload in (case_pack, review_memory, strategy_quality):
        value = str(payload.get("as_of_date") or "")
        if value:
            resolved_as_of = value
            break
    if not resolved_as_of and isinstance(case_pack.get("case_meta"), dict):
        resolved_as_of = str(case_pack["case_meta"].get("as_of_date") or "")

    print("cognitive_review_smoke ok")
    print(f"as_of_date {resolved_as_of or 'unknown'}")
    print(f"output_root {output_root.as_posix()}")
    print("说明 reads=formal_ssot writes=runtime_data/test")
    print("note 当前产物只用于临时验证 / 新窗口分析，不得冒充正式财富")
    print(f"source_lane {args.source_lane}")
    if str(args.source_lane) in {"backfill", "replay"}:
        print("note 该轮样本属于研究候选，不得直接冒充正式经验")
    for name, status, path in outputs:
        print(f"{name} status={status} wrote={path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
