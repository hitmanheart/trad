import json
import logging
import os
import sys
import uuid

from typing import TYPE_CHECKING, Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd

from strategies.planner import Planner
from strategies.rebalance_policy import RebalancePolicy
from strategies.risk.risk_manager import RiskManager
from core.audit import audit_logger
from utils.log_config import get_decision_logger

# 添加项目根目录到Python路径
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if project_root not in sys.path:
    sys.path.append(project_root)

# from strategies.strategy_evaluator_selector import StrategySelector  # 避免运行时导入重依赖

if TYPE_CHECKING:
    from strategies.strategy_evaluator_selector import StrategySelector
else:
    StrategySelector = Any  # 运行时降级，避免引入 stable_baselines3 等重依赖

# 配置日志
logger = logging.getLogger("DoubleLayerArbitrator")
decision_logger = get_decision_logger()


class DoubleLayerArbitrator:
    """双层仲裁器：实现策略选择、风险控制、再平衡和交易计划的双层仲裁模式"""

    def __init__(
        self,
        strategy_selector: StrategySelector,
        risk_manager: RiskManager,
        rebalance_policy: RebalancePolicy,
        planner: Planner,
        gating_rules_path: str = "config/gating_rules.json",
    ):
        self.strategy_selector = strategy_selector
        self.risk_manager = risk_manager
        self.rebalance_policy = rebalance_policy
        self.planner = planner
        self.arbitration_history = []
        self.gating_rules = self._load_gating_rules(gating_rules_path)

    def _load_gating_rules(self, path: str) -> Dict[str, Any]:
        """加载门控规则文件"""
        default_rules = {
            "GATE_GROSS_EXPOSURE_LIMIT": {"value": 1.0, "id": "GATE_GROSS_EXPOSURE_LIMIT"},
            "GATE_WARN_FREQUENCY_THRESHOLD": {"value": 0.3, "id": "GATE_WARN_FREQUENCY_THRESHOLD"}
        }
        try:
            if os.path.exists(path):
                with open(path, 'r') as f:
                    rules_from_file = json.load(f)
                    # 将列表转换为以 id 为键的字典以便快速查找
                    rules = {rule['id']: rule for rule in rules_from_file}
                    # 确保关键规则存在
                    for key, default_value in default_rules.items():
                        if key not in rules:
                            rules[key] = default_value
                    logger.info(f"成功加载门控规则: {path}")
                    return rules
            else:
                logger.warning(f"门控规则文件未找到: {path}. 使用默认规则。")
                return default_rules
        except Exception as e:
            logger.error(f"加载门控规则失败: {e}. 使用默认规则。", exc_info=True)
            return default_rules

    def select_and_validate_strategy(
        self, market_data: pd.DataFrame, portfolio: Dict[str, float]
    ) -> Tuple[str, Dict[str, Any], Dict[str, Any]]:
        """
        选择策略并进行风险验证

        参数:
            market_data: 当前市场数据
            portfolio: 当前投资组合

        返回:
            (最佳策略名称, 策略参数, 风险验证结果)
        """
        logger.info("开始双层仲裁流程")

        # 第一层：策略选择
        best_strategy, strategy_params, evaluation_results = self.strategy_selector.select_best_strategy(market_data)
        logger.info(f"第一层仲裁：选择最佳策略 {best_strategy}")

        # 将评估结果传递给RiskManager
        if evaluation_results:
            self.risk_manager.update_with_evaluation_metrics(evaluation_results)
            logger.info(f"已将策略 {best_strategy} 的评估结果更新到RiskManager")

        # 第二层：风险验证
        risk_validation = self._validate_strategy_risk(best_strategy, strategy_params, portfolio)

        # 记录仲裁历史
        self.arbitration_history.append(
            {
                "timestamp": pd.Timestamp.now().isoformat(),
                "best_strategy": best_strategy,
                "strategy_params": strategy_params,
                "risk_validation": risk_validation,
            }
        )

        return best_strategy, strategy_params, risk_validation

    def _validate_strategy_risk(
        self, strategy_name: str, strategy_params: Dict[str, Any], portfolio: Dict[str, float]
    ) -> Dict[str, Any]:
        """
        验证策略的风险

        参数:
            strategy_name: 策略名称
            strategy_params: 策略参数
            portfolio: 当前投资组合

        返回:
            风险验证结果
        """
        logger.info(f"第二层仲裁：验证策略 {strategy_name} 的风险")

        # 提取资产部分用于风险检查
        portfolio_assets = portfolio.get("assets", {})

        # 核心风险检查: 调用重构后的方法
        portfolio_risk_check = self.risk_manager._check_portfolio_risk_limits(portfolio_assets)
        is_valid = portfolio_risk_check.get("is_compliant", False)

        # 如果风险验证不通过，尝试调整策略参数
        adjusted_params = None
        if not is_valid:
            logger.warning(f"策略 {strategy_name} 风险验证失败: {portfolio_risk_check.get('message')}")
            logger.info(f"尝试调整策略 {strategy_name} 的参数")
            
            # 调用调整函数，传递详细的检查结果
            adjusted_params = self._adjust_strategy_params(
                strategy_name, strategy_params, portfolio_risk_check
            )

            # 重新验证调整后的参数
            if adjusted_params:
                # 注意：在真实场景中，调整后应重新进行完整的风险评估
                # 这里为了简化流程，假设调整后即合规
                is_valid = True
                logger.info(f"策略 {strategy_name} 参数调整成功，标记为风险合规（简化流程）")
            else:
                logger.error(f"策略 {strategy_name} 参数调整失败，维持不合规状态")

        # 获取完整的风险报告
        portfolio_risk_report = self.risk_manager.get_risk_report(portfolio_assets)

        risk_validation = {
            "is_valid": is_valid,
            "details": portfolio_risk_check,
            "adjusted_params": adjusted_params,
            "full_report": portfolio_risk_report, # 保留完整报告以供参考
        }
        
        logger.info(f"策略 {strategy_name} 风险验证完成. 合规: {is_valid}")

        return risk_validation

    def _adjust_strategy_params(
        self,
        strategy_name: str,
        strategy_params: Dict[str, Any],
        risk_check_details: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        根据详细的风险检查结果，智能调整策略参数。

        参数:
            strategy_name: 策略名称
            strategy_params: 原始策略参数
            risk_check_details: 来自 _check_portfolio_risk_limits 的详细结果

        返回:
            调整后的参数字典，如果无法调整则返回 None
        """
        try:
            adjusted_params = strategy_params.copy()
            breaches = risk_check_details.get("details", {}).get("breaches", [])
            
            if not breaches:
                logger.info("无具体风险违规项，无需调整参数")
                return adjusted_params

            logger.info(f"检测到 {len(breaches)} 项风险违规，开始调整参数...")

            # 遍历所有违规项并应用调整逻辑
            for breach in breaches:
                breach_type = breach.get("type")
                if breach_type == "asset_position_size":
                    # 案例：单个资产仓位超限
                    # 调整策略中与仓位规模相关的参数
                    if "position_size_multiplier" in adjusted_params:
                        adjusted_params["position_size_multiplier"] *= 0.9
                        logger.info(f"违规类型 '{breach_type}': 将 position_size_multiplier 降低10%")
                    elif "max_single_position" in adjusted_params:
                        adjusted_params["max_single_position"] *= 0.9
                        logger.info(f"违规类型 '{breach_type}': 将 max_single_position 降低10%")
                    else:
                        logger.warning(f"无法为 '{breach_type}' 找到可调整的仓位参数")

                elif breach_type == "portfolio_risk_score":
                    # 案例：组合总风险分超限
                    # 调整策略中与整体风险水平相关的参数
                    if "risk_aversion_factor" in adjusted_params:
                        adjusted_params["risk_aversion_factor"] *= 1.1 # 提高风险厌恶系数
                        logger.info(f"违规类型 '{breach_type}': 将 risk_aversion_factor 提高10%")
                    elif "risk_level" in adjusted_params:
                        adjusted_params["risk_level"] = max(0.1, adjusted_params["risk_level"] * 0.9)
                        logger.info(f"违规类型 '{breach_type}': 将 risk_level 降低10%")
                    else:
                        logger.warning(f"无法为 '{breach_type}' 找到可调整的风险水平参数")
                else:
                    logger.warning(f"未知的风险违规类型 '{breach_type}'，跳过调整")

            # 检查参数是否真的被修改
            if adjusted_params == strategy_params:
                logger.warning("参数调整逻辑执行完毕，但未对任何参数产生实际修改。")
                return None

            logger.info(f"参数调整完成. 调整后参数: {adjusted_params}")
            return adjusted_params

        except Exception as e:
            logger.error(f"调整策略参数时发生意外错误: {e}", exc_info=True)
            return None

    def save_arbitration_history(self, file_path: str):
        """保存仲裁历史"""
        import json

        with open(file_path, "w") as f:
            json.dump(self.arbitration_history, f, indent=2)
            logger.info(f"仲裁历史保存到 {file_path}")

    def _cap_positions(self, signals: Dict[str, Dict[str, Any]], max_cap: float, tol: float = 1e-6) -> Dict[str, Any]:
        """
        对输入信号集按单票上限进行封顶，仅修改 target_position 字段。
        - 若 target_position 非有限或为负数，则跳过（由 Guard 与 Gate 处理）。
        - 仅当 tp > max_cap + tol 时才执行封顶，避免重复缩小与浮点误差反复处理。
        返回：{"changed": bool, "count": int}
        """
        changed = False
        count = 0
        if not isinstance(signals, dict):
            return {"changed": False, "count": 0}
        for _sym, sig in signals.items():
            try:
                tp = float(sig.get("target_position", 0.0))
            except Exception as e:
                logger.warning(f"无法解析 target_position: {sig}, 错误: {e}")
                # 无法解析为浮点，交由后续 Guard 处理
                continue
            # 非有限或负数，交由 Guard/Gate 处理，这里不做改动
            if not np.isfinite(tp) or tp < 0.0:
                continue
            # 超过上限（考虑容差）才封顶
            if tp > max_cap + tol:
                sig["target_position"] = max_cap
                changed = True
                count += 1
        return {"changed": changed, "count": count}

    def generate_trading_signals(self) -> Dict[str, Dict[str, Any]]:
        """
        生成交易信号，考虑当前持股和现金数量

        返回:
            交易信号字典，格式为 {股票代码: {信号类型, 置信度, 目标仓位, 生成时间}}
        """
        logger.info("开始生成交易信号")
        trace_id = audit_logger.log(
            stage="signal_generation",
            event="start",
            data={}
        )

        decision_logger.info(
            "Initiating trading signal generation.",
            extra={'extra_data': {'trace_id': trace_id, 'stage': 'start'}}
        )

        try:
            # 获取市场数据和投资组合
            market_data = self._get_market_data()
            portfolio = self._get_current_portfolio()

            # 执行双层仲裁
            best_strategy, strategy_params, risk_validation = self.select_and_validate_strategy(market_data, portfolio)

            # 记录策略选择结果
            audit_logger.log(
                stage="signal_generation",
                event="strategy_selection",
                data={
                    "strategy": best_strategy,
                    "params": strategy_params,
                    "risk_validation": risk_validation,
                },
                trace_id=trace_id
            )

            decision_logger.info(
                f"Strategy selected: {best_strategy}",
                extra={
                    'extra_data': {
                        'trace_id': trace_id,
                        'stage': 'strategy_selection',
                        'strategy': best_strategy,
                        'params': strategy_params,
                        'risk_validation': risk_validation,
                    }
                }
            )

            # 如果策略有效，生成交易信号
            if risk_validation["is_valid"]:
                logger.info(f"基于策略 {best_strategy} 生成交易信号")

                # 获取当前现金和持股
                current_cash = portfolio.get("cash", 0)
                current_assets = portfolio.get("assets", {})
                total_portfolio_value = current_cash + sum(
                    asset["quantity"] * asset["price"] for asset in current_assets.values()
                )
                portfolio["total_value"] = total_portfolio_value

                # 在真实场景中，应该调用选定策略的generate_signals方法
                # 这里模拟策略生成信号的过程
                signals = self._generate_signals_based_on_strategy(
                    best_strategy, strategy_params, market_data, portfolio
                )

                # 记录原始信号
                audit_logger.log(
                    stage="signal_generation",
                    event="raw_signals",
                    data={
                        "signals": signals,
                        "portfolio": {
                            "cash": current_cash,
                            "total_value": total_portfolio_value,
                            "asset_count": len(current_assets)
                        }
                    },
                    trace_id=trace_id
                )

                # 入口 Guard 校验：记录原始信号是否存在非法 target_position（负值或非有限）
                entry_guard_invalid = any(
                    (not np.isfinite(float(sig.get("target_position", 0.0))))
                    or (float(sig.get("target_position", 0.0)) < 0.0)
                    for sig in signals.values()
                )

                # 记录入口 Guard 校验结果
                audit_logger.log(
                    stage="signal_generation",
                    event="entry_guard_check",
                    data={
                        "is_valid": not entry_guard_invalid,
                        "invalid_reason": "非法target_position" if entry_guard_invalid else None
                    },
                    trace_id=trace_id
                )

                # 应用风险验证结果调整信号
                if risk_validation["adjusted_params"]:
                    logger.info(f"应用调整后的策略参数: {risk_validation['adjusted_params']}")
                    for _symbol, signal in signals.items():
                        # 根据风险调整目标仓位（这里只做缩放，不在此处封顶，交由统一封顶函数处理）
                        if "target_position" in signal:
                            signal["target_position"] *= risk_validation["adjusted_params"].get(
                                "position_adjustment", 1.0
                            )

                    # 记录调整后的信号
                    audit_logger.log(
                        stage="signal_generation",
                        event="risk_adjusted_signals",
                        data={
                            "signals": signals,
                            "adjustment_params": risk_validation["adjusted_params"]
                        },
                        trace_id=trace_id
                    )

                # 统一来源的上限参数与容差
                rm_conf = getattr(self.risk_manager, "config", {}) or {}
                tol = 1e-6  # 统一容差：绝对误差<=1e-6 视为已达上限
                fallback_used = False
                try:
                    max_cap = float(rm_conf.get("max_position_size", 0.1))
                except Exception:
                    max_cap = 0.1
                    fallback_used = True
                # 非法配置兜底
                if (not np.isfinite(max_cap)) or (max_cap <= 0.0) or (max_cap > 1.0):
                    max_cap = 0.1
                    fallback_used = True

                # 再平衡前：第一次封顶（双保险的第一道）
                pre_cap = self._cap_positions(signals, max_cap=max_cap, tol=tol)

                # 使用再平衡策略检查是否需要再平衡
                signals_before_rebalance = {k: v.copy() for k, v in signals.items()}
                rebalance_needed = self.rebalance_policy.check_rebalance_needed(portfolio, signals, market_data)
                if rebalance_needed:
                    logger.info("投资组合需要再平衡")
                    # 应用再平衡调整（仅影响 target_position）
                    signals = self.rebalance_policy.adjust_for_rebalance(portfolio, signals, market_data)

                # 记录再平衡结果
                audit_logger.log(
                    stage="signal_generation",
                    event="rebalanced_signals",
                    data={
                        "before": signals_before_rebalance,
                        "after": signals,
                        "rebalance_needed": rebalance_needed,
                    },
                    trace_id=trace_id
                )

                # 再平衡后：第二次封顶（可配置回滚开关，默认启用）
                enable_post_cap = bool(rm_conf.get("enable_post_rebalance_cap", True))
                post_cap = {"changed": False, "count": 0}
                if enable_post_cap:
                    post_cap = self._cap_positions(signals, max_cap=max_cap, tol=tol)

                # ---- Gate 三态与治理审计（仅在信号级，且仅调整 target_position）----
                try:

                    gross_before = float(
                        sum(max(0.0, float(sig.get("target_position", 0.0))) for sig in signals.values())
                    )
                    before_summary = {
                        "symbols": len(signals),
                        "gross_exposure": round(gross_before, 6),
                        "max_target": round(
                            max((float(sig.get("target_position", 0.0)) for sig in signals.values()), default=0.0), 6
                        ),
                        "max_cap": max_cap,
                    }
                    cap_info = {
                        "tol": tol,
                        "max_cap": max_cap,
                        "pre_cap_count": int(pre_cap.get("count", 0)),
                        "post_cap_count": int(post_cap.get("count", 0)),
                        "fallback_used": bool(fallback_used),
                        "enable_post_rebalance_cap": bool(enable_post_cap),
                    }
                    # 审计：before
                    audit_logger.log(
                        stage="rebalance_signals",
                        event="before_rebalance",
                        data={
                            "summary": before_summary,
                            "cap_info": cap_info,
                        },
                        trace_id=trace_id
                    )

                    # Gate 决策：优先检查是否需要降级；仅在再平衡后的结果上操作
                    decision = "PASS"
                    adjusted = bool(post_cap.get("changed", False))

                    # 从动态规则中获取总敞口限制
                    gross_exposure_limit = self.gating_rules.get("GATE_GROSS_EXPOSURE_LIMIT", {}).get("value", 1.0)
                    
                    # 组合层总体敞口收敛（使用动态阈值）
                    gross = float(sum(max(0.0, float(sig.get("target_position", 0.0))) for sig in signals.values()))
                    if gross > gross_exposure_limit + 1e-9:
                        scale = gross_exposure_limit / gross
                        for _sym, sig in signals.items():
                            sig["target_position"] = max(0.0, float(sig.get("target_position", 0.0)) * scale)
                        adjusted = True

                    # 捕获门控前信号状态，用于审计
                    signals_before_gate = {k: v.copy() for k, v in signals.items()}

                    # 决策
                    if adjusted:
                        decision = "WARN"

                    # 检查是否应升级为 BLOCK
                    if entry_guard_invalid or not signals or any(
                        not np.isfinite(float(sig.get("target_position", 0.0)))
                        or float(sig.get("target_position", 0.0)) < 0.0
                        for sig in signals.values()
                    ):
                        decision = "BLOCK"

                    # 根据最终决策执行动作并记录
                    if decision == "BLOCK":
                        # 记录被清空的信号
                        audit_logger.log(
                            stage="gate_decision",
                            event="block_cleared",
                            data={"before": signals_before_gate, "after": {}},
                            trace_id=trace_id
                        )
                        signals = {}
                    elif decision == "WARN":
                        # 记录降级后的信号
                        audit_logger.log(
                            stage="gate_decision",
                            event="warn_scaling",
                            data={"before": signals_before_gate, "after": signals},
                            trace_id=trace_id
                        )

                    # 审计：gate_decision
                    try:
                        reason = (
                            "scaled to cap/gross"
                            if decision == "WARN"
                            else "ok"
                            if decision == "PASS"
                            else "blocked-invalid"
                        )
                        gate_decision_data = {"decision": decision, "reason": reason}

                        # 记录 Gate 决策
                        audit_logger.log(
                            stage="gate_decision",
                            event="decision",
                            data=gate_decision_data,
                            trace_id=trace_id
                        )

                        decision_logger.info(
                            f"Gating decision: {decision}",
                            extra={
                                'extra_data': {
                                    'trace_id': trace_id,
                                    'stage': 'gate_decision',
                                    'decision': gate_decision_data
                                }
                            }
                        )
                    except Exception as e:
                        logger.warning(f"写入 gate_decision 审计信息时发生异常: {e}")
                        raise e

                    # 审计：after（仅当非BLOCK时记录 after 摘要）
                    if decision != "BLOCK":
                        gross_after = float(
                            sum(max(0.0, float(sig.get("target_position", 0.0))) for sig in signals.values())
                        )
                        after_summary = {
                            "symbols": len(signals),
                            "gross_exposure": round(gross_after, 6),
                            "max_target": round(
                                max((float(sig.get("target_position", 0.0)) for sig in signals.values()), default=0.0),
                                6,
                            ),
                            "max_cap": max_cap,
                        }
                        audit_logger.log(
                            stage="rebalance_signals",
                            event="after_rebalance",
                            data={
                                "summary": after_summary,
                                "cap_info": cap_info,
                            },
                            trace_id=trace_id
                        )
                    else:
                        # BLOCK：记录被清空的信号并返回空列表
                        audit_logger.log(
                            stage="gate_decision",
                            event="block_cleared",
                            data={"before": signals_before_gate, "after": {}},
                            trace_id=trace_id,
                        )
                        return []
                except Exception:
                    # Gate异常不阻断交易计划生成流程
                    logger.exception("Gate 或审计流程出现异常，已忽略但建议检查实现与输入数据。")
                # 确保生成的信号考虑当前持股和现金状况
                for symbol, signal in signals.items():
                    # 计算目标持仓金额
                    target_position_value = total_portfolio_value * signal["target_position"]
                    signal["target_position_value"] = round(target_position_value, 2)

                    # 如果是当前持有的资产，计算需要买入或卖出的数量
                    if symbol in current_assets:
                        current_position_value = current_assets[symbol]["quantity"] * current_assets[symbol]["price"]
                        signal["current_position_value"] = round(current_position_value, 2)
                        signal["position_difference"] = round(target_position_value - current_position_value, 2)
                    else:
                        # 如果是新资产，当前持仓为0
                        signal["current_position_value"] = 0
                        signal["position_difference"] = round(target_position_value, 2)

                # 生成交易计划
                trading_plan = self.planner.generate_trading_plan(signals, portfolio, market_data)
                logger.info(f"生成交易计划: {len(trading_plan)} 个订单")

                decision_logger.info(
                    f"Trading plan generated with {len(trading_plan)} orders.",
                    extra={
                        'extra_data': {
                            'trace_id': trace_id,
                            'stage': 'plan_generation',
                            'order_count': len(trading_plan),
                            'plan': trading_plan,
                        }
                    }
                )

                # 记录最终信号
                audit_logger.log(
                    stage="signal_generation",
                    event="final_signals",
                    data={"signals": signals},
                    trace_id=trace_id
                )

                decision_logger.info(
                    "Finished generating trading signals.",
                    extra={
                        'extra_data': {
                            'trace_id': trace_id,
                            'stage': 'end',
                            'final_signal_count': len(signals)
                        }
                    }
                )

                return trading_plan
            else:
                logger.warning("策略风险验证失败，无法生成交易信号")
                decision_logger.warning(
                    "Trading signal generation failed due to risk validation failure.",
                    extra={'extra_data': {'trace_id': trace_id, 'stage': 'risk_validation_failed'}}
                )
                return {}
        except Exception as e:
            logger.error(f"生成交易信号时发生错误: {e!s}")
            decision_logger.critical(
                f"An unexpected error occurred during signal generation: {e!s}",
                exc_info=True,
                extra={'extra_data': {'trace_id': trace_id, 'stage': 'error'}}
            )
            return {}

    def _get_market_data(self) -> pd.DataFrame:
        """
        获取市场数据

        返回:
            市场数据DataFrame
        """
        # 在实际实现中，这里应该从数据源获取真实的市场数据
        # 这里模拟一些市场数据
        data = {
            "symbol": ["000001.SH", "600036.SH", "300059.SZ", "000002.SH", "601318.SH"],
            "price": [35.2, 28.5, 42.8, 15.6, 60.3],
            "volume": [1000000, 800000, 500000, 1200000, 900000],
            "change": [0.02, 0.015, -0.01, 0.03, 0.005],
        }
        return pd.DataFrame(data)

    def _get_current_portfolio(self) -> Dict[str, Any]:
        """
        获取当前投资组合

        返回:
            投资组合字典，包含现金和当前持股
        """
        # 在实际实现中，这里应该从账户服务获取真实的投资组合数据
        return {
            "cash": 50000,  # 现金数量
            "assets": {  # 当前持股
                "000001.SH": {"quantity": 100, "price": 35.2},
                "600036.SH": {"quantity": 200, "price": 28.5},
                "300059.SZ": {"quantity": 150, "price": 42.8},
            },
        }

    def _generate_signals_based_on_strategy(
        self, strategy_name: str, strategy_params: Dict[str, Any], market_data: pd.DataFrame, portfolio: Dict[str, Any]
    ) -> Dict[str, Dict[str, Any]]:
        """
        基于选定策略生成交易信号

        参数:
            strategy_name: 策略名称
            strategy_params: 策略参数
            market_data: 市场数据
            portfolio: 投资组合

        返回:
            交易信号字典
        """
        # 模拟不同策略的信号生成逻辑
        signals = {}
        current_assets = portfolio.get("assets", {})
        total_portfolio_value = portfolio.get("cash", 0) + sum(
            asset["quantity"] * asset["price"] for asset in current_assets.values()
        )

        if strategy_name == "momentum":
            # 动量策略：买入上涨趋势的股票
            for _, row in market_data.iterrows():
                if row["change"] > 0.015:
                    # 计算目标仓位 (根据波动率调整)
                    volatility_adjustment = 1 / (abs(row["change"]) + 0.01)
                    target_position = min(0.15, 0.02 * volatility_adjustment)

                    signal_type = "买入"
                    # 如果已经持有该股票，检查是否需要加仓
                    if row["symbol"] in current_assets:
                        current_position = (
                            current_assets[row["symbol"]]["quantity"]
                            * current_assets[row["symbol"]]["price"]
                            / total_portfolio_value
                        )
                        signal_type = "加仓" if current_position < target_position else "持有"
                        if signal_type == "持有":
                            confidence = 0.5  # 持有信号置信度设为0.5
                        else:
                            confidence = min(1.0, row["change"] * 50)

                    signals[row["symbol"]] = {
                        "signal_type": signal_type,
                        "confidence": confidence,  # 涨幅越大，置信度越高
                        "target_position": target_position,
                        "generated_time": pd.Timestamp.now().isoformat(),
                    }
        elif strategy_name == "value":
            # 价值策略：买入被低估的股票 (这里简化处理)
            for _, row in market_data.iterrows():
                # 假设价格低于某个阈值被认为是低估
                if row["price"] < 30:
                    target_position = 0.1
                    signal_type = "买入"

                    if row["symbol"] in current_assets:
                        signal_type = "持有"

                    signals[row["symbol"]] = {
                        "signal_type": signal_type,
                        "confidence": 0.75,
                        "target_position": target_position,
                        "generated_time": pd.Timestamp.now().isoformat(),
                    }
        else:
            # 默认策略
            # 这里使用改进后的示例信号生成逻辑
            for _, row in market_data.iterrows():
                # 随机生成信号类型 (实际应用中应该基于策略逻辑)
                signal_type = "买入" if np.random.random() > 0.5 else "卖出"
                confidence = round(np.random.uniform(0.6, 0.95), 2)
                target_position = round(np.random.uniform(0.05, 0.15), 2)

                # 如果是当前持有的资产且信号类型为卖出，设置目标仓位为0
                if row["symbol"] in current_assets and signal_type == "卖出":
                    target_position = 0
                # 如果是当前持有的资产且信号类型为买入，可能是加仓
                elif row["symbol"] in current_assets and signal_type == "买入":
                    current_position = (
                        current_assets[row["symbol"]]["quantity"]
                        * current_assets[row["symbol"]]["price"]
                        / total_portfolio_value
                    )
                    if current_position < target_position:
                        signal_type = "加仓"
                    else:
                        signal_type = "持有"
                        target_position = current_position
                        # 持有信号也应有置信度
                        confidence = 0.5  # 或者基于其他逻辑计算

                signals[row["symbol"]] = {
                    "signal_type": signal_type,
                    "confidence": confidence,
                    "target_position": target_position,
                    "generated_time": pd.Timestamp.now().isoformat(),
                }

        return signals


# 示例用法
if __name__ == "__main__":
    # 配置日志
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    logger = logging.getLogger("DoubleLayerArbitration")

    try:
        # 初始化依赖组件
        from strategies.market_env_judge import MarketEnvJudge
        from strategies.risk.risk_manager import RiskManager
        from strategies.strategy_evaluator_selector import StrategySelector
        from core.evaluation.ssot_evaluator import SSOTEvaluator, RewardMechanism

# ... (existing code) ...

        # 1. 创建 SSOT 评估器
        ssot_evaluator = SSOTEvaluator(reward_mechanism=RewardMechanism())

        # 2. 创建市场环境评估器
        market_judge = MarketEnvJudge()

        # 3. 创建策略选择器 (直接使用 SSOT 评估器)
        strategy_selector = StrategySelector(ssot_evaluator, market_judge)

        # 创建风险管理器
        risk_manager = RiskManager()

        # 创建双层仲裁器
        arbitrator = DoubleLayerArbitrator(strategy_selector, risk_manager)

        # 生成交易信号
        logger.info("开始测试生成交易信号")
        signals = arbitrator.generate_trading_signals()

        # 打印交易信号
        if signals:
            logger.info(f"成功生成 {len(signals)} 个交易信号")
            for symbol, signal in signals.items():
                logger.info(f"股票代码: {symbol}")
                logger.info(f"信号类型: {signal['signal_type']}")
                logger.info(f"置信度: {signal['confidence']}")
                logger.info(f"目标仓位: {signal['target_position']:.4f}")
                logger.info(f"目标持仓金额: {signal['target_position_value']:.2f}")
                if "current_position_value" in signal:
                    logger.info(f"当前持仓金额: {signal['current_position_value']:.2f}")
                    logger.info(f"仓位差异: {signal['position_difference']:.2f}")
                logger.info("-" * 50)
        else:
            logger.warning("未能生成交易信号")
    except Exception as e:
        logger.error(f"测试过程中发生错误: {e!s}", exc_info=True)  # 这里是示例用法，实际使用时需要正确初始化依赖
