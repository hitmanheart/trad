# 文件路径：strategies/risk/risk_manager.py
# 文件名：risk_manager.py
# 文件职责：提供风险参数、硬风控限制、组合风险检查与机构资金流风险评估。

import json
import math
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import SupportsFloat, SupportsIndex, SupportsInt, TypedDict, cast

from config.unified_config_v2 import get_risk_management_config
from share.exceptions import StrategyError as RiskException
from zinfra.logging import get_audit_logger, get_logger

_RECOVERABLE_RISK_INPUT_EXCEPTIONS = (
    AttributeError,
    json.JSONDecodeError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _finite_float_or_none(value: object) -> float | None:
    try:
        if isinstance(value, str | bytes | bytearray | int | float):
            parsed = float(value)
        elif hasattr(value, "__float__"):
            parsed = float(cast(SupportsFloat, value))
        elif hasattr(value, "__index__"):
            parsed = float(cast(SupportsIndex, value))
        else:
            return None
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


def _finite_float(value: object, default: float) -> float:
    parsed = _finite_float_or_none(value)
    return default if parsed is None else parsed


def _int_or_default(value: object, default: int) -> int:
    try:
        if isinstance(value, str | bytes | bytearray | int):
            return int(value)
        if isinstance(value, float):
            return int(value)
        if hasattr(value, "__int__"):
            return int(cast(SupportsInt, value))
        if hasattr(value, "__index__"):
            return int(cast(SupportsIndex, value))
    except (TypeError, ValueError, OverflowError):
        return default
    return default


class _NormalizedPortfolioAsset(TypedDict):
    asset_id: str
    value: float
    volatility: float


class RiskManager:
    """风险管理类，负责监控和控制交易风险。
    支持动态风险参数调整、多级风险评估等功能
    """

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        """初始化风险管理器。
        :param config: (可选) 配置字典，用于覆盖默认配置。
        """
        self._explicit_config_provided = bool(config)
        if config:
            self.config = dict(config)
        else:
            self.config = dict(get_risk_management_config().__dict__)

        self.logger = get_logger("risk_manager")
        self.audit_logger = get_audit_logger("governance_audit")

        self.logger.info("初始化风险管理模块")

        # NOTE:
        # - We intentionally do NOT initialize any ML-based risk optimizer here.
        # - Historical RiskParameterOptimizer was a stub / contract-mismatched and could mislead ops.
        # - Risk parameter evolution should be done via paper-only SSOT overrides with gates/audit.
        self.optimizer = None
        self._paper_active_override_diag: JsonDict | None = None
        self._try_apply_paper_active_overrides()

        self.original_risk_params = self.config.copy()
        self.risk_params: JsonDict = {}
        self.trader_performance: dict[str, JsonDict] = {}
        self.portfolio_risk_score = 0.0
        self.asset_specific_risk: dict[str, object] = {}
        self.risk_budget: dict[str, float] = {}
        self.current_sharpe_ratio = 0.0
        self.current_max_drawdown = 0.0
        self.current_cvar = 0.0

        self.logger.info("风险管理器初始化完成")

    PAPER_ACTIVE_RISK_OVERRIDES_PATH = (
        Path("runtime_data") / "paper_active" / "risk_management_overrides.json"
    )
    _ALLOWED_PAPER_ACTIVE_OVERRIDE_KEYS: set[str] = {
        # Keep this whitelist small and business-owned; avoid "everything configurable".
        "max_position_size",
        "max_peak_drawdown",
        "max_daily_drawdown",
        "max_daily_loss",
        "max_consecutive_losses",
        # Optional: thresholds used by this module
        "stop_loss_threshold",
        "take_profit_threshold",
    }

    def _hard_limit_thresholds_snapshot(self) -> dict[str, float | int]:
        def _float_cfg(key: str, default: float) -> float:
            return _finite_float(self.config.get(key, default) or default, default)

        def _int_cfg(key: str, default: int) -> int:
            return _int_or_default(self.config.get(key, default) or default, default)

        cfg_max_pos = _float_cfg("max_position_size", 0.2)
        cfg_peak_dd = _float_cfg("max_peak_drawdown", 0.1)
        cfg_daily_dd = _float_cfg("max_daily_drawdown", 0.05)
        cfg_daily_loss = _float_cfg("max_daily_loss", 0.05)
        cfg_consec = _int_cfg("max_consecutive_losses", 3)
        capped_reentry_ratio = _float_cfg("peak_drawdown_capped_reentry_ratio", 0.125)
        if capped_reentry_ratio <= 0.0:
            capped_reentry_ratio = 0.125
        return {
            "max_peak_drawdown": float(cfg_peak_dd),
            "max_daily_drawdown": float(cfg_daily_dd),
            "max_daily_loss": float(cfg_daily_loss),
            "max_position_size": float(cfg_max_pos),
            "max_consecutive_losses": int(cfg_consec),
            "peak_drawdown_capped_reentry_ratio": float(capped_reentry_ratio),
        }

    def _try_apply_paper_active_overrides(self) -> None:
        """Best-effort: apply paper-active risk parameter overrides.

        Contract:
        - Paper-only scope: do NOT change git-tracked configs.
        - Explicit config passed by caller wins (tests/experiments); do not override it.
        - Missing/invalid file => no-op.
        """
        if getattr(self, "_explicit_config_provided", False):
            return

        p = self.PAPER_ACTIVE_RISK_OVERRIDES_PATH
        if not p.exists():
            return
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or not raw:
                return
            if str(raw.get("scope") or "").strip().lower() != "paper_only":
                return
            params = raw.get("params")
            if not isinstance(params, dict) or not params:
                return

            applied: JsonDict = {}
            for k, v in params.items():
                key = str(k).strip()
                if key not in self._ALLOWED_PAPER_ACTIVE_OVERRIDE_KEYS:
                    continue
                try:
                    if key == "max_consecutive_losses":
                        applied[key] = int(v)
                    else:
                        applied[key] = float(v)
                except (TypeError, ValueError, OverflowError):
                    continue

            if not applied:
                return

            self.config.update(applied)
            self._paper_active_override_diag = {
                "status": "applied",
                "path": str(p).replace("\\", "/"),
                "schema_version": raw.get("schema_version"),
                "generated_at": raw.get("generated_at"),
                "reason": raw.get("reason"),
                "applied_keys": sorted(list(applied.keys())),
            }
            try:
                self.audit_logger.info(
                    "paper_active_risk_overrides_applied path=%s keys=%s",
                    str(p).replace("\\", "/"),
                    ",".join(sorted(list(applied.keys()))),
                )
            except _RECOVERABLE_RISK_INPUT_EXCEPTIONS:
                pass
        except _RECOVERABLE_RISK_INPUT_EXCEPTIONS:
            return

    def update_risk_parameters(self, params: Mapping[str, object]) -> None:
        """更新风险参数
        :param params: 风险参数字典
        """
        if not isinstance(params, dict):
            raise RiskException("参数必须是字典类型", error_code=4001)

        alias_map = {
            "max_daily_dd": "max_daily_drawdown",
        }

        for key, value in params.items():
            raw_key = str(key)
            target_key = alias_map.get(raw_key, raw_key)
            if target_key in self.config:
                if isinstance(self.config[target_key], int | float) and not isinstance(
                    value,
                    int | float,
                ):
                    raise RiskException(f"参数 {target_key} 必须是数字", error_code=4001)
                self.config[target_key] = value
                self.logger.info("更新风险参数: %s = %s", target_key, value)
            else:
                self.risk_params[target_key] = value
                self.logger.warning("未知风险参数: %s", target_key)

        self.risk_params.update(params)

    def update_trader_performance(self, trader_id: str, performance: Mapping[str, object]) -> None:
        """更新交易员表现
        :param trader_id: 交易员ID
        :param performance: 表现数据
        """
        if not isinstance(performance, dict):
            raise RiskException("表现数据必须是字典类型", error_code=4002)

        required_fields = ["sharpe_ratio", "max_drawdown"]
        for field in required_fields:
            if field not in performance:
                raise RiskException(f"缺少必要的表现字段: {field}", error_code=4003)

        self.trader_performance[trader_id] = dict(performance)
        self.logger.info("更新交易员 %s 表现数据", trader_id)
        self._adjust_risk_params_based_on_performance(trader_id)

    def _adjust_risk_params_based_on_performance(self, trader_id: str) -> None:
        """根据交易员表现调整风险参数
        :param trader_id: 交易员ID
        """
        if trader_id not in self.trader_performance:
            self.logger.warning("交易员 %s 不存在", trader_id)
            return

        performance = self.trader_performance[trader_id]
        sharpe_ratio = self._float_config_value(performance, "sharpe_ratio", 0.0)
        max_drawdown = self._float_config_value(performance, "max_drawdown", 0.0)

        if sharpe_ratio > 1.5:
            self.logger.info("交易员 %s Sharpe比率优秀 (%s), 增加风险预算", trader_id, sharpe_ratio)
            self.risk_budget[trader_id] = self.risk_budget.get(trader_id, 0.1) * 1.1
        elif sharpe_ratio < 0.5:
            self.logger.warning("交易员 %s Sharpe比率不佳 (%s), 减少风险预算", trader_id, sharpe_ratio)
            self.risk_budget[trader_id] = max(0.05, self.risk_budget.get(trader_id, 0.1) * 0.9)

        if max_drawdown > 0.2:
            self.logger.warning("交易员 %s 最大回撤过大 (%s), 减少风险预算", trader_id, max_drawdown)
            self.risk_budget[trader_id] = max(0.05, self.risk_budget.get(trader_id, 0.1) * 0.8)

    def _adjust_risk_params_based_on_volatility(self, asset_id: str, volatility: float) -> None:
        """根据资产波动率调整风险参数
        :param asset_id: 资产ID
        :param volatility: 波动率
        """
        safe_volatility = float(volatility)
        current_entry = self.asset_specific_risk.get(asset_id, {})
        current_params = current_entry if isinstance(current_entry, dict) else {}
        current_limit = float(current_params.get("max_position_size", 0.1) or 0.1)

        if safe_volatility > 0.15:
            self.logger.warning("资产 %s 波动率过高 (%s), 降低风险敞口", asset_id, volatility)
            current_params["max_position_size"] = max(0.05, current_limit * 0.8)
            self.asset_specific_risk[asset_id] = current_params
        elif safe_volatility < 0.05:
            self.logger.info("资产 %s 波动率过低 (%s), 增加风险敞口", asset_id, volatility)
            current_params["max_position_size"] = min(0.2, current_limit * 1.1)
            self.asset_specific_risk[asset_id] = current_params

    def optimize_risk_params(self, market_state: object) -> JsonDict:
        """优化风险参数
        :param market_state: 市场状态
        :return: 优化后的风险参数
        """
        if not isinstance(market_state, Mapping):
            self.logger.warning("市场状态不是字典，回退为当前风险参数快照")
            return self.config.copy()

        # NOTE: ML-based optimizer is intentionally removed. Keep a deterministic fallback.
        try:
            vol = float(market_state.get("market_volatility", 0) or 0.0)
        except (TypeError, ValueError, OverflowError):
            self.logger.warning("市场波动率非法，回退为当前风险参数快照")
            return self.config.copy()
        if vol > 0.3:
            return {"max_position_size": 0.05, "stop_loss_threshold": 0.03}
        return self.config.copy()

    def get_trader_risk_params(self, trader_id: str) -> JsonDict:
        """获取交易员风险参数
        :param trader_id: 交易员ID
        :return: 风险参数字典
        """
        # 说明：
        # - 多数调用链在"尚无离线评估/表现 SSOT"阶段也会调用该方法；此时刷屏告警没有业务价值；
        # - 只有在已有 trader_performance 基线时，未知 trader_id 才更值得提示。
        if not trader_id or not self.trader_performance or trader_id not in self.trader_performance:
            return self.config.copy()

        params = self.config.copy()
        if trader_id in self.risk_budget:
            params["max_position_size"] = self.risk_budget[trader_id]
        return params

    def get_base_thresholds(self) -> dict[str, float]:
        """返回基础风险阈值（供阈值映射器/训练域使用的只读视图）。

        说明：
        - 该方法不引入任何新业务规则，仅暴露当前 RiskManager 持有的阈值事实；
        - 若配置中缺失对应字段，返回 0.0（调用方可自行做降级/默认）。
        """
        keys = ("var_max", "cvar_max", "single_name_max", "volatility_target")
        out: dict[str, float] = {}
        for key in keys:
            raw = self.config.get(key, self.risk_params.get(key, 0.0))
            out[key] = _finite_float(raw, 0.0)
        return out

    def get_risk_report(self) -> JsonDict:
        """返回当前风险状态报告（对外只读聚合）。

        说明：仅聚合现有字段，避免多处重复拼装导致口径漂移。
        """
        return {
            "risk_parameters": self.get_base_thresholds(),
            "portfolio_risk_score": float(getattr(self, "portfolio_risk_score", 0.0)),
            "current_sharpe_ratio": float(getattr(self, "current_sharpe_ratio", 0.0)),
            "current_max_drawdown": float(getattr(self, "current_max_drawdown", 0.0)),
            "current_cvar": float(getattr(self, "current_cvar", 0.0)),
        }

    def set_asset_specific_risk(self, asset_id: str, risk_params: Mapping[str, object]) -> None:
        """设置资产特定风险参数
        :param asset_id: 资产ID
        :param risk_params: 风险参数字典
        """
        if not isinstance(risk_params, dict):
            raise RiskException("风险参数必须是字典类型", error_code=4007)
        self.asset_specific_risk[asset_id] = dict(risk_params)
        self.logger.info("设置资产 %s 特定风险参数", asset_id)

    def perform_post_trade_risk_check(
        self,
        trade: Mapping[str, object],
        portfolio: Mapping[str, object],
    ) -> tuple[bool, str]:
        """执行交易后的二次硬线检查
        :param trade: 交易信息
        :param portfolio: 投资组合信息
        :return: (是否通过检查, 检查结果说明)
        """
        try:
            asset_id_raw = trade.get("asset_id")
            if asset_id_raw is None:
                return False, "风险检查失败: 缺少资产ID"
            asset_id = str(asset_id_raw)

            position_size_raw = trade.get("position_size")
            if position_size_raw is None:
                return False, "风险检查失败: 非法仓位输入"
            position_size = _finite_float(position_size_raw, math.nan)
            if not math.isfinite(position_size):
                return False, "风险检查失败: 非法仓位输入"

            # 1. 检查交易是否符合风险参数
            is_compliant, msg = self._check_risk_limits(asset_id, position_size)
            if not is_compliant:
                self._log_governance_audit(
                    "risk_check",
                    "fail",
                    msg,
                    {"trade": trade, "portfolio": portfolio},
                )
                return False, msg

            # 2. 检查每日亏损限制
            daily_loss = self._float_config_value(portfolio, "daily_loss", 0.0)
            max_daily_loss = self._float_config_value(self.config, "max_daily_loss", 0.05)
            if daily_loss > max_daily_loss:
                msg = f"每日亏损 ({daily_loss:.2%}) 超过限制 ({max_daily_loss:.2%})"
                self._log_governance_audit(
                    "risk_check",
                    "fail",
                    msg,
                    {"trade": trade, "portfolio": portfolio},
                )
                return False, msg

            # 3. 检查流动性
            liquidity = self._float_config_value(portfolio, "liquidity", 1.0)
            min_liquidity = self._float_config_value(self.config, "min_liquidity", 0.1)
            if liquidity < min_liquidity:
                msg = f"流动性 ({liquidity:.2f}) 低于阈值 ({min_liquidity:.2f})"
                self._log_governance_audit(
                    "risk_check",
                    "fail",
                    msg,
                    {"trade": trade, "portfolio": portfolio},
                )
                return False, msg

            msg = "所有交易后风险检查通过"
            self._log_governance_audit(
                "risk_check",
                "pass",
                msg,
                {"trade": trade, "portfolio": portfolio},
            )
            return True, msg
        except Exception as e:
            error_msg = f"执行交易后风险检查时发生错误: {e!s}"
            self._log_governance_audit(
                "risk_check",
                "error",
                error_msg,
                {"trade": trade, "portfolio": portfolio, "exception": str(e)},
            )
            return False, error_msg

    def _log_governance_audit(
        self,
        audit_type: str,
        status: str,
        message: str,
        details: JsonDict | None = None,
    ) -> None:
        """记录治理审计日志"""
        try:
            log_entry = {
                "timestamp": datetime.now().isoformat(),
                "audit_type": audit_type,
                "status": status,
                "message": message,
                "details": details or {},
            }
            self.audit_logger.info(json.dumps(log_entry))
            self.logger.info("审计记录: %s - %s - %s", audit_type, status, message)
        except _RECOVERABLE_RISK_INPUT_EXCEPTIONS as e:
            self.logger.error("写入审计日志失败: %s", e)

    def _float_config_value(self, data: Mapping[str, object], key: str, default: float) -> float:
        return _finite_float(data.get(key, default), default)

    def _update_portfolio_risk_score(self, portfolio: object) -> float:
        """更新组合风险评分"""
        normalized_assets = self._normalize_portfolio_assets(portfolio)
        total_value = sum(asset["value"] for asset in normalized_assets)
        if total_value <= 0:
            self.portfolio_risk_score = 0.0
            return 0.0

        total_risk = 0.0
        for asset_data in normalized_assets:
            weight = asset_data["value"] / total_value
            volatility = asset_data["volatility"]
            total_risk += weight * volatility

        self.portfolio_risk_score = total_risk
        self.logger.info("更新组合风险评分: %.4f", total_risk)
        return total_risk

    def _check_portfolio_risk_limits(self, portfolio: object) -> JsonDict:
        """检查组合风险限制"""
        breaches: JsonRows = []
        details: JsonDict = {"breaches": breaches}
        result: JsonDict = {
            "is_compliant": True,
            "message": "组合风险限制检查通过",
            "details": details,
        }

        try:
            normalized_assets = self._normalize_portfolio_assets(portfolio)
            risk_score = self._update_portfolio_risk_score(portfolio)
        except (AttributeError, TypeError, ValueError, KeyError) as exc:
            return {
                "is_compliant": False,
                "message": "检查组合风险限制失败",
                "details": {
                    "error": "invalid_portfolio_input",
                    "error_message": str(exc),
                    "breaches": [],
                },
            }

        risk_limit = _finite_float_or_none(self.config.get("portfolio_risk_limit", 0.15))
        if risk_limit is None:
            return {
                "is_compliant": False,
                "message": "检查组合风险限制失败",
                "details": {
                    "error": "invalid_portfolio_risk_limit_config",
                    "error_message": "portfolio_risk_limit 配置非法",
                    "breaches": [],
                },
            }
        details["risk_score"] = risk_score
        details["risk_limit"] = risk_limit

        if risk_score > risk_limit:
            result["is_compliant"] = False
            result["message"] = "组合风险评分超过限制"
            breaches.append(
                {"type": "portfolio_risk_score", "value": risk_score, "limit": risk_limit},
            )

        total_value = sum(asset["value"] for asset in normalized_assets)
        if total_value > 0:
            max_position_size = _finite_float_or_none(self.config.get("max_position_size", 0.2))
            if max_position_size is None:
                return {
                    "is_compliant": False,
                    "message": "检查组合风险限制失败",
                    "details": {
                        "error": "invalid_max_position_size_config",
                        "error_message": "max_position_size 配置非法",
                        "breaches": [],
                    },
                }
            for asset_data in normalized_assets:
                asset_id = asset_data["asset_id"]
                position_weight = asset_data["value"] / total_value
                if position_weight > max_position_size:
                    result["is_compliant"] = False
                    result["message"] = "组合风险限制检查失败"
                    breaches.append(
                        {
                            "type": "asset_position_size",
                            "asset_id": asset_id,
                            "value": position_weight,
                            "limit": max_position_size,
                        },
                    )
        return result

    def _check_risk_limits(self, asset_id: str, position_size: float) -> tuple[bool, str]:
        """检查单资产风险限制"""
        try:
            safe_position_size = float(position_size)
        except (TypeError, ValueError, OverflowError):
            return False, "风险检查失败: 非法仓位输入"

        max_position_size = _finite_float_or_none(self.config.get("max_position_size", 0.2))
        if max_position_size is None:
            return False, "风险检查失败: max_position_size 配置非法"

        if safe_position_size > max_position_size:
            return False, f"仓位 ({safe_position_size:.4f}) 超过最大限制 ({max_position_size})"

        if asset_id in self.asset_specific_risk:
            raw_asset_limit_holder = self.asset_specific_risk[asset_id]
            if not isinstance(raw_asset_limit_holder, dict):
                return False, f"风险检查失败: 资产 {asset_id} 风控配置非法"
            try:
                asset_limit = float(
                    raw_asset_limit_holder.get(
                        "max_position_size",
                        max_position_size,
                    )
                )
            except (TypeError, ValueError, OverflowError):
                return False, f"风险检查失败: 资产 {asset_id} 风控上限非法"
            if safe_position_size > asset_limit:
                return (
                    False,
                    f"资产 {asset_id} 仓位 ({safe_position_size:.4f}) 超过特定限制 ({asset_limit})",
                )

        return True, "风险检查通过"

    def _check_position_limits(self, asset_id: str, position_size: float) -> tuple[bool, str]:
        """检查仓位限制"""
        return self._check_risk_limits(asset_id, position_size)

    def get_hard_risk_limits(self, market_data: Mapping[str, object]) -> JsonDict:
        """获取风控硬护栏限制（facts + fail-fast）。

        约束（用户决策：Option A / fail-fast）：
        - 缺少关键输入时，返回 status=no_data，并把有效仓位限制压到 0.0（阻止新开仓）。
        - 避免"像真的"限制结果掩盖数据/口径问题。

        输入口径（market_data 最小契约）：
        - current_portfolio_value: 当前权益/组合价值（float）
        - peak_portfolio_value: 近期/全程 peak 权益（float，用于 peak-to-current 回撤）
        - day_start_portfolio_value: 当日开盘/日切权益（float，用于日内亏损）
        - intraday_peak_portfolio_value: 日内 peak 权益（float，可选；仅在提供时启用
          daily_drawdown 口径）
        - consecutive_losses: 连续亏损计数（int，可选）
        """
        try:
            peak_drawdown, daily_drawdown, daily_loss, missing = self._calc_drawdown_bundle(
                market_data
            )
            if missing:
                return {
                    "status": "no_data",
                    "reasons": [f"missing:{k}" for k in missing],
                    "max_position_size": 0.0,
                    "effective_position_limit": 0.0,
                    "risk_score": 1.0,
                    "trade_permissions": {
                        "allow_new_buy": False,
                        "allow_reduce_sell": False,
                        "allow_hold": False,
                        "permission_mode": "halted",
                    },
                    "evidence": {
                        "missing_keys": list(missing),
                        "seen_keys": sorted([str(k) for k in market_data.keys()]),
                        "thresholds": self._hard_limit_thresholds_snapshot(),
                        "paper_active_overrides": self._paper_active_override_diag,
                    },
                }

            consecutive_losses = _int_or_default(market_data.get("consecutive_losses", 0) or 0, 0)
            thresholds = self._hard_limit_thresholds_snapshot()
            cfg_max_pos = float(thresholds["max_position_size"])
            cfg_peak_dd = float(thresholds["max_peak_drawdown"])
            cfg_daily_dd = float(thresholds["max_daily_drawdown"])
            cfg_daily_loss = float(thresholds["max_daily_loss"])
            cfg_consec = int(thresholds["max_consecutive_losses"])
            capped_reentry_ratio = float(thresholds["peak_drawdown_capped_reentry_ratio"])

            reasons: list[str] = []
            status = "ok"
            permission_mode = "normal"
            peak_drawdown_breached = False
            daily_drawdown_breached = False
            daily_loss_breached = False

            if peak_drawdown >= cfg_peak_dd:
                peak_drawdown_breached = True
                reasons.append(f"peak_drawdown_breached:{peak_drawdown:.6f}>={cfg_peak_dd:.6f}")

            # daily_drawdown 的正确口径依赖 intraday_peak；缺失时不应"伪造"，
            # 更不应触发硬线（否则会把 daily_loss 与 daily_drawdown 混为一谈）。
            has_intraday_peak = (
                self._to_float_or_none((market_data or {}).get("intraday_peak_portfolio_value"))
                is not None
            )
            if has_intraday_peak and daily_drawdown >= cfg_daily_dd:
                daily_drawdown_breached = True
                reasons.append(f"daily_drawdown_breached:{daily_drawdown:.6f}>={cfg_daily_dd:.6f}")
            if daily_loss >= cfg_daily_loss:
                daily_loss_breached = True
                reasons.append(f"daily_loss_breached:{daily_loss:.6f}>={cfg_daily_loss:.6f}")

            if daily_drawdown_breached or daily_loss_breached:
                status = "risk_blocked"
                permission_mode = "sell_only"
            elif peak_drawdown_breached:
                status = "risk_capped"
                permission_mode = "capped_reentry"

            risk_score = self._calculate_risk_score(
                peak_drawdown=peak_drawdown,
                daily_drawdown=daily_drawdown,
                daily_loss=daily_loss,
                consecutive_losses=consecutive_losses,
                max_peak_drawdown=cfg_peak_dd,
                max_daily_drawdown=cfg_daily_dd,
                max_daily_loss=cfg_daily_loss,
                max_consecutive_losses=cfg_consec,
                has_intraday_peak=has_intraday_peak,
            )

            effective_limit = float(max(0.0, cfg_max_pos * (1.0 - risk_score)))

            # Soft clamp on consecutive losses (still allow reductions even if other signals OK).
            if consecutive_losses >= cfg_consec and status == "ok":
                reasons.append(f"consecutive_losses_caution:{consecutive_losses}>={cfg_consec}")
                effective_limit *= 0.5

            if status == "risk_blocked":
                effective_limit = 0.0
            elif status == "risk_capped":
                effective_limit = float(
                    max(
                        0.01,
                        min(
                            float(cfg_max_pos) * float(capped_reentry_ratio),
                            float(cfg_peak_dd),
                        ),
                    )
                )

            allow_new_buy = status in {"ok", "risk_capped"}
            allow_reduce_sell = status in {"ok", "risk_blocked", "risk_capped"}
            allow_hold = status in {"ok", "risk_blocked", "risk_capped"}

            return {
                "status": status,
                "reasons": reasons,
                "max_position_size": float(effective_limit),
                "effective_position_limit": float(max(0.01, effective_limit)) if effective_limit > 0 else 0.0,
                "risk_score": float(risk_score),
                "trade_permissions": {
                    "allow_new_buy": bool(allow_new_buy),
                    "allow_reduce_sell": bool(allow_reduce_sell),
                    "allow_hold": bool(allow_hold),
                    "permission_mode": str(permission_mode),
                },
                "evidence": {
                    "peak_drawdown": float(peak_drawdown),
                    "daily_drawdown": float(daily_drawdown),
                    "daily_drawdown_source": "intraday_peak" if has_intraday_peak else "no_data",
                    "daily_loss": float(daily_loss),
                    "consecutive_losses": int(consecutive_losses),
                    "thresholds": dict(thresholds),
                    "paper_active_overrides": self._paper_active_override_diag,
                },
            }
        except _RECOVERABLE_RISK_INPUT_EXCEPTIONS as e:
            self.logger.error("计算风控限制失败: %s", e)
            return {
                "status": "error",
                "reasons": [f"exception:{e!s}"],
                "max_position_size": 0.0,
                "effective_position_limit": 0.0,
                "risk_score": 1.0,
                "trade_permissions": {
                    "allow_new_buy": False,
                    "allow_reduce_sell": False,
                    "allow_hold": False,
                    "permission_mode": "halted",
                },
                "evidence": {
                    "thresholds": self._hard_limit_thresholds_snapshot(),
                    "paper_active_overrides": self._paper_active_override_diag,
                },
            }

    def _to_float_or_none(self, value: object) -> float | None:
        try:
            v = _finite_float_or_none(value)
            return v if v is not None and v > 0.0 else None
        except (TypeError, ValueError, OverflowError):
            return None

    def _calc_drawdown_bundle(self, market_data: Mapping[str, object]) -> tuple[float, float, float, list[str]]:
        """Return (peak_dd, daily_dd, daily_loss, missing_keys)."""
        md = market_data or {}
        cur = self._to_float_or_none(md.get("current_portfolio_value"))
        peak = self._to_float_or_none(md.get("peak_portfolio_value"))
        day0 = self._to_float_or_none(md.get("day_start_portfolio_value"))
        # Optional: can be provided by account snapshot SSOT to represent the
        # intraday peak portfolio value (used for "max intraday drawdown").
        day_peak = self._to_float_or_none(md.get("intraday_peak_portfolio_value"))

        missing: list[str] = []
        if cur is None:
            missing.append("current_portfolio_value")
        if peak is None:
            missing.append("peak_portfolio_value")
        if day0 is None:
            missing.append("day_start_portfolio_value")
        if missing:
            return 0.0, 0.0, 0.0, missing

        peak_dd = float((peak - cur) / peak) if peak and cur else 0.0

        # daily_loss: day_start -> current (equity-based; includes unrealized P&L).
        loss_ratio = float((day0 - cur) / day0) if day0 and cur else 0.0
        daily_loss = float(max(0.0, loss_ratio))

        # daily_drawdown: intraday_peak -> current when available.
        #
        # 业务口径（强约束）：daily_drawdown 与 daily_loss 不是一个概念。
        # 缺失 intraday_peak 时，不应使用 day_start 伪造 daily_drawdown（否则会
        # 与 daily_loss 混为一谈并被重复计入风险评分）。
        if day_peak is None:
            daily_dd = 0.0
        else:
            daily_dd = float((day_peak - cur) / day_peak) if day_peak and cur else 0.0

        return float(max(0.0, peak_dd)), float(max(0.0, daily_dd)), float(max(0.0, daily_loss)), []

    def _calculate_risk_score(
        self,
        *,
        peak_drawdown: float,
        daily_drawdown: float,
        daily_loss: float,
        consecutive_losses: int,
        max_peak_drawdown: float,
        max_daily_drawdown: float,
        max_daily_loss: float,
        max_consecutive_losses: int,
        has_intraday_peak: bool,
    ) -> float:
        """计算风险评分（0~1）。"""
        try:
            # Keep it simple + deterministic: combine the most relevant ratios.
            dd_peak_score = min(1.0, peak_drawdown / max(1e-9, float(max_peak_drawdown)))
            # daily_drawdown 只有在提供 intraday_peak 口径时才可用。
            dd_daily_score = (
                min(1.0, daily_drawdown / max(1e-9, float(max_daily_drawdown)))
                if has_intraday_peak
                else 0.0
            )
            loss_score = min(1.0, daily_loss / max(1e-9, float(max_daily_loss)))
            consec_score = min(
                1.0, float(consecutive_losses) / max(1, int(max_consecutive_losses))
            )

            # Weighting: prioritize drawdowns, then daily loss, then streak.
            # 注意：缺失 intraday_peak 时，不应把 daily_drawdown 当作"0"参与 max() 竞争。
            # 否则会在未来引入"看起来正常但其实没数据"的误导（尤其是当 dd_peak 也接近 0 时）。
            drawdown_component = max(dd_peak_score, dd_daily_score) if has_intraday_peak else dd_peak_score
            score = 0.45 * drawdown_component + 0.35 * loss_score + 0.20 * consec_score
            return float(max(0.0, min(1.0, score)))
        except (TypeError, ValueError, OverflowError, ZeroDivisionError):
            return 1.0

    def set_expected_return(self, asset_id: str, expected_return: float) -> None:
        """设置资产预期收益"""
        if not isinstance(expected_return, int | float):
            raise RiskException("预期收益必须是数字", error_code=4013)

        if asset_id not in self.asset_specific_risk:
            self.asset_specific_risk[asset_id] = {}

        current_entry = self.asset_specific_risk.get(asset_id, {})
        asset_risk = current_entry if isinstance(current_entry, dict) else {}
        asset_risk["expected_return"] = expected_return
        self.asset_specific_risk[asset_id] = asset_risk
        self.logger.info("设置资产 %s 预期收益: %.4f", asset_id, expected_return)

    def validate_position_size(self, asset_id: str, position_size: float) -> tuple[bool, str]:
        """验证仓位大小"""
        return self._check_risk_limits(asset_id, position_size)

    def update_with_evaluation_metrics(self, metrics: object) -> None:
        """使用评估指标更新风险管理器的内部状态"""
        if not isinstance(metrics, dict):
            self.logger.warning("接收到的评估指标不是字典格式，已跳过。类型: %s", type(metrics))
            return

        self.current_sharpe_ratio = self._float_config_value(
            metrics,
            "mean_sharpe_ratio",
            self.current_sharpe_ratio,
        )
        self.current_max_drawdown = self._float_config_value(
            metrics,
            "mean_max_drawdown",
            self.current_max_drawdown,
        )
        self.current_cvar = self._float_config_value(
            metrics,
            "mean_cvar",
            self.current_cvar,
        )

        self.logger.info(
            "RiskManager 已通过评估指标更新: 夏普率 %s, 最大回撤 %s, CVaR=%s",
            self.current_sharpe_ratio,
            self.current_max_drawdown,
            self.current_cvar,
        )

    def size_positions(
        self,
        target_positions: dict[str, object],
        available_cash: float,
    ) -> dict[str, float]:
        """根据可用现金调整目标仓位大小
        :param target_positions: 目标仓位字典 {asset_id: target_position}
        :param available_cash: 可用现金
        :return: 调整后的仓位字典 {asset_id: adjusted_position}
        """
        normalized_positions = self._normalize_target_positions(target_positions)
        try:
            safe_available_cash = float(available_cash)
        except (TypeError, ValueError, OverflowError):
            safe_available_cash = 0.0
        if not math.isfinite(safe_available_cash) or safe_available_cash <= 0:
            self.logger.warning("可用现金不足，无法调整仓位")
            return dict.fromkeys(normalized_positions, 0.0)

        # 计算总目标仓位
        total_target_position = sum(
            abs(position_size) for position_size in normalized_positions.values()
        )

        # 如果总目标仓位为0，直接返回
        if total_target_position == 0:
            return normalized_positions

        # 根据可用现金按比例调整仓位
        adjusted_positions: dict[str, float] = {}
        try:
            for asset_id, target_position in normalized_positions.items():
                adjusted_position = self._calculate_adjusted_position(
                    asset_id,
                    target_position,
                    safe_available_cash,
                    total_target_position,
                )
                adjusted_positions[asset_id] = adjusted_position
        except Exception as exc:
            self.logger.error("现金约束仓位调整失败，回退为原目标仓位: %s", exc)
            return normalized_positions

        self.logger.info("已根据可用现金 %s 调整仓位", safe_available_cash)
        return adjusted_positions

    def _normalize_target_positions(self, target_positions: object) -> dict[str, float]:
        normalized_positions: dict[str, float] = {}
        if not isinstance(target_positions, dict):
            return normalized_positions

        for asset_id, target_position in target_positions.items():
            try:
                safe_position = float(target_position)
                normalized_positions[str(asset_id)] = safe_position if math.isfinite(safe_position) else 0.0
            except (TypeError, ValueError, OverflowError):
                normalized_positions[str(asset_id)] = 0.0
        return normalized_positions

    def _normalize_portfolio_assets(self, portfolio: object) -> list[_NormalizedPortfolioAsset]:
        if not isinstance(portfolio, dict):
            raise ValueError("portfolio 必须是字典")

        normalized_assets: list[_NormalizedPortfolioAsset] = []
        for asset_id, asset_data in portfolio.items():
            if not isinstance(asset_data, dict):
                raise ValueError(f"asset_data 非法: {asset_id}")
            try:
                value = float(asset_data.get("value", 0.0) or 0.0)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"asset_value 非法: {asset_id}") from exc
            if not math.isfinite(value):
                raise ValueError(f"asset_value 非法: {asset_id}")
            try:
                volatility = float(asset_data.get("volatility", 0.1) or 0.1)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"asset_volatility 非法: {asset_id}") from exc
            if not math.isfinite(volatility):
                raise ValueError(f"asset_volatility 非法: {asset_id}")
            normalized_assets.append(
                {
                    "asset_id": str(asset_id),
                    "value": value,
                    "volatility": volatility,
                }
            )
        return normalized_assets

    def _calculate_adjusted_position(
        self,
        asset_id: str,
        target_position: float,
        available_cash: float,
        total_target_position: float,
    ) -> float:
        """计算单个资产的调整后仓位"""
        try:
            safe_target_position = float(target_position)
            safe_available_cash = float(available_cash)
            safe_total_target_position = float(total_target_position)
        except (TypeError, ValueError, OverflowError):
            return 0.0
        if (
            not math.isfinite(safe_target_position)
            or not math.isfinite(safe_available_cash)
            or not math.isfinite(safe_total_target_position)
            or safe_available_cash <= 0.0
            or safe_total_target_position <= 0.0
        ):
            return 0.0

        # 计算按比例调整后的仓位
        adjusted_position = safe_target_position * (safe_available_cash / safe_total_target_position)

        # 应用风险限制检查
        is_valid, _ = self.validate_position_size(asset_id, abs(adjusted_position))
        if not is_valid:
            # 如果超出限制，按最大允许仓位调整
            max_position_size = self._get_max_position_size_for_asset(asset_id)

            # 保持原方向，但限制大小
            if adjusted_position > 0:
                adjusted_position = min(adjusted_position, max_position_size)
            else:
                adjusted_position = max(adjusted_position, -max_position_size)

        return adjusted_position

    def _get_max_position_size_for_asset(self, asset_id: str) -> float:
        """获取单个资产的最大允许仓位大小"""
        max_position_size = _finite_float(self.config.get("max_position_size", 0.2), 0.2)
        if asset_id in self.asset_specific_risk:
            asset_risk = self.asset_specific_risk[asset_id]
            if isinstance(asset_risk, dict):
                try:
                    max_position_size = float(asset_risk.get("max_position_size", max_position_size))
                except (TypeError, ValueError, OverflowError):
                    pass
        return max(0.0, max_position_size)

    def assess_institutional_flow_risk(
        self,
        institutional_flow_data: object,
        portfolio_positions: dict[str, float],
    ) -> JsonDict:
        """评估机构资金流风险

        基于机构资金流数据分析投资组合的风险暴露

        Args:
            institutional_flow_data: 机构资金流数据
            portfolio_positions: 投资组合持仓信息

        Returns:
            JsonDict: 机构资金流风险评估结果

        """
        try:
            self.logger.info("开始评估机构资金流风险")
            if not isinstance(institutional_flow_data, Mapping):
                raise TypeError("institutional_flow_data 必须是字典")

            # 提取机构资金流关键指标
            net_institutional_flow = self._float_config_value(
                institutional_flow_data, "net_flow", 0.0
            )
            flow_concentration = self._float_config_value(
                institutional_flow_data, "concentration", 0.0
            )
            flow_volatility = self._float_config_value(
                institutional_flow_data, "volatility", 0.0
            )

            # 计算投资组合与机构资金流的相关性
            portfolio_exposure = self._calculate_institutional_exposure(
                institutional_flow_data,
                portfolio_positions,
            )

            # 风险等级评估
            risk_level = self._assess_institutional_risk_level(
                net_institutional_flow,
                flow_concentration,
                flow_volatility,
            )

            # 生成风险调整建议
            risk_adjustments = self._generate_institutional_risk_adjustments(
                risk_level,
                portfolio_exposure,
            )

            risk_assessment: JsonDict = {
                "assessment_timestamp": datetime.now().isoformat(),
                "institutional_metrics": {
                    "net_flow": net_institutional_flow,
                    "concentration": flow_concentration,
                    "volatility": flow_volatility,
                },
                "portfolio_exposure": portfolio_exposure,
                "risk_level": risk_level,
                "risk_score": self._calculate_institutional_risk_score(
                    flow_concentration,
                    flow_volatility,
                    portfolio_exposure,
                ),
                "adjustments": risk_adjustments,
                "monitoring_alerts": self._generate_institutional_alerts(
                    risk_level,
                    portfolio_exposure,
                ),
            }

            # 记录审计日志
            if hasattr(self, "audit_logger") and self.audit_logger:
                try:
                    self.audit_logger.info(
                        json.dumps(
                            {
                                "assessment_type": "institutional_flow",
                                "risk_score": risk_assessment.get("risk_score", 0.0),
                                "adjustments": risk_adjustments,
                            },
                            ensure_ascii=False,
                        ),
                    )
                except _RECOVERABLE_RISK_INPUT_EXCEPTIONS:
                    self.audit_logger.info("institutional_flow risk assessment recorded")

            self.logger.info("机构资金流风险评估完成，风险等级: %s", risk_level)
            return risk_assessment

        except (AttributeError, TypeError, ValueError, KeyError) as e:
            self.logger.error("机构资金流风险评估失败: %s", e)
            return {
                "error": str(e),
                "assessment_timestamp": datetime.now().isoformat(),
                "risk_level": "unknown",
            }

    def _calculate_institutional_exposure(
        self,
        institutional_data: Mapping[str, object],
        positions: dict[str, float],
    ) -> float:
        """计算投资组合对机构资金流的暴露度"""
        try:
            # 获取机构重仓股列表
            raw_favorites = institutional_data.get("heavy_positions", [])
            institutional_favorites = (
                {str(symbol) for symbol in raw_favorites}
                if isinstance(raw_favorites, list | tuple | set)
                else set()
            )
            raw_weights = institutional_data.get("weights", {})
            institutional_weights = raw_weights if isinstance(raw_weights, dict) else {}

            # 计算投资组合在机构重仓股中的权重
            total_exposure = 0.0
            for symbol, weight in positions.items():
                if symbol in institutional_favorites:
                    try:
                        institutional_weight = float(institutional_weights.get(symbol, 0.0))
                    except (TypeError, ValueError, OverflowError):
                        institutional_weight = 0.0
                    total_exposure += float(weight) * institutional_weight

            return min(total_exposure, 1.0)  # 限制在0-1之间

        except _RECOVERABLE_RISK_INPUT_EXCEPTIONS as e:
            self.logger.error("计算机构暴露度失败: %s", e)
            return 0.0

    def _assess_institutional_risk_level(
        self,
        net_flow: float,
        concentration: float,
        volatility: float,
    ) -> str:
        """评估机构资金流风险等级"""
        # 风险评分计算
        risk_score = 0

        # 净流出风险
        if net_flow < -0.1:  # 净流出超过10%
            risk_score += 3
        elif net_flow < -0.05:  # 净流出5-10%
            risk_score += 2
        elif net_flow < 0:  # 轻微净流出
            risk_score += 1

        # 集中度风险
        if concentration > 0.8:  # 高度集中
            risk_score += 3
        elif concentration > 0.6:  # 中度集中
            risk_score += 2
        elif concentration > 0.4:  # 轻度集中
            risk_score += 1

        # 波动性风险
        if volatility > 0.3:  # 高波动
            risk_score += 2
        elif volatility > 0.2:  # 中波动
            risk_score += 1

        # 风险等级映射
        if risk_score >= 6:
            return "high"
        if risk_score >= 3:
            return "medium"
        return "low"

    def _calculate_institutional_risk_score(
        self,
        concentration: float,
        volatility: float,
        exposure: float,
    ) -> float:
        """计算机构资金流风险评分"""
        # 综合风险评分 (0-100)
        concentration_score = concentration * 40  # 集中度权重40%
        volatility_score = volatility * 30  # 波动性权重30%
        exposure_score = exposure * 30  # 暴露度权重30%

        return min(concentration_score + volatility_score + exposure_score, 100.0)

    def _generate_institutional_risk_adjustments(
        self,
        risk_level: str,
        exposure: float,
    ) -> JsonDict:
        """生成机构资金流风险调整建议"""
        adjustments: JsonDict = {
            "position_adjustments": {},
            "risk_limits": {},
            "monitoring_frequency": "daily",
        }

        if risk_level == "high":
            adjustments.update(
                {
                    "position_adjustments": {
                        "reduce_institutional_exposure": True,
                        "max_single_position": 0.03,  # 单票最大3%
                        "sector_concentration_limit": 0.15,  # 行业集中度15%
                    },
                    "risk_limits": {
                        "var_multiplier": 0.8,  # VaR限制收紧20%
                        "stop_loss_threshold": 0.02,  # 止损阈值2%
                    },
                    "monitoring_frequency": "intraday",
                }
            )
        elif risk_level == "medium":
            adjustments.update(
                {
                    "position_adjustments": {
                        "max_single_position": 0.05,  # 单票最大5%
                        "sector_concentration_limit": 0.20,  # 行业集中度20%
                    },
                    "risk_limits": {
                        "var_multiplier": 0.9,  # VaR限制收紧10%
                        "stop_loss_threshold": 0.03,  # 止损阈值3%
                    },
                }
            )

        return adjustments

    def _generate_institutional_alerts(
        self,
        risk_level: str,
        exposure: float,
    ) -> JsonRows:
        """生成机构资金流监控预警"""
        alerts: JsonRows = []

        if risk_level == "high":
            alerts.append(
                {
                    "level": "critical",
                    "message": "机构资金大幅流出，建议降低仓位",
                    "action": "reduce_positions",
                }
            )

        if exposure > 0.7:
            alerts.append(
                {
                    "level": "warning",
                    "message": f"投资组合机构暴露度过高: {exposure:.2%}",
                    "action": "diversify_holdings",
                }
            )

        return alerts
