"""
文件路径：zservices/preflight/rl_attribution_service.py
文件名：rl_attribution_service.py
文件职责：
- 基于正式赚钱证据摘要、ICIR 与市场环境切片，生成最小 `RL attribution` 只读归因快照；
- 回答"当前更像上游选股弱、执行弱、风控/治理弱，还是市场环境失配"；
- 只写摘要与指针，不重算正式收益、回撤、胜率、换手等核心指标。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from datetime import date, datetime, timezone
from pathlib import Path
from typing import NotRequired, TypedDict

from zservices.preflight.formal_evidence_summary_core_compacts import _build_offline_eval_compact
from zservices.preflight.formal_evidence_summary_service import build_formal_evidence_summary

SCHEMA_VERSION = "rl_attribution_v1"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
_TRADERS = ("stable", "trend", "opportunistic", "explorer")


class SelectionQualitySummary(TypedDict):
    status: str
    headline: str
    selected_horizon: NotRequired[str]
    ic_ir: NotRequired[object]
    rank_ic_mean: NotRequired[object]
    source: NotRequired[str]


class ExecutionQualitySummary(TypedDict):
    status: str
    headline: str
    reason: NotRequired[str]
    rejected_ratio: NotRequired[object]
    evidence_source: NotRequired[str]
    window_end: NotRequired[str]


class RiskControlSummary(TypedDict):
    status: str
    headline: str
    cand_minus_eq_ret: object
    recommendation_decision: str


class RegimeSliceSide(TypedDict):
    slice_kind: str
    slice_value: str
    ic_ir: float
    rank_ic_mean: float | None


class RegimeSliceSummary(TypedDict):
    status: str
    headline: str
    best_slice: NotRequired[RegimeSliceSide]
    worst_slice: NotRequired[RegimeSliceSide]


class RlAttributionTraderRow(TypedDict):
    trader_type: str
    selection_quality_summary: SelectionQualitySummary
    execution_quality_summary: ExecutionQualitySummary
    risk_control_summary: RiskControlSummary
    regime_slice_summary: RegimeSliceSummary
    root_cause_code: str
    current_claim_boundary: str
    recommended_next_focus: str


class RootCausePriorityRow(TypedDict):
    code: str
    weight: float
    summary: str
    evidence_refs: list[str]


class RlAttributionGlobalSummary(TypedDict):
    headline: str
    claim_boundary: str
    next_focus: str


class RlAttributionRegimeSliceSummary(TypedDict):
    status: str
    summary: str


class RlAttributionUpstreamReferences(TypedDict):
    formal_evaluation: list[str]
    training_explainer: list[str]
    cognitive_review: list[str]


class EvidenceChannelSummary(TypedDict):
    target_source: str
    status: str
    facts_only: bool
    reason: NotRequired[str]
    runtime_path: NotRequired[str]
    replay_last_path: NotRequired[str]
    offline_eval_report_path: NotRequired[str]
    offline_eval_payload: NotRequired[Mapping[str, object]]
    window_end: NotRequired[str]
    alignment_mode: NotRequired[str]
    can_be_used_for_replace_decision: NotRequired[bool]
    rolling_execution_day_count: NotRequired[int]


class RlAttributionPayload(TypedDict):
    schema_version: str
    generated_at: str
    status: str
    read_only: bool
    input_root: str
    output_root: str
    as_of_date: str
    window_end: str
    missing_inputs: list[str]
    global_summary: RlAttributionGlobalSummary
    root_cause_priority: list[RootCausePriorityRow]
    regime_slice_summary: RlAttributionRegimeSliceSummary
    formal_evidence_summary: Mapping[str, object]
    research_evidence_summary: Mapping[str, object]
    evidence_channels: dict[str, EvidenceChannelSummary]
    by_trader: dict[str, RlAttributionTraderRow]
    upstream_references: RlAttributionUpstreamReferences
    evidence_paths: dict[str, str | None]
    note: str


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, object] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _selector_snapshot_semantics(value: object, *, root: bool = True) -> object:
    if isinstance(value, dict):
        return {
            str(key): _selector_snapshot_semantics(item, root=False)
            for key, item in value.items()
            if str(key) != "trace_id" and not (root and str(key) == "generated_at")
        }
    if isinstance(value, list):
        return [_selector_snapshot_semantics(item, root=False) for item in value]
    return value


def _frozen_selector_snapshot(
    report: Mapping[str, object],
) -> tuple[str, object] | None:
    request = _as_dict(report.get("request"))
    results = _as_dict(report.get("results"))
    frozen_inputs = _as_dict(results.get("frozen_replay_input_digests"))
    selector_identity = _as_dict(frozen_inputs.get("selector_snapshot"))
    declared_digest = str(request.get("selector_snapshot_content_digest") or "")
    if (
        str(selector_identity.get("status") or "") != "ok"
        or selector_identity.get("content_digest") != declared_digest
        or not declared_digest
    ):
        return None

    root_value = selector_identity.get("root")
    request_root = request.get("snapshot_root")
    trading_days = request.get("replay_trading_days")
    if (
        not isinstance(root_value, str)
        or not root_value
        or not isinstance(request_root, str)
        or not request_root
        or not isinstance(trading_days, list)
    ):
        return None
    root = Path(root_value)
    try:
        roots_match = root.resolve() == Path(request_root).resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    if not roots_match:
        return None
    digest = hashlib.sha256()
    semantic_rows: list[tuple[str, str]] = []
    if (
        any(not isinstance(day, str) or not day for day in trading_days)
        or len(trading_days) != len(set(trading_days))
        or type(selector_identity.get("file_count")) is not int
        or selector_identity.get("file_count") != len(trading_days)
    ):
        return None
    try:
        for day_value in trading_days:
            name = f"{day_value}_stock_selection_by_trader.json"
            path = root / name
            raw_content = path.read_bytes()
            payload = json.loads(raw_content)
            if not isinstance(payload, dict):
                return None
            digest.update(name.encode("utf-8"))
            digest.update(b"\x00")
            digest.update(raw_content)
            digest.update(b"\x00")
            semantic_rows.append(
                (
                    name,
                    json.dumps(
                        _selector_snapshot_semantics(payload),
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                )
            )
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None
    actual_digest = digest.hexdigest()[:16]
    if actual_digest != declared_digest:
        return None
    return actual_digest, semantic_rows


def _quality_snapshot_as_of(payload: Mapping[str, object]) -> str:
    value = payload.get("as_of_date")
    if not isinstance(value, str):
        return ""
    text = value.strip()
    try:
        return text if date.fromisoformat(text).isoformat() == text else ""
    except ValueError:
        return ""


def _quality_snapshot_has_ranked_metrics(payload: Mapping[str, object]) -> bool:
    metadata = _as_dict(payload.get("metadata"))
    if str(metadata.get("rank_ic_unavailable_reason") or "").strip():
        return False
    by_trader = _as_dict(payload.get("by_trader"))
    return any(
        bool(_as_dict(item).get("rank_ic_by_horizon"))
        for item in by_trader.values()
        if isinstance(item, dict)
    )


def _resolve_selector_quality_snapshot(
    input_root: Path,
    *,
    expected_as_of_date: str = "",
) -> tuple[dict[str, object] | None, str]:
    """复用 quality history 解析当前归因可用的最新 selector 快照。

    ``stock_selection_quality_last.json`` 是四席共享 latest，可能因某一席
    尚未成熟而保持旧值；RL 归因按席位读取历史中的同一正式快照，不改变
    latest、历史文件或任何正式 selector 状态。
    """

    candidates: list[tuple[str, Path, dict[str, object]]] = []
    latest_path = input_root / "stock_selection_quality_last.json"
    latest_payload = _try_read_json(latest_path)
    if latest_payload is not None:
        candidates.append((_quality_snapshot_as_of(latest_payload), latest_path, latest_payload))
    history_dir = input_root / "stock_selection_quality_history"
    for path in sorted(history_dir.glob("*.json"), reverse=True) if history_dir.is_dir() else ():
        payload = _try_read_json(path)
        if payload is not None:
            candidates.append((_quality_snapshot_as_of(payload), path, payload))
    if expected_as_of_date:
        candidates = [
            item
            for item in candidates
            if item[0] and item[0] <= expected_as_of_date
        ]
    if not candidates:
        return None, ""
    candidates.sort(key=lambda item: (item[0], item[1].name), reverse=True)
    exact_date = [item for item in candidates if item[0] == expected_as_of_date]
    if expected_as_of_date and exact_date:
        candidates = exact_date
    ranked = [item for item in candidates if _quality_snapshot_has_ranked_metrics(item[2])]
    if ranked:
        as_of, path, payload = ranked[0]
        return payload, path.as_posix()
    as_of, path, payload = candidates[0]
    return payload, path.as_posix()


def _latest_evidence_date(*values: object) -> str:
    """Choose the newest valid evidence date instead of a stale review label."""

    dates = sorted(
        {
            str(value).strip()
            for value in values
            if isinstance(value, str)
            and len(value.strip()) == 10
            and value.strip()[4] == "-"
            and value.strip()[7] == "-"
        }
    )
    return dates[-1] if dates else ""


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _as_dict(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _as_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    float_method = getattr(value, "__float__", None)
    if callable(float_method):
        try:
            float_value = float_method()
        except (TypeError, ValueError, OverflowError):
            return default
        if isinstance(float_value, float):
            return float_value
    index_method = getattr(value, "__index__", None)
    if callable(index_method):
        try:
            index_value = index_method()
        except (TypeError, ValueError, OverflowError):
            return default
        if isinstance(index_value, int):
            return float(index_value)
    return default


def _normalize_score_status(value: object) -> str:
    if not _is_number(value):
        return "missing"
    number = _as_float(value)
    if number >= 0.20:
        return "supportive"
    if number <= -0.20:
        return "weak"
    return "mixed"


def _root_cause_code(
    *,
    selection_status: str,
    execution_status: str,
    risk_status: str,
    regime_status: str,
) -> str:
    if selection_status == "weak":
        return "selection_quality_weak"
    if execution_status in {"fail", "warn"}:
        return "execution_constraint_drag"
    if risk_status in {"fail", "warn"}:
        return "governance_or_risk_drag"
    if regime_status == "mixed":
        return "market_regime_mismatch"
    return "evidence_still_incomplete"


def _build_selection_quality_summary(
    stock_selection_quality: Mapping[str, object] | None,
    trader_type: str,
    *,
    expected_selector_version: str = "",
    expected_as_of_date: str = "",
) -> SelectionQualitySummary:
    quality = _as_dict(stock_selection_quality)
    source = str(quality.get("source") or "")
    quality_as_of_date = _quality_snapshot_as_of(quality)
    # live selector 质量快照的 ``as_of_date`` 是可用行情评价截止日；
    # ``window_end`` 是已成熟信号末日，可能因成熟期落后。评价截止日
    # 必须匹配当前窗口，不能用未来快照或信号末日替代同日评价证据。
    if expected_as_of_date and not quality_as_of_date:
        return {
            "status": "missing",
            "headline": "选股质量快照缺少合法评价日期，不能用于当前 RL 根因归因。",
            "source": source,
        }
    if (
        expected_as_of_date
        and quality_as_of_date
        and quality_as_of_date < expected_as_of_date
    ):
        return {
            "status": "missing",
            "headline": (
                f"选股质量快照日期 {quality_as_of_date} 落后当前窗口 "
                f"{expected_as_of_date}，不能用于当前 RL 根因归因。"
            ),
            "source": source,
        }
    if expected_as_of_date and quality_as_of_date > expected_as_of_date:
        return {
            "status": "missing",
            "headline": (
                f"选股质量快照日期 {quality_as_of_date} 晚于当前窗口 "
                f"{expected_as_of_date}，不能用于当前 RL 根因归因。"
            ),
            "source": source,
        }
    metadata = _as_dict(quality.get("metadata"))
    quality_selector_version = str(metadata.get("stock_selector_version_id") or "")
    if (
        expected_selector_version
        and quality_selector_version
        and quality_selector_version != expected_selector_version
    ):
        return {
            "status": "missing",
            "headline": (
                "选股质量快照与当前 fair25d 的 selector 身份不一致，"
                "不能用于当前 RL 根因归因。"
            ),
            "source": source,
        }
    by_trader = _as_dict(quality.get("by_trader"))
    payload = by_trader.get(trader_type)
    if not isinstance(payload, dict):
        return {
            "status": "missing",
            "headline": "缺少 ICIR / 选股质量快照，当前不能判断上游排序是否仍有信息含量。",
            "source": source,
        }
    diagnostics = _as_dict(payload.get("diagnostics"))
    mature_window = _as_dict(diagnostics.get("mature_window"))
    mature_status = str(mature_window.get("status") or "").strip()
    if mature_window and mature_status != "ready":
        return {
            "status": "missing",
            "headline": (
                f"{trader_type} 的选股标签尚未成熟，不能用于当前 RL 根因归因："
                f"{mature_status or 'unknown'}。"
            ),
            "source": source,
        }
    if metadata.get("all_requested_traders_mature") is False and not mature_window:
        return {
            "status": "missing",
            "headline": (
                "选股质量快照未覆盖全部请求 trader，且当前 trader 没有独立成熟度证据。"
            ),
            "source": source,
        }
    # ``derived_readout_eligible`` 是四席共享 latest 的整体资格，供
    # weekly/regime 派生读板使用。RL 归因按席位读取已有成熟、完整排名
    # 的直接证据；不能让 explorer 未成熟或 stable 仅保留 TopK，阻断
    # trend/opportunistic 的独立只读归因。席位自身若缺 IC/IR，仍由下方
    # 的指标检查返回 unavailable。
    horizons = _as_dict(payload.get("rank_ic_by_horizon"))
    selected_key = next(
        (
            item
            for item in ("20d", "10d", "5d")
            if isinstance(horizons.get(item), dict)
            and _is_number(_as_dict(horizons.get(item)).get("ic_ir"))
        ),
        "",
    )
    if not selected_key:
        diagnostics = _as_dict(payload.get("diagnostics"))
        reason = str(
            diagnostics.get("rank_ic_unavailable_reason")
            or metadata.get("rank_ic_unavailable_reason")
            or payload.get("ic_decay_summary")
            or "rank_ic_by_horizon_missing"
        )
        return {
            "status": "missing",
            "headline": f"缺少可读 ICIR，当前不能判断上游排序质量：{reason}。",
            "source": source,
        }
    selected = horizons.get(selected_key) if selected_key else {}
    ic_ir = selected.get("ic_ir") if isinstance(selected, dict) else None
    rank_ic_mean = selected.get("rank_ic_mean") if isinstance(selected, dict) else None
    status = _normalize_score_status(ic_ir)
    headline = f"{selected_key} ICIR={_as_float(ic_ir):.3f}"
    if _is_number(rank_ic_mean):
        headline += f"，rank_ic={_as_float(rank_ic_mean):.3f}"
    return {
        "status": status,
        "selected_horizon": selected_key,
        "ic_ir": ic_ir if _is_number(ic_ir) else None,
        "rank_ic_mean": rank_ic_mean if _is_number(rank_ic_mean) else None,
        "headline": headline,
        "source": source,
    }


def _build_short_selection_quality_hint(
    quality: Mapping[str, object] | None,
    trader_type: str,
    *,
    main_summary: SelectionQualitySummary,
    expected_selector_version: str,
    expected_as_of_date: str,
) -> str:
    """Expose the producer's short window as a hint, preserving the main verdict."""
    payload = _as_dict(quality)
    as_of = _quality_snapshot_as_of(payload)
    if (
        main_summary["status"] != "missing"
        or payload.get("source") != "stock_selection_history_live_scores"
        or not as_of
        or (expected_as_of_date and as_of != expected_as_of_date)
    ):
        return ""
    metadata = _as_dict(payload.get("metadata"))
    version = str(metadata.get("stock_selector_version_id") or "")
    if not version or (expected_selector_version and version != expected_selector_version):
        return ""
    main_trader = _as_dict(_as_dict(payload.get("by_trader")).get(trader_type))
    main_diagnostics = _as_dict(main_trader.get("diagnostics"))
    main_window = _as_dict(main_diagnostics.get("mature_window"))
    maturity_horizon = main_window.get("label_maturity_horizon_days")
    if (
        main_window.get("status") != "ready"
        or main_diagnostics.get("full_ranked_rows") is not False
        or not isinstance(maturity_horizon, int) or isinstance(maturity_horizon, bool)
        or maturity_horizon <= 0
    ):
        return ""
    short = _as_dict(metadata.get("short_mature_readout"))
    window = _as_dict(_as_dict(short.get("window_by_trader")).get(trader_type))
    short_by_trader = _as_dict(short.get("by_trader"))
    short_trader = _as_dict(short_by_trader.get(trader_type))
    diagnostics = _as_dict(short_trader.get("diagnostics"))
    requested = short.get("requested_signal_days")
    count = window.get("mature_signal_days")
    if (
        not isinstance(requested, int) or isinstance(requested, bool)
        or not isinstance(count, int) or isinstance(count, bool)
        or not 0 < count <= requested
        or window.get("status") != "ready"
        or window != _as_dict(diagnostics.get("mature_window"))
        or window.get("label_maturity_horizon_days") != maturity_horizon
        or diagnostics.get("full_ranked_rows") is not True
    ):
        return ""
    start = _quality_snapshot_as_of({"as_of_date": window.get("window_start")})
    end = _quality_snapshot_as_of({"as_of_date": window.get("window_end")})
    main_start = _quality_snapshot_as_of({"as_of_date": main_window.get("window_start")})
    main_end = _quality_snapshot_as_of({"as_of_date": main_window.get("window_end")})
    if not all((start, end, main_start, main_end)) or not main_start <= start <= end <= main_end <= as_of:
        return ""
    summary = _build_selection_quality_summary(
        {**payload, "by_trader": dict(short_by_trader)}, trader_type,
        expected_selector_version=expected_selector_version, expected_as_of_date=expected_as_of_date,
    )
    ic_ir = summary.get("ic_ir")
    rank_ic_mean = summary.get("rank_ic_mean")
    selected_metric = _as_dict(
        _as_dict(short_trader.get("rank_ic_by_horizon")).get(summary.get("selected_horizon", ""))
    )
    sample_days = selected_metric.get("sample_days")
    if (
        summary["status"] == "missing"
        or not _is_number(ic_ir) or not math.isfinite(_as_float(ic_ir))
        or (rank_ic_mean is not None and not math.isfinite(_as_float(rank_ic_mean)))
        or not isinstance(sample_days, int) or isinstance(sample_days, bool)
        or not 0 < sample_days <= count
    ):
        return ""
    return (
        f"主窗排名证据仍缺失；已有短窗{count}个成熟信号日（{start}..{end}）："
        f"{summary['headline']}（指标有效日{sample_days}）；仅作辅助，不能替代主窗判断。"
    )


