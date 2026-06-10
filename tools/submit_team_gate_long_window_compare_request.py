"""
文件路径：tools/submit_team_gate_long_window_compare_request.py
文件名：submit_team_gate_long_window_compare_request.py
文件职责：提交 Team Gate 长窗 apply/off 对照任务请求到 canonical inbox，供 scheduler 容器消费。

我们想做什么（目标）：
- 给运维/新人一个稳定、易用的统一提交入口，避免继续直接把旧 wrapper 当成唯一入口。

为什么要做（贴近炒股赚钱）：
- 长窗对照用于判断 Team Gate apply 是否值得上线；入口越统一，结论越不容易被脚本分叉误导。

做完如何判断有没有用（验收）：
- 执行脚本后，`runtime_data/task_requests/inbox/` 下会出现一份 `team_gate_long_window_compare` 请求 JSON。

模式说明（给新人/新窗口，避免误用）：
- `full_research`：完整长窗研究；适合回答“要不要把某个重大机制升级到发布级”。
- `decision_fast`：轻量决策；适合回答“当前这版实现还值不值得继续投入时间去做赚钱优化”。
- `summary_only`：阶段汇总；适合重 run 太慢时，先看当前 sandbox 已经跑出了什么，不再继续等完整重报告。

常用参数：
- `--resume`：已有阶段产物时优先续跑，减少重复耗时。
- `--reuse-existing-artifacts`：优先复用 sandbox 现有产物，避免重复生成。
- `--stop-after-stage`：跑到某个阶段就停，适合 fix-rl-2 当前只需要轻量读板时使用。

边界提醒：
- 这只是长窗研究/治理任务入口，不是正式交易计划生成入口，也不会直接改生产配置。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from zservices.jobs.data_update_scheduler.task_request_inbox import TaskRequestPaths, submit_task_request

PRESET_OPPORTUNISTIC_HELD_ADD_C2 = "opportunistic_held_add_c2"
DEFAULT_TRADERS_CSV = "stable,trend,opportunistic,explorer"
ALLOWED_MODES = {"full_research", "decision_fast", "summary_only"}


def _resolve_cli_trader_types(*, traders_csv: str | None, preset: str | None) -> list[str] | None:
    raw = str(traders_csv or "").strip()
    preset_key = str(preset or "").strip().lower()
    if preset_key and raw == DEFAULT_TRADERS_CSV:
        return None
    traders = [x.strip() for x in raw.split(",") if x.strip()]
    if traders:
        return traders
    if preset_key:
        return None
    return [x.strip() for x in DEFAULT_TRADERS_CSV.split(",") if x.strip()]


def _normalize_mode(mode: str | None) -> str:
    resolved = str(mode or "full_research").strip().lower() or "full_research"
    if resolved not in ALLOWED_MODES:
        raise ValueError(f"unsupported mode: {resolved}")
    return resolved


def _estimate_runtime_hint(*, mode: str, resume: bool, reuse_existing_artifacts: bool) -> str:
    resolved_mode = _normalize_mode(mode)
    if resolved_mode == "decision_fast":
        return "预计几分钟内完成；适合先看当前值不值得继续投入。"
    if resolved_mode == "summary_only":
        return "预计几分钟内完成；适合先整理已有 sandbox 阶段结果。"
    if bool(resume or reuse_existing_artifacts):
        return "预计数小时到 1 天以上；若阶段复用命中差，仍可能接近 1–2 天。"
    return "预计 1–2 天；不要按小时级承诺。"


def _build_full_research_notice(
    *,
    reason: str,
    resume: bool,
    reuse_existing_artifacts: bool,
) -> dict[str, Any]:
    return {
        "will_start_full_research": True,
        "reason": str(reason).strip(),
        "estimated_duration": _estimate_runtime_hint(
            mode="full_research",
            resume=bool(resume),
            reuse_existing_artifacts=bool(reuse_existing_artifacts),
        ),
        "recommended_alternative": "若当前只是验证 D0 能力或先看值不值得继续，请优先改用 decision_fast / summary_only。",
    }


def _validate_full_research_requirements(
    *,
    mode: str | None,
    resume: bool,
    reuse_existing_artifacts: bool,
    full_research_reason: str | None,
    confirm_full_research: bool,
) -> tuple[str, dict[str, Any] | None]:
    resolved_mode = _normalize_mode(mode)
    if resolved_mode != "full_research":
        return resolved_mode, None
    reason = str(full_research_reason or "").strip()
    if not reason:
        raise ValueError(
            "full_research 属于重型研究；启动前必须先说明启动原因（--full-research-reason）。"
        )
    if not bool(confirm_full_research):
        raise ValueError(
            "full_research 属于重型研究；已要求先告诉用户启动原因和预估时间，请显式传入 --confirm-full-research。"
        )
    return resolved_mode, _build_full_research_notice(
        reason=reason,
        resume=bool(resume),
        reuse_existing_artifacts=bool(reuse_existing_artifacts),
    )


def _resolve_team_gate_long_window_compare_preset(
    *,
    preset: str | None,
    trader_types: list[str] | None,
    source: str,
) -> tuple[list[str] | None, str]:
    preset_key = str(preset or "").strip().lower()
    if not preset_key:
        return trader_types, str(source)
    if preset_key != PRESET_OPPORTUNISTIC_HELD_ADD_C2:
        raise ValueError(f"unsupported preset: {preset}")

    resolved = [str(x).strip().lower() for x in (trader_types or []) if str(x).strip()]
    if resolved and resolved != ["opportunistic"]:
        raise ValueError("preset opportunistic_held_add_c2 仅允许 trader_types=opportunistic")
    resolved_source = str(source or "").strip() or "cli:team_gate_long_window_compare"
    if resolved_source == "cli:team_gate_long_window_compare":
        resolved_source = "cli:team_gate_long_window_compare:opportunistic_held_add_c2"
    return ["opportunistic"], resolved_source


def submit_team_gate_long_window_compare_request(
    *,
    sandbox_root: str,
    months: int = 18,
    end_date: str | None = None,
    update_every_trading_days: int = 5,
    warmup_trading_days: int = 60,
    trader_types: list[str] | None = None,
    mode: str = "full_research",
    resume: bool = False,
    reuse_existing_artifacts: bool = False,
    stop_after_stage: str | None = None,
    source: str = "cli:team_gate_long_window_compare",
    base_dir: str = "runtime_data/task_requests",
    preset: str | None = None,
    full_research_reason: str | None = None,
    confirm_full_research: bool = False,
) -> dict[str, Any]:
    resolved_trader_types, resolved_source = _resolve_team_gate_long_window_compare_preset(
        preset=preset,
        trader_types=trader_types,
        source=source,
    )
    resolved_mode, heavy_notice = _validate_full_research_requirements(
        mode=mode,
        resume=bool(resume),
        reuse_existing_artifacts=bool(reuse_existing_artifacts),
        full_research_reason=full_research_reason,
        confirm_full_research=bool(confirm_full_research),
    )
    effective_resume = bool(resume)
    effective_reuse_existing_artifacts = bool(reuse_existing_artifacts)
    if str(resolved_mode) == "full_research":
        effective_resume = True
        effective_reuse_existing_artifacts = True

    payload: dict[str, Any] = {
        "sandbox_root": str(sandbox_root),
        "months": int(months),
        "update_every_trading_days": int(update_every_trading_days),
        "warmup_trading_days": int(warmup_trading_days),
        "mode": str(resolved_mode),
        "resume": bool(effective_resume),
        "reuse_existing_artifacts": bool(effective_reuse_existing_artifacts),
    }
    if isinstance(heavy_notice, dict):
        payload["full_research_reason"] = str(heavy_notice.get("reason") or "")
        payload["estimated_duration_hint"] = str(heavy_notice.get("estimated_duration") or "")
        payload["operator_acknowledged_heavy_run"] = True
    if end_date is not None and str(end_date).strip():
        payload["end_date"] = str(end_date).strip()
    if stop_after_stage is not None and str(stop_after_stage).strip():
        payload["stop_after_stage"] = str(stop_after_stage).strip()
    if preset is not None and str(preset).strip():
        payload["request_purpose"] = str(preset).strip()
        payload["request_preset"] = str(preset).strip()
    traders = [str(x).strip() for x in (resolved_trader_types or []) if str(x).strip()]
    if traders:
        payload["trader_types"] = traders

    return submit_task_request(
        request_type="team_gate_long_window_compare",
        payload=payload,
        source=str(resolved_source),
        paths=TaskRequestPaths(base_dir=Path(str(base_dir))),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sandbox-root", required=True, help="sandbox 输出根目录（建议独立 run 目录）")
    parser.add_argument("--months", type=int, default=18)
    parser.add_argument("--end-date", default=None, help="YYYY-MM-DD；默认由 service 自行解析本地最大交易日")
    parser.add_argument("--update-every-trading-days", type=int, default=5)
    parser.add_argument("--warmup-trading-days", type=int, default=60)
    parser.add_argument("--traders", default=DEFAULT_TRADERS_CSV)
    parser.add_argument("--preset", default=None, help="预设：opportunistic_held_add_c2（自动聚焦机会席位 held_add C2 长窗证据）")
    parser.add_argument("--mode", default="full_research", help="模式：full_research / decision_fast / summary_only")
    parser.add_argument("--resume", action="store_true", help="若存在可复用阶段产物则优先续跑")
    parser.add_argument("--reuse-existing-artifacts", action="store_true", help="优先复用已有 sandbox 产物，减少重算")
    parser.add_argument("--stop-after-stage", default=None, help="跑到某阶段就停并输出 partial summary")
    parser.add_argument("--full-research-reason", default=None, help="仅 full_research 必填：告诉用户为什么要启动这次重型研究")
    parser.add_argument("--confirm-full-research", action="store_true", help="仅 full_research 必填：确认已向用户说明启动原因和预估时间")
    parser.add_argument("--source", default="cli:team_gate_long_window_compare")
    parser.add_argument("--task-request-base-dir", default="runtime_data/task_requests")
    args = parser.parse_args()

    traders = _resolve_cli_trader_types(traders_csv=str(args.traders), preset=str(args.preset) if args.preset else None)
    resolved_mode, heavy_notice = _validate_full_research_requirements(
        mode=str(args.mode),
        resume=bool(args.resume),
        reuse_existing_artifacts=bool(args.reuse_existing_artifacts),
        full_research_reason=str(args.full_research_reason) if args.full_research_reason else None,
        confirm_full_research=bool(args.confirm_full_research),
    )
    if isinstance(heavy_notice, dict):
        print(
            json.dumps({"full_research_notice": heavy_notice}, ensure_ascii=False, indent=2),
            file=sys.stderr,
        )
    req = submit_team_gate_long_window_compare_request(
        sandbox_root=str(args.sandbox_root),
        months=int(args.months),
        end_date=str(args.end_date) if args.end_date else None,
        update_every_trading_days=int(args.update_every_trading_days),
        warmup_trading_days=int(args.warmup_trading_days),
        trader_types=traders,
        mode=str(resolved_mode),
        resume=bool(args.resume),
        reuse_existing_artifacts=bool(args.reuse_existing_artifacts),
        stop_after_stage=str(args.stop_after_stage) if args.stop_after_stage else None,
        source=str(args.source),
        base_dir=str(args.task_request_base_dir),
        preset=str(args.preset) if args.preset else None,
        full_research_reason=str(args.full_research_reason) if args.full_research_reason else None,
        confirm_full_research=bool(args.confirm_full_research),
    )
    print(json.dumps(req, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
