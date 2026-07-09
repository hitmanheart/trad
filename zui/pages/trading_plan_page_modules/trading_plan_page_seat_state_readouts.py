"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_seat_state_readouts.py
文件名：trading_plan_page_seat_state_readouts.py
文件职责：
- 构造交易计划页面的团队席位 / held 证据只读读板；
- 仅做 UI 展示数据整理，不参与交易计划生成、下单、仓位裁决。
"""

from __future__ import annotations

_TRADER_LABELS: dict[str, str] = {
    "stable": "稳健席位",
    "trend": "趋势席位",
    "opportunistic": "机会席位",
    "explorer": "探索席位",
}

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _as_dict(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _as_dict_rows(value: object) -> JsonRows:
    return [_as_dict(item) for item in _as_list(value) if isinstance(item, dict)]


def _int_or_zero(value: object) -> int:
    try:
        if isinstance(value, str | bytes | bytearray):
            return int(value)
        if isinstance(value, int):
            return int(value)
        if isinstance(value, float):
            return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    return 0


def _to_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, int | float | str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _label_trader(trader: object) -> str:
    key = str(trader or "").strip()
    return _TRADER_LABELS.get(key, key or "未知席位")


def _label_non_buy_reason(reason: object) -> str:
    key = str(reason or "").strip().lower()
    mapping = {
        "seat_blocked": "席位限制阻断新买入",
        "filter_out": "标的未通过当前 Trader 过滤",
        "held_keep_minimal": "已有持仓继续观察",
        "held_reduce_minimal": "已有持仓触发最小减仓判断",
        "held_exit_minimal": "已有持仓触发最小卖出判断",
        "non_buy_without_reason": "未记录非买入原因",
    }
    return mapping.get(key, str(reason or "未知原因"))


def _label_held_reasoning_key(reason: object) -> str:
    key = str(reason or "").strip().lower()
    mapping = {
        "held_add_minimal": "保守加仓",
        "held_reduce_minimal": "减仓保护",
        "held_exit_minimal": "卖出保护",
        "held_keep_minimal": "继续观察",
    }
    return mapping.get(key, str(reason or "未知原因"))


def _fmt_pct_compact(value: object) -> str:
    number = _to_float(value)
    if number is None:
        return ""
    return f"{number * 100.0:.1f}%"


def _fmt_money_compact(value: object) -> str:
    number = _to_float(value)
    if number is None:
        return ""
    return f"{number:,.2f}"


def _parse_pct_text(value: object) -> float | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("%"):
        text = text[:-1]
    try:
        return float(text) / 100.0
    except ValueError:
        return None


def _parse_money_text(value: object) -> float | None:
    text = str(value or "").strip().replace(",", "")
    if not text or text == "-":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _build_held_reasoning_summary_line(summary: JsonDict | None) -> str:
    payload = _as_dict(summary)
    reason_counts = _as_dict(payload.get("held_reasoning_snapshot_reason_counts"))
    if not reason_counts:
        return ""
    ordered = sorted(reason_counts.items(), key=lambda kv: (-_int_or_zero(kv[1]), str(kv[0] or "")))
    parts = [
        f"{_label_held_reasoning_key(reason)}{_int_or_zero(count)}次"
        for reason, count in ordered[:2]
        if _int_or_zero(count) > 0
    ]
    if not parts:
        return ""
    return "持仓原因=" + "、".join(parts)


def _build_held_reasoning_examples_note(summary: JsonDict | None) -> str:
    payload = _as_dict(summary)
    examples = _as_dict_rows(payload.get("held_reasoning_snapshot_examples"))
    if not examples:
        return ""
    rendered: list[str] = []
    for row in examples[:2]:
        symbol = str(row.get("symbol") or "").strip()
        reason_label = _label_held_reasoning_key(row.get("reasoning_key"))
        current_ratio = _fmt_pct_compact(row.get("current_position_ratio"))
        target_ratio = _fmt_pct_compact(row.get("target_position"))
        approved_buying_power = _fmt_money_compact(row.get("approved_buying_power"))
        deployable_cash = _fmt_money_compact(row.get("deployable_cash"))
        bits: list[str] = []
        if current_ratio or target_ratio:
            current_text = current_ratio or "未知"
            target_text = target_ratio or "未知"
            bits.append(f"当前仓位={current_text}->目标={target_text}")
        if approved_buying_power:
            bits.append(f"可批资金={approved_buying_power}")
        if deployable_cash:
            bits.append(f"可动用={deployable_cash}")
        style_metrics = _as_dict(row.get("style_metrics"))
        trend_strength = _fmt_pct_compact(style_metrics.get("trend_strength"))
        if trend_strength:
            bits.append(f"趋势强度={trend_strength}")
        prefix = symbol or "未知标的"
        if bits:
            rendered.append(f"{prefix} {reason_label}（{'；'.join(bits)}）")
        else:
            rendered.append(f"{prefix} {reason_label}")
    if not rendered:
        return ""
    return "样例=" + "；".join(rendered)


def _build_single_trader_held_reasoning_rows(summary: JsonDict | None) -> list[dict[str, str]]:
    payload = _as_dict(summary)
    examples = _as_dict_rows(payload.get("held_reasoning_snapshot_examples"))
    rows: list[dict[str, str]] = []
    for row in examples[:5]:
        symbol = str(row.get("symbol") or "").strip() or "未知标的"
        reason_label = _label_held_reasoning_key(row.get("reasoning_key"))
        current_ratio = _fmt_pct_compact(row.get("current_position_ratio")) or "未知"
        target_ratio = _fmt_pct_compact(row.get("target_position")) or "未知"
        approved_buying_power = _fmt_money_compact(row.get("approved_buying_power")) or "-"
        deployable_cash = _fmt_money_compact(row.get("deployable_cash")) or "-"
        style_metrics = _as_dict(row.get("style_metrics"))
        trend_strength = _fmt_pct_compact(style_metrics.get("trend_strength")) or "-"
        rows.append(
            {
                "标的": symbol,
                "动作原因": reason_label,
                "当前仓位": current_ratio,
                "目标仓位": target_ratio,
                "可批资金": approved_buying_power,
                "可动用": deployable_cash,
                "趋势强度": trend_strength,
            }
        )
    return rows


def _build_signal_held_snapshot_brief(row: JsonDict | None) -> str:
    payload = _as_dict(row)
    snapshot = _as_dict(payload.get("held_reasoning_snapshot"))
    if not snapshot:
        return ""
    current_ratio = _fmt_pct_compact(snapshot.get("current_position_ratio"))
    target_ratio = _fmt_pct_compact(snapshot.get("target_position"))
    approved_buying_power = _fmt_money_compact(snapshot.get("approved_buying_power"))
    deployable_cash = _fmt_money_compact(snapshot.get("deployable_cash"))
    bits: list[str] = []
    if current_ratio or target_ratio:
        current_text = current_ratio or "未知"
        target_text = target_ratio or "未知"
        bits.append(f"当前仓位={current_text}->目标={target_text}")
    if approved_buying_power:
        bits.append(f"可批资金={approved_buying_power}")
    if deployable_cash:
        bits.append(f"可动用={deployable_cash}")
    style_metrics = _as_dict(snapshot.get("style_metrics"))
    trend_strength = _fmt_pct_compact(style_metrics.get("trend_strength"))
    if trend_strength:
        bits.append(f"趋势强度={trend_strength}")
    if not bits:
        return ""
    return "结构化证据=" + "；".join(bits)


def _build_single_trader_seat_state_action_readout(
    trader_name: str,
    summary: JsonDict | None,
) -> JsonDict | None:
    payload = _as_dict(summary)
    if not payload:
        return None
    action_counts = _as_dict(payload.get("action_counts"))
    mode_counts = _as_dict(payload.get("seat_action_mode_counts"))
    non_buy_counts = _as_dict(payload.get("non_buy_reason_counts"))
    sell_signal_count = _int_or_zero(payload.get("sell_signal_symbol_count"))
    blocked_count = _int_or_zero(payload.get("seat_blocked_count"))
    limited_buy_count = _int_or_zero(mode_counts.get("limited_buy"))
    active_buy_count = _int_or_zero(mode_counts.get("active_buy"))
    held_reduce_count = _int_or_zero(mode_counts.get("held_reduce"))
    held_exit_count = _int_or_zero(mode_counts.get("held_exit"))
    held_keep_count = _int_or_zero(mode_counts.get("held_keep"))
    held_add_count = _int_or_zero(payload.get("held_add_count"))
    hold_count = _int_or_zero(action_counts.get("hold"))
    buy_count = _int_or_zero(action_counts.get("buy"))
    sell_count = _int_or_zero(action_counts.get("sell"))
    sellable_max = _int_or_zero(payload.get("sellable_symbol_count_max"))
    locked_max = _int_or_zero(payload.get("locked_symbol_count_max"))
    reserve_avg = payload.get("cash_reserve_ratio_avg")
    reserve_max = payload.get("cash_reserve_ratio_max")

    if blocked_count > 0:
        headline = f"席位限制阻断新买入 {blocked_count} 次"
    elif limited_buy_count > 0:
        headline = f"席位限制缩买 {limited_buy_count} 次"
    elif held_add_count > 0:
        headline = f"已出现持仓后谨慎加仓 {held_add_count} 次"
    elif held_reduce_count > 0:
        headline = f"已出现最小减仓判断 {held_reduce_count} 次"
    elif sell_signal_count > 0:
        headline = f"已出现最小卖出信号 {sell_signal_count} 只"
    elif buy_count > 0 and active_buy_count > 0:
        headline = f"今天以正常新增买入为主（{buy_count} 次）"
    elif held_keep_count > 0:
        headline = f"今天以持仓观察为主（{held_keep_count} 次）"
    else:
        headline = f"今天以持有观察为主（hold={hold_count}）"

    bits = [
        f"buy={buy_count}",
        f"hold={hold_count}",
        f"sell={sell_count}",
    ]
    if limited_buy_count > 0:
        bits.append(f"缩买={limited_buy_count}")
    if blocked_count > 0:
        bits.append(f"冻结阻断={blocked_count}")
    if reserve_avg is not None:
        reserve_avg_number = _to_float(reserve_avg)
        if reserve_avg_number is not None:
            bits.append(f"保留现金均值={reserve_avg_number * 100.0:.1f}%")
    if reserve_max is not None:
        reserve_max_number = _to_float(reserve_max)
        if reserve_max_number is not None:
            bits.append(f"保留现金峰值={reserve_max_number * 100.0:.1f}%")
    if sellable_max > 0:
        bits.append(f"可卖仓位最多={sellable_max}")
    if locked_max > 0:
        bits.append(f"锁仓最多={locked_max}")
    if sell_signal_count > 0:
        bits.append(f"卖出信号={sell_signal_count}")
    if held_add_count > 0:
        bits.append(f"持仓谨慎加仓={held_add_count}")
    if held_reduce_count > 0:
        bits.append(f"持仓减仓判断={held_reduce_count}")
    if held_exit_count > 0:
        bits.append(f"持仓卖出判断={held_exit_count}")
    if held_keep_count > 0:
        bits.append(f"持仓继续观察={held_keep_count}")
    held_reasoning_summary_line = _build_held_reasoning_summary_line(payload)
    if held_reasoning_summary_line:
        bits.append(held_reasoning_summary_line)

    top_reason = ""
    if non_buy_counts:
        ordered = sorted(non_buy_counts.items(), key=lambda kv: (-_int_or_zero(kv[1]), str(kv[0] or "")))
        top_reason = "；".join([f"{_label_non_buy_reason(k)}={_int_or_zero(v)}" for k, v in ordered[:2]])
    held_reasoning_examples_line = _build_held_reasoning_examples_note(payload)
    if held_reasoning_examples_line:
        top_reason = "；".join([x for x in [top_reason, held_reasoning_examples_line] if str(x).strip()])
    held_reasoning_rows = _build_single_trader_held_reasoning_rows(payload)

    return {
        "trader": _label_trader(trader_name),
        "headline": headline,
        "summary_line": "；".join(bits),
        "note": top_reason,
        "held_add_count": held_add_count,
        "cash_reserve_ratio_avg": reserve_avg,
        "held_reasoning_summary_line": held_reasoning_summary_line,
        "held_reasoning_examples_line": held_reasoning_examples_line,
        "held_reasoning_rows": held_reasoning_rows,
    }


def _build_team_trader_seat_state_action_rows(
    window_by_trader: JsonDict | None,
) -> JsonRows:
    payload = _as_dict(window_by_trader)
    rows: JsonRows = []
    ordered = [x for x in ["stable", "trend", "opportunistic", "explorer"] if x in payload] + [
        x for x in payload.keys() if x not in {"stable", "trend", "opportunistic", "explorer", "default"}
    ]
    for trader_name in ordered:
        node = _as_dict(payload.get(trader_name))
        diagnostics = _as_dict(node.get("diagnostics"))
        trader_diag = _as_dict(diagnostics.get("trader"))
        summary = _as_dict(trader_diag.get("seat_state_action_summary"))
        row = _build_single_trader_seat_state_action_readout(str(trader_name), summary)
        if isinstance(row, dict) and row:
            rows.append(row)
    return rows


def _build_team_trader_seat_state_action_evidence_rows(
    action_rows: JsonRows | None,
) -> list[dict[str, str]]:
    rows = _as_dict_rows(action_rows)
    out: list[dict[str, str]] = []
    for row in rows:
        trader = str(row.get("trader") or "").strip() or "未知席位"
        detail_rows = _as_dict_rows(row.get("held_reasoning_rows"))
        for detail in detail_rows[:3]:
            out.append(
                {
                    "席位": trader,
                    "标的": str(detail.get("标的") or ""),
                    "动作原因": str(detail.get("动作原因") or ""),
                    "当前仓位": str(detail.get("当前仓位") or ""),
                    "目标仓位": str(detail.get("目标仓位") or ""),
                    "可批资金": str(detail.get("可批资金") or ""),
                    "可动用": str(detail.get("可动用") or ""),
                    "趋势强度": str(detail.get("趋势强度") or ""),
                }
            )
    return out


def _build_team_trader_held_reasoning_comparison_rows(
    action_rows: JsonRows | None,
) -> list[dict[str, str]]:
    rows = _as_dict_rows(action_rows)
    out: list[dict[str, str]] = []
    for row in rows:
        trader = str(row.get("trader") or "").strip() or "未知席位"
        detail_rows = _as_dict_rows(row.get("held_reasoning_rows"))
        lead = _as_dict(detail_rows[0]) if detail_rows else {}
        action_reason = str(lead.get("动作原因") or "").strip()
        if not action_reason:
            headline = str(row.get("headline") or "").strip()
            action_reason = headline or "暂无 held 证据"
        current_ratio_value = _parse_pct_text(lead.get("当前仓位"))
        target_ratio_value = _parse_pct_text(lead.get("目标仓位"))
        trend_strength_value = _parse_pct_text(lead.get("趋势强度"))
        approved_buying_power_value = _parse_money_text(lead.get("可批资金"))
        deployable_cash_value = _parse_money_text(lead.get("可动用"))
        anomaly_bits: list[str] = []
        if action_reason == "保守加仓":
            if (
                current_ratio_value is not None
                and current_ratio_value >= 0.08
                and target_ratio_value is not None
                and target_ratio_value > current_ratio_value
            ):
                anomaly_bits.append("高仓位仍想加仓")
            if (
                trend_strength_value is not None
                and trend_strength_value <= 0.015
                and target_ratio_value is not None
                and target_ratio_value > 0.0
            ):
                anomaly_bits.append("趋势偏弱仍想加仓")
            if (
                target_ratio_value is not None
                and current_ratio_value is not None
                and target_ratio_value <= current_ratio_value
            ):
                anomaly_bits.append("想加仓但目标未高于当前仓位")
            if (
                approved_buying_power_value is not None
                and approved_buying_power_value <= 0.0
            ) or (deployable_cash_value is not None and deployable_cash_value <= 0.0):
                anomaly_bits.append("预算已接近用尽")
        elif action_reason == "继续观察":
            if current_ratio_value is not None and current_ratio_value >= 0.08:
                anomaly_bits.append("高仓位继续观察")
            if trend_strength_value is not None and trend_strength_value <= 0.01:
                anomaly_bits.append("趋势偏弱仍未减仓")
        elif (
            action_reason == "减仓保护"
            and current_ratio_value is not None
            and target_ratio_value is not None
            and target_ratio_value >= current_ratio_value
        ):
            anomaly_bits.append("减仓判断但目标未低于当前仓位")
        anomaly_text = "；".join(anomaly_bits) if anomaly_bits else "-"
        out.append(
            {
                "席位": trader,
                "主动作": action_reason,
                "当前仓位": str(lead.get("当前仓位") or "-"),
                "目标仓位": str(lead.get("目标仓位") or "-"),
                "可批资金": str(lead.get("可批资金") or "-"),
                "可动用": str(lead.get("可动用") or "-"),
                "趋势强度": str(lead.get("趋势强度") or "-"),
                "异常提示": anomaly_text,
                "动作摘要": str(row.get("headline") or ""),
            }
        )
    return out


def _build_team_trader_held_reasoning_comparison_summary_line(
    rows: JsonRows | None,
) -> str:
    payload = _as_dict_rows(rows)
    if not payload:
        return ""
    parts: list[str] = []
    for row in payload[:4]:
        trader = str(row.get("席位") or "").strip()
        action = str(row.get("主动作") or "").strip()
        if trader and action:
            parts.append(f"{trader}={action}")
    if not parts:
        return ""
    return "4个席位持仓动作对比：" + "；".join(parts)


def _build_team_trader_held_reasoning_alert_summary_line(
    rows: JsonRows | None,
) -> str:
    payload = _as_dict_rows(rows)
    flagged: list[str] = []
    for row in payload[:4]:
        alert = str(row.get("异常提示") or "").strip()
        trader = str(row.get("席位") or "").strip()
        if not trader or not alert or alert == "-":
            continue
        flagged.append(f"{trader}={alert}")
    if not flagged:
        return ""
    return "重点盯盘：" + "；".join(flagged)


def _build_team_trader_held_add_summary_line(action_rows: JsonRows | None) -> str:
    rows = _as_dict_rows(action_rows)
    held_add_rows: list[tuple[str, int]] = []
    for row in rows:
        count = _int_or_zero(row.get("held_add_count"))
        if count <= 0:
            continue
        held_add_rows.append((str(row.get("trader") or "未知席位"), count))
    if not held_add_rows:
        return ""
    parts = [f"{trader} {count} 次" for trader, count in held_add_rows[:3]]
    return "本轮已观察到持仓后谨慎加仓：" + "；".join(parts)