def _read_channel_selector_version(channel: EvidenceChannelSummary) -> str:
    path_text = channel.get("replay_last_path")
    if not isinstance(path_text, str) or not path_text:
        return ""
    payload = _as_dict(_try_read_json(Path(path_text)))
    results = _as_dict(payload.get("results"))
    current_incumbents = _as_dict(results.get("current_incumbents_snapshot"))
    stock_selector = _as_dict(current_incumbents.get("stock_selector"))
    return str(stock_selector.get("version_id") or "")


def _read_channel_offline_eval_row(
    *,
    channel: EvidenceChannelSummary,
    trader_type: str,
) -> tuple[Mapping[str, object], str]:
    path_text = channel.get("offline_eval_report_path")
    if not isinstance(path_text, str) or not path_text:
        return {}, ""
    payload = _as_dict(_try_read_json(Path(path_text)))
    results = _as_dict(payload.get("results"))
    return _as_dict(results.get(f"{trader_type}__25")), str(payload.get("window_end") or "")


def _build_formal_execution_quality_summary(
    *,
    channel: EvidenceChannelSummary,
    trader_type: str,
) -> ExecutionQualitySummary:
    if str(channel.get("status") or "") != "ok":
        return {
            "status": "unavailable",
            "headline": "formal-current 同窗证据不可用，不能判断当前下游执行质量。",
            "reason": str(channel.get("reason") or "formal_current_unavailable"),
            "evidence_source": "formal_current_offline_eval",
        }
    row, payload_window_end = _read_channel_offline_eval_row(
        channel=channel,
        trader_type=trader_type,
    )
    candidate = _as_dict(row.get("candidate"))
    execution = _as_dict(candidate.get("execution_diagnostics"))
    orders = _as_dict(execution.get("orders"))
    total = orders.get("total")
    rejected = orders.get("rejected")
    cash_partial = orders.get("cash_constrained_partial_fill")
    if not _is_number(total):
        return {
            "status": "insufficient_data",
            "headline": "formal-current 同窗缺少 candidate.execution_diagnostics.orders.total。",
            "reason": "formal_current_execution_diagnostics_missing",
            "evidence_source": "formal_current_offline_eval",
            "window_end": str(channel.get("window_end") or payload_window_end),
        }
    total_value = _as_float(total)
    rejected_value = _as_float(rejected) if _is_number(rejected) else 0.0
    cash_partial_value = _as_float(cash_partial) if _is_number(cash_partial) else 0.0
    rejected_ratio = rejected_value / total_value if total_value > 0 else None
    return {
        "status": "facts_only",
        "reason": "formal_current_execution_facts_available",
        "rejected_ratio": rejected_ratio,
        "headline": (
            f"formal-current 同窗 orders={int(total_value)}，"
            f"rejected={int(rejected_value)}，cash_partial={int(cash_partial_value)}。"
        ),
        "evidence_source": "formal_current_offline_eval",
        "window_end": str(channel.get("window_end") or payload_window_end),
    }


