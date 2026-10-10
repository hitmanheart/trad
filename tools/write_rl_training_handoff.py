#!/usr/bin/env python3
"""
文件路径：tools/write_rl_training_handoff.py
文件名：write_rl_training_handoff.py
文件职责：
- 生成一份“交接模板”（人话：把最新一轮 RL batch 的关键证据/路径/结论写成固定格式的 MD），
  用于换窗口/换 AI/断电后快速接手，不再靠口头记忆。

设计约束：
- facts-only：只读 `runtime_data/` 与 `runtime_data/tmp/`，不触网、不改业务语义、不写生产 SSOT。
- 只写 `runtime_data/tmp/rl_training_handoff/`（运行期产物，可删可重建）。
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from tools.rl_evaluation_p1_facts import build_rl_evaluation_p1_facts
from zservices.training.rl_training_runtime_schedule import resolve_canonical_repeat_result


def _read_json(path: Path) -> dict[str, object]:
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


def _as_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _as_int(value: object, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, (str, int, float)):
        return int(value)
    return default


def _host_path_from_container_path(s: str) -> Path:
    p = str(s or "").strip()
    if p.startswith("/app/"):
        p = p[len("/app/") :]
    return Path(p)


def _resolve_existing_path(path_s: str) -> Path | None:
    raw = str(path_s or "").strip()
    if not raw:
        return None
    candidates = [Path(raw), _host_path_from_container_path(raw)]
    seen: set[str] = set()
    for candidate in candidates:
        normalized = candidate.as_posix()
        if normalized in seen:
            continue
        seen.add(normalized)
        try:
            if candidate.exists():
                return candidate
        except OSError:
            continue
    return None


def _fmt_float(v: object, nd: int = 6) -> str:
    try:
        if v is None:
            return "-"
        if not isinstance(v, (str, int, float)):
            return "-"
        return f"{float(v):.{nd}f}"
    except (TypeError, ValueError, OverflowError):
        return "-"


def _fmt_int(v: object) -> str:
    try:
        if v is None:
            return "-"
        if not isinstance(v, (str, int, float)):
            return "-"
        return str(int(v))
    except (TypeError, ValueError, OverflowError):
        return "-"


def _humanize_feature_set_id(feature_set_id: object) -> str:
    raw = str(feature_set_id or "").strip()
    if not raw:
        return ""
    bits = raw.split("__")
    if not bits:
        return raw
    label_parts: list[str] = [bits[0]]
    named_counts: dict[str, str] = {}
    for bit in bits[1:]:
        s = str(bit or "").strip()
        if not s:
            continue
        for prefix in ("tech", "fund", "sector", "cyq", "portfolio"):
            if s.startswith(prefix):
                named_counts[prefix] = s[len(prefix):]
                break
    if named_counts.get("sector") is not None:
        label_parts.append(f"板块{named_counts.get('sector')}")
    if named_counts.get("cyq") is not None:
        label_parts.append(f"筹码{named_counts.get('cyq')}")
    if named_counts.get("portfolio") is not None:
        label_parts.append(f"仓位{named_counts.get('portfolio')}")
    return " / ".join([str(x) for x in label_parts if str(x)])


def _build_observation_summary(
    *,
    observation_schema_version: object,
    feature_set_id: object,
    latest_complete_trade_date: object,
    latest_date_based_complete_trade_date: object = None,
    observation_latest_complete_trade_date_resolution_status: object = None,
    observation_cyq_suspend_exempt_symbol_count: object = None,
    observation_cyq_suspend_exempt_symbols_sample: object = None,
) -> str:
    schema = str(observation_schema_version or "").strip()
    feature_set = str(feature_set_id or "").strip()
    latest_trade_date = str(latest_complete_trade_date or "").strip()
    if not schema and not feature_set:
        return "-"
    feature_label = _humanize_feature_set_id(feature_set) if feature_set else ""
    if schema and feature_label:
        summary = f"输入配方={schema}（{feature_label}）"
    elif schema:
        summary = f"输入配方={schema}"
    else:
        summary = f"输入配方={feature_label}"
    if latest_trade_date:
        summary += f"｜齐日={latest_trade_date}"
    latest_date_based_trade_date = str(latest_date_based_complete_trade_date or "").strip()
    resolution_status = str(observation_latest_complete_trade_date_resolution_status or "").strip().lower()
    suspend_exempt_count = _as_int(observation_cyq_suspend_exempt_symbol_count or 0)
    suspend_exempt_sample = [
        str(x).strip()
        for x in _as_list(observation_cyq_suspend_exempt_symbols_sample)
        if str(x).strip()
    ]
    notes: list[str] = []
    if latest_trade_date and latest_date_based_trade_date and latest_trade_date != latest_date_based_trade_date:
        notes.append(f"日期快照齐日={latest_date_based_trade_date}")
        notes.append(f"筹码对齐后回退到={latest_trade_date}")
    if suspend_exempt_count > 0 and resolution_status in {"", "exact_date_based_with_suspend_exemption", "exact_date_based"}:
        note = f"停牌豁免={suspend_exempt_count}只"
        if suspend_exempt_sample:
            note += f"（样本={','.join(suspend_exempt_sample[:3])}）"
        notes.append(note)
    if notes:
        summary += "｜" + "；".join(notes)
    return summary


def _load_manifest_for_handoff(manifest_path: str) -> dict[str, object]:
    path = _resolve_existing_path(manifest_path)
    if path is None:
        return {}
    try:
        return _read_json(path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return {}


def _load_manifest_meta_for_handoff(manifest_path: str) -> dict[str, object]:
    return _as_dict(_load_manifest_for_handoff(manifest_path).get("metadata"))


def _build_role_behavior_summary(meta: dict[str, object]) -> tuple[str, str, str, str, str]:
    if not isinstance(meta, dict) or not meta:
        return "-", "-", "-", "-", "-"
    role = str(meta.get("role_contract_version") or "-").strip() or "-"
    role_identity = str(meta.get("role_identity") or "-").strip() or "-"
    role_source = str(meta.get("role_source") or "-").strip() or "-"
    style_card = str(meta.get("role_profit_style_summary_line") or "-").strip() or "-"
    style = _as_dict(meta.get("style_divergence_report"))
    own = _as_dict(style.get("own_metrics"))
    behavior = str(own.get("behavior_profile_summary_line") or "-").strip() or "-"
    gate = _as_dict(meta.get("research_divergence_gate"))
    if not gate:
        gate = _as_dict(style.get("research_gate"))
    gate_status = str(gate.get("status") or "").strip()
    gate_label = {
        "pass": "研究门禁=通过",
        "review_required": "研究门禁=需复核",
        "restricted_independent_alpha_claim": "研究门禁=限制独立腿宣称",
    }.get(gate_status, "")
    if gate_label and behavior == "-":
        behavior = gate_label
    elif gate_label:
        behavior = f"{gate_label}｜{behavior}"
    return role, role_identity, style_card, role_source, behavior


def _build_market_env_summary(meta: dict[str, object]) -> str:
    if not isinstance(meta, dict):
        return "unknown"
    market_node = _as_dict(meta.get("market_env_features"))
    enabled_effective = bool(market_node.get("enabled_effective"))
    if not enabled_effective:
        return "未启用"
    preflight = _as_dict(market_node.get("preflight"))
    ready = bool(preflight.get("ready"))
    model_version_id = str(meta.get("market_env_model_version_id") or preflight.get("model_version_id") or "-")
    trade_date_max = str(meta.get("market_env_daily_facts_trade_date_max") or preflight.get("cache_trade_date_max") or "-")
    feature_profile = str(meta.get("market_env_feature_profile") or preflight.get("feature_profile") or "-")
    feature_count = _as_int(meta.get("market_env_feature_count") or preflight.get("feature_count") or 0)
    source = "daily_facts" if ready else str(preflight.get("effective_source") or preflight.get("status") or "degraded")
    return f"{'ready' if ready else 'degraded'}｜v={model_version_id}｜date={trade_date_max}｜profile={feature_profile}/{feature_count}｜src={source}"


def _build_sector_env_summary(meta: dict[str, object]) -> str:
    if not isinstance(meta, dict):
        return "unknown"
    sector_node = _as_dict(meta.get("sector_features"))
    enabled_effective = bool(sector_node.get("enabled_effective"))
    if not enabled_effective:
        return "未启用"
    ready = bool(meta.get("sector_env_calibration_ready"))
    model_version_id = str(meta.get("sector_env_model_version_id") or "-")
    source = str(meta.get("sector_env_calibration_source") or "-")
    status = "ready" if ready else str(meta.get("sector_env_calibration_status") or "default")
    return f"{status}｜v={model_version_id}｜src={source}"


def _build_fundamental_runtime_summary(meta: dict[str, object]) -> str:
    if not isinstance(meta, dict):
        return "unknown"
    node = _as_dict(meta.get("fundamental"))
    if not node:
        enabled = bool(meta.get("enable_fundamental"))
        return f"req={1 if enabled else 0} eff={1 if enabled else 0}"
    req = bool(node.get("enabled_requested"))
    eff = bool(node.get("enabled_effective"))
    mode = str(node.get("mode") or "disabled_by_request").strip() or "disabled_by_request"
    boundary = str(node.get("compatibility_boundary") or "-").strip() or "-"
    dep = str(node.get("formal_mainline_dependency") or "-").strip() or "-"
    src = str(node.get("analyzer_source") or "-").strip() or "-"
    return (
        f"req={1 if req else 0}"
        f" eff={1 if eff else 0}"
        f" mode={mode}"
        f" boundary={boundary}"
        f" dep={dep}"
        f" src={src}"
    )


def _build_registry_write_gate_summary(meta: dict[str, object]) -> str:
    if not isinstance(meta, dict):
        return "-"
    gate = _as_dict(meta.get("registry_write_gate"))
    promotion = _as_dict(meta.get("promotion_decision"))
    reason = str(gate.get("reason") or promotion.get("reason") or "").strip()
    compare_status = str(gate.get("compare_summary_status") or "").strip()
    allowed = gate.get("allowed")
    if allowed is True:
        return f"正式上岗门禁=放行｜compare_summary={compare_status or 'ready'}"
    if allowed is False:
        if reason == "compare_summary_not_ready":
            return f"正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary={compare_status or 'unknown'}"
        if reason == "compare_baseline_as_of_date_missing":
            current_as_of_date = str(gate.get("current_as_of_date") or "").strip()
            return (
                "正式上岗门禁=阻断｜原因=冠军对照窗口日期缺失"
                f"｜current={current_as_of_date or 'unknown'}"
            )
        if reason == "compare_baseline_as_of_date_mismatch":
            baseline_as_of_date = str(gate.get("compare_baseline_as_of_date") or "").strip()
            current_as_of_date = str(gate.get("current_as_of_date") or "").strip()
            return (
                "正式上岗门禁=阻断｜原因=冠军对照窗口不是当前交易日"
                f"｜baseline={baseline_as_of_date or 'unknown'}｜current={current_as_of_date or 'unknown'}"
            )
        return f"正式上岗门禁=阻断｜原因={reason or '未满足晋升条件'}"
    if reason == "challenger_compare_summary_not_ready":
        return f"正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary={compare_status or 'unknown'}"
    return "-"


def _build_reward_knob_audit_summary(meta: dict[str, object]) -> str:
    if not isinstance(meta, dict):
        return "-"
    audit = _as_dict(meta.get("reward_knob_influence_audit"))
    if not audit:
        return "-"
    status = str(audit.get("status") or "-").strip() or "-"
    summary_line = str(audit.get("summary_line") or "").strip()
    if not summary_line:
        return f"status={status}"
    return f"status={status}｜{summary_line}"


def _build_observation_fit_summary(meta: dict[str, object]) -> str:
    if not isinstance(meta, dict):
        return "-"
    audit = _as_dict(meta.get("role_observation_fit_audit"))
    if not audit:
        return "-"
    status = str(audit.get("status") or "-").strip() or "-"
    summary_line = str(audit.get("summary_line") or "").strip()
    if not summary_line:
        return f"status={status}"
    return f"status={status}｜{summary_line}"


def _build_new_standard_precheck_summary(meta: dict[str, object]) -> str:
    if not isinstance(meta, dict):
        return "-"
    if not bool(meta.get("new_standard_precheck")):
        return "-"
    summary_line = str(meta.get("new_standard_precheck_summary_line") or "").strip()
    source = str(meta.get("new_standard_precheck_source") or "").strip()
    parts = ["status=on"]
    if summary_line:
        parts.append(summary_line)
    if source:
        parts.append(f"source={source}")
    return "｜".join(parts)


def _build_execution_friction_summary(meta: dict[str, object]) -> str:
    if not isinstance(meta, dict):
        return "-"
    summary = _as_dict(meta.get("execution_friction_summary"))
    if not summary:
        return "-"
    status = str(summary.get("status") or "-").strip() or "-"
    summary_line = str(summary.get("summary_line") or "").strip()
    if not summary_line:
        return f"status={status}"
    return f"status={status}｜{summary_line}"


def _infer_batch_duration_from_receipts(batch_id: str) -> tuple[str, str, str]:
    """
    Returns: (duration_human, start_utc, finish_utc)
    """
    bid = str(batch_id or "").strip()
    if not bid:
        return "-", "-", "-"
    d = Path("runtime_data/tmp/run_receipts")
    if not d.exists():
        return "-", "-", "-"

    start = next(iter(sorted(d.glob(f"*__run_rl_training_from_schedule__rl_training_batch__start__{bid}.json"))), None)
    finish = next(iter(sorted(d.glob(f"*__run_rl_training_from_schedule__rl_training_batch__finish__{bid}.json"))), None)
    if not start or not finish:
        return "-", "-", "-"
    try:
        start_receipt = _as_dict(_read_json(start).get("receipt"))
        finish_receipt = _as_dict(_read_json(finish).get("receipt"))
        a = start_receipt.get("written_at_utc")
        b = finish_receipt.get("written_at_utc")
        if not (isinstance(a, str) and isinstance(b, str) and a and b):
            return "-", "-", "-"
        ta = datetime.fromisoformat(a.replace("Z", "+00:00"))
        tb = datetime.fromisoformat(b.replace("Z", "+00:00"))
        sec = max(0, int((tb - ta).total_seconds()))
        m, s = divmod(sec, 60)
        h, m = divmod(m, 60)
        dur = f"{h}h{m}m{s}s" if h > 0 else f"{m}m{s}s"
        return dur, a, b
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError, AttributeError):
        return "-", "-", "-"


@dataclass(frozen=True)
class _TraderFacts:
    trader: str
    run_id: str
    repeat_digest: str
    manifest_path: str
    evidence_passed: bool | None
    eval_schema: str
    epm_n: str
    profitability: str
    sharpe_like: str
    mdd: str
    hold_rate: str
    buy_rate: str
    sell_rate: str
    executed_buy: str
    executed_sell: str
    fee_ratio_min0: str
    fee_ratio_min5: str
    env_turnover_coef: str
    env_invalid_action_penalty: str
    env_slippage_model: str
    observation_builder_id: str
    observation_summary: str
    market_env_summary: str
    sector_env_summary: str
    fundamental_runtime_summary: str
    registry_write_gate_summary: str


def _build_repeat_digest(trader_node: dict[str, object]) -> str:
    repeat_summary = _as_dict(trader_node.get("repeat_summary"))
    if not repeat_summary:
        return "-"
    return (
        f"primary#{repeat_summary.get('primary_repeat_index') or '-'}"
        f"/{repeat_summary.get('primary_repeat_selection_mode') or '-'} "
        f"latest#{repeat_summary.get('latest_repeat_index') or '-'}"
        f"/{repeat_summary.get('latest_repeat_selection_mode') or '-'} "
        f"best#{repeat_summary.get('best_repeat_index') or '-'}"
        f"/net5={_fmt_float(repeat_summary.get('best_repeat_net5'), 6)}"
    )


def _extract_trader_facts(tt: str, trader_node: dict[str, object]) -> _TraderFacts:
    result_node = _as_dict(resolve_canonical_repeat_result(batch_node=trader_node))
    run_id = str(result_node.get("run_id") or "")
    mp = str(result_node.get("manifest_path") or "")
    eg = result_node.get("evidence_gate") if isinstance(result_node.get("evidence_gate"), dict) else {}
    evp = eg.get("passed") if isinstance(eg, dict) else None

    evalm = _safe_get(result_node, "metrics", "eval")
    evalm = evalm if isinstance(evalm, dict) else {}
    schema_v = evalm.get("schema_version")
    schema_s = str(schema_v) if isinstance(schema_v, int) else "-"
    epm = evalm.get("episode_metrics")
    epm_n = str(len(epm)) if isinstance(epm, list) else "-"

    ad = _as_dict(evalm.get("action_diagnostics"))
    ar = _as_dict(ad.get("action_rates"))
    te = _as_dict(ad.get("trade_execution"))
    buy_exec = _safe_get(te, "buy", "executed")
    sell_exec = _safe_get(te, "sell", "executed")

    fees = _as_dict(evalm.get("cost_diagnostics"))
    fee_ratio = _as_dict(fees.get("estimated_fees_ratio_of_notional"))
    env_proxy = _as_dict(fees.get("env_cost_proxy"))
    meta = _load_manifest_meta_for_handoff(mp)
    observation_preflight = _as_dict(meta.get("observation_preflight"))
    observation_builder_id = str(meta.get("observation_builder_id") or "-")
    observation_summary = _build_observation_summary(
        observation_schema_version=meta.get("observation_schema_version"),
        feature_set_id=meta.get("feature_set_id"),
        latest_complete_trade_date=meta.get("latest_complete_trade_date"),
        latest_date_based_complete_trade_date=observation_preflight.get("latest_date_based_complete_trade_date"),
        observation_latest_complete_trade_date_resolution_status=observation_preflight.get("latest_complete_trade_date_resolution_status"),
        observation_cyq_suspend_exempt_symbol_count=observation_preflight.get("cyq_suspend_exempt_symbol_count"),
        observation_cyq_suspend_exempt_symbols_sample=observation_preflight.get("cyq_suspend_exempt_symbols_sample"),
    )

    return _TraderFacts(
        trader=str(tt),
        run_id=run_id or "-",
        repeat_digest=_build_repeat_digest(trader_node),
        manifest_path=mp or "-",
        evidence_passed=evp if isinstance(evp, bool) else None,
        eval_schema=schema_s,
        epm_n=epm_n,
        profitability=_fmt_float(evalm.get("profitability_mean")),
        sharpe_like=_fmt_float(evalm.get("risk_adjusted_return_mean")),
        mdd=_fmt_float(evalm.get("max_drawdown_mean")),
        hold_rate=_fmt_float(ar.get("hold"), 4),
        buy_rate=_fmt_float(ar.get("buy"), 4),
        sell_rate=_fmt_float(ar.get("sell"), 4),
        executed_buy=_fmt_int(buy_exec),
        executed_sell=_fmt_int(sell_exec),
        fee_ratio_min0=_fmt_float(fee_ratio.get("rate_only_min0")),
        fee_ratio_min5=_fmt_float(fee_ratio.get("realistic_with_min_commission")),
        env_turnover_coef=_fmt_float(env_proxy.get("turnover_penalty_coef"), 6),
        env_invalid_action_penalty=_fmt_float(env_proxy.get("invalid_action_penalty"), 6),
        env_slippage_model=str(env_proxy.get("slippage_model") or "-"),
        observation_builder_id=observation_builder_id,
        observation_summary=observation_summary,
        market_env_summary=_build_market_env_summary(meta),
        sector_env_summary=_build_sector_env_summary(meta),
        fundamental_runtime_summary=_build_fundamental_runtime_summary(meta),
        registry_write_gate_summary=_build_registry_write_gate_summary(meta),
    )


def _load_homogeneity_avg(batch_obj: dict[str, object]) -> tuple[str, str]:
    hp = batch_obj.get("homogeneity_report_path") or batch_obj.get("homogeneity_report_last_path") or ""
    hp_s = str(hp or "").strip()
    if not hp_s:
        return "-", "-"
    path = _resolve_existing_path(hp_s)
    if path is None:
        return "-", hp_s
    try:
        obj = _read_json(path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return "-", str(path.as_posix())

    v = _safe_get(obj, "summary", "action_rates_cosine", "avg")
    if not isinstance(v, (int, float)):
        v = obj.get("avg_cosine_similarity")
    if isinstance(v, (int, float)):
        return _fmt_float(v), str(path.as_posix())

    vals: list[float] = []
    for row in _as_list(obj.get("pairwise")):
        if not isinstance(row, dict):
            continue
        value = row.get("action_rates_cosine")
        if isinstance(value, (int, float)):
            vals.append(float(value))
    if not vals:
        return "-", str(path.as_posix())
    return _fmt_float(sum(vals) / float(len(vals))), str(path.as_posix())


def _load_optional_report(path_s: str) -> tuple[dict[str, object], str]:
    path = _resolve_existing_path(path_s)
    if path is None:
        return {}, ""
    try:
        return _read_json(path), str(path.as_posix())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return {}, str(path.as_posix())


def _is_diagnostic_only_formal_batch(batch_obj: dict[str, object]) -> bool:
    results = _as_dict(batch_obj.get("results_by_trader_type"))
    if not results:
        return False
    request_purposes: set[str] = set()
    for node in results.values():
        if not isinstance(node, dict):
            continue
        planned = _as_dict(node.get("planned"))
        meta = _as_dict(planned.get("meta"))
        purpose = str(meta.get("request_purpose") or "").strip()
        if purpose:
            request_purposes.add(purpose)
    return bool(request_purposes) and request_purposes == {"same_pool_paired_control"}


def _auto_mode_formal_priority(batch_obj: dict[str, object]) -> int:
    results = _as_dict(batch_obj.get("results_by_trader_type"))
    request_purposes: set[str] = set()
    for node in results.values():
        if not isinstance(node, dict):
            continue
        planned = _as_dict(node.get("planned"))
        meta = _as_dict(planned.get("meta"))
        purpose = str(meta.get("request_purpose") or "").strip()
        if purpose:
            request_purposes.add(purpose)
    if "same_pool_paired_control" in request_purposes:
        return 2
    return 1


def _load_latest_batch_pointer_summary() -> dict[str, str]:
    path = Path("runtime_data/tmp/rl_training_batch_last.json")
    if not path.exists():
        return {}
    try:
        obj = _read_json(path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return {}
    return {
        "batch_id": str(obj.get("batch_id") or "").strip(),
        "mode": str(obj.get("mode") or "").strip(),
        "status": str(obj.get("status") or "").strip(),
        "as_of_date": str(obj.get("as_of_date") or "").strip(),
        "last_path": str(path.as_posix()),
    }


def _resolve_default_formal_batch_path(batch_path: Path) -> Path:
    """Resolve the default pointer without allowing smoke/research masquerading."""
    if batch_path.as_posix() != "runtime_data/tmp/rl_training_batch_last.json":
        return batch_path
    try:
        payload = _read_json(batch_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return batch_path
    mode = str(payload.get("mode") or "").strip().lower()
    if mode in {"", "formal"}:
        return batch_path
    batch_dir = Path("runtime_data/tmp/rl_training_batch")
    candidates: list[tuple[int, float, Path]] = []
    if batch_dir.exists():
        for path in batch_dir.glob("*.json"):
            try:
                obj = _read_json(path)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                continue
            if str(obj.get("mode") or "").strip().lower() != "formal":
                continue
            try:
                mtime = path.stat().st_mtime
            except OSError:
                mtime = 0.0
            candidates.append((_auto_mode_formal_priority(obj), mtime, path))
    if not candidates:
        return batch_path
    candidates.sort(key=lambda item: (item[0], -item[1]))
    return candidates[0][2]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--batch",
        type=str,
        default="runtime_data/tmp/rl_training_batch_last.json",
        help="batch json path (default: runtime_data/tmp/rl_training_batch_last.json)",
    )
    ap.add_argument(
        "--auto-mode",
        type=str,
        default="",
        choices=["", "formal", "smoke"],
        help="auto pick latest batch file under runtime_data/tmp/rl_training_batch/ with this mode; overrides --batch",
    )
    ap.add_argument(
        "--out-dir",
        type=str,
        default="runtime_data/tmp/rl_training_handoff",
        help="output dir (default: runtime_data/tmp/rl_training_handoff)",
    )
    args = ap.parse_args()

    if str(args.auto_mode or "").strip():
        batch_dir = Path("runtime_data/tmp/rl_training_batch")
        mode = str(args.auto_mode).strip()
        latest_pointer = _load_latest_batch_pointer_summary()
        latest_batch_id = str(latest_pointer.get("batch_id") or "").strip()
        pointed_batch = batch_dir / f"{latest_batch_id}.json" if latest_batch_id else None
        if (
            str(latest_pointer.get("mode") or "").strip() == mode
            and pointed_batch is not None
            and pointed_batch.exists()
        ):
            batch_path = pointed_batch
        else:
            cands: list[tuple[Path, int]] = []
            if batch_dir.exists():
                for p in batch_dir.glob("*.json"):
                    try:
                        obj = _read_json(p)
                    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                        continue
                    if str(obj.get("mode") or "") != mode:
                        continue
                    cands.append((p, _auto_mode_formal_priority(obj)))
            if not cands:
                print(f"未找到 mode={mode} 的 batch 文件：{batch_dir.as_posix()}")
                return 2
            cands.sort(key=lambda item: (item[1], -item[0].stat().st_mtime))
            batch_path = cands[0][0]
    else:
        batch_path = Path(str(args.batch))
        batch_path = _resolve_default_formal_batch_path(batch_path)
    if not batch_path.exists():
        print(f"未找到 batch 文件：{batch_path}")
        return 2

    batch_obj = _read_json(batch_path)
    batch_id = str(batch_obj.get("batch_id") or "")
    mode = str(batch_obj.get("mode") or "")
    status = str(batch_obj.get("status") or "")
    as_of_date = str(batch_obj.get("as_of_date") or "")
    device = str(batch_obj.get("device") or "")
    traders = _as_list(batch_obj.get("trader_types"))
    latest_batch_pointer = _load_latest_batch_pointer_summary()
    latest_batch_id = str(latest_batch_pointer.get("batch_id") or "").strip()
    batch_matches_latest_pointer = bool(batch_id) and batch_id == latest_batch_id
    diagnostic_only_formal_batch = _is_diagnostic_only_formal_batch(batch_obj)

    duration_h, start_utc, finish_utc = _infer_batch_duration_from_receipts(batch_id)
    homo_avg, homo_path = _load_homogeneity_avg(batch_obj)

    rb = _as_dict(batch_obj.get("results_by_trader_type"))
    facts: list[_TraderFacts] = []
    for tt in [str(x) for x in traders]:
        node = _as_dict(rb.get(tt))
        facts.append(_extract_trader_facts(tt, node))

    out_dir = Path(str(args.out_dir))
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{batch_id or 'unknown'}.md"
    last_path = out_dir / "rl_training_handoff_last.md"

    lines: list[str] = []
    lines.append("# RL 训练交接回执（facts-only）")
    lines.append("")
    lines.append(f"- batch_id：`{batch_id}`")
    lines.append(f"- mode：`{mode}`；status：`{status}`；as_of_date：`{as_of_date}`；device：`{device}`")
    lines.append(f"- duration：`{duration_h}`（start={start_utc} finish={finish_utc}）")
    if mode == "formal":
        if diagnostic_only_formal_batch:
            lines.append("- 当前读法：`same_pool_paired_control` 补证批次（diagnostic-only），用于公平性/lineage 复核，不等于可开主线新轮。")
        elif batch_matches_latest_pointer:
            lines.append("- 当前读法：该 handoff 与 `rl_training_batch_last` 一致，可视为当前 formal 主线 latest 读板。")
        else:
            latest_mode = str(latest_batch_pointer.get("mode") or "").strip() or "-"
            latest_status = str(latest_batch_pointer.get("status") or "").strip() or "-"
            latest_as_of_date = str(latest_batch_pointer.get("as_of_date") or "").strip() or "-"
            latest_path = str(latest_batch_pointer.get("last_path") or "").strip() or "runtime_data/tmp/rl_training_batch_last.json"
            lines.append(
                "- 当前读法：该 handoff 是主线优先/显式指定批次视角，不保证等于当前 runtime 最新 batch；"
                f"latest 指针见 `{latest_path}` -> batch_id=`{latest_batch_id or '-'}`"
                f"（mode={latest_mode} status={latest_status} as_of_date={latest_as_of_date}）。"
            )
    if homo_path and homo_path != "-":
        lines.append(f"- 同质化（action_rates_cosine avg）：`{homo_avg}`；report：`{homo_path}`")
        try:
            homo_obj = _read_json(Path(homo_path))
            summary = _as_dict(homo_obj.get("summary"))
            top20 = _as_dict(summary.get("fine_top20_jaccard")).get("avg")
            top50 = _as_dict(summary.get("fine_top50_jaccard")).get("avg")
            top100 = _as_dict(summary.get("fine_top100_jaccard")).get("avg")
            if isinstance(top20, (int, float)) or isinstance(top50, (int, float)) or isinstance(top100, (int, float)):
                lines.append(
                    f"- 候选前排重合（top20/top50/top100）：`{_fmt_float(top20, 6)}/{_fmt_float(top50, 6)}/{_fmt_float(top100, 6)}`"
                )
        except (AttributeError, TypeError, ValueError):
            pass
    lines.append("")
    lines.append("## 一键复核入口（推荐）")
    lines.append("")
    lines.append("- 批量结论一眼汇总：`python tools/show_rl_training_batch_summary.py`")
    lines.append("- 批量汇总 JSON（稳定指针）：`runtime_data/tmp/rl_training_batch_last.json`")
    lines.append("- homogeneity（稳定指针）：`runtime_data/tmp/rl_training_homogeneity_last.json`")
    lines.append("- run_receipts：`runtime_data/tmp/run_receipts/`（用于确认是否自动重跑、耗时、run_id）")
    lines.append("")
    lines.append("## 4-trader 关键字段（用于回答“是否在交易/是否赚钱/是否被手续费吃掉/是否同质化”）")
    lines.append("")
    lines.append(
        "| trader | evidence_gate | eval_schema | epm_n | profitability_mean | sharpe_like | mdd_mean | hold/buy/sell | "
        "executed_buy/sell | fee_ratio(min0/min5) | env_cost_proxy(turnover/invalid/slippage) | formal_registry_gate | repeat_digest | run_id | manifest |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|")
    for f in facts:
        ev = "-" if f.evidence_passed is None else ("True" if f.evidence_passed else "False")
        lines.append(
            "| "
            + " | ".join(
                [
                    f.trader,
                    ev,
                    f.eval_schema,
                    f.epm_n,
                    f.profitability,
                    f.sharpe_like,
                    f.mdd,
                    f"{f.hold_rate}/{f.buy_rate}/{f.sell_rate}",
                    f"{f.executed_buy}/{f.executed_sell}",
                    f"{f.fee_ratio_min0}/{f.fee_ratio_min5}",
                    f"{f.env_turnover_coef}/{f.env_invalid_action_penalty}/{f.env_slippage_model}",
                    f.registry_write_gate_summary,
                    f"`{f.repeat_digest}`",
                    f"`{f.run_id}`",
                    f"`{f.manifest_path}`",
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("## Observation 配方（本轮训练到底看了什么）")
    lines.append("")
    lines.append("| trader | observation_builder_id | observation_summary |")
    lines.append("|---|---|---|")
    for f in facts:
        lines.append(
            "| "
            + " | ".join(
                [
                    f.trader,
                    f"`{f.observation_builder_id}`",
                    f.observation_summary,
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("## 环境输入健康摘要（本轮训练到底吃了哪版环境 / 基本面兼容边界）")
    lines.append("")
    lines.append("| trader | market_env | sector_env | fundamental_runtime |")
    lines.append("|---|---|---|---|")
    for f in facts:
        lines.append(
            "| "
            + " | ".join(
                [
                    f.trader,
                    f.market_env_summary,
                    f.sector_env_summary,
                    f.fundamental_runtime_summary,
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("## 奖惩旋钮影响快照（近似）")
    lines.append("")
    lines.append("| trader | reward_knob_audit |")
    lines.append("|---|---|")
    for f in facts:
        meta = _load_manifest_meta_for_handoff(f.manifest_path)
        lines.append(
            "| "
            + " | ".join(
                [
                    f.trader,
                    _build_reward_knob_audit_summary(meta),
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("## Observation 适配审计（当前输入够不够支撑该 trader）")
    lines.append("")
    lines.append("| trader | observation_fit_audit |")
    lines.append("|---|---|")
    for f in facts:
        meta = _load_manifest_meta_for_handoff(f.manifest_path)
        lines.append(
            "| "
            + " | ".join(
                [
                    f.trader,
                    _build_observation_fit_summary(meta),
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("## 新统一标准预检（是否只是小烟雾预检，不是正式赚钱结论）")
    lines.append("")
    lines.append("| trader | new_standard_precheck |")
    lines.append("|---|---|")
    for f in facts:
        meta = _load_manifest_meta_for_handoff(f.manifest_path)
        lines.append(
            "| "
            + " | ".join(
                [
                    f.trader,
                    _build_new_standard_precheck_summary(meta),
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("## 执行摩擦摘要（训练动作为什么落地会被打折）")
    lines.append("")
    lines.append("| trader | execution_friction |")
    lines.append("|---|---|")
    for f in facts:
        meta = _load_manifest_meta_for_handoff(f.manifest_path)
        lines.append(
            "| "
            + " | ".join(
                [
                    f.trader,
                    _build_execution_friction_summary(meta),
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("## 角色与行为画像（本轮 trader 到底像什么打法）")
    lines.append("")
    lines.append("| trader | role_contract | role_identity | style_card | role_source | behavior_profile |")
    lines.append("|---|---|---|---|---|---|")
    for f in facts:
        meta = _load_manifest_meta_for_handoff(f.manifest_path)
        role_contract, role_identity, style_card, role_source, behavior = _build_role_behavior_summary(meta)
        lines.append(
            "| "
            + " | ".join(
                [
                    f.trader,
                    role_contract,
                    role_identity,
                    style_card,
                    role_source,
                    behavior,
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("## 行为画像 × 赚钱结果 × 当前阶段适配")
    lines.append("")
    lines.append("| trader | behavior_profile | stage_fit |")
    lines.append("|---|---|---|")
    for f in facts:
        meta = _load_manifest_meta_for_handoff(f.manifest_path)
        _role_contract, _role_identity, _style_card, _role_source, behavior = _build_role_behavior_summary(meta)
        result_node = _as_dict(_as_dict(rb.get(f.trader)).get("result"))
        p1 = build_rl_evaluation_p1_facts(trader=f.trader, result_node=result_node, manifest_meta=meta)
        stage_fit = str(_as_dict(p1.get("market_stage_fit")).get("summary_line") or "-")
        lines.append(
            "| "
            + " | ".join(
                [
                    f.trader,
                    behavior,
                    stage_fit,
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("## 备注（防误解）")
    lines.append("")
    lines.append("- fee_ratio 是“真实费用对照诊断”（facts-only）：用于解释“看起来赚钱是否被手续费吃掉”。训练 reward 目前仍以 proxy 成本为主，不直接替换生产撮合语义。")
    lines.append("- homogeneity 现在除 `action_rates_cosine` 外，也补看 `fine_top20/top50/top100_jaccard`（人话：先看候选前排是否真的分开，再看最后交易行为有没有继续分开）。")
    lines.append("")

    body = "\n".join(lines) + "\n"
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp.write_text(body, encoding="utf-8", newline="\n")
    tmp.replace(out_path)
    last_path.write_text(body, encoding="utf-8", newline="\n")

    print(json.dumps({"status": "ok", "batch_id": batch_id, "out_path": str(out_path.as_posix()), "last_path": str(last_path.as_posix())}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
