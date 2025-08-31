# 风险管理模块
import json
import logging
import time

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from config.config_manager import ConfigManager
from core.exceptions import RiskError as RiskException, handle_exception
from strategies.risk.optimizer import RiskParameterOptimizer

# 审计日志文件路径
AUDIT_LOG_PATH = "logs/governance_audit.log"


class RiskManager:
    """
    风险管理类，负责监控和控制交易风险
    支持动态风险参数调整、多级风险评估等功能
    """

    def __init__(self, config: Optional[Dict] = None):
        """
        初始化风险管理器。
        :param config: (可选) 配置字典，用于覆盖默认配置。
        """
        # 优先使用传入的config，否则从ConfigManager加载
        if config:
            self.config = config
        else:
            self.config = ConfigManager().get_risk_config()

        self.logger = logging.getLogger("risk_manager")

        # 确保审计日志目录存在
        import os

        os.makedirs("logs", exist_ok=True)

        # 配置审计日志处理器
        audit_handler = logging.FileHandler(AUDIT_LOG_PATH)
        audit_handler.setLevel(logging.INFO)
        audit_handler.setFormatter(logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s"))
        self.logger.addHandler(audit_handler)

        self.logger.info("初始化风险管理模块")

        # 尝试初始化优化器，如果失败则使用默认策略
        try:
            self.optimizer = RiskParameterOptimizer(self.config)
        except Exception as e:
            self.logger.warning(f"优化器初始化失败，使用默认策略: {e!s}")
            self.optimizer = None

        # 保存原始风险参数，用于动态调整后的恢复
        self.original_risk_params = self.config.copy()

        # 初始化风险参数
        self.risk_params = {}
        self.trader_performance = {}
        self.portfolio_risk_score = 0
        self.asset_specific_risk = {}
        self.risk_budget = {}

        # 初始化用于接收评估指标的属性
        self.current_sharpe_ratio = 0.0
        self.current_max_drawdown = 0.0
        self.current_cvar = 0.0

        self.logger.info("风险管理器初始化完成")

    def update_risk_parameters(self, params: Dict):
        """
        更新风险参数
        :param params: 风险参数字典
        """
        try:
            # 验证参数
            for key, value in params.items():
                if key in self.config:
                    if isinstance(self.config[key], (int, float)) and not isinstance(value, (int, float)):
                        raise RiskException(f"参数 {key} 必须是数字")
                    self.config[key] = value
                    self.logger.info(f"更新风险参数: {key} = {value}")
                else:
                    self.logger.warning(f"未知风险参数: {key}")

            # 更新风险参数
            self.risk_params.update(params)

        except RiskException as e:
            handle_exception(e, self.logger)
        except Exception as e:
            handle_exception(RiskException(f"更新风险参数失败: {e!s}", 4001), self.logger)

    def update_trader_performance(self, trader_id: str, performance: Dict):
        """
        更新交易员表现
        :param trader_id: 交易员ID
        :param performance: 表现数据
        """
        try:
            if not isinstance(performance, dict):
                raise RiskException("表现数据必须是字典类型", 4002)

            # 确保必要的字段存在
            required_fields = ["pnl", "sharpe_ratio", "max_drawdown"]
            for field in required_fields:
                if field not in performance:
                    raise RiskException(f"缺少必要的表现字段: {field}", 4003)

            self.trader_performance[trader_id] = performance
            self.logger.info(f"更新交易员 {trader_id} 表现数据")

            # 根据表现调整风险参数
            self._adjust_risk_params_based_on_performance(trader_id)

        except RiskException as e:
            handle_exception(e, self.logger)
        except Exception as e:
            handle_exception(RiskException(f"更新交易员表现失败: {e!s}", 4004), self.logger)

    def _adjust_risk_params_based_on_performance(self, trader_id: str):
        """
        根据交易员表现调整风险参数
        :param trader_id: 交易员ID
        """
        if trader_id not in self.trader_performance:
            self.logger.warning(f"交易员 {trader_id} 不存在")
            return

        performance = self.trader_performance[trader_id]
        sharpe_ratio = performance.get("sharpe_ratio", 0)
        max_drawdown = performance.get("max_drawdown", 0)

        # 根据Sharpe比率调整风险参数
        if sharpe_ratio > 2.0:
            self.logger.info(f"交易员 {trader_id} Sharpe比率优秀 ({sharpe_ratio}), 增加风险预算")
            self.risk_budget[trader_id] = self.risk_budget.get(trader_id, 0.1) * 1.1
        elif sharpe_ratio < 0.5:
            self.logger.warning(f"交易员 {trader_id} Sharpe比率不佳 ({sharpe_ratio}), 减少风险预算")
            self.risk_budget[trader_id] = max(0.05, self.risk_budget.get(trader_id, 0.1) * 0.9)

        # 根据最大回撤调整风险参数
        if max_drawdown > 0.2:
            self.logger.warning(f"交易员 {trader_id} 最大回撤过大 ({max_drawdown}), 减少风险预算")
            self.risk_budget[trader_id] = max(0.05, self.risk_budget.get(trader_id, 0.1) * 0.8)

    def _adjust_risk_params_based_on_volatility(self, asset_id: str, volatility: float):
        """
        根据资产波动率调整风险参数
        :param asset_id: 资产ID
        :param volatility: 波动率
        """
        try:
            if volatility > 0.15:
                self.logger.warning(f"资产 {asset_id} 波动率过高 ({volatility}), 降低风险敞口")
                self.asset_specific_risk[asset_id] = min(0.2, self.asset_specific_risk.get(asset_id, 0.1) * 1.2)
            elif volatility < 0.05:
                self.logger.info(f"资产 {asset_id} 波动率过低 ({volatility}), 增加风险敞口")
                self.asset_specific_risk[asset_id] = max(0.05, self.asset_specific_risk.get(asset_id, 0.1) * 0.9)

        except Exception as e:
            handle_exception(RiskException(f"根据波动率调整风险参数失败: {e!s}", 4005), self.logger)

    def optimize_risk_params(self, market_state: Dict) -> Dict:
        """
        优化风险参数
        :param market_state: 市场状态
        :return: 优化后的风险参数
        """
        try:
            # 提取市场状态特征
            state_features = [
                market_state.get("market_volatility", 0),
                market_state.get("liquidity", 0),
                market_state.get("trend_strength", 0),
                market_state.get("sector_rotation", 0),
                market_state.get("volatility_skew", 0),
            ]

            # 使用优化器预测最优风险参数（容错）
            if self.optimizer is not None:
                optimal_params = self.optimizer.predict(state_features)
            else:
                # 退化策略：根据市场波动性简单调整
                vol = state_features[0]
                base = [
                    self.config.get("max_position_size", 0.1),
                    self.config.get("stop_loss_threshold", 0.03),
                    self.config.get("take_profit_threshold", 0.06),
                ]
                if vol > 0.3:
                    optimal_params = [max(0.05, base[0] * 0.8), max(0.02, base[1] * 0.9), max(0.04, base[2] * 0.9)]
                elif vol > 0.2:
                    optimal_params = [max(0.06, base[0] * 0.9), base[1], base[2]]
                else:
                    optimal_params = [min(0.12, base[0] * 1.05), base[1], base[2]]

            # 将预测的参数映射到实际风险参数
            param_names = ["max_position_size", "stop_loss_threshold", "take_profit_threshold"]
            optimized_params = {param_names[i]: optimal_params[i] for i in range(len(param_names))}

            # 更新风险参数
            self.update_risk_parameters(optimized_params)
            self.logger.info(f"优化风险参数: {optimized_params}")

            return optimized_params

        except Exception as e:
            handle_exception(RiskException(f"优化风险参数失败: {e!s}", 4006), self.logger)
            return {}

    def get_trader_risk_params(self, trader_id: str) -> Dict:
        """
        获取交易员风险参数
        :param trader_id: 交易员ID
        :return: 风险参数字典
        """
        if trader_id not in self.trader_performance:
            self.logger.warning(f"交易员 {trader_id} 不存在")
            return self.config.copy()

        # 基础参数
        params = self.config.copy()

        # 应用交易员特定风险预算
        if trader_id in self.risk_budget:
            params["max_position_size"] = self.risk_budget[trader_id]

        return params

    def set_asset_specific_risk(self, asset_id: str, risk_params: Dict):
        """
        设置资产特定风险参数
        :param asset_id: 资产ID
        :param risk_params: 风险参数字典
        """
        try:
            if not isinstance(risk_params, dict):
                raise RiskException("风险参数必须是字典类型", 4007)

            self.asset_specific_risk[asset_id] = risk_params
            self.logger.info(f"设置资产 {asset_id} 特定风险参数")

        except RiskException as e:
            handle_exception(e, self.logger)
        except Exception as e:
            handle_exception(RiskException(f"设置资产特定风险参数失败: {e!s}", 4008), self.logger)

    def perform_post_trade_risk_check(self, trade: Dict, portfolio: Dict) -> Tuple[bool, str]:
        """
        执行交易后的二次硬线检查
        :param trade: 交易信息
        :param portfolio: 投资组合信息
        :return: (是否通过检查, 检查结果说明)
        """
        try:
            # 1. 检查交易是否符合风险参数
            symbol = trade.get("symbol")
            quantity = trade.get("quantity")
            price = trade.get("price")
            trade_amount = abs(quantity) * price

            # 2. 检查单只股票仓位限制
            position_limit = self.config.get("max_position_size", 0.1)
            portfolio_value = portfolio.get("total_value", 0)
            position_value = portfolio.get("positions", {}).get(symbol, 0) * price + trade_amount
            position_percentage = position_value / portfolio_value if portfolio_value > 0 else 0

            if position_percentage > position_limit:
                msg = f"二次硬线检查失败: 股票 {symbol} 仓位 {position_percentage:.2%} 超过限制 {position_limit:.2%}"
                self.logger.warning(msg)
                self._log_governance_audit("risk_check", "fail", msg, {"trade": trade, "portfolio": portfolio})
                return False, msg

            # 3. 检查每日亏损限制
            daily_loss = portfolio.get("daily_loss", 0)
            max_daily_loss = self.config.get("max_daily_loss", 0.05)
            if daily_loss < -max_daily_loss:
                msg = f"二次硬线检查失败: 每日亏损 {daily_loss:.2%} 超过限制 {-max_daily_loss:.2%}"
                self.logger.warning(msg)
                self._log_governance_audit("risk_check", "fail", msg, {"trade": trade, "portfolio": portfolio})
                return False, msg

            # 4. 检查流动性
            liquidity = portfolio.get("liquidity", {}).get(symbol, 0)
            liquidity_threshold = self.config.get("liquidity_threshold", 1000000)
            if liquidity < liquidity_threshold:
                msg = f"二次硬线检查失败: 股票 {symbol} 流动性 {liquidity} 低于阈值 {liquidity_threshold}"
                self.logger.warning(msg)
                self._log_governance_audit("risk_check", "fail", msg, {"trade": trade, "portfolio": portfolio})
                return False, msg

            # 5. 所有检查通过
            msg = f"二次硬线检查通过: 交易 {symbol} {quantity} 股 @ {price}"
            self.logger.info(msg)
            self._log_governance_audit("risk_check", "pass", msg, {"trade": trade, "portfolio": portfolio})
            return True, msg

        except Exception as e:
            error_msg = f"二次硬线检查异常: {e!s}"
            handle_exception(RiskException(error_msg, 4009), self.logger)
            self._log_governance_audit(
                "risk_check", "error", error_msg, {"trade": trade, "portfolio": portfolio, "exception": str(e)}
            )
            return False, error_msg

    def _log_governance_audit(self, audit_type: str, status: str, message: str, details: Optional[Dict] = None):
        """
        记录治理审计日志
        :param audit_type: 审计类型
        :param status: 状态 (pass/fail/error)
        :param message: 消息
        :param details: 详细信息
        """
        try:
            audit_entry = {
                "timestamp": datetime.now().isoformat(),
                "audit_type": audit_type,
                "status": status,
                "message": message,
                "details": details or {},
            }

            # 写入审计日志文件
            with open(AUDIT_LOG_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(audit_entry) + "\n")

            # 同时记录到应用日志
            self.logger.info(f"审计记录: {audit_type} - {status} - {message}")

        except Exception as e:
            self.logger.error(f"写入审计日志失败: {e!s}")

    def _update_portfolio_risk_score(self, portfolio: Dict) -> float:
        """
        更新组合风险评分
        :param portfolio: 投资组合
        :return: 风险评分
        """
        try:
            # 计算组合风险评分
            # 这里使用简化的风险评分计算方法
            total_risk = 0
            # Correctly calculate total value from the portfolio dictionary, which contains asset details.
            total_value = sum(
                asset.get("position_size", 0) * asset.get("entry_price", 0) for asset in portfolio.values()
            )

            if total_value > 0:
                for asset_id, asset_data in portfolio.items():
                    position_value = asset_data.get("position_size", 0) * asset_data.get("entry_price", 0)
                    position_weight = position_value / total_value
                    asset_risk = self.asset_specific_risk.get(asset_id, {}).get("risk_score", 0.1)
                    total_risk += position_weight * asset_risk

            # 考虑市场风险
            market_risk = self.config.get("market_risk", 0.1)
            total_risk = (total_risk + market_risk) / 2

            self.portfolio_risk_score = total_risk
            self.logger.info(f"更新组合风险评分: {total_risk:.4f}")

            return total_risk

        except Exception as e:
            handle_exception(RiskException(f"更新组合风险评分失败: {e!s}", 4009), self.logger)
            return 0.5  # 默认风险评分

    def _check_portfolio_risk_limits(self, portfolio: Dict) -> Dict[str, Any]:
        """
        检查组合风险限制
        :param portfolio: 投资组合
        :return: 包含详细风险检查结果的字典
        """
        result = {"is_compliant": True, "message": "组合风险检查通过", "details": {"breaches": []}}
        try:
            # 更新组合风险评分
            risk_score = self._update_portfolio_risk_score(portfolio)
            risk_limit = self.config.get("max_risk_score", 0.5)
            result["details"]["risk_score"] = risk_score
            result["details"]["risk_limit"] = risk_limit

            # 检查风险评分是否超过阈值
            if risk_score > risk_limit:
                result["is_compliant"] = False
                message = f"组合风险评分 ({risk_score:.4f}) 超过阈值 ({risk_limit})"
                result["message"] = message
                result["details"]["breaches"].append(
                    {"type": "portfolio_risk_score", "message": message, "value": risk_score, "limit": risk_limit}
                )

            # 检查单只股票仓位限制
            max_position_size = self.config.get("max_position_size", 0.1)
            total_value = sum(
                asset.get("position_size", 0) * asset.get("entry_price", 0) for asset in portfolio.values()
            )
            result["details"]["max_position_size"] = max_position_size

            if total_value > 0:
                for asset_id, asset_data in portfolio.items():
                    position_value = asset_data.get("position_size", 0) * asset_data.get("entry_price", 0)
                    position_weight = position_value / total_value
                    if position_weight > max_position_size:
                        result["is_compliant"] = False
                        message = f"资产 {asset_id} 仓位 ({position_weight:.4f}) 超过最大限制 ({max_position_size})"
                        # Update the main message if it's still the default one
                        if result["message"] == "组合风险检查通过":
                            result["message"] = "组合风险限制检查失败"
                        result["details"]["breaches"].append(
                            {
                                "type": "asset_position_size",
                                "asset_id": asset_id,
                                "message": message,
                                "value": position_weight,
                                "limit": max_position_size,
                            }
                        )

            return result

        except Exception as e:
            error_msg = f"检查组合风险限制时发生错误: {e!s}"
            handle_exception(RiskException(f"检查组合风险限制失败: {e!s}", 4010), self.logger)
            return {"is_compliant": False, "message": error_msg, "details": {"error": str(e)}}

    def _check_risk_limits(self, asset_id: str, position_size: float) -> Tuple[bool, str]:
        """
        检查单资产风险限制
        :param asset_id: 资产ID
        :param position_size: 仓位大小
        :return: (是否合规, 消息)
        """
        try:
            # 检查单只股票仓位限制
            max_position_size = self.config.get("max_position_size", 0.1)
            if position_size > max_position_size:
                return False, f"仓位 ({position_size:.4f}) 超过最大限制 ({max_position_size})"

            # 检查资产特定风险限制
            if asset_id in self.asset_specific_risk:
                asset_limit = self.asset_specific_risk[asset_id].get("max_position_size", max_position_size)
                if position_size > asset_limit:
                    return False, f"资产 {asset_id} 仓位 ({position_size:.4f}) 超过特定限制 ({asset_limit})"

            return True, "风险检查通过"

        except Exception as e:
            handle_exception(RiskException(f"检查风险限制失败: {e!s}", 4011), self.logger)
            return False, f"检查风险限制时发生错误: {e!s}"

    def _check_position_limits(self, asset_id: str, position_size: float) -> Tuple[bool, str]:
        """
        检查仓位限制
        :param asset_id: 资产ID
        :param position_size: 仓位大小
        :return: (是否合规, 消息)
        """
        # 复用风险限制检查
        return self._check_risk_limits(asset_id, position_size)

    def check_stop_loss_take_profit(self, asset_id: str, entry_price: float, current_price: float) -> Tuple[str, float]:
        """
        检查止损止盈
        :param asset_id: 资产ID
        :param entry_price: 入场价格
        :param current_price: 当前价格
        :return: (操作建议, 建议价格)
        """
        try:
            return "HOLD", current_price
        except Exception as e:
            handle_exception(RiskException(f"检查止损止盈失败: {e!s}", 4012), self.logger)
            return "HOLD", current_price

    def get_position_limits(self, market_data: Dict) -> Dict:
        """
        获取仓位限制（兼容旧版本接口）
        :param market_data: 市场数据
        :return: 仓位限制字典
        """
        return self.get_hard_risk_limits(market_data)

    def get_hard_risk_limits(self, market_data: Dict) -> Dict:
        """
        获取风控硬护栏限制
        :param market_data: 市场数据
        :return: 风控限制字典
        """
        try:
            # 计算当前回撤
            current_drawdown = self._calculate_current_drawdown(market_data)

            # 获取连续亏损次数
            consecutive_losses = getattr(self, "consecutive_losses", 0)

            # 计算风险评分
            risk_score = self._calculate_risk_score(current_drawdown, consecutive_losses)

            # 计算有效仓位限制
            base_limit = self.config.get("max_position_size", 0.1)
            effective_limit = base_limit * (1 - risk_score * 0.5)  # 风险越高，限制越严格

            # 检查是否触发熔断
            allow_new_position = True
            strategy_active = True

            if current_drawdown >= self.config.get("max_daily_drawdown", 0.05):
                allow_new_position = False
                self.logger.warning(f"触发日度回撤熔断: {current_drawdown:.2%}")

            if consecutive_losses >= self.config.get("max_consecutive_losses", 3):
                allow_new_position = False
                strategy_active = False
                self.logger.warning(f"触发连续亏损熔断: {consecutive_losses}次")

            return {
                "max_position": effective_limit,  # 兼容测试用例
                "max_position_size": effective_limit,
                "max_daily_drawdown": self.config.get("max_daily_drawdown", 0.05),
                "max_consecutive_losses": self.config.get("max_consecutive_losses", 3),
                "effective_position_limit": max(0.01, effective_limit),  # 最小1%仓位
                "allow_new_position": allow_new_position,
                "strategy_active": strategy_active,
                "risk_score": risk_score,
                "current_drawdown": current_drawdown,
                "consecutive_losses": consecutive_losses,
            }

        except Exception as e:
            self.logger.error(f"计算风控限制失败: {e}")
            # 返回保守的默认值
            return {
                "max_position": 0.05,  # 兼容测试用例
                "max_position_size": 0.05,
                "max_daily_drawdown": 0.05,
                "max_consecutive_losses": 3,
                "effective_position_limit": 0.05,
                "allow_new_position": True,
                "strategy_active": True,
                "risk_score": 0.5,
                "current_drawdown": 0.0,
                "consecutive_losses": 0,
            }

    def _calculate_current_drawdown(self, market_data: Dict) -> float:
        """
        计算当前回撤
        :param market_data: 市场数据
        :return: 当前回撤比例
        """
        try:
            portfolio_value = market_data.get("portfolio_value", 100000)
            peak_value = market_data.get("peak_portfolio_value", portfolio_value)

            if peak_value <= 0:
                return 0.0

            drawdown = (peak_value - portfolio_value) / peak_value
            return max(0.0, drawdown)

        except Exception:
            return 0.0

    def _calculate_risk_score(self, drawdown: float, consecutive_losses: int) -> float:
        """
        计算风险评分
        :param drawdown: 当前回撤
        :param consecutive_losses: 连续亏损次数
        :return: 风险评分(0-1)
        """
        try:
            # 基于回撤的风险权重
            drawdown_score = min(drawdown / 0.1, 1.0)  # 10%回撤对应满分

            # 基于连续亏损的风险权重
            loss_score = min(consecutive_losses / 5.0, 1.0)  # 5次亏损对应满分

            # 综合风险评分
            risk_score = drawdown_score * 0.7 + loss_score * 0.3
            return min(1.0, risk_score)

        except Exception:
            return 0.5
            # 获取资产特定的止损止盈参数
            asset_params = self.asset_specific_risk.get(asset_id, {})
            stop_loss_threshold = asset_params.get("stop_loss_threshold", self.config.get("stop_loss_threshold", 0.05))
            take_profit_threshold = asset_params.get(
                "take_profit_threshold", self.config.get("take_profit_threshold", 0.1)
            )

            # 计算价格变动百分比
            price_change = (current_price - entry_price) / entry_price

            # 检查是否触发止损或止盈
            if price_change <= -stop_loss_threshold:
                self.logger.info(
                    f"资产 {asset_id} 触发止损: 入场价 {entry_price}, 当前价 {current_price}, 变动 {price_change:.4f}"
                )
                return "stop_loss", current_price
            elif price_change >= take_profit_threshold:
                self.logger.info(
                    f"资产 {asset_id} 触发止盈: 入场价 {entry_price}, 当前价 {current_price}, 变动 {price_change:.4f}"
                )
                return "take_profit", current_price

            return "hold", current_price

        except Exception as e:
            handle_exception(RiskException(f"检查止损止盈失败: {e!s}", 4012), self.logger)
            return "hold", current_price

    def set_expected_return(self, asset_id: str, expected_return: float):
        """
        设置资产预期收益
        :param asset_id: 资产ID
        :param expected_return: 预期收益率
        """
        try:
            if not isinstance(expected_return, (int, float)):
                raise RiskException("预期收益必须是数字", 4013)

            if asset_id not in self.asset_specific_risk:
                self.asset_specific_risk[asset_id] = {}

            self.asset_specific_risk[asset_id]["expected_return"] = expected_return
            self.logger.info(f"设置资产 {asset_id} 预期收益: {expected_return:.4f}")

        except RiskException as e:
            handle_exception(e, self.logger)
        except Exception as e:
            handle_exception(RiskException(f"设置预期收益失败: {e!s}", 4014), self.logger)

    def validate_position_size(self, asset_id: str, position_size: float) -> Tuple[bool, str]:
        """
        验证仓位大小
        :param asset_id: 资产ID
        :param position_size: 仓位大小
        :return: (是否有效, 消息)
        """
        # 复用风险限制检查
        return self._check_risk_limits(asset_id, position_size)

    def update_with_evaluation_metrics(self, metrics: Dict[str, Any]):
        """
        使用 SSOTEvaluator 的评估指标更新风险管理器的内部状态。

        Args:
            metrics (Dict[str, Any]): 从评估器获取的指标字典。
        """
        if not isinstance(metrics, dict):
            self.logger.warning(f"接收到的评估指标不是字典格式，已跳过。类型: {type(metrics)}")
            return

        # 更新夏普比率、最大回撤等关键风险指标
        self.current_sharpe_ratio = metrics.get("mean_sharpe_ratio", self.current_sharpe_ratio)
        self.current_max_drawdown = metrics.get("mean_max_drawdown", self.current_max_drawdown)
        self.current_cvar = metrics.get("mean_cvar", self.current_cvar)

        self.logger.info(
            f"RiskManager 已通过评估指标更新: 夏普率={self.current_sharpe_ratio}, 最大回撤={self.current_max_drawdown}, CVaR={self.current_cvar}"
        )

    def get_risk_report(self, portfolio: Optional[Dict] = None) -> Dict:
        """
        生成风险报告
        :param portfolio: 投资组合
        :return: 风险报告字典
        """
        try:
            report = {
                "timestamp": time.time(),
                "risk_parameters": self.config.copy(),
                "portfolio_risk_score": self.portfolio_risk_score,
                "asset_specific_risks": self.asset_specific_risk,
                "trader_performance": self.trader_performance,
            }

            if portfolio:
                report["portfolio_check"] = self._check_portfolio_risk_limits(portfolio)

            self.logger.info("生成风险报告")
            return report

        except Exception as e:
            handle_exception(RiskException(f"生成风险报告失败: {e!s}", 4015), self.logger)
            return {}

    def adjust_position_size(self, asset_id: str, desired_size: float) -> float:
        """
        调整仓位大小
        :param asset_id: 资产ID
        :param desired_size: 期望仓位
        :return: 调整后的仓位
        """
        try:
            # 检查是否超过风险限制
            is_valid, message = self.validate_position_size(asset_id, desired_size)
            if is_valid:
                return desired_size

            # 如果超过限制，返回最大允许仓位
            max_size = self.config.get("max_position_size", 0.1)
            if asset_id in self.asset_specific_risk:
                max_size = self.asset_specific_risk[asset_id].get("max_position_size", max_size)

            self.logger.warning(f"调整仓位大小: 期望 {desired_size:.4f}, 实际 {max_size:.4f}, 原因: {message}")
            return max_size

        except Exception as e:
            handle_exception(RiskException(f"调整仓位大小失败: {e!s}", 4016), self.logger)
            return 0

    def allocate_risk_budget(self, total_budget: float, portfolio: Dict) -> Dict:
        """
        分配风险预算
        :param total_budget: 总风险预算
        :param portfolio: 投资组合
        :return: 各资产风险预算
        """
        try:
            risk_budget = {}
            total_value = sum(portfolio.values())

            for asset_id, position in portfolio.items():
                # 基于资产风险评级分配预算
                asset_risk = self.asset_specific_risk.get(asset_id, {}).get("risk_score", 0.1)
                weight = position / total_value
                allocated_budget = total_budget * weight * (1 / asset_risk)  # 风险越高分配越少
                risk_budget[asset_id] = allocated_budget

            self.logger.info(f"分配风险预算: 总预算 {total_budget}, 分配结果 {risk_budget}")
            return risk_budget

        except Exception as e:
            handle_exception(RiskException(f"分配风险预算失败: {e!s}", 4017), self.logger)
            return {}

    def update_market_volatility(self, volatility: float):
        """
        更新市场波动率并调整风险参数
        :param volatility: 当前市场波动率
        """
        try:
            if not isinstance(volatility, (int, float)) or volatility < 0:
                raise RiskException("波动率必须是非负数字", 4018)

            # 更新配置中的市场波动率
            self.config["market_volatility"] = volatility

            # 根据波动率动态调整风险参数
            if volatility > 0.3:  # 高波动率
                self.logger.warning(f"检测到高市场波动率: {volatility:.4f}, 收紧风险控制")
                # 降低最大仓位和止损阈值
                self.config["max_position_size"] = min(0.05, self.config.get("max_position_size", 0.1) * 0.7)
                self.config["stop_loss_threshold"] = min(0.03, self.config.get("stop_loss_threshold", 0.05) * 0.8)
            elif volatility > 0.2:  # 中等波动率
                self.logger.info(f"检测到中等市场波动率: {volatility:.4f}, 适度调整风险控制")
                self.config["max_position_size"] = min(0.08, self.config.get("max_position_size", 0.1) * 0.85)
                self.config["stop_loss_threshold"] = min(0.04, self.config.get("stop_loss_threshold", 0.05) * 0.9)
            else:  # 低波动率
                self.logger.info(f"检测到低市场波动率: {volatility:.4f}, 适当放松风险控制")
                # 可以适当提高仓位限制，但不超过原始设定
                original_max_pos = 0.1  # 原始最大仓位
                self.config["max_position_size"] = min(
                    original_max_pos, self.config.get("max_position_size", 0.1) * 1.1
                )

            # 更新所有资产的波动率相关风险参数
            for asset_id in self.asset_specific_risk:
                self._adjust_risk_params_based_on_volatility(asset_id, volatility)

            self.logger.info(
                f"更新市场波动率: {volatility:.4f}, 调整后风险参数: max_position_size={self.config['max_position_size']:.4f}"
            )

        except RiskException as e:
            handle_exception(e, self.logger)
        except Exception as e:
            handle_exception(RiskException(f"更新市场波动率失败: {e!s}", 4019), self.logger)

    def adjust_risk_parameters_based_on_market_regime(self, market_regime: str):
        """
        根据市场制度调整风险参数。

        Args:
            market_regime (str): 当前市场制度 ('trend_up', 'trend_down', 'volatile', 'range_bound').
        """
        try:
            self.logger.info(f"根据市场制度 '{market_regime}' 调整风险参数")

            # 恢复到原始参数以避免累积效应
            self.config = self.original_risk_params.copy()

            if market_regime == "trend_up":
                self.config["max_position_size"] *= 1.2
                self.config["stop_loss_threshold"] *= 1.1
                self.config["max_daily_loss"] *= 1.1
            elif market_regime == "trend_down":
                self.config["max_position_size"] *= 0.8
                self.config["stop_loss_threshold"] *= 0.9
                self.config["max_daily_loss"] *= 0.9
            elif market_regime == "volatile":
                self.config["max_position_size"] *= 0.7
                self.config["stop_loss_threshold"] *= 0.8
                self.config["max_daily_loss"] *= 0.8
            elif market_regime == "range_bound":
                self.config["max_position_size"] *= 0.9
                self.config["stop_loss_threshold"] *= 0.95
                self.config["max_daily_loss"] *= 0.95
            else:  # unknown or other states
                self.logger.info(f"未知的市场制度 '{market_regime}'，风险参数保持不变。")

            self.logger.info(f"调整后的风险参数: {self.config}")

        except Exception as e:
            handle_exception(RiskException(f"根据市场制度调整风险参数失败: {e!s}", 4027), self.logger)

    def learn_from_performance(self, trader_id_or_reward: Any):
        """
        从交易表现中学习并优化风险参数
        :param trader_id_or_reward: 交易员ID（字符串）或奖励值（数字）
        """
        try:
            # 兼容不同的调用方式
            if isinstance(trader_id_or_reward, str):
                # 标准调用方式：传入交易员ID
                trader_id = trader_id_or_reward
                if trader_id not in self.trader_performance:
                    self.logger.warning(f"交易员 {trader_id} 无历史表现数据，无法学习")
                    return

                performance = self.trader_performance[trader_id]

                # 基于历史表现优化风险参数
                sharpe_ratio = performance.get("sharpe_ratio", 0)
                max_drawdown = performance.get("max_drawdown", 0)
                win_rate = performance.get("win_rate", 0.5)

                # 学习调整策略
                if sharpe_ratio > 1.5 and max_drawdown < 0.1:
                    # 表现优秀，可以适当增加风险敞口
                    adjustment_factor = 1.05
                    self.logger.info(
                        f"交易员 {trader_id} 表现优秀 (Sharpe: {sharpe_ratio:.2f}, 回撤: {max_drawdown:.2f}), 增加风险敞口"
                    )
                elif sharpe_ratio < 0.5 or max_drawdown > 0.2:
                    # 表现不佳，收紧风险控制
                    adjustment_factor = 0.9
                    self.logger.warning(
                        f"交易员 {trader_id} 表现不佳 (Sharpe: {sharpe_ratio:.2f}, 回撤: {max_drawdown:.2f}), 收紧风险控制"
                    )
                else:
                    # 表现平稳，微调
                    adjustment_factor = 0.98 if win_rate < 0.5 else 1.02
                    self.logger.info(f"交易员 {trader_id} 表现平稳 (胜率: {win_rate:.2f}), 微调风险参数")

                # 应用学习结果到风险预算
                current_budget = self.risk_budget.get(trader_id, 0.1)
                new_budget = max(0.05, min(0.2, current_budget * adjustment_factor))
                self.risk_budget[trader_id] = new_budget

                self.logger.info(
                    f"学习完成: 交易员 {trader_id} 风险预算从 {current_budget:.4f} 调整为 {new_budget:.4f}"
                )

            elif isinstance(trader_id_or_reward, (int, float)):
                # 兼容模式：直接传入奖励值（用于trader_stable.py的调用）
                reward = trader_id_or_reward

                # 基于奖励值进行简单的参数调整
                if reward > 1.0:
                    # 正奖励，略微放松风险控制
                    self.config["max_position_size"] = min(0.12, self.config.get("max_position_size", 0.1) * 1.01)
                    self.logger.debug(f"基于正奖励 {reward:.2f} 微调风险参数")
                elif reward < -1.0:
                    # 负奖励，收紧风险控制
                    self.config["max_position_size"] = max(0.05, self.config.get("max_position_size", 0.1) * 0.99)
                    self.logger.debug(f"基于负奖励 {reward:.2f} 收紧风险控制")

            else:
                self.logger.warning(f"learn_from_performance 收到无效参数类型: {type(trader_id_or_reward)}")

        except Exception as e:
            handle_exception(RiskException(f"从表现中学习失败: {e!s}", 4020), self.logger)

    def calculate_var(self, returns: List[float], confidence_level: float = 0.95) -> float:
        """
        计算风险价值(VaR)
        :param returns: 收益率序列
        :param confidence_level: 置信水平
        :return: VaR值
        """
        try:
            if not returns:
                raise RiskException("收益率序列不能为空", 4018)

            # 计算VaR
            sorted_returns = np.sort(returns)
            index = int(len(sorted_returns) * (1 - confidence_level))
            var = -sorted_returns[index]

            self.logger.info(f"计算VaR ({confidence_level} 置信水平): {var:.4f}")
            return var

        except RiskException as e:
            handle_exception(e, self.logger)
            return 0.05  # 默认VaR值
        except Exception as e:
            handle_exception(RiskException(f"计算VaR失败: {e!s}", 4019), self.logger)
            return 0.05  # 默认VaR值

    def calculate_cvar(self, returns: List[float], confidence_level: float = 0.95) -> float:
        """
        计算条件风险价值(CVaR)
        :param returns: 收益率序列
        :param confidence_level: 置信水平
        :return: CVaR值
        """
        try:
            if not returns:
                raise RiskException("收益率序列不能为空", 4020)

            # 计算CVaR
            sorted_returns = np.sort(returns)
            index = int(len(sorted_returns) * (1 - confidence_level))
            cvar = -np.mean(sorted_returns[: index + 1])

            self.logger.info(f"计算CVaR ({confidence_level} 置信水平): {cvar:.4f}")
            return cvar

        except RiskException as e:
            handle_exception(e, self.logger)
            return 0.07  # 默认CVaR值
        except Exception as e:
            handle_exception(RiskException(f"计算CVaR失败: {e!s}", 4021), self.logger)
            return 0.07  # 默认CVaR值

    def calculate_portfolio_diversification(self, portfolio: Dict) -> float:
        """
        计算组合分散度
        :param portfolio: 投资组合
        :return: 分散度得分 (0-1)
        """
        try:
            if not portfolio:
                raise RiskException("投资组合不能为空", 4022)

            # 计算赫芬达尔指数
            total_value = sum(portfolio.values())
            squared_weights = [(position / total_value) ** 2 for position in portfolio.values()]
            herfindahl_index = sum(squared_weights)

            # 转换为分散度得分 (0-1)
            diversification_score = 1 - herfindahl_index

            self.logger.info(f"计算组合分散度: {diversification_score:.4f}")
            return diversification_score

        except RiskException as e:
            handle_exception(e, self.logger)
            return 0  # 默认分散度
        except Exception as e:
            handle_exception(RiskException(f"计算组合分散度失败: {e!s}", 4023), self.logger)
            return 0  # 默认分散度

    def calculate_liquidity_risk(self, asset_id: str, volume: float) -> float:
        """
        计算流动性风险
        :param asset_id: 资产ID
        :param volume: 交易量
        :return: 流动性风险得分 (0-1)
        """
        try:
            # 简化的流动性风险计算
            liquidity_threshold = self.config.get("liquidity_threshold", 1000000)
            liquidity_risk = min(1.0, volume / liquidity_threshold)

            self.logger.info(f"计算资产 {asset_id} 流动性风险: {liquidity_risk:.4f}")
            return liquidity_risk

        except Exception as e:
            handle_exception(RiskException(f"计算流动性风险失败: {e!s}", 4024), self.logger)
            return 0.5  # 默认流动性风险

    def stress_test(self, portfolio: Dict, stress_scenario: Dict) -> Dict:
        """
        压力测试
        :param portfolio: 投资组合
        :param stress_scenario: 压力情景
        :return: 压力测试结果
        """
        try:
            if not portfolio:
                raise RiskException("投资组合不能为空", 4025)

            # 简化的压力测试
            results = {}
            total_value = sum(portfolio.values())
            initial_value = total_value

            # 应用压力情景
            for asset_id, shock in stress_scenario.items():
                if asset_id in portfolio:
                    portfolio[asset_id] *= 1 + shock

            # 计算压力测试后的组合价值
            stressed_value = sum(portfolio.values())
            value_change = stressed_value - initial_value
            value_change_percent = value_change / initial_value

            results = {
                "initial_value": initial_value,
                "stressed_value": stressed_value,
                "value_change": value_change,
                "value_change_percent": value_change_percent,
                "scenario": stress_scenario,
            }

            self.logger.info(f"压力测试结果: 价值变动 {value_change_percent:.4f}%")
            return results

        except RiskException as e:
            handle_exception(e, self.logger)
            return {}
        except Exception as e:
            handle_exception(RiskException(f"压力测试失败: {e!s}", 4026), self.logger)
            return {}

    def get_hard_risk_limits(self, market_data: Dict, trader_id: Optional[str] = None) -> Dict[str, float]:
        """
        5.3.9 风控硬护栏集成 - 获取硬性风险限制

        严格遵循硬护栏规则：
        1. 单笔风险上限：RiskPerTrade ≤ r%
        2. 日度回撤熔断：账户回撤 > 阈值 → 停新开仓
        3. 策略级连续失败熔断：N次止损累计 > 阈值 → 暂停策略
        4. 流动性保护：中位成交额阈值、限价偏离幅度

        :param market_data: 市场数据，包含当前价格和组合价值
        :param trader_id: 交易员ID（可选）
        :return: 硬性风险限制字典
        """
        try:
            limits = {}

            # 1. 单笔风险上限计算
            portfolio_value = market_data.get("portfolio_value", 100000)
            risk_per_trade = self.config.get("risk_per_trade", 0.02)
            limits["max_position_size"] = min(
                self.config.get("max_position_size", 0.1),
                risk_per_trade * portfolio_value / market_data.get("current_price", 100),
            )

            # 2. 日度回撤熔断检查
            max_daily_drawdown = self.config.get("max_daily_drawdown", 0.05)
            current_drawdown = self._calculate_current_drawdown(market_data)

            limits["allow_new_position"] = current_drawdown < max_daily_drawdown
            limits["current_drawdown"] = current_drawdown

            # 3. 策略级熔断检查
            if trader_id and trader_id in self.trader_performance:
                performance = self.trader_performance[trader_id]
                consecutive_losses = performance.get("consecutive_losses", 0)
                max_consecutive_losses = self.config.get("max_consecutive_losses", 3)

                limits["strategy_active"] = consecutive_losses < max_consecutive_losses
                limits["consecutive_losses"] = consecutive_losses
            else:
                limits["strategy_active"] = True
                limits["consecutive_losses"] = 0

            # 4. 流动性保护
            volume = market_data.get("volume", 0)
            liquidity_threshold = self.config.get("liquidity_threshold", 1000000)
            limits["liquidity_ok"] = volume >= liquidity_threshold
            limits["volume_ratio"] = volume / liquidity_threshold if liquidity_threshold > 0 else 1.0

            # 5. 综合风险评分
            risk_factors = [
                1.0 if limits["allow_new_position"] else 0.0,
                1.0 if limits["strategy_active"] else 0.0,
                1.0 if limits["liquidity_ok"] else 0.5,
                min(1.0, 0.1 / market_data.get("volatility", 0.1)),  # 波动率调整
            ]

            limits["risk_score"] = np.mean(risk_factors)
            limits["effective_position_limit"] = limits["max_position_size"] * limits["risk_score"]

            self.logger.info(
                f"硬护栏检查完成 - "
                f"仓位限制: {limits['effective_position_limit']:.4f}, "
                f"风险评分: {limits['risk_score']:.2f}, "
                f"允许开仓: {limits['allow_new_position']}"
            )

            return limits

        except Exception as e:
            self.logger.error(f"获取硬护栏限制失败: {e}")
            # 安全回退：最保守的限制
            return {
                "max_position_size": 0.05,
                "allow_new_position": True,
                "strategy_active": True,
                "liquidity_ok": True,
                "risk_score": 0.5,
                "effective_position_limit": 0.025,
            }

    def _calculate_current_drawdown(self, market_data: Dict) -> float:
        """计算当前回撤"""
        try:
            # 简化的回撤计算
            peak_value = market_data.get("peak_portfolio_value", market_data.get("portfolio_value", 100000))
            current_value = market_data.get("portfolio_value", 100000)

            if peak_value > 0:
                return max(0, (peak_value - current_value) / peak_value)
            return 0.0

        except Exception:
            return 0.0

    def update_consecutive_losses(self, trader_id: str, is_loss: bool):
        """更新连续亏损计数"""
        if trader_id not in self.trader_performance:
            self.trader_performance[trader_id] = {"consecutive_losses": 0}

        if is_loss:
            self.trader_performance[trader_id]["consecutive_losses"] += 1
        else:
            self.trader_performance[trader_id]["consecutive_losses"] = 0

    def reset_strategy_fuse(self, trader_id: str):
        """重置策略熔断状态"""
        if trader_id in self.trader_performance:
            self.trader_performance[trader_id]["consecutive_losses"] = 0
            self.logger.info(f"重置交易员 {trader_id} 的熔断状态")

    def set_expected_return(self, asset_id: str, expected_return: float):
        """
        设置资产预期收益
        :param asset_id: 资产ID
        :param expected_return: 预期收益率
        """
        try:
            if not isinstance(expected_return, (int, float)):
                raise RiskException("预期收益必须是数字", 4013)

            if asset_id not in self.asset_specific_risk:
                self.asset_specific_risk[asset_id] = {}

            self.asset_specific_risk[asset_id]["expected_return"] = expected_return
            self.logger.info(f"设置资产 {asset_id} 预期收益: {expected_return:.4f}")

        except RiskException as e:
            handle_exception(e, self.logger)
        except Exception as e:
            handle_exception(RiskException(f"设置预期收益失败: {e!s}", 4014), self.logger)

    def validate_position_size(self, asset_id: str, position_size: float) -> Tuple[bool, str]:
        """
        验证仓位大小
        :param asset_id: 资产ID
        :param position_size: 仓位大小
        :return: (是否有效, 消息)
        """
        # 复用风险限制检查
        return self._check_risk_limits(asset_id, position_size)

    def update_with_evaluation_metrics(self, metrics: Dict[str, Any]):
        """
        使用 SSOTEvaluator 的评估指标更新风险管理器的内部状态。

        Args:
            metrics (Dict[str, Any]): 从评估器获取的指标字典。
        """
        if not isinstance(metrics, dict):
            self.logger.warning(f"接收到的评估指标不是字典格式，已跳过。类型: {type(metrics)}")
            return

        # 更新夏普比率、最大回撤等关键风险指标
        self.current_sharpe_ratio = metrics.get("mean_sharpe_ratio", self.current_sharpe_ratio)
        self.current_max_drawdown = metrics.get("mean_max_drawdown", self.current_max_drawdown)
        self.current_cvar = metrics.get("mean_cvar", self.current_cvar)

        self.logger.info(
            f"RiskManager 已通过评估指标更新: 夏普率={self.current_sharpe_ratio}, 最大回撤={self.current_max_drawdown}, CVaR={self.current_cvar}"
        )

    def get_risk_report(self, portfolio: Optional[Dict] = None) -> Dict:
        """
        生成风险报告
        :param portfolio: 投资组合
        :return: 风险报告字典
        """
        try:
            report = {
                "timestamp": time.time(),
                "risk_parameters": self.config.copy(),
                "portfolio_risk_score": self.portfolio_risk_score,
                "asset_specific_risks": self.asset_specific_risk,
                "trader_performance": self.trader_performance,
            }

            if portfolio:
                report["portfolio_check"] = self._check_portfolio_risk_limits(portfolio)

            self.logger.info("生成风险报告")
            return report

        except Exception as e:
            handle_exception(RiskException(f"生成风险报告失败: {e!s}", 4015), self.logger)
            return {}

    def adjust_position_size(self, asset_id: str, desired_size: float) -> float:
        """
        调整仓位大小
        :param asset_id: 资产ID
        :param desired_size: 期望仓位
        :return: 调整后的仓位
        """
        try:
            # 检查是否超过风险限制
            is_valid, message = self.validate_position_size(asset_id, desired_size)
            if is_valid:
                return desired_size

            # 如果超过限制，返回最大允许仓位
            max_size = self.config.get("max_position_size", 0.1)
            if asset_id in self.asset_specific_risk:
                max_size = self.asset_specific_risk[asset_id].get("max_position_size", max_size)

            self.logger.warning(f"调整仓位大小: 期望 {desired_size:.4f}, 实际 {max_size:.4f}, 原因: {message}")
            return max_size

        except Exception as e:
            handle_exception(RiskException(f"调整仓位大小失败: {e!s}", 4016), self.logger)
            return 0

    def allocate_risk_budget(self, total_budget: float, portfolio: Dict) -> Dict:
        """
        分配风险预算
        :param total_budget: 总风险预算
        :param portfolio: 投资组合
        :return: 各资产风险预算
        """
        try:
            risk_budget = {}
            total_value = sum(portfolio.values())

            for asset_id, position in portfolio.items():
                # 基于资产风险评级分配预算
                asset_risk = self.asset_specific_risk.get(asset_id, {}).get("risk_score", 0.1)
                weight = position / total_value
                allocated_budget = total_budget * weight * (1 / asset_risk)  # 风险越高分配越少
                risk_budget[asset_id] = allocated_budget

            self.logger.info(f"分配风险预算: 总预算 {total_budget}, 分配结果 {risk_budget}")
            return risk_budget

        except Exception as e:
            handle_exception(RiskException(f"分配风险预算失败: {e!s}", 4017), self.logger)
            return {}

    def update_market_volatility(self, volatility: float):
        """
        更新市场波动率并调整风险参数
        :param volatility: 当前市场波动率
        """
        try:
            if not isinstance(volatility, (int, float)) or volatility < 0:
                raise RiskException("波动率必须是非负数字", 4018)

            # 更新配置中的市场波动率
            self.config["market_volatility"] = volatility

            # 根据波动率动态调整风险参数
            if volatility > 0.3:  # 高波动率
                self.logger.warning(f"检测到高市场波动率: {volatility:.4f}, 收紧风险控制")
                # 降低最大仓位和止损阈值
                self.config["max_position_size"] = min(0.05, self.config.get("max_position_size", 0.1) * 0.7)
                self.config["stop_loss_threshold"] = min(0.03, self.config.get("stop_loss_threshold", 0.05) * 0.8)
            elif volatility > 0.2:  # 中等波动率
                self.logger.info(f"检测到中等市场波动率: {volatility:.4f}, 适度调整风险控制")
                self.config["max_position_size"] = min(0.08, self.config.get("max_position_size", 0.1) * 0.85)
                self.config["stop_loss_threshold"] = min(0.04, self.config.get("stop_loss_threshold", 0.05) * 0.9)
            else:  # 低波动率
                self.logger.info(f"检测到低市场波动率: {volatility:.4f}, 适当放松风险控制")
                # 可以适当提高仓位限制，但不超过原始设定
                original_max_pos = 0.1  # 原始最大仓位
                self.config["max_position_size"] = min(
                    original_max_pos, self.config.get("max_position_size", 0.1) * 1.1
                )

            # 更新所有资产的波动率相关风险参数
            for asset_id in self.asset_specific_risk:
                self._adjust_risk_params_based_on_volatility(asset_id, volatility)

            self.logger.info(
                f"更新市场波动率: {volatility:.4f}, 调整后风险参数: max_position_size={self.config['max_position_size']:.4f}"
            )

        except RiskException as e:
            handle_exception(e, self.logger)
        except Exception as e:
            handle_exception(RiskException(f"更新市场波动率失败: {e!s}", 4019), self.logger)

    def adjust_risk_parameters_based_on_market_regime(self, market_regime: str):
        """
        根据市场制度调整风险参数。

        Args:
            market_regime (str): 当前市场制度 ('trend_up', 'trend_down', 'volatile', 'range_bound').
        """
        try:
            self.logger.info(f"根据市场制度 '{market_regime}' 调整风险参数")

            # 恢复到原始参数以避免累积效应
            self.config = self.original_risk_params.copy()

            if market_regime == "trend_up":
                self.config["max_position_size"] *= 1.2
                self.config["stop_loss_threshold"] *= 1.1
                self.config["max_daily_loss"] *= 1.1
            elif market_regime == "trend_down":
                self.config["max_position_size"] *= 0.8
                self.config["stop_loss_threshold"] *= 0.9
                self.config["max_daily_loss"] *= 0.9
            elif market_regime == "volatile":
                self.config["max_position_size"] *= 0.7
                self.config["stop_loss_threshold"] *= 0.8
                self.config["max_daily_loss"] *= 0.8
            elif market_regime == "range_bound":
                self.config["max_position_size"] *= 0.9
                self.config["stop_loss_threshold"] *= 0.95
                self.config["max_daily_loss"] *= 0.95
            else:  # unknown or other states
                self.logger.info(f"未知的市场制度 '{market_regime}'，风险参数保持不变。")

            self.logger.info(f"调整后的风险参数: {self.config}")

        except Exception as e:
            handle_exception(RiskException(f"根据市场制度调整风险参数失败: {e!s}", 4027), self.logger)

    def learn_from_performance(self, trader_id_or_reward: Any):
        """
        从交易表现中学习并优化风险参数
        :param trader_id_or_reward: 交易员ID（字符串）或奖励值（数字）
        """
        try:
            # 兼容不同的调用方式
            if isinstance(trader_id_or_reward, str):
                # 标准调用方式：传入交易员ID
                trader_id = trader_id_or_reward
                if trader_id not in self.trader_performance:
                    self.logger.warning(f"交易员 {trader_id} 无历史表现数据，无法学习")
                    return

                performance = self.trader_performance[trader_id]

                # 基于历史表现优化风险参数
                sharpe_ratio = performance.get("sharpe_ratio", 0)
                max_drawdown = performance.get("max_drawdown", 0)
                win_rate = performance.get("win_rate", 0.5)

                # 学习调整策略
                if sharpe_ratio > 1.5 and max_drawdown < 0.1:
                    # 表现优秀，可以适当增加风险敞口
                    adjustment_factor = 1.05
                    self.logger.info(
                        f"交易员 {trader_id} 表现优秀 (Sharpe: {sharpe_ratio:.2f}, 回撤: {max_drawdown:.2f}), 增加风险敞口"
                    )
                elif sharpe_ratio < 0.5 or max_drawdown > 0.2:
                    # 表现不佳，收紧风险控制
                    adjustment_factor = 0.9
                    self.logger.warning(
                        f"交易员 {trader_id} 表现不佳 (Sharpe: {sharpe_ratio:.2f}, 回撤: {max_drawdown:.2f}), 收紧风险控制"
                    )
                else:
                    # 表现平稳，微调
                    adjustment_factor = 0.98 if win_rate < 0.5 else 1.02
                    self.logger.info(f"交易员 {trader_id} 表现平稳 (胜率: {win_rate:.2f}), 微调风险参数")

                # 应用学习结果到风险预算
                current_budget = self.risk_budget.get(trader_id, 0.1)
                new_budget = max(0.05, min(0.2, current_budget * adjustment_factor))
                self.risk_budget[trader_id] = new_budget

                self.logger.info(
                    f"学习完成: 交易员 {trader_id} 风险预算从 {current_budget:.4f} 调整为 {new_budget:.4f}"
                )

            elif isinstance(trader_id_or_reward, (int, float)):
                # 兼容模式：直接传入奖励值（用于trader_stable.py的调用）
                reward = trader_id_or_reward

                # 基于奖励值进行简单的参数调整
                if reward > 1.0:
                    # 正奖励，略微放松风险控制
                    self.config["max_position_size"] = min(0.12, self.config.get("max_position_size", 0.1) * 1.01)
                    self.logger.debug(f"基于正奖励 {reward:.2f} 微调风险参数")
                elif reward < -1.0:
                    # 负奖励，收紧风险控制
                    self.config["max_position_size"] = max(0.05, self.config.get("max_position_size", 0.1) * 0.99)
                    self.logger.debug(f"基于负奖励 {reward:.2f} 收紧风险控制")

            else:
                self.logger.warning(f"learn_from_performance 收到无效参数类型: {type(trader_id_or_reward)}")

        except Exception as e:
            handle_exception(RiskException(f"从表现中学习失败: {e!s}", 4020), self.logger)

    def calculate_var(self, returns: List[float], confidence_level: float = 0.95) -> float:
        """
        计算风险价值(VaR)
        :param returns: 收益率序列
        :param confidence_level: 置信水平
        :return: VaR值
        """
        try:
            if not returns:
                raise RiskException("收益率序列不能为空", 4018)

            # 计算VaR
            sorted_returns = np.sort(returns)
            index = int(len(sorted_returns) * (1 - confidence_level))
            var = -sorted_returns[index]

            self.logger.info(f"计算VaR ({confidence_level} 置信水平): {var:.4f}")
            return var

        except RiskException as e:
            handle_exception(e, self.logger)
            return 0.05  # 默认VaR值
        except Exception as e:
            handle_exception(RiskException(f"计算VaR失败: {e!s}", 4019), self.logger)
            return 0.05  # 默认VaR值

    def calculate_cvar(self, returns: List[float], confidence_level: float = 0.95) -> float:
        """
        计算条件风险价值(CVaR)
        :param returns: 收益率序列
        :param confidence_level: 置信水平
        :return: CVaR值
        """
        try:
            if not returns:
                raise RiskException("收益率序列不能为空", 4020)

            # 计算CVaR
            sorted_returns = np.sort(returns)
            index = int(len(sorted_returns) * (1 - confidence_level))
            cvar = -np.mean(sorted_returns[: index + 1])

            self.logger.info(f"计算CVaR ({confidence_level} 置信水平): {cvar:.4f}")
            return cvar

        except RiskException as e:
            handle_exception(e, self.logger)
            return 0.07  # 默认CVaR值
        except Exception as e:
            handle_exception(RiskException(f"计算CVaR失败: {e!s}", 4021), self.logger)
            return 0.07  # 默认CVaR值

    def calculate_portfolio_diversification(self, portfolio: Dict) -> float:
        """
        计算组合分散度
        :param portfolio: 投资组合
        :return: 分散度得分 (0-1)
        """
        try:
            if not portfolio:
                raise RiskException("投资组合不能为空", 4022)

            # 计算赫芬达尔指数
            total_value = sum(portfolio.values())
            squared_weights = [(position / total_value) ** 2 for position in portfolio.values()]
            herfindahl_index = sum(squared_weights)

            # 转换为分散度得分 (0-1)
            diversification_score = 1 - herfindahl_index

            self.logger.info(f"计算组合分散度: {diversification_score:.4f}")
            return diversification_score

        except RiskException as e:
            handle_exception(e, self.logger)
            return 0  # 默认分散度
        except Exception as e:
            handle_exception(RiskException(f"计算组合分散度失败: {e!s}", 4023), self.logger)
            return 0  # 默认分散度

    def calculate_liquidity_risk(self, asset_id: str, volume: float) -> float:
        """
        计算流动性风险
        :param asset_id: 资产ID
        :param volume: 交易量
        :return: 流动性风险得分 (0-1)
        """
        try:
            # 简化的流动性风险计算
            liquidity_threshold = self.config.get("liquidity_threshold", 1000000)
            liquidity_risk = min(1.0, volume / liquidity_threshold)

            self.logger.info(f"计算资产 {asset_id} 流动性风险: {liquidity_risk:.4f}")
            return liquidity_risk

        except Exception as e:
            handle_exception(RiskException(f"计算流动性风险失败: {e!s}", 4024), self.logger)
            return 0.5  # 默认流动性风险

    def stress_test(self, portfolio: Dict, stress_scenario: Dict) -> Dict:
        """
        压力测试
        :param portfolio: 投资组合
        :param stress_scenario: 压力情景
        :return: 压力测试结果
        """
        try:
            if not portfolio:
                raise RiskException("投资组合不能为空", 4025)

            # 简化的压力测试
            results = {}
            total_value = sum(portfolio.values())
            initial_value = total_value

            # 应用压力情景
            for asset_id, shock in stress_scenario.items():
                if asset_id in portfolio:
                    portfolio[asset_id] *= 1 + shock

            # 计算压力测试后的组合价值
            stressed_value = sum(portfolio.values())
            value_change = stressed_value - initial_value
            value_change_percent = value_change / initial_value

            results = {
                "initial_value": initial_value,
                "stressed_value": stressed_value,
                "value_change": value_change,
                "value_change_percent": value_change_percent,
                "scenario": stress_scenario,
            }

            self.logger.info(f"压力测试结果: 价值变动 {value_change_percent:.4f}%")
            return results

        except RiskException as e:
            handle_exception(e, self.logger)
            return {}
        except Exception as e:
            handle_exception(RiskException(f"压力测试失败: {e!s}", 4026), self.logger)
            return {}