def _build_research_execution_quality_summary(
    *,
    channel: EvidenceChannelSummary,
    trader_type: str,
    horizon: int = 25,
) -> ExecutionQualitySummary:
    """Read execution facts from the explicit research replay only.

    This is a diagnostic fallback for an unavailable formal-current channel;
    it cannot authorize promotion, capital changes, or formal replacement.
    """

    path_text = channel.get("offline_eval_report_path")
    if not isinstance(path_text, str) or not path_text:
        return {
            "status": "insufficient_data",
            "headline": "缺少 research-only offline_eval 路径。",
            "reason": "research_offline_eval_path_missing",
            "evidence_source": "research_policy_raw_seat_local",
        }
    payload = _try_read_json(Path(path_text))
    results = _as_dict(_as_dict(payload).get("results"))
    row = _as_dict(results.get(f"{trader_type}__{int(horizon)}"))
    candidate = _as_dict(row.get("candidate"))
    execution = _as_dict(candidate.get("execution_diagnostics"))
    if not execution:
        return {
            "status": "insufficient_data",
            "headline": "research-only replay 缺少 candidate.execution_diagnostics。",
            "reason": "research_execution_diagnostics_missing",
            "evidence_source": "research_policy_raw_seat_local",
            "window_end": str(_as_dict(payload).get("window_end") or ""),
        }
    orders = _as_dict(execution.get("orders"))
    total = orders.get("total")
    rejected = orders.get("rejected")
    cash_partial = orders.get("cash_constrained_partial_fill")
    total_value = _as_float(total) if _is_number(total) else None
    rejected_value = _as_float(rejected) if _is_number(rejected) else None
    cash_partial_value = _as_float(cash_partial) if _is_number(cash_partial) else None
    if total_value is None:
        return {
            "status": "insufficient_data",
            "headline": "research-only replay 缺少 orders.total，不能判断执行质量。",
            "reason": "research_orders_total_missing",
            "evidence_source": "research_policy_raw_seat_local",
            "window_end": str(_as_dict(payload).get("window_end") or row.get("window_end") or ""),
        }
    rejected_ratio: float | None = None
    if total_value is not None and total_value > 0 and rejected_value is not None:
        rejected_ratio = rejected_value / total_value
    headline = (
        f"research-only orders={int(total_value) if total_value is not None else 'unknown'}, "
        f"rejected={int(rejected_value) if rejected_value is not None else 'unknown'}, "
        "cash_partial="
        f"{int(cash_partial_value) if cash_partial_value is not None else 'unknown'}"
    )
    return {
        "status": "facts_only",
        "reason": "research_execution_facts_available",
        "headline": headline,
        "rejected_ratio": rejected_ratio,
        "evidence_source": "research_policy_raw_seat_local",
        "window_end": str(_as_dict(payload).get("window_end") or row.get("window_end") or ""),
    }


