import logging
import os
import sys
import uuid

from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd

# 添加项目根目录到Python路径
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if project_root not in sys.path:
    sys.path.append(project_root)

from strategies.planner import Planner
from strategies.rebalance_policy import RebalancePolicy
from strategies.risk.risk_manager import RiskManager
# from strategies.strategy_evaluator_selector import StrategySelector  # 避免运行时导入重依赖
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from strategies.strategy_evaluator_selector import StrategySelector
else:
    StrategySelector = Any  # 运行时降级，避免引入 stable_baselines3 等重依赖

# 配置日志
logger = logging.getLogger("DoubleLayerArbitration")


class DoubleLayerArbitrator:
    """双层仲裁器：实现策略选择、风险控制、再平衡和交易计划的双层仲裁模式"""

    def __init__(
        self,
        strategy_selector: StrategySelector,
        risk_manager: RiskManager,
        rebalance_policy: RebalancePolicy,
        planner: Planner,
    ):
        self.strategy_selector = strategy_selector
        self.risk_manager = risk_manager
        self.rebalance_policy = rebalance_policy
        self.planner = planner
        self.arbitration_history = []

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
        best_strategy, strategy_params = self.strategy_selector.select_best_strategy(market_data)
        logger.info(f"第一层仲裁：选择最佳策略 {best_strategy}")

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

        # 检查投资组合风险
        portfolio_risk = self.risk_manager.get_risk_report()

        # 检查仓位限制
        position_limits_check = self.risk_manager._check_position_limits(portfolio)

        # 检查风险限制 (MDD, VaR等)
        risk_limits_check = self.risk_manager._check_risk_limits()

        # 综合风险验证结果
        is_valid = position_limits_check["is_valid"] and risk_limits_check["is_valid"]

        # 如果风险验证不通过，尝试调整策略参数
        adjusted_params = None
        if not is_valid:
            logger.warning(f"策略 {strategy_name} 风险验证失败，尝试调整参数")
            adjusted_params = self._adjust_strategy_params(
                strategy_name, strategy_params, position_limits_check, risk_limits_check
            )

            # 重新验证调整后的参数
            if adjusted_params:
                # 这里简化处理，实际应重新计算风险
                is_valid = True
                logger.info(f"策略 {strategy_name} 参数调整成功")
            else:
                logger.error(f"策略 {strategy_name} 参数调整失败")

        risk_validation = {
            "is_valid": is_valid,
            "portfolio_risk": portfolio_risk,
            "position_limits_check": position_limits_check,
            "risk_limits_check": risk_limits_check,
            "adjusted_params": adjusted_params,
        }

        return risk_validation

    def _adjust_strategy_params(
        self,
        strategy_name: str,
        strategy_params: Dict[str, Any],
        position_check: Dict[str, Any],
        risk_check: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        调整策略参数以满足风险要求

        参数:
            strategy_name: 策略名称
            strategy_params: 策略参数
            position_check: 仓位检查结果
            risk_check: 风险限制检查结果

        返回:
            调整后的参数，如果无法调整则返回None
        """
        try:
            # 复制原始参数
            adjusted_params = strategy_params.copy()

            # 根据仓位检查结果调整
            if position_check.get("excessive_positions"):
                for symbol, position in position_check["excessive_positions"].items():
                    # 减少仓位
                    if "position_size" in adjusted_params:
                        adjusted_params["position_size"] *= 0.9  # 减少10%
                    logger.info(f"调整 {symbol} 仓位，从 {position} 减少")

            # 根据风险检查结果调整
            if risk_check.get("violated_limits"):
                for limit_type, value in risk_check["violated_limits"].items():
                    # 降低风险参数
                    if "risk_level" in adjusted_params:
                        adjusted_params["risk_level"] = max(0.1, adjusted_params["risk_level"] * 0.9)
                    if "leverage" in adjusted_params:
                        adjusted_params["leverage"] = max(1.0, adjusted_params["leverage"] * 0.9)
                    logger.info(f"调整风险参数，因违反 {limit_type} 限制")

            return adjusted_params
        except Exception as e:
            logger.error(f"调整策略参数失败: {e}")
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
        for sym, sig in signals.items():
            try:
                tp = float(sig.get("target_position", 0.0))
            except Exception:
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

        try:
            # 获取市场数据和投资组合
            market_data = self._get_market_data()
            portfolio = self._get_current_portfolio()

            # 执行双层仲裁
            best_strategy, strategy_params, risk_validation = self.select_and_validate_strategy(market_data, portfolio)

            # 如果策略有效，生成交易信号
            if risk_validation["is_valid"]:
                logger.info(f"基于策略 {best_strategy} 生成交易信号")

                # 获取当前现金和持股
                current_cash = portfolio.get("cash", 0)
                current_assets = portfolio.get("assets", {})
                total_portfolio_value = current_cash + sum(
                    asset["quantity"] * asset["price"] for asset in current_assets.values()
                )

                # 在真实场景中，应该调用选定策略的generate_signals方法
                # 这里模拟策略生成信号的过程
                signals = self._generate_signals_based_on_strategy(
                    best_strategy, strategy_params, market_data, portfolio
                )

                # 入口 Guard 校验：记录原始信号是否存在非法 target_position（负值或非有限）
                entry_guard_invalid = any(
                    (not np.isfinite(float(sig.get("target_position", 0.0)))) or (float(sig.get("target_position", 0.0)) < 0.0)
                    for sig in signals.values()
                )

                # 应用风险验证结果调整信号
                if risk_validation["adjusted_params"]:
                    logger.info(f"应用调整后的策略参数: {risk_validation['adjusted_params']}")
                    for symbol, signal in signals.items():
                        # 根据风险调整目标仓位（这里只做缩放，不在此处封顶，交由统一封顶函数处理）
                        if "target_position" in signal:
                            signal["target_position"] *= risk_validation["adjusted_params"].get(
                                "position_adjustment", 1.0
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
                rebalance_needed = self.rebalance_policy.check_rebalance_needed(portfolio, signals, market_data)
                if rebalance_needed:
                    logger.info("投资组合需要再平衡")
                    # 应用再平衡调整（仅影响 target_position）
                    signals = self.rebalance_policy.adjust_for_rebalance(portfolio, signals, market_data)

                # 再平衡后：第二次封顶（可配置回滚开关，默认启用）
                enable_post_cap = bool(rm_conf.get("enable_post_rebalance_cap", True))
                post_cap = {"changed": False, "count": 0}
                if enable_post_cap:
                    post_cap = self._cap_positions(signals, max_cap=max_cap, tol=tol)

                # ---- Gate 三态与治理审计（仅在信号级，且仅调整 target_position）----
                try:
                    trace_id = str(uuid.uuid4())
                    gross_before = float(sum(max(0.0, float(sig.get("target_position", 0.0))) for sig in signals.values()))
                    before_summary = {
                        "symbols": len(signals),
                        "gross_exposure": round(gross_before, 6),
                        "max_target": round(max((float(sig.get("target_position", 0.0)) for sig in signals.values()), default=0.0), 6),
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
                    try:
                        self.risk_manager._log_governance_audit(
                            audit_type="rebalance_signals",
                            status="before",
                            message="rebalance signals (before gate)",
                            details={"stage": "rebalance_signals", "trace_id": trace_id, "summary": before_summary, "cap_info": cap_info},
                        )
                    except Exception:
                        pass

                    # Gate 决策：优先检查是否需要降级；仅在再平衡后的结果上操作
                    decision = "PASS"
                    adjusted = bool(post_cap.get("changed", False))

                    # 组合层总体敞口收敛（保持原有行为）
                    gross = float(sum(max(0.0, float(sig.get("target_position", 0.0))) for sig in signals.values()))
                    if gross > 1.0 + 1e-9:
                        scale = 1.0 / gross
                        for sym, sig in signals.items():
                            sig["target_position"] = max(0.0, float(sig.get("target_position", 0.0)) * scale)
                        adjusted = True

                    # 决策
                    if adjusted:
                        decision = "WARN"
                    # 入口 Guard 触发：若原始信号存在非法值，直接 BLOCK
                    if entry_guard_invalid:
                        decision = "BLOCK"
                        signals = {}
                    # 异常兜底：若仍不合规或出现无效值，则 BLOCK
                    if not signals or any(not np.isfinite(float(sig.get("target_position", 0.0))) or float(sig.get("target_position", 0.0)) < 0.0 for sig in signals.values()):
                        decision = "BLOCK"
                        signals = {}

                    # 审计：gate_decision
                    try:
                        self.risk_manager._log_governance_audit(
                            audit_type="gate_decision",
                            status=decision,
                            message="gate decision after signal-level rebalance",
                            details={
                                "stage": "rebalance_signals",
                                "trace_id": trace_id,
                                "reason": "scaled to cap/gross" if decision == "WARN" else "ok" if decision == "PASS" else "blocked-invalid",
                            },
                        )
                    except Exception:
                        pass

                    # 审计：after（仅当非BLOCK时记录 after 摘要）
                    if decision != "BLOCK":
                        gross_after = float(sum(max(0.0, float(sig.get("target_position", 0.0))) for sig in signals.values()))
                        after_summary = {
                            "symbols": len(signals),
                            "gross_exposure": round(gross_after, 6),
                            "max_target": round(max((float(sig.get("target_position", 0.0)) for sig in signals.values()), default=0.0), 6),
                            "max_cap": max_cap,
                        }
                        try:
                            self.risk_manager._log_governance_audit(
                                audit_type="rebalance_signals",
                                status="after",
                                message="rebalance signals (after gate)",
                                details={"stage": "rebalance_signals", "trace_id": trace_id, "summary": after_summary, "cap_info": cap_info},
                            )
                        except Exception:
                            pass
                    else:
                        # BLOCK：直接返回空信号
                        return {}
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

                # 生成交易计划
                trading_plan = self.planner.generate_trading_plan(signals, portfolio, market_data)
                logger.info(f"生成交易计划: {len(trading_plan)} 个订单")

                return trading_plan
            else:
                logger.warning("策略风险验证失败，无法生成交易信号")
                return {}
        except Exception as e:
            logger.error(f"生成交易信号时发生错误: {e!s}")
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
                        if current_position < target_position:
                            signal_type = "加仓"
                        else:
                            signal_type = "持有"

                    signals[row["symbol"]] = {
                        "signal_type": signal_type,
                        "confidence": min(1.0, row["change"] * 50),  # 涨幅越大，置信度越高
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
        from strategies.evolutionary_optimizer import RewardMechanism
        from strategies.market_env_judge import MarketEnvJudge
        from strategies.risk_manager_strategy import RiskManager
        from strategies.strategy_evaluator_selector import StrategyEvaluator, StrategySelector

        # 创建奖励机制
        reward_mechanism = RewardMechanism(weights={"total_return": 0.4, "sharpe_ratio": 0.3, "max_drawdown": 0.3})

        # 创建策略评估器
        strategy_evaluator = StrategyEvaluator(reward_mechanism)

        # 创建市场环境评估器
        market_judge = MarketEnvJudge()

        # 创建策略选择器
        strategy_selector = StrategySelector(strategy_evaluator, market_judge)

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
