"""
文件路径：strategies/ai_traders/trader_runtime_base.py
文件名：trader_runtime_base.py
文件职责：为 4 个正式 trader 提供统一的轻量 runtime 基座，只收口身份元信息与状态摘要，不承载训练/预测壳。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import SupportsFloat, SupportsIndex, cast

import pandas as pd

from .trader_runtime_contracts import JsonDict, TraderLearningFieldsPayload, TraderRuntimeStatusPayload, TraderSignalPayload
from .trader_runtime_support import (
    apply_buy_side_seat_state,
    attach_named_seat_state_features,
    build_learning_fields_output,
    build_runtime_status_summary,
    compute_named_seat_current_position_ratio,
    extract_named_seat_state,
    extract_symbol_from_ohlcv,
    resolve_learning_fields_candidate_cached,
)

FORMAL_TRAINING_ENTRYPOINT = "zservices/training/rl_training_runtime.py"
FORMAL_RUNTIME_SURFACE = "signal_and_learning_fields_only"
TRAINING_ENTRY_BOUNDARY = "legacy_compatibility_only"
CONTRACT_RUNTIME_ONLY_ROLE = "contract_runtime_only"
_TRADER_RUNTIME_SAFE_FLOAT_EXCEPTIONS = (TypeError, ValueError)
_LEGACY_RULE_COMPATIBILITY_COUNT_EXCEPTIONS = (TypeError, ValueError)
FloatInput = str | bytes | bytearray | SupportsFloat | SupportsIndex


class TraderRuntimeBase:
    """4 个正式 trader 共用的轻量运行时基座。

    设计边界：
    - 这里只统一 trader 的身份字段、边界留痕与状态摘要；
    - 不提供 `predict / save_model / load_model / train_model` 等历史兼容壳；
    - 正式成员资格仍由 runtime contract 决定，不由是否继承本类决定。
    """

    TRADER_TYPE = ""
    SEAT_ID = ""
    PRIMARY_CLASS_NAME = ""
    COMPAT_RULE_FIXED_PRESET = False

    def __init__(
        self,
        config: Mapping[str, object] | None = None,
        *,
        compatibility_role: str = CONTRACT_RUNTIME_ONLY_ROLE,
    ) -> None:
        self.config = dict(config or {})
        self.trader_type = self._resolve_trader_type()
        self.seat_id = self._resolve_seat_id()
        self.primary_class_name = self._resolve_primary_class_name()
        self.trader_id = str(self.config.get("trader_id", self.__class__.__name__) or self.__class__.__name__)
        self.version = str(self.config.get("version", "1.0.0") or "1.0.0")
        self.is_trained = bool(getattr(self, "is_trained", False))
        self.enable_fundamental = bool(self.config.get("enable_fundamental", False))
        self.training_entry_boundary = TRAINING_ENTRY_BOUNDARY
        self.formal_training_entrypoint = FORMAL_TRAINING_ENTRYPOINT
        self.formal_runtime_surface = FORMAL_RUNTIME_SURFACE
        self.compatibility_role = str(compatibility_role or CONTRACT_RUNTIME_ONLY_ROLE)
        self.legacy_training_shell_present = False
        self.legacy_prediction_shell_present = False
        self.legacy_prediction_entrypoint = "none"

    @classmethod
    def _resolve_trader_type(cls) -> str:
        raw = str(getattr(cls, "TRADER_TYPE", "") or "").strip().lower()
        if raw:
            return raw
        name = str(cls.__name__ or "").strip()
        return name[:-6].lower() if name.endswith("Trader") and len(name) > 6 else name.lower()

    @classmethod
    def _resolve_seat_id(cls) -> str:
        raw = str(getattr(cls, "SEAT_ID", "") or "").strip().lower()
        return raw or cls._resolve_trader_type()

    @classmethod
    def _resolve_primary_class_name(cls) -> str:
        raw = str(getattr(cls, "PRIMARY_CLASS_NAME", "") or "").strip()
        return raw or str(cls.__name__ or "").strip()

    def _runtime_trader_type(self) -> str:
        raw = str(getattr(self, "trader_type", "") or "").strip().lower()
        return raw or self._resolve_trader_type()

    def _runtime_seat_id(self) -> str:
        raw = str(getattr(self, "seat_id", "") or "").strip().lower()
        return raw or self._resolve_seat_id()

    def _runtime_primary_class_name(self) -> str:
        raw = str(getattr(self, "primary_class_name", "") or "").strip()
        return raw or self._resolve_primary_class_name()

    @staticmethod
    def _safe_float(value: object, default: float = 0.0) -> float:
        try:
            if value in {None, ""}:
                return float(default)
            num = float(cast(FloatInput, value))
            if num != num:
                return float(default)
            return float(num)
        except _TRADER_RUNTIME_SAFE_FLOAT_EXCEPTIONS:
            return float(default)

    def _extract_current_symbol_position(self, portfolio_context: Mapping[str, object] | None) -> JsonDict:
        payload = portfolio_context if isinstance(portfolio_context, dict) else {}
        position = payload.get("current_symbol_position") if isinstance(payload.get("current_symbol_position"), dict) else {}
        return dict(position) if isinstance(position, dict) else {}

    def _has_current_position(self, current_symbol_position: Mapping[str, object] | None) -> bool:
        position = current_symbol_position if isinstance(current_symbol_position, dict) else {}
        return bool(self._safe_float(position.get("shares_total"), 0.0) > 0.0)

    def _extract_seat_state(self, portfolio_context: Mapping[str, object] | None) -> JsonDict:
        seat_state = extract_named_seat_state(portfolio_context, self._runtime_seat_id())
        return dict(seat_state) if isinstance(seat_state, dict) and seat_state else {}

    def _apply_buy_side_signal(
        self,
        signal: Mapping[str, object],
        *,
        portfolio_context: Mapping[str, object] | None,
    ) -> TraderSignalPayload:
        return apply_buy_side_seat_state(signal, portfolio_context=portfolio_context, seat_id=self._runtime_seat_id())

    def _attach_seat_state_features(
        self,
        signal: Mapping[str, object],
        *,
        portfolio_context: Mapping[str, object] | None,
    ) -> TraderSignalPayload:
        return attach_named_seat_state_features(signal, portfolio_context=portfolio_context, seat_id=self._runtime_seat_id())

    def _current_position_ratio(
        self,
        *,
        current_symbol_position: Mapping[str, object] | None,
        seat_state: Mapping[str, object] | None,
        last_price: float,
    ) -> float:
        return compute_named_seat_current_position_ratio(
            current_symbol_position=current_symbol_position,
            seat_state=seat_state,
            last_price=last_price,
        )

    def _build_held_position_context(
        self,
        *,
        portfolio_context: Mapping[str, object] | None,
        last_price: float,
    ) -> JsonDict:
        current_symbol_position = self._extract_current_symbol_position(portfolio_context)
        seat_state = self._extract_seat_state(portfolio_context)
        return {
            "current_symbol_position": dict(current_symbol_position),
            "has_position": bool(self._has_current_position(current_symbol_position)),
            "shares_total": float(max(0.0, self._safe_float(current_symbol_position.get("shares_total"), 0.0))),
            "sellable_shares": float(max(0.0, self._safe_float(current_symbol_position.get("sellable_shares"), 0.0))),
            "locked_shares_today": float(max(0.0, self._safe_float(current_symbol_position.get("locked_shares_today"), 0.0))),
            "avg_cost": float(max(0.0, self._safe_float(current_symbol_position.get("avg_cost"), 0.0))),
            "seat_state": dict(seat_state),
            "current_position_ratio": float(
                self._current_position_ratio(
                    current_symbol_position=current_symbol_position,
                    seat_state=seat_state,
                    last_price=float(last_price),
                )
            ),
        }

    def _build_seat_budget_snapshot(
        self,
        *,
        current_symbol_position: Mapping[str, object] | None,
        seat_state: Mapping[str, object] | None,
        last_price: float,
    ) -> dict[str, float]:
        position = current_symbol_position if isinstance(current_symbol_position, dict) else {}
        seat = seat_state if isinstance(seat_state, dict) else {}
        shares_total = float(max(0.0, self._safe_float(position.get("shares_total"), 0.0)))
        approved_buying_power = float(max(0.0, self._safe_float(seat.get("approved_buying_power"), 0.0)))
        deployable_cash = float(max(0.0, self._safe_float(seat.get("deployable_cash"), 0.0)))
        reserved_cash = float(max(0.0, self._safe_float(seat.get("reserved_cash"), 0.0)))
        committed_capital = float(max(0.0, self._safe_float(seat.get("committed_capital"), 0.0)))
        current_market_value = float(max(0.0, shares_total * max(0.0, float(last_price or 0.0))))
        total_seat_capital = float(max(1.0, committed_capital + deployable_cash + reserved_cash, approved_buying_power, current_market_value))
        return {
            "approved_buying_power": float(approved_buying_power),
            "deployable_cash": float(deployable_cash),
            "reserved_cash": float(reserved_cash),
            "committed_capital": float(committed_capital),
            "current_market_value": float(current_market_value),
            "total_seat_capital": float(total_seat_capital),
        }

    def _extract_experiment_flags(self, portfolio_context: Mapping[str, object] | None) -> JsonDict:
        payload = portfolio_context if isinstance(portfolio_context, dict) else {}
        flags = payload.get("experiment_flags") if isinstance(payload.get("experiment_flags"), dict) else {}
        return dict(flags) if isinstance(flags, dict) else {}

    def _experiment_enabled(self, portfolio_context: Mapping[str, object] | None, flag_name: str) -> bool:
        flags = self._extract_experiment_flags(portfolio_context)
        return bool(flags.get(str(flag_name or "").strip()))

    def _build_held_add_budget_context(
        self,
        *,
        current_position_ratio: float,
        current_symbol_position: Mapping[str, object] | None,
        seat_state: Mapping[str, object] | None,
        last_price: float,
    ) -> dict[str, float]:
        seat_budget = self._build_seat_budget_snapshot(
            current_symbol_position=current_symbol_position,
            seat_state=seat_state,
            last_price=last_price,
        )
        total_seat_capital = float(seat_budget["total_seat_capital"])
        approved_buying_power = float(seat_budget["approved_buying_power"])
        max_additional_ratio = float(min(1.0, max(0.0, approved_buying_power / total_seat_capital))) if total_seat_capital > 0.0 else 0.0
        max_affordable_target = float(min(1.0, max(0.0, float(current_position_ratio) + max_additional_ratio)))
        out = dict(seat_budget)
        out["max_additional_ratio"] = float(max_additional_ratio)
        out["max_affordable_target"] = float(max_affordable_target)
        return out

    def _cap_held_add_target(
        self,
        *,
        desired_target: float,
        current_position_ratio: float,
        budget_context: Mapping[str, object] | None,
    ) -> float:
        current_ratio = float(max(0.0, min(1.0, self._safe_float(current_position_ratio, 0.0))))
        raw_desired = float(max(current_ratio, min(1.0, self._safe_float(desired_target, current_ratio))))
        budget = budget_context if isinstance(budget_context, dict) else {}
        affordable_target = float(
            max(
                current_ratio,
                min(1.0, self._safe_float(budget.get("max_affordable_target"), raw_desired)),
            )
        )
        return float(max(current_ratio, min(raw_desired, affordable_target)))

    def _has_held_add_budget(
        self,
        *,
        budget_context: Mapping[str, object] | None,
        current_position_ratio: float,
    ) -> bool:
        budget = budget_context if isinstance(budget_context, dict) else {}
        approved_buying_power = float(max(0.0, self._safe_float(budget.get("approved_buying_power"), 0.0)))
        deployable_cash = float(max(0.0, self._safe_float(budget.get("deployable_cash"), 0.0)))
        max_affordable_target = float(max(0.0, self._safe_float(budget.get("max_affordable_target"), 0.0)))
        current_ratio = float(max(0.0, self._safe_float(current_position_ratio, 0.0)))
        return bool(
            approved_buying_power > 0.0
            and deployable_cash > 0.0
            and max_affordable_target > current_ratio + 1e-9
        )

    def _min_increment_satisfied(
        self,
        *,
        target_position: float,
        current_position_ratio: float,
        min_increment: float,
    ) -> bool:
        target = float(max(0.0, self._safe_float(target_position, 0.0)))
        current_ratio = float(max(0.0, self._safe_float(current_position_ratio, 0.0)))
        minimum = float(max(0.0, self._safe_float(min_increment, 0.0)))
        increment = float(max(0.0, target - current_ratio))
        return bool(increment > minimum)

    def _build_reasoning_text(
        self,
        prefix: str,
        items: list[tuple[str, object, str | None]] | None = None,
    ) -> str:
        parts: list[str] = []
        for key, value, float_format in list(items or []):
            if float_format is None:
                parts.append(f"{key}={value}")
                continue
            parts.append(f"{key}={format(self._safe_float(value, 0.0), float_format)}")
        return f"{str(prefix)}({','.join(parts)})"

    def _build_held_reasoning_snapshot(
        self,
        prefix: str,
        *,
        metric_items: list[tuple[str, object, str | None]] | None = None,
        sellable_shares: float,
        locked_shares_today: float,
        current_position_ratio: float,
        avg_cost: float,
        target_label: str | None = None,
        target_position: float | None = None,
        approved_buying_power: float | None = None,
        deployable_cash: float | None = None,
    ) -> JsonDict:
        style_metrics: JsonDict = {}
        metric_sequence: list[tuple[str, object, str | None]] = []
        for key, value, float_format in list(metric_items or []):
            normalized_value: object
            if float_format is None:
                normalized_value = value
            else:
                normalized_value = float(self._safe_float(value, 0.0))
            style_metrics[str(key)] = normalized_value
            metric_sequence.append((str(key), normalized_value, float_format))

        snapshot: JsonDict = {
            "reasoning_key": str(prefix),
            "style_metrics": dict(style_metrics),
            "metric_sequence": list(metric_sequence),
            "sellable_shares": float(max(0.0, self._safe_float(sellable_shares, 0.0))),
            "locked_shares_today": float(max(0.0, self._safe_float(locked_shares_today, 0.0))),
            "current_position_ratio": float(max(0.0, self._safe_float(current_position_ratio, 0.0))),
            "avg_cost": float(max(0.0, self._safe_float(avg_cost, 0.0))),
        }
        if target_label:
            snapshot["target_position_label"] = str(target_label)
            snapshot["target_position"] = float(max(0.0, self._safe_float(target_position, 0.0)))
        if approved_buying_power is not None:
            snapshot["approved_buying_power"] = float(max(0.0, self._safe_float(approved_buying_power, 0.0)))
        if deployable_cash is not None:
            snapshot["deployable_cash"] = float(max(0.0, self._safe_float(deployable_cash, 0.0)))
        return snapshot

    def _build_reasoning_text_from_snapshot(self, snapshot: Mapping[str, object] | None) -> str:
        payload = snapshot if isinstance(snapshot, dict) else {}
        prefix = str(payload.get("reasoning_key") or "").strip() or "held_reasoning"
        raw_metric_sequence = payload.get("metric_sequence")
        metric_sequence = raw_metric_sequence if isinstance(raw_metric_sequence, list) else []
        items: list[tuple[str, object, str | None]] = []
        for row in metric_sequence:
            if isinstance(row, tuple) and len(row) == 3:
                items.append((str(row[0]), row[1], row[2]))
            elif isinstance(row, list) and len(row) == 3:
                items.append((str(row[0]), row[1], row[2]))
        items.extend(
            [
                ("sellable", payload.get("sellable_shares"), ".0f"),
                ("locked", payload.get("locked_shares_today"), ".0f"),
                ("current_position_ratio", payload.get("current_position_ratio"), ".4f"),
            ]
        )
        target_label = str(payload.get("target_position_label") or "").strip()
        if target_label:
            items.append((target_label, payload.get("target_position"), ".4f"))
        items.append(("avg_cost", payload.get("avg_cost"), ".4f"))
        if "approved_buying_power" in payload:
            items.append(("approved_buying_power", payload.get("approved_buying_power"), ".2f"))
        if "deployable_cash" in payload:
            items.append(("deployable_cash", payload.get("deployable_cash"), ".2f"))
        return self._build_reasoning_text(prefix, items)

    def _build_held_reasoning(
        self,
        prefix: str,
        *,
        metric_items: list[tuple[str, object, str | None]] | None = None,
        sellable_shares: float,
        locked_shares_today: float,
        current_position_ratio: float,
        avg_cost: float,
        target_label: str | None = None,
        target_position: float | None = None,
        approved_buying_power: float | None = None,
        deployable_cash: float | None = None,
    ) -> str:
        snapshot = self._build_held_reasoning_snapshot(
            prefix,
            metric_items=metric_items,
            sellable_shares=sellable_shares,
            locked_shares_today=locked_shares_today,
            current_position_ratio=current_position_ratio,
            avg_cost=avg_cost,
            target_label=target_label,
            target_position=target_position,
            approved_buying_power=approved_buying_power,
            deployable_cash=deployable_cash,
        )
        return self._build_reasoning_text_from_snapshot(snapshot)

    def _build_held_signal(
        self,
        *,
        action: str,
        position: float,
        confidence: float,
        intended_target_position: float,
        source: str,
        current_symbol_position: Mapping[str, object] | None,
        portfolio_context: Mapping[str, object] | None,
        reasoning: str,
        reasoning_snapshot: Mapping[str, object] | None = None,
        seat_action_mode: str | None = None,
        extra_fields: Mapping[str, object] | None = None,
    ) -> TraderSignalPayload:
        out: JsonDict = {}
        if isinstance(extra_fields, dict) and extra_fields:
            out.update(extra_fields)
        out.update(
            {
            "action": str(action),
            "position": float(position),
            "confidence": float(confidence),
            "local_intended_target_position_before_position_sizing": float(intended_target_position),
            "source": str(source),
            "current_symbol_position": dict(current_symbol_position or {}),
            "seat_state_applied": True,
            "reasoning": str(reasoning),
            }
        )
        if isinstance(reasoning_snapshot, dict) and reasoning_snapshot:
            out["held_reasoning_snapshot"] = dict(reasoning_snapshot)
        if seat_action_mode:
            out["seat_action_mode"] = str(seat_action_mode)
        if str(action).lower() == "buy":
            final = self._apply_buy_side_signal(out, portfolio_context=portfolio_context)
            final.pop("last_price", None)
            return final
        return self._attach_seat_state_features(out, portfolio_context=portfolio_context)

    def _build_held_reduce_signal(
        self,
        *,
        position: float,
        confidence: float,
        source: str,
        current_symbol_position: Mapping[str, object] | None,
        portfolio_context: Mapping[str, object] | None,
        reasoning: str,
        reasoning_snapshot: Mapping[str, object] | None = None,
        extra_fields: Mapping[str, object] | None = None,
    ) -> TraderSignalPayload:
        return self._build_held_signal(
            action="sell",
            position=position,
            confidence=confidence,
            intended_target_position=position,
            source=source,
            current_symbol_position=current_symbol_position,
            portfolio_context=portfolio_context,
            reasoning=reasoning,
            reasoning_snapshot=reasoning_snapshot,
            seat_action_mode="held_reduce",
            extra_fields=extra_fields,
        )

    def _build_held_exit_signal(
        self,
        *,
        confidence: float,
        source: str,
        current_symbol_position: Mapping[str, object] | None,
        portfolio_context: Mapping[str, object] | None,
        reasoning: str,
        reasoning_snapshot: Mapping[str, object] | None = None,
        extra_fields: Mapping[str, object] | None = None,
    ) -> TraderSignalPayload:
        return self._build_held_signal(
            action="sell",
            position=0.0,
            confidence=confidence,
            intended_target_position=0.0,
            source=source,
            current_symbol_position=current_symbol_position,
            portfolio_context=portfolio_context,
            reasoning=reasoning,
            reasoning_snapshot=reasoning_snapshot,
            seat_action_mode="held_exit",
            extra_fields=extra_fields,
        )

    def _build_held_keep_signal(
        self,
        *,
        confidence: float,
        current_position_ratio: float,
        source: str,
        current_symbol_position: Mapping[str, object] | None,
        portfolio_context: Mapping[str, object] | None,
        reasoning: str,
        reasoning_snapshot: Mapping[str, object] | None = None,
        extra_fields: Mapping[str, object] | None = None,
    ) -> TraderSignalPayload:
        return self._build_held_signal(
            action="hold",
            position=0.0,
            confidence=confidence,
            intended_target_position=current_position_ratio,
            source=source,
            current_symbol_position=current_symbol_position,
            portfolio_context=portfolio_context,
            reasoning=reasoning,
            reasoning_snapshot=reasoning_snapshot,
            seat_action_mode="held_keep",
            extra_fields=extra_fields,
        )

    def _build_held_add_signal(
        self,
        *,
        position: float,
        confidence: float,
        source: str,
        current_symbol_position: Mapping[str, object] | None,
        portfolio_context: Mapping[str, object] | None,
        reasoning: str,
        reasoning_snapshot: Mapping[str, object] | None = None,
        extra_fields: Mapping[str, object] | None = None,
    ) -> TraderSignalPayload:
        return self._build_held_signal(
            action="buy",
            position=position,
            confidence=confidence,
            intended_target_position=position,
            source=source,
            current_symbol_position=current_symbol_position,
            portfolio_context=portfolio_context,
            reasoning=reasoning,
            reasoning_snapshot=reasoning_snapshot,
            extra_fields=extra_fields,
        )

    def _extract_symbol_from_ohlcv(self, ohlcv: pd.DataFrame | None) -> str | None:
        return extract_symbol_from_ohlcv(ohlcv)

    def _resolve_learning_fields_candidate(self) -> JsonDict | None:
        return resolve_learning_fields_candidate_cached(self, trader_type=self._runtime_trader_type())

    def generate_learning_fields(
        self,
        ohlcv: pd.DataFrame,
        prediction: JsonDict | None = None,
        portfolio_context: JsonDict | None = None,
    ) -> TraderLearningFieldsPayload:
        _ = prediction
        candidate = self._resolve_learning_fields_candidate()
        return build_learning_fields_output(
            trader_type=self._runtime_trader_type(),
            ohlcv=ohlcv,
            portfolio_context=portfolio_context,
            candidate=candidate,
        )

    def _get_runtime_status_extras(self) -> JsonDict:
        return {}

    def _compat_rule_fixed_preset(self) -> bool:
        return bool(getattr(self, "COMPAT_RULE_FIXED_PRESET", False))

    def _legacy_rule_compatibility_count(self) -> int:
        raw = getattr(self, "LEGACY_RULE_COMPATIBILITY_COUNT", 0)
        try:
            return max(0, int(raw or 0))
        except _LEGACY_RULE_COMPATIBILITY_COUNT_EXCEPTIONS:
            return 0

    def get_status(self) -> TraderRuntimeStatusPayload:
        legacy_rule_compatibility_count = int(self._legacy_rule_compatibility_count())
        extras = {
            "trader_type": str(self._runtime_trader_type()),
            "seat_id": str(self._runtime_seat_id()),
            "primary_class_name": str(self._runtime_primary_class_name()),
            "formal_runtime_surface": str(self.formal_runtime_surface),
            "compatibility_role": str(self.compatibility_role),
            "legacy_training_shell_present": bool(self.legacy_training_shell_present),
            "legacy_prediction_shell_present": bool(self.legacy_prediction_shell_present),
            "legacy_prediction_entrypoint": str(self.legacy_prediction_entrypoint),
            "formal_rl_mainline_ignores_rule_knobs": True,
            "legacy_rule_knobs_runtime_tunable": False,
            "legacy_rule_knob_values_exposed": False,
            "legacy_rule_knob_status": "summary_only_legacy_compatibility",
            "legacy_rule_internal_preset_locked": bool(self._compat_rule_fixed_preset()),
            "legacy_rule_compatibility_present": bool(legacy_rule_compatibility_count > 0),
            "legacy_rule_compatibility_count": int(legacy_rule_compatibility_count),
        }
        custom_extras = self._get_runtime_status_extras()
        if isinstance(custom_extras, dict) and custom_extras:
            extras.update(custom_extras)
        return build_runtime_status_summary(
            strategy_name=str(self._runtime_primary_class_name() or self.__class__.__name__),
            trader_id=self.trader_id,
            version=self.version,
            is_trained=bool(getattr(self, "is_trained", False)),
            enable_fundamental=bool(getattr(self, "enable_fundamental", False)),
            training_entry_boundary=str(self.training_entry_boundary),
            formal_training_entrypoint=str(self.formal_training_entrypoint),
            extras=extras,
        )