def _replay_channels_are_comparable(
    formal_channel: EvidenceChannelSummary,
    raw_channel: EvidenceChannelSummary,
) -> bool:
    """Reuse replay identities before subtracting otherwise valid channel returns."""
    from zservices.trading.replay.index_service import build_fra_comparability_qualification

    reports: list[Mapping[str, object]] = []
    for channel in (formal_channel, raw_channel):
        path = channel.get("replay_last_path")
        if not isinstance(path, str) or not path:
            return False
        report = _as_dict(_try_read_json(Path(path)))
        if not report:
            return False
        reports.append(report)
    formal, raw = reports
    formal_request = _as_dict(formal.get("request"))
    raw_request = _as_dict(raw.get("request"))
    for key in ("evaluation_trading_days", "account_seed_content_digest"):
        value = formal_request.get(key)
        if not value or value != raw_request.get(key):
            return False
    formal_selector = _frozen_selector_snapshot(formal)
    raw_selector = _frozen_selector_snapshot(raw)
    if not formal_selector or not raw_selector or formal_selector[1] != raw_selector[1]:
        return False
    formal_results = _as_dict(formal.get("results"))
    raw_results = _as_dict(raw.get("results"))
    formal_incumbents = _as_dict(formal_results.get("current_incumbents_snapshot"))
    raw_incumbents = _as_dict(raw_results.get("current_incumbents_snapshot"))
    for key in ("stock_selector", "rl_incumbents"):
        value = _as_dict(formal_incumbents.get(key))
        if not value or value != _as_dict(raw_incumbents.get(key)):
            return False
    qualification = build_fra_comparability_qualification(
        {
            "F": _as_dict(formal_results.get("lane_comparability_evidence")),
            "R": _as_dict(raw_results.get("lane_comparability_evidence")),
        },
        required_lanes=("F", "R"),
    )
    return qualification.get("status") == "comparable"


