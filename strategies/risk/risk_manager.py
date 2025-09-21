# 风险管理模块
import json
import logging
import os
from datetime import datetime
from typing import Any

from config import get_risk_config
from core.exceptions import RiskError as RiskException, handle_exception
from strategies.risk.optimizer import RiskParameterOptimizer


class RiskManager:
    """
    风险管理类，负责监控和控制交易风险。
    支持动态风险参数调整、多级风险评估等功能
    """

    def __init__(self, config: dict | None = None):
        """
        初始化风险管理器。
        :param config: (可选) 配置字典，用于覆盖默认配置。
        """
        if config:
            self.config = config
        else:
            self.config = get_risk_config()

        self.logger = logging.getLogger("risk_manager")

        # 确保审计日志目录存在
        os.makedirs("logs", exist_ok=True)

        # 配置审计日志处理器
        from logging.handlers import RotatingFileHandler

        audit_handler = RotatingFileHandler(
            "logs/governance_audit.log", maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
        )
        audit_handler.setFormatter(logging.Formatter("%(asctime)s - %(message)s"))
        self.audit_logger = logging.getLogger("governance_audit")
        self.audit_logger.addHandler(audit_handler)
        self.audit_logger.setLevel(logging.INFO)

        self.logger.info("初始化风险管理模块")

        try:
            self.optimizer = RiskParameterOptimizer(self.config)
        except Exception as e:
            self.logger.warning(f"优化器初始化失败，使用默认策略: {e!s}")
            self.optimizer = None

        self.original_risk_params = self.config.copy()
        self.risk_params = {}
        self.trader_performance = {}
        self.portfolio_risk_score = 0.0
        self.asset_specific_risk = {}
        self.risk_budget = {}
        self.current_sharpe_ratio = 0.0
        self.current_max_drawdown = 0.0
        self.current_cvar = 0.0

        self.logger.info("风险管理器初始化完成")

    def update_risk_parameters(self, params: dict):
        """
        更新风险参数
        :param params: 风险参数字典
        """
        try:
            if not isinstance(params, dict):
                raise RiskException("参数必须是字典类型", 4001)

            alias_map = {
                "max_daily_dd": "max_daily_drawdown",
            }

            for key, value in params.items():
                target_key = alias_map.get(key, key)
                if target_key in self.config:
                    if isinstance(self.config[target_key], int | float) and not isinstance(
                        value, int | float
                    ):
                        raise RiskException(f"参数 {target_key} 必须是数字", 4001)
                    self.config[target_key] = value
                    self.logger.info(f"更新风险参数: {target_key} = {value}")
                else:
                    self.risk_params[target_key] = value
                    self.logger.warning(f"未知风险参数: {target_key}")

            self.risk_params.update(params)

        except RiskException as e:
            handle_exception(e, self.logger)
        except Exception as e:
            handle_exception(RiskException(f"更新风险参数失败: {e!s}", 4001), self.logger)

    def update_trader_performance(self, trader_id: str, performance: dict):
        """
        更新交易员表现
        :param trader_id: 交易员ID
        :param performance: 表现数据
        """
        try:
            if not isinstance(performance, dict):
                raise RiskException("表现数据必须是字典类型", 4002)

            required_fields = ["sharpe_ratio", "max_drawdown"]
            for field in required_fields:
                if field not in performance:
                    raise RiskException(f"缺少必要的表现字段: {field}", 4003)

            self.trader_performance[trader_id] = performance
            self.logger.info(f"更新交易员 {trader_id} 表现数据")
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

        if sharpe_ratio > 1.5:
            self.logger.info(f"交易员 {trader_id} Sharpe比率优秀 ({sharpe_ratio}), 增加风险预算")
            self.risk_budget[trader_id] = self.risk_budget.get(trader_id, 0.1) * 1.1
        elif sharpe_ratio < 0.5:
            self.logger.warning(f"交易员 {trader_id} Sharpe比率不佳 ({sharpe_ratio}), 减少风险预算")
            self.risk_budget[trader_id] = max(0.05, self.risk_budget.get(trader_id, 0.1) * 0.9)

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
                self.asset_specific_risk[asset_id] = min(
                    0.2, self.asset_specific_risk.get(asset_id, 0.1) * 1.2
                )
            elif volatility < 0.05:
                self.logger.info(f"资产 {asset_id} 波动率过低 ({volatility}), 增加风险敞口")
                self.asset_specific_risk[asset_id] = max(
                    0.05, self.asset_specific_risk.get(asset_id, 0.1) * 0.9
                )
        except Exception as e:
            handle_exception(RiskException(f"根据波动率调整风险参数失败: {e!s}", 4005), self.logger)

    def optimize_risk_params(self, market_state: dict) -> dict:
        """
        优化风险参数
        :param market_state: 市场状态
        :return: 优化后的风险参数
        """
        try:
            if self.optimizer is not None:
                features = [
                    market_state.get("market_volatility", 0),
                    market_state.get("liquidity", 0),
                    market_state.get("trend_strength", 0),
                ]
                optimized_params = self.optimizer.predict(features)
                self.logger.info(f"优化风险参数: {optimized_params}")
                return optimized_params
            else:
                # 退化策略
                vol = market_state.get("market_volatility", 0)
                if vol > 0.3:
                    return {"max_position_size": 0.05, "stop_loss_threshold": 0.03}
                return self.config.copy()
        except Exception as e:
            handle_exception(RiskException(f"优化风险参数失败: {e!s}", 4006), self.logger)
            return {}

    def get_trader_risk_params(self, trader_id: str) -> dict:
        """
        获取交易员风险参数
        :param trader_id: 交易员ID
        :return: 风险参数字典
        """
        if trader_id not in self.trader_performance:
            self.logger.warning(f"交易员 {trader_id} 不存在")
            return self.config.copy()

        params = self.config.copy()
        if trader_id in self.risk_budget:
            params["max_position_size"] = self.risk_budget[trader_id]
        return params

    def set_asset_specific_risk(self, asset_id: str, risk_params: dict):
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

    def perform_post_trade_risk_check(self, trade: dict, portfolio: dict) -> tuple[bool, str]:
        """
        执行交易后的二次硬线检查
        :param trade: 交易信息
        :param portfolio: 投资组合信息
        :return: (是否通过检查, 检查结果说明)
        """
        try:
            asset_id = trade.get("asset_id")
            position_size = trade.get("position_size")

            # 1. 检查交易是否符合风险参数
            is_compliant, msg = self._check_risk_limits(asset_id, position_size)
            if not is_compliant:
                self._log_governance_audit(
                    "risk_check", "fail", msg, {"trade": trade, "portfolio": portfolio}
                )
                return False, msg

            # 2. 检查每日亏损限制
            daily_loss = portfolio.get("daily_loss", 0)
            max_daily_loss = self.config.get("max_daily_loss", 0.05)
            if daily_loss > max_daily_loss:
                msg = f"每日亏损 ({daily_loss:.2%}) 超过限制 ({max_daily_loss:.2%})"
                self._log_governance_audit(
                    "risk_check", "fail", msg, {"trade": trade, "portfolio": portfolio}
                )
                return False, msg

            # 3. 检查流动性
            liquidity = portfolio.get("liquidity", 1.0)
            min_liquidity = self.config.get("min_liquidity", 0.1)
            if liquidity < min_liquidity:
                msg = f"流动性 ({liquidity:.2f}) 低于阈值 ({min_liquidity:.2f})"
                self._log_governance_audit(
                    "risk_check", "fail", msg, {"trade": trade, "portfolio": portfolio}
                )
                return False, msg

            msg = "所有交易后风险检查通过"
            self._log_governance_audit(
                "risk_check", "pass", msg, {"trade": trade, "portfolio": portfolio}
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
        self, audit_type: str, status: str, message: str, details: dict | None = None
    ):
        """
        记录治理审计日志
        """
        try:
            log_entry = {
                "timestamp": datetime.now().isoformat(),
                "audit_type": audit_type,
                "status": status,
                "message": message,
                "details": details or {},
            }
            self.audit_logger.info(json.dumps(log_entry))
            self.logger.info(f"审计记录: {audit_type} - {status} - {message}")
        except Exception as e:
            self.logger.error(f"写入审计日志失败: {e!s}")

    def _update_portfolio_risk_score(self, portfolio: dict) -> float:
        """
        更新组合风险评分
        """
        try:
            total_value = sum(asset.get("value", 0) for asset in portfolio.values())
            if total_value <= 0:
                return 0.0

            total_risk = 0.0
            for _asset_id, asset_data in portfolio.items():
                weight = asset_data.get("value", 0) / total_value
                volatility = asset_data.get("volatility", 0.1)
                total_risk += weight * volatility

            self.portfolio_risk_score = total_risk
            self.logger.info(f"更新组合风险评分: {total_risk:.4f}")
            return total_risk
        except Exception as e:
            handle_exception(RiskException(f"更新组合风险评分失败: {e!s}", 4009), self.logger)
            return 0.5

    def _check_portfolio_risk_limits(self, portfolio: dict) -> dict[str, Any]:
        """
        检查组合风险限制
        """
        result = {
            "is_compliant": True,
            "message": "组合风险限制检查通过",
            "details": {"breaches": []},
        }
        try:
            risk_score = self._update_portfolio_risk_score(portfolio)
            risk_limit = self.config.get("portfolio_risk_limit", 0.15)
            result["details"]["risk_score"] = risk_score
            result["details"]["risk_limit"] = risk_limit

            if risk_score > risk_limit:
                result["is_compliant"] = False
                result["message"] = "组合风险评分超过限制"
                result["details"]["breaches"].append(
                    {"type": "portfolio_risk_score", "value": risk_score, "limit": risk_limit}
                )

            total_value = sum(asset.get("value", 0) for asset in portfolio.values())
            if total_value > 0:
                max_position_size = self.config.get("max_position_size", 0.2)
                for asset_id, asset_data in portfolio.items():
                    position_weight = asset_data.get("value", 0) / total_value
                    if position_weight > max_position_size:
                        result["is_compliant"] = False
                        result["message"] = "组合风险限制检查失败"
                        result["details"]["breaches"].append(
                            {
                                "type": "asset_position_size",
                                "asset_id": asset_id,
                                "value": position_weight,
                                "limit": max_position_size,
                            }
                        )
            return result
        except Exception as e:
            error_msg = f"检查组合风险限制失败: {e!s}"
            handle_exception(RiskException(error_msg, 4010), self.logger)
            return {"is_compliant": False, "message": error_msg, "details": {"error": str(e)}}

    def _check_risk_limits(self, asset_id: str, position_size: float) -> tuple[bool, str]:
        """
        检查单资产风险限制
        """
        try:
            max_position_size = self.config.get("max_position_size", 0.2)
            if position_size > max_position_size:
                return False, f"仓位 ({position_size:.4f}) 超过最大限制 ({max_position_size})"

            if asset_id in self.asset_specific_risk:
                asset_limit = self.asset_specific_risk[asset_id].get(
                    "max_position_size", max_position_size
                )
                if position_size > asset_limit:
                    return (
                        False,
                        f"资产 {asset_id} 仓位 ({position_size:.4f}) 超过特定限制 ({asset_limit})",
                    )

            return True, "风险检查通过"
        except Exception as e:
            handle_exception(RiskException(f"检查风险限制失败: {e!s}", 4011), self.logger)
            return False, f"检查风险限制时发生错误: {e!s}"

    def _check_position_limits(self, asset_id: str, position_size: float) -> tuple[bool, str]:
        """
        检查仓位限制
        """
        return self._check_risk_limits(asset_id, position_size)

    def check_stop_loss_take_profit(
        self, asset_id: str, entry_price: float, current_price: float
    ) -> tuple[str, float]:
        """
        检查止损止盈
        """
        try:
            if entry_price <= 0:
                return "hold", current_price

            price_change = (current_price - entry_price) / entry_price

            asset_params = self.asset_specific_risk.get(asset_id, {})
            stop_loss_threshold = asset_params.get(
                "stop_loss_threshold", self.config.get("stop_loss_threshold", 0.05)
            )
            take_profit_threshold = asset_params.get(
                "take_profit_threshold", self.config.get("take_profit_threshold", 0.1)
            )

            if price_change <= -stop_loss_threshold:
                self.logger.info(
                    f"资产 {asset_id} 触发止损: "
                    f"入场价 {entry_price}, 当前价 {current_price}, 变动 {price_change:.4f}"
                )
                return "stop_loss", current_price
            elif price_change >= take_profit_threshold:
                self.logger.info(
                    f"资产 {asset_id} 触发止盈: "
                    f"入场价 {entry_price}, 当前价 {current_price}, 变动 {price_change:.4f}"
                )
                return "take_profit", current_price

            return "hold", current_price
        except Exception as e:
            handle_exception(RiskException(f"检查止损止盈失败: {e!s}", 4012), self.logger)
            return "hold", current_price

    def get_hard_risk_limits(self, market_data: dict) -> dict:
        """
        获取风控硬护栏限制
        """
        try:
            current_drawdown = self._calculate_current_drawdown(market_data)
            consecutive_losses = market_data.get("consecutive_losses", 0)
            risk_score = self._calculate_risk_score(current_drawdown, consecutive_losses)

            effective_limit = self.config.get("max_position_size", 0.2) * (1 - risk_score)

            if current_drawdown >= self.config.get("max_daily_drawdown", 0.05):
                self.logger.warning(f"触发最大日回撤熔断: {current_drawdown:.2%}")
                effective_limit *= 0.5

            if consecutive_losses >= self.config.get("max_consecutive_losses", 3):
                self.logger.warning(f"触发连续亏损熔断: {consecutive_losses}次")
                effective_limit *= 0.5

            return {
                "max_position_size": effective_limit,
                "effective_position_limit": max(0.01, effective_limit),
                "risk_score": risk_score,
            }
        except Exception as e:
            self.logger.error(f"计算风控限制失败: {e}")
            return {
                "max_position_size": 0.05,
                "effective_position_limit": 0.05,
                "risk_score": 0.5,
            }

    def _calculate_current_drawdown(self, market_data: dict) -> float:
        """
        计算当前回撤
        """
        try:
            peak_value = market_data.get("peak_portfolio_value", 0)
            current_value = market_data.get("current_portfolio_value", 0)
            if peak_value <= 0:
                return 0.0
            return (peak_value - current_value) / peak_value
        except Exception:
            return 0.0

    def _calculate_risk_score(self, drawdown: float, consecutive_losses: int) -> float:
        """
        计算风险评分
        """
        try:
            drawdown_weight = 0.6
            loss_weight = 0.4

            drawdown_score = min(1, drawdown / self.config.get("max_daily_drawdown", 0.05))
            loss_score = min(1, consecutive_losses / self.config.get("max_consecutive_losses", 3))

            return drawdown_weight * drawdown_score + loss_weight * loss_score
        except Exception:
            return 0.5

    def set_expected_return(self, asset_id: str, expected_return: float):
        """
        设置资产预期收益
        """
        try:
            if not isinstance(expected_return, int | float):
                raise RiskException("预期收益必须是数字", 4013)

            if asset_id not in self.asset_specific_risk:
                self.asset_specific_risk[asset_id] = {}

            self.asset_specific_risk[asset_id]["expected_return"] = expected_return
            self.logger.info(f"设置资产 {asset_id} 预期收益: {expected_return:.4f}")
        except RiskException as e:
            handle_exception(e, self.logger)
        except Exception as e:
            handle_exception(RiskException(f"设置预期收益失败: {e!s}", 4014), self.logger)

    def validate_position_size(self, asset_id: str, position_size: float) -> tuple[bool, str]:
        """
        验证仓位大小
        """
        return self._check_risk_limits(asset_id, position_size)

    def update_with_evaluation_metrics(self, metrics: dict[str, Any]):
        """
        使用评估指标更新风险管理器的内部状态
        """
        if not isinstance(metrics, dict):
            self.logger.warning(f"接收到的评估指标不是字典格式，已跳过。类型: {type(metrics)}")
            return

        self.current_sharpe_ratio = metrics.get("mean_sharpe_ratio", self.current_sharpe_ratio)
        self.current_max_drawdown = metrics.get("mean_max_drawdown", self.current_max_drawdown)
        self.current_cvar = metrics.get("mean_cvar", self.current_cvar)

        self.logger.info(
            f"RiskManager 已通过评估指标更新: 夏普率 {self.current_sharpe_ratio}, "
            f"最大回撤 {self.current_max_drawdown}, CVaR={self.current_cvar}"
        )

    def size_positions(
        self, target_positions: dict[str, float], available_cash: float
    ) -> dict[str, float]:
        """
        根据可用现金调整目标仓位大小
        :param target_positions: 目标仓位字典 {asset_id: target_position}
        :param available_cash: 可用现金
        :return: 调整后的仓位字典 {asset_id: adjusted_position}
        """
        try:
            if available_cash <= 0:
                self.logger.warning("可用现金不足，无法调整仓位")
                return {asset_id: 0.0 for asset_id in target_positions}

            # 计算总目标仓位
            total_target_position = sum(
                abs(position_size) for position_size in target_positions.values()
            )

            # 如果总目标仓位为0，直接返回
            if total_target_position == 0:
                return target_positions

            # 根据可用现金按比例调整仓位
            adjusted_positions = {}
            for asset_id, target_position in target_positions.items():
                adjusted_position = self._calculate_adjusted_position(
                    asset_id, target_position, available_cash, total_target_position
                )
                adjusted_positions[asset_id] = adjusted_position

            self.logger.info(f"已根据可用现金 {available_cash} 调整仓位")
            return adjusted_positions
        except Exception as e:
            handle_exception(RiskException(f"调整仓位大小失败: {e!s}", 4015), self.logger)
            return target_positions

    def _calculate_adjusted_position(
        self,
        asset_id: str,
        target_position: float,
        available_cash: float,
        total_target_position: float,
    ) -> float:
        """
        计算单个资产的调整后仓位
        """
        # 计算按比例调整后的仓位
        adjusted_position = target_position * (available_cash / total_target_position)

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
        """
        获取单个资产的最大允许仓位大小
        """
        max_position_size = self.config.get("max_position_size", 0.2)
        if asset_id in self.asset_specific_risk:
            max_position_size = self.asset_specific_risk[asset_id].get(
                "max_position_size", max_position_size
            )
        return max_position_size
