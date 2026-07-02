#!/usr/bin/env python3
"""
文件路径：tools/write_d2_action_pair_closure_report.py
文件名：write_d2_action_pair_closure_report.py
文件职责：
- 从 `tools/dev/run_d2_action_tuning_stable_explorer_pair.sh` 产物目录中读取 batch / offline_eval / promotion_evidence 快照，
  生成一份固定格式的 D2-action 收口报告；
- 目标是把“今晚 4 组正式对照到底有没有更值钱”收成统一模板，避免每次人工翻多份 JSON。

设计约束：
- facts-only：只读运行产物，不改生产 SSOT。
- 默认输出到 pair 目录内的 `closure_report.md`，可重复生成覆盖。
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def _read_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"expected dict json: {path}")
    return obj


def _safe_get(d: object, *keys: str) -> object:
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float | str):
        try:
            return float(value)
        except (TypeError, ValueError, OverflowError):
            return None
    return None


def _fmt_float(v: object, nd: int = 6) -> str:
    value = _as_float(v)
    if value is None:
        return "-"
    return f"{value:.{nd}f}"


def _fmt_pct(v: object, nd: int = 1) -> str:
    value = _as_float(v)
    if value is None:
        return "-"
    return f"{value * 100.0:.{nd}f}%"


def _fmt_bool(v: object) -> str:
    if v is True:
        return "True"
    if v is False:
        return "False"
    return "-"


def _load_state_env(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip()] = value.strip()
    return out


@dataclass(frozen=True)
class PairLabelFacts:
    label: str
    trader: str
    batch_id: str
    run_id: str
    quality_gate: str
    evidence_gate: str
    optimization_lane: str
    optimization_pack_id: str
    compare_baseline_run_id: str
    compare_baseline_source: str
    selection_reuse_run_id: str
    selection_reuse_required: str
    selection_reuse_summary_line: str
    prof: str
    net0: str
    net5: str
    mdd: str
    sharpe_like: str
    action_summary: str
    lower_edge: str
    upper_edge: str
    middle_rate: str
    preferred_horizon: str
    eval_total_return: str
    eval_mdd: str
    eval_win_rate: str
    eval_profit_factor: str
    eval_sharpe: str
    eval_trade_count: str
    eval_turnover: str
    eval_fees_total: str
    promotion_reason: str


def _extract_batch_facts(pair_dir: Path, label: str, trader: str, batch_id: str) -> dict[str, str]:
    p = Path("runtime_data/tmp/rl_training_batch") / f"{batch_id}.json"
    obj = _read_json(p)
    result = _safe_get(obj, "results_by_trader_type", trader, "result")
    result = result if isinstance(result, dict) else {}
    manifest_path = Path(str(result.get("manifest_path") or ""))
    meta: dict[str, Any] = {}
    if manifest_path.exists():
        try:
            manifest = _read_json(manifest_path)
            meta = _as_dict(manifest.get("metadata"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            meta = {}
    evalm = _safe_get(result, "metrics", "eval")
    evalm = evalm if isinstance(evalm, dict) else {}
    ad = _as_dict(evalm.get("action_diagnostics"))
    action_space_summary = _as_dict(ad.get("action_space_summary"))
    return {
        "run_id": str(result.get("run_id") or "-"),
        "quality_gate": _fmt_bool(result.get("quality_gate_passed")),
        "evidence_gate": _fmt_bool(_safe_get(result, "evidence_gate", "passed")),
        "optimization_lane": str(meta.get("optimization_lane") or "-"),
        "optimization_pack_id": str(meta.get("optimization_pack_id") or "-"),
        "compare_baseline_run_id": str(meta.get("compare_baseline_run_id") or "-"),
        "compare_baseline_source": str(meta.get("compare_baseline_source") or "-"),
        "selection_reuse_run_id": str(meta.get("selection_reuse_run_id") or "-"),
        "selection_reuse_required": _fmt_bool(meta.get("selection_reuse_required")),
        "selection_reuse_summary_line": str(meta.get("selection_reuse_summary_line") or "-"),
        "prof": _fmt_float(evalm.get("profitability_mean")),
        "net0": _fmt_float(_safe_get(evalm, "profitability_after_fee_estimate", "rate_only_min0")),
        "net5": _fmt_float(_safe_get(evalm, "profitability_after_fee_estimate", "realistic_with_min_commission")),
        "mdd": _fmt_float(evalm.get("max_drawdown_mean")),
        "sharpe_like": _fmt_float(evalm.get("risk_adjusted_return_mean")),
        "action_summary": str(action_space_summary.get("summary_line") or "-"),
        "lower_edge": _fmt_pct(action_space_summary.get("lower_boundary_hit_rate")),
        "upper_edge": _fmt_pct(action_space_summary.get("upper_boundary_hit_rate")),
        "middle_rate": _fmt_pct(action_space_summary.get("non_boundary_rate")),
    }


def _extract_eval_facts(pair_dir: Path, label: str, trader: str) -> dict[str, str]:
    offline_path = pair_dir / f"{label}.offline_eval_last.json"
    promotion_path = pair_dir / f"{label}.promotion_evidence_last.json"
    preferred_horizon = "60"
    promotion_reason = "-"

    if promotion_path.exists():
        pobj = _read_json(promotion_path)
        preferred_horizon = str(_safe_get(pobj, "inputs", "preferred_horizon") or "60")
        rows = _as_list(pobj.get("rows"))
        for row in rows:
            if isinstance(row, dict) and str(row.get("trader_type") or "") == trader:
                promotion_reason = str(row.get("reason") or "-")
                break

    eval_total_return = "-"
    eval_mdd = "-"
    eval_win_rate = "-"
    eval_profit_factor = "-"
    eval_sharpe = "-"
    eval_trade_count = "-"
    eval_turnover = "-"
    eval_fees_total = "-"

    if offline_path.exists():
        oobj = _read_json(offline_path)
        result_key = f"{trader}__{preferred_horizon}"
        node = _safe_get(oobj, "results", result_key, "candidate")
        node = node if isinstance(node, dict) else {}
        metrics = _as_dict(node.get("metrics"))
        exec_diag = _as_dict(node.get("execution_diagnostics"))
        cost = _as_dict(exec_diag.get("cost"))
        eval_total_return = _fmt_float(metrics.get("total_return"))
        eval_mdd = _fmt_float(metrics.get("max_drawdown"))
        eval_win_rate = _fmt_float(metrics.get("win_rate"))
        eval_profit_factor = _fmt_float(metrics.get("profit_factor"))
        eval_sharpe = _fmt_float(metrics.get("sharpe_ratio"))
        eval_trade_count = str(metrics.get("trade_count") or "-")
        eval_turnover = _fmt_float(cost.get("turnover"))
        eval_fees_total = _fmt_float(cost.get("fees_total"))

    return {
        "preferred_horizon": preferred_horizon,
        "eval_total_return": eval_total_return,
        "eval_mdd": eval_mdd,
        "eval_win_rate": eval_win_rate,
        "eval_profit_factor": eval_profit_factor,
        "eval_sharpe": eval_sharpe,
        "eval_trade_count": eval_trade_count,
        "eval_turnover": eval_turnover,
        "eval_fees_total": eval_fees_total,
        "promotion_reason": promotion_reason,
    }


def _collect_pair_facts(pair_dir: Path) -> list[PairLabelFacts]:
    state = _load_state_env(pair_dir / "state.env")
    labels = [
        ("stable_control", "stable"),
        ("stable_tune", "stable"),
        ("explorer_control", "explorer"),
        ("explorer_tune", "explorer"),
    ]
    out: list[PairLabelFacts] = []
    for label, trader in labels:
        batch_id = state.get(f"{label}_batch_id", "-")
        batch = _extract_batch_facts(pair_dir, label, trader, batch_id) if batch_id != "-" else {
            "run_id": "-",
            "quality_gate": "-",
            "evidence_gate": "-",
            "optimization_lane": "-",
            "optimization_pack_id": "-",
            "compare_baseline_run_id": "-",
            "compare_baseline_source": "-",
            "selection_reuse_run_id": "-",
            "selection_reuse_required": "-",
            "selection_reuse_summary_line": "-",
            "prof": "-",
            "net0": "-",
            "net5": "-",
            "mdd": "-",
            "sharpe_like": "-",
            "action_summary": "-",
            "lower_edge": "-",
            "upper_edge": "-",
            "middle_rate": "-",
        }
        evalf = _extract_eval_facts(pair_dir, label, trader)
        out.append(
            PairLabelFacts(
                label=label,
                trader=trader,
                batch_id=batch_id,
                run_id=batch["run_id"],
                quality_gate=batch["quality_gate"],
                evidence_gate=batch["evidence_gate"],
                optimization_lane=batch["optimization_lane"],
                optimization_pack_id=batch["optimization_pack_id"],
                compare_baseline_run_id=batch["compare_baseline_run_id"],
                compare_baseline_source=batch["compare_baseline_source"],
                selection_reuse_run_id=batch["selection_reuse_run_id"],
                selection_reuse_required=batch["selection_reuse_required"],
                selection_reuse_summary_line=batch["selection_reuse_summary_line"],
                prof=batch["prof"],
                net0=batch["net0"],
                net5=batch["net5"],
                mdd=batch["mdd"],
                sharpe_like=batch["sharpe_like"],
                action_summary=batch["action_summary"],
                lower_edge=batch["lower_edge"],
                upper_edge=batch["upper_edge"],
                middle_rate=batch["middle_rate"],
                preferred_horizon=evalf["preferred_horizon"],
                eval_total_return=evalf["eval_total_return"],
                eval_mdd=evalf["eval_mdd"],
                eval_win_rate=evalf["eval_win_rate"],
                eval_profit_factor=evalf["eval_profit_factor"],
                eval_sharpe=evalf["eval_sharpe"],
                eval_trade_count=evalf["eval_trade_count"],
                eval_turnover=evalf["eval_turnover"],
                eval_fees_total=evalf["eval_fees_total"],
                promotion_reason=evalf["promotion_reason"],
            )
        )
    return out


def _pair_block(label: str, control: PairLabelFacts, tune: PairLabelFacts) -> str:
    formal_identity_line = (
        f"- 正式身份证：control `lane={control.optimization_lane}` / `pack={control.optimization_pack_id}` / "
        f"`baseline={control.compare_baseline_run_id}` / `baseline_source={control.compare_baseline_source}`；"
        f"tune `lane={tune.optimization_lane}` / `pack={tune.optimization_pack_id}` / "
        f"`baseline={tune.compare_baseline_run_id}` / `baseline_source={tune.compare_baseline_source}`"
    )
    selection_reuse_line = (
        f"- 同池对照：control `{control.selection_reuse_summary_line}` / "
        f"`required={control.selection_reuse_required}`；"
        f"tune `{tune.selection_reuse_summary_line}` / `required={tune.selection_reuse_required}`"
    )
    training_summary_line = (
        f"- 训练摘要对照：control `net5={control.net5}` / `mdd={control.mdd}` / "
        f"`中间仓位占比={control.middle_rate}`；"
        f"tune `net5={tune.net5}` / `mdd={tune.mdd}` / `中间仓位占比={tune.middle_rate}`"
    )
    formal_board_line = (
        f"- 正式读板对照（preferred_horizon={control.preferred_horizon}）："
        f"control `ret={control.eval_total_return}` / `mdd={control.eval_mdd}` / "
        f"`win_rate={control.eval_win_rate}` / `profit_factor={control.eval_profit_factor}` / "
        f"`sharpe={control.eval_sharpe}` / `fees_total={control.eval_fees_total}`；"
        f"tune `ret={tune.eval_total_return}` / `mdd={tune.eval_mdd}` / "
        f"`win_rate={tune.eval_win_rate}` / `profit_factor={tune.eval_profit_factor}` / "
        f"`sharpe={tune.eval_sharpe}` / `fees_total={tune.eval_fees_total}`"
    )
    return "\n".join(
        [
            f"## {label}",
            "",
            f"- 控制组：`{control.label}`｜batch=`{control.batch_id}`｜run=`{control.run_id}`｜质量门=`{control.quality_gate}`｜证据门=`{control.evidence_gate}`",
            f"- 调优组：`{tune.label}`｜batch=`{tune.batch_id}`｜run=`{tune.run_id}`｜质量门=`{tune.quality_gate}`｜证据门=`{tune.evidence_gate}`",
            formal_identity_line,
            selection_reuse_line,
            training_summary_line,
            formal_board_line,
            f"- 动作空间读板：control `{control.action_summary}`；tune `{tune.action_summary}`",
            f"- 正式晋升短因子：control `{control.promotion_reason}`；tune `{tune.promotion_reason}`",
            "- 人工结论栏：",
            "  - 是否更值钱：`待填写`",
            "  - 是否更稳：`待填写`",
            "  - 是否继续升默认：`待填写`",
            "",
        ]
    )


def build_report(pair_dir: Path) -> str:
    facts = _collect_pair_facts(pair_dir)
    mapping = {fact.label: fact for fact in facts}
    lines = [
        "<!--",
        f"文件路径：{(pair_dir / 'closure_report.md').as_posix()}",
        "文件名：closure_report.md",
        "文件职责：记录 stable/explorer 4 组正式对照的固定收口模板与本轮事实摘要",
        "-->",
        "",
        "# D2-action stable / explorer 正式收口报告",
        "",
        "## 先看结论",
        "",
        "- 我们想做什么：回答 `stable / explorer` 在不改 reward 目标的前提下，纯算法调优能不能让连续动作模型更值钱。",
        "- 为什么做：如果同一套赚钱目标下，只靠学法优化就能改善扣费后收益或回撤，说明当前更该先优化 RL 怎么学，而不是急着加规则或改奖励。",
        "- 做完如何判断有没有用：只看正式 `offline_eval`、手续费、回撤、胜率、`promotion_evidence` 原因短句，以及动作空间是否更自然使用中间仓位。",
        "",
        "## 路径",
        "",
        f"- pair_dir：`{pair_dir.as_posix()}`",
        f"- state：`{(pair_dir / 'state.env').as_posix()}`",
        f"- log：`{(pair_dir / 'pair.log').as_posix()}`",
        f"- summary：`{(pair_dir / 'summary.txt').as_posix()}`",
        "",
        _pair_block("stable", mapping["stable_control"], mapping["stable_tune"]),
        _pair_block("explorer", mapping["explorer_control"], mapping["explorer_tune"]),
        "## 最后判定（人工填写）",
        "",
        "- 推荐结论：`待填写`",
        "- 升默认建议：`待填写`",
        "- 下一步：`待填写`",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pair-dir", type=str, required=True, help="pair-run output dir, e.g. runtime_data/tmp/d2_action_tuning_pair_xxx")
    args = ap.parse_args()

    pair_dir = Path(args.pair_dir)
    report = build_report(pair_dir)
    out = pair_dir / "closure_report.md"
    out.write_text(report, encoding="utf-8")
    print(out.as_posix())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