def _build_risk_control_summary(
    *,
    formal_channel: EvidenceChannelSummary,
    raw_channel: EvidenceChannelSummary,
    trader_type: str,
) -> RiskControlSummary:
    if str(formal_channel.get("status") or "") != "ok" or str(raw_channel.get("status") or "") != "ok":
        return {
            "status": "unavailable",
            "headline": "formal-current 或 policy RAW 同窗证据不可用，不能判断下游兑现差异。",
            "cand_minus_eq_ret": None,
            "recommendation_decision": "",
        }
    formal_row, formal_window_end = _read_channel_offline_eval_row(
        channel=formal_channel,
        trader_type=trader_type,
    )
    raw_row, raw_window_end = _read_channel_offline_eval_row(
        channel=raw_channel,
        trader_type=trader_type,
    )
    formal_metrics = _as_dict(_as_dict(formal_row.get("candidate")).get("metrics"))
    raw_metrics = _as_dict(_as_dict(raw_row.get("candidate")).get("metrics"))
    formal_return = formal_metrics.get("total_return")
    raw_return = raw_metrics.get("total_return")
    if (
        not formal_window_end
        or formal_window_end != raw_window_end
        or not _is_number(formal_return)
        or not _is_number(raw_return)
    ):
        return {
            "status": "unavailable",
            "headline": "formal-current 与 policy RAW 缺少严格同窗收益事实，不能判断下游兑现差异。",
            "cand_minus_eq_ret": None,
            "recommendation_decision": "",
        }
    if not _replay_channels_are_comparable(formal_channel, raw_channel):
        return {
            "status": "unavailable",
            "headline": "F/RAW 共享执行条件、选股、账户种子或模型身份未配对，不能归因收益差异。",
            "cand_minus_eq_ret": None,
            "recommendation_decision": "",
        }
    delta = _as_float(formal_return) - _as_float(raw_return)
    return {
        "status": "facts_only",
        "headline": (
            f"同窗 formal-current 相对 policy RAW 收益差={delta * 100:+.2f}pp；"
            "该事实只描述下游兑现差异，不单独证明治理层是收益根因。"
        ),
        "cand_minus_eq_ret": None,
        "recommendation_decision": "",
    }


def _build_regime_slice_summary(
    regime_slice: Mapping[str, object] | None,
    trader_type: str,
) -> RegimeSliceSummary:
    rows = [
        row
        for row in _as_list(_as_dict(regime_slice).get("slice_rows"))
        if isinstance(row, dict) and str(row.get("trader_type") or "") == trader_type
    ]
    if not rows:
        return {
            "status": "missing",
            "headline": "缺少按市场环境切片证据，当前不能确认该 trader 是否只在特定盘面有效。",
        }
    preferred = [row for row in rows if str(row.get("horizon") or "") == "20d"] or [row for row in rows if str(row.get("horizon") or "") == "10d"] or rows
    valid = [row for row in preferred if _is_number(row.get("ic_ir"))]
    if not valid:
        return {
            "status": "mixed",
            "headline": "已有 regime 切片，但缺少可读 ICIR 摘要。",
        }
    best = max(valid, key=lambda item: _as_float(item.get("ic_ir")))
    worst = min(valid, key=lambda item: _as_float(item.get("ic_ir")))
    spread = _as_float(best.get("ic_ir")) - _as_float(worst.get("ic_ir"))
    status = "mixed" if spread >= 0.25 else "stable"
    headline = (
        f"best={best.get('slice_kind')}:{best.get('slice_value')} "
        f"ic_ir={_as_float(best.get('ic_ir')):.3f} | "
        f"worst={worst.get('slice_kind')}:{worst.get('slice_value')} "
        f"ic_ir={_as_float(worst.get('ic_ir')):.3f}"
    )
    return {
        "status": status,
        "headline": headline,
        "best_slice": {
            "slice_kind": str(best.get("slice_kind") or ""),
            "slice_value": str(best.get("slice_value") or ""),
            "ic_ir": _as_float(best.get("ic_ir")),
            "rank_ic_mean": _as_float(best.get("rank_ic_mean")) if _is_number(best.get("rank_ic_mean")) else None,
        },
        "worst_slice": {
            "slice_kind": str(worst.get("slice_kind") or ""),
            "slice_value": str(worst.get("slice_value") or ""),
            "ic_ir": _as_float(worst.get("ic_ir")),
            "rank_ic_mean": _as_float(worst.get("rank_ic_mean")) if _is_number(worst.get("rank_ic_mean")) else None,
        },
    }


def _build_claim_boundary(
    *,
    root_cause_code: str,
) -> str:
    if root_cause_code == "selection_quality_weak":
        return "当前不能宣称 RL 已证明更赚钱；更像上游候选排序本身就在减弱。"
    if root_cause_code == "execution_constraint_drag":
        return "当前不能宣称 RL 无效；更像执行/资金约束把潜在优势漏掉了。"
    if root_cause_code == "governance_or_risk_drag":
        return "当前不能宣称 RL 已稳定可放行；治理或风险门禁仍在压制正式赚钱证明。"
    return "当前正式赚钱证据仍不足，本摘要只用于帮助决定下一步先看哪里。"


def _build_next_focus(*, root_cause_code: str, trader_type: str) -> str:
    if root_cause_code == "selection_quality_weak":
        return f"先回看 `{trader_type}` 的 ICIR / 因子治理，确认上游候选排序是否还有真实信息含量。"
    if root_cause_code == "execution_constraint_drag":
        return f"先回看 `{trader_type}` 的 execution_sanity 与资金约束，确认执行层是否把优势漏掉。"
    if root_cause_code == "governance_or_risk_drag":
        return f"先回看 `{trader_type}` 的 promotion blocker 与风险治理门禁，确认是不是治理层先卡住。"
    if root_cause_code == "market_regime_mismatch":
        return f"先回看 `{trader_type}` 的 regime 切片，确认是否只在特定盘面有效。"
    return f"继续补 `{trader_type}` 的真实窗口与正式赚钱证据，再决定是否继续投入训练预算。"


def _build_root_cause_priority(by_trader: Mapping[str, RlAttributionTraderRow]) -> list[RootCausePriorityRow]:
    weights = {
        "selection_quality_weak": 0.0,
        "execution_constraint_drag": 0.0,
        "governance_or_risk_drag": 0.0,
        "market_regime_mismatch": 0.0,
        "evidence_still_incomplete": 0.0,
    }
    refs: dict[str, list[str]] = {key: [] for key in weights}
    for trader_type, row in by_trader.items():
        if not isinstance(row, dict):
            continue
        code = str(row.get("root_cause_code") or "evidence_still_incomplete")
        if code not in weights:
            continue
        weights[code] += 1.0
        refs[code].append(f"by_trader.{trader_type}")
    total = sum(weights.values()) or 1.0
    summaries = {
        "selection_quality_weak": "更多 trader 表现出上游选股质量变弱，先回看 ICIR / 因子治理。",
        "execution_constraint_drag": "更多 trader 更像执行或现金约束在拖累正式收益。",
        "governance_or_risk_drag": "更多 trader 当前被治理/风险门禁卡住，暂不能外推成正式优势。",
        "market_regime_mismatch": "更多迹象指向市场环境切换后有效性不稳定。",
        "evidence_still_incomplete": "当前仍有不少关键证据缺口，先补事实再下结论。",
    }
    ordered = sorted(weights.items(), key=lambda item: item[1], reverse=True)
    out: list[RootCausePriorityRow] = []
    for code, weight in ordered:
        if weight <= 0:
            continue
        out.append(
            {
                "code": code,
                "weight": round(float(weight) / float(total), 6),
                "summary": summaries[code],
                "evidence_refs": refs.get(code) or [],
            }
        )
    if out:
        rounded_total = sum(float(item["weight"]) for item in out)
        diff = round(1.0 - rounded_total, 6)
        if diff and out:
            out[0]["weight"] = round(float(out[0]["weight"]) + diff, 6)
    return out or [
        {
            "code": "evidence_still_incomplete",
            "weight": 1.0,
            "summary": summaries["evidence_still_incomplete"],
            "evidence_refs": [],
        }
    ]


def _resolve_evidence_channel(
    *,
    input_root: Path,
    target_source: str,
) -> EvidenceChannelSummary:
    """Record channel-specific resolver facts without mixing RAW and formal semantics."""
    summary: EvidenceChannelSummary = {
        "target_source": target_source,
        "status": "unavailable",
        "facts_only": True,
    }
    if input_root != DEFAULT_INPUT_ROOT:
        summary["reason"] = "custom_input_root_resolution_skipped"
        return summary
    try:
        from zservices.trading.trading_plan_generation_service import (
            resolve_current_research_fair25d_evidence,
        )

        resolved = resolve_current_research_fair25d_evidence(
            as_of_date="9999-12-31",
            trader_types=list(_TRADERS),
            evaluation_target_source=target_source,
            horizon=25,
            primary_reason="rl_attribution",
        )
    except (ImportError, OSError, RuntimeError, TypeError, ValueError) as exc:
        summary["reason"] = f"resolver_error:{type(exc).__name__}"
        return summary
    summary["status"] = str(resolved.get("status") or "missing")
    for key in (
        "reason",
        "runtime_path",
        "replay_last_path",
        "offline_eval_report_path",
        "window_end",
        "alignment_mode",
    ):
        value = resolved.get(key)
        if isinstance(value, str) and value:
            summary[key] = value
    payload = resolved.get("offline_eval_payload")
    if isinstance(payload, Mapping):
        summary["offline_eval_payload"] = dict(payload)
    can_replace = resolved.get("can_be_used_for_replace_decision")
    if isinstance(can_replace, bool):
        summary["can_be_used_for_replace_decision"] = can_replace
    rolling_days = resolved.get("rolling_execution_day_count")
    if isinstance(rolling_days, int) and not isinstance(rolling_days, bool):
        summary["rolling_execution_day_count"] = rolling_days
    return summary


def _read_research_offline_eval(channel: EvidenceChannelSummary) -> Mapping[str, object] | None:
    """读取已解析 research channel 的 offline-eval，不把它冒充 formal-current。"""

    payload = channel.get("offline_eval_payload")
    if not isinstance(payload, Mapping):
        return None
    compact = _build_offline_eval_compact(payload)
    return compact if isinstance(compact, dict) else None


def generate_rl_attribution(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    write: bool = False,
) -> RlAttributionPayload:
    input_root_path = Path(input_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "rl_attribution_last.json"
    out_hist_dir = output_root_path / "rl_attribution_history"

    formal_evidence_summary, formal_input_sources = build_formal_evidence_summary(input_root=input_root_path)
    regime_slice = _try_read_json(input_root_path / "stock_selection_quality_regime_slice_last.json")
    review_case_pack = _try_read_json(input_root_path / "review" / "review_case_pack_last.json")
    evidence_channels = {
        "formal_current": _resolve_evidence_channel(
            input_root=input_root_path,
            target_source="formal_current",
        ),
        "policy_raw_seat_local": _resolve_evidence_channel(
            input_root=input_root_path,
            target_source="policy_raw_seat_local",
        ),
    }
    research_offline_eval = _read_research_offline_eval(evidence_channels["policy_raw_seat_local"])
    research_evidence_summary: dict[str, object] = {
        "facts_only": True,
        "source_channel": "policy_raw_seat_local",
        "status": "ok" if research_offline_eval is not None else "unavailable",
        "offline_eval": research_offline_eval,
        "claim_boundary": "研究 fair25d 只用于 RL 归因与训练假设，不构成 formal-current 晋级或替换证据。",
    }
    offline_eval = _as_dict(formal_evidence_summary.get("offline_eval"))
    evaluation_window_end = str(
        offline_eval.get("window_end")
        or _as_dict(research_offline_eval).get("window_end")
        or ""
    )
    # 共享 latest 可能等待四席成熟；复用 history，但先按实际评价日解析，
    # 让缺失状态、来源路径和席位结论消费同一对象。
    stock_selection_quality, stock_selection_quality_path = (
        _resolve_selector_quality_snapshot(
            input_root_path, expected_as_of_date=evaluation_window_end,
        )
    )

    missing_inputs = [
        key
        for key, exists in (
            (
                "offline_eval",
                isinstance(formal_evidence_summary.get("offline_eval"), dict)
                or research_offline_eval is not None,
            ),
            ("promotion_evidence", isinstance(formal_evidence_summary.get("promotion_evidence"), dict)),
            ("stock_selection_quality", isinstance(stock_selection_quality, dict)),
        )
        if not exists
    ]

    review_case_meta = _as_dict(_as_dict(review_case_pack).get("case_meta"))
    stock_selection_quality_payload = _as_dict(stock_selection_quality)
    regime_slice_payload = _as_dict(regime_slice)
    as_of_date = _latest_evidence_date(
        review_case_meta.get("as_of_date"),
        stock_selection_quality_payload.get("as_of_date"),
        regime_slice_payload.get("as_of_date"),
        _as_dict(research_offline_eval).get("window_end"),
        offline_eval.get("window_end"),
    )
    window_end = evaluation_window_end or as_of_date

    by_trader: dict[str, RlAttributionTraderRow] = {}
    expected_selector_version = _read_channel_selector_version(
        evidence_channels["formal_current"]
    )
    for trader_type in _TRADERS:
        selection_quality_summary = _build_selection_quality_summary(
            stock_selection_quality,
            trader_type,
            expected_selector_version=expected_selector_version,
            expected_as_of_date=window_end,
        )
        execution_quality_summary = _build_formal_execution_quality_summary(
            channel=evidence_channels["formal_current"],
            trader_type=trader_type,
        )
        if (
            str(evidence_channels["formal_current"].get("status") or "") != "ok"
            and execution_quality_summary.get("status") in {"missing", "insufficient_data", "unavailable"}
        ):
            execution_quality_summary = _build_research_execution_quality_summary(
                channel=evidence_channels["policy_raw_seat_local"],
                trader_type=trader_type,
            )
        risk_control_summary = _build_risk_control_summary(
            formal_channel=evidence_channels["formal_current"],
            raw_channel=evidence_channels["policy_raw_seat_local"],
            trader_type=trader_type,
        )
        regime_slice_summary = _build_regime_slice_summary(
            regime_slice,
            trader_type,
        )
        root_cause_code = _root_cause_code(
            selection_status=str(selection_quality_summary.get("status") or ""),
            execution_status=str(execution_quality_summary.get("status") or ""),
            risk_status=str(risk_control_summary.get("status") or ""),
            regime_status=str(regime_slice_summary.get("status") or ""),
        )
        next_focus = _build_next_focus(root_cause_code=root_cause_code, trader_type=trader_type)
        short_hint = _build_short_selection_quality_hint(
            stock_selection_quality, trader_type, main_summary=selection_quality_summary,
            expected_selector_version=expected_selector_version, expected_as_of_date=window_end,
        )
        if short_hint:
            next_focus = f"{next_focus} {short_hint}"
        by_trader[trader_type] = {
            "trader_type": trader_type,
            "selection_quality_summary": selection_quality_summary,
            "execution_quality_summary": execution_quality_summary,
            "risk_control_summary": risk_control_summary,
            "regime_slice_summary": regime_slice_summary,
            "root_cause_code": root_cause_code,
            "current_claim_boundary": _build_claim_boundary(
                root_cause_code=root_cause_code,
            ),
            "recommended_next_focus": next_focus,
        }

    root_cause_priority = _build_root_cause_priority(by_trader)
    top_cause = root_cause_priority[0]
    payload: RlAttributionPayload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok" if not missing_inputs else "partial_missing_inputs",
        "read_only": True,
        "input_root": input_root_path.as_posix(),
        "output_root": output_root_path.as_posix(),
        "as_of_date": as_of_date,
        "window_end": window_end,
        "missing_inputs": missing_inputs,
        "global_summary": {
            "headline": str(top_cause.get("summary") or ""),
            "claim_boundary": "该摘要只用于帮助定位 RL 当前最值得优先看的问题层，不替代正式 offline_eval / promotion_evidence 结论。",
            "next_focus": "先按 root_cause_priority 的第一项回看对应来源证据，再决定是补训练、补执行还是补治理。",
        },
        "root_cause_priority": root_cause_priority,
        "regime_slice_summary": {
            "status": "ok" if isinstance(regime_slice, dict) else "missing",
            "summary": "按 trader 汇总市场环境切片，只回答‘哪个盘面更灵/更弱’，不重算正式赚钱指标。",
        },
        "formal_evidence_summary": formal_evidence_summary,
        "research_evidence_summary": research_evidence_summary,
        "evidence_channels": evidence_channels,
        "by_trader": by_trader,
        "upstream_references": {
            "formal_evaluation": ["trading_plan_offline_eval", "promotion_evidence"],
            "training_explainer": ["stock_selection_quality", "stock_selection_quality_regime_slice"],
            "cognitive_review": ["review_case_pack"],
        },
        "evidence_paths": {
            **formal_input_sources,
            "stock_selection_quality": stock_selection_quality_path or None,
            "stock_selection_quality_regime_slice": (input_root_path / "stock_selection_quality_regime_slice_last.json").as_posix() if isinstance(regime_slice, dict) else None,
            "review_case_pack": (input_root_path / "review" / "review_case_pack_last.json").as_posix() if isinstance(review_case_pack, dict) else None,
            "research_offline_eval": str(evidence_channels["policy_raw_seat_local"].get("offline_eval_report_path") or "") or None,
        },
        "note": "该摘要分别读取 formal-current 与 policy_raw_seat_local 证据做归因导航；研究 fair25d 不冒充正式晋级证据，不重算收益/回撤/胜率/换手，不自动改参数、不自动晋级。",
    }

    if write:
        _safe_write_json(out_last, payload)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist_dir / f"{as_of_date or 'unknown'}__{stamp}.json", payload)
    return payload


__all__ = ["DEFAULT_INPUT_ROOT", "DEFAULT_OUTPUT_ROOT", "generate_rl_attribution"]
