# 风险管理模块
import json
import logging
import time

from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from config.config_manager import ConfigManager
from core.exceptions import RiskError as RiskException, handle_exception
from strategies.risk.optimizer import RiskParameterOptimizer

# 审计日志文件路径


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
                            # 参数基础校验
                            if not isinstance(params, dict):
raise RiskException("参数必须是字典类型", 4001)

                                # 允许接收但不直接参与本模块核心计算的扩展参数（例如供其它策略模块使用）

                                # 别名映射，保证向后兼容
"max_daily_dd": "max_daily_drawdown",


                                # 记录本轮有效更新的键，便于审计/排查

                                for key, value in params.items():
                                    # 若是别名，则转换为目标键
                                    if target_key in self.config:
                                        # 若原配置是数值，要求新值也为数值类型
                                        if isinstance(self.config[target_key], (int, float)) and not isinstance(value, (int, float)):
raise RiskException(f"参数 {target_key} 必须是数字", 4001)

                                            # 正确更新配置
                                            self.config[target_key] = value
                                            self.logger.info(f"更新风险参数: {target_key} = {value}")
continue

                                            # 非 config 已知键：接受扩展参数，入 risk_params；对完全未知键给出告警
                                                self.risk_params[target_key] = value
                                                self.logger.info(f"接受扩展风险参数: {target_key} = {value}")
                                            else:
                                                self.risk_params[target_key] = value
self.logger.warning(f"未知风险参数: {target_key}")

                                                # 同步最新的传入快照（保持原有行为）
self.risk_params.update(params)

                                                except RiskException as e:
handle_exception(e, self.logger)
                                                    except Exception as e:
handle_exception(RiskException(f"更新风险参数失败: {e!s}", 4001), self.logger)

"""
更新交易员表现
:param trader_id: 交易员ID
:param performance: 表现数据
"""
                                                            try:
                                                                if not isinstance(performance, dict):
raise RiskException("表现数据必须是字典类型", 4002)

                                                                    # 确保必要的字段存在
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
market_state.get("market_volatility", 0),
market_state.get("liquidity", 0),
market_state.get("trend_strength", 0),
market_state.get("sector_rotation", 0),
market_state.get("volatility_skew", 0),
]

                                                                                                                            # 使用优化器预测最优风险参数（容错）
                                                                                                                            if self.optimizer is not None:
                                                                                                                                # 退化策略：根据市场波动性简单调整
]
                                                                                                                                if vol > 0.3:

                                                                                                                                    # 将预测的参数映射到实际风险参数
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
self._log_governance_audit("risk_check", "fail", msg, {"trade": trade, "portfolio": portfolio})
return False, msg

                                                                                                                                                                                    # 3. 检查每日亏损限制
self._log_governance_audit("risk_check", "fail", msg, {"trade": trade, "portfolio": portfolio})
return False, msg

                                                                                                                                                                                        # 4. 检查流动性
self._log_governance_audit("risk_check", "fail", msg, {"trade": trade, "portfolio": portfolio})
return False, msg

                                                                                                                                                                                            # 5. 所有检查通过
self._log_governance_audit("risk_check", "pass", msg, {"trade": trade, "portfolio": portfolio})
return True, msg

                                                                                                                                                                                            except Exception as e:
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
"timestamp": datetime.now().isoformat(),
"audit_type": audit_type,
"status": status,
"message": message,
"details": details or {},
}

                                                                                                                                                                                                        # 写入审计日志文件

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
)

                                                                                                                                                                                                                        if total_value > 0:
                                                                                                                                                                                                                            for asset_id, asset_data in portfolio.items():

                                                                                                                                                                                                                                # 考虑市场风险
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
                                                                                                                                                                                                                                            # 更新组合风险评分
                                                                                                                                                                                                                                            result["details"]["risk_limit"] = risk_limit

                                                                                                                                                                                                                                            # 检查风险评分是否超过阈值
                                                                                                                                                                                                                                            if risk_score > risk_limit:
                                                                                                                                                                                                                                                result["is_compliant"] = False
result["details"]["breaches"].append(
{"type": "portfolio_risk_score", "message": message, "value": risk_score, "limit": risk_limit}
)

                                                                                                                                                                                                                                                # 检查单只股票仓位限制
)
                                                                                                                                                                                                                                                result["details"]["max_position_size"] = max_position_size

                                                                                                                                                                                                                                                if total_value > 0:
                                                                                                                                                                                                                                                    for asset_id, asset_data in portfolio.items():
                                                                                                                                                                                                                                                            result["is_compliant"] = False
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
                                                                                                                                                                                                                                                                            if position_size > max_position_size:
return False, f"仓位 ({position_size:.4f}) 超过最大限制 ({max_position_size})"

                                                                                                                                                                                                                                                                                # 检查资产特定风险限制
                                                                                                                                                                                                                                                                                if asset_id in self.asset_specific_risk:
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
                                                                                                                                                                                                                                                                                                        # 获取资产特定的止损止盈参数
"take_profit_threshold", self.config.get("take_profit_threshold", 0.1)
)

                                                                                                                                                                                                                                                                                                        # 计算价格变动百分比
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
                                                                                                                                                                                                                                                                                                                            if current_drawdown >= self.config.get("max_daily_drawdown", 0.05):

                                                                                                                                                                                                                                                                                                                                if consecutive_losses >= self.config.get("max_consecutive_losses", 3):
self.logger.warning(f"触发连续亏损熔断: {consecutive_losses}次")

return {
"max_position_size": effective_limit,
"max_daily_drawdown": self.config.get("max_daily_drawdown", 0.05),
"max_consecutive_losses": self.config.get("max_consecutive_losses", 3),
"effective_position_limit": max(0.01, effective_limit),  # 最小1%仓位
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
                                                                                                                                                                                                                                                                                                                                                if peak_value <= 0:
return 0.0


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

                                                                                                                                                                                                                                                                                                                                                                except Exception:
return 0.5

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
                                                                                                                                                                                                                                                                                                                                                                                                                                                        for asset_id, position in portfolio.items():
                                                                                                                                                                                                                                                                                                                                                                                                                                                            # 基于资产风险评级分配预算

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
                                                                                                                                                                                                                                                                                                                                                                                                                                                                    self.config["max_position_size"] = min(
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

                                                                                                                                                                                                                                                                                                                                                                                                                                                                                def learn_from_performance(self, trader_id_or_reward: Any):
"""
从交易表现中学习并优化风险参数
:param trader_id_or_reward: 交易员ID（字符串）或奖励值（数字）
"""
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    try:
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        # 兼容不同的调用方式
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        if isinstance(trader_id_or_reward, str):
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            # 标准调用方式：传入交易员ID
self.logger.warning(f"交易员 {trader_id} 无历史表现数据，无法学习")
return


                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                # 基于历史表现优化风险参数
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    # 表现优秀，可以适当增加风险敞口
f"交易员 {trader_id} 表现优秀 (Sharpe: {sharpe_ratio:.2f}, 回撤: {max_drawdown:.2f}), 增加风险敞口"
)
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                elif sharpe_ratio < 0.5 or max_drawdown > 0.2:
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    # 表现不佳，收紧风险控制
f"交易员 {trader_id} 表现不佳 (Sharpe: {sharpe_ratio:.2f}, 回撤: {max_drawdown:.2f}), 收紧风险控制"
)
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                else:
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    # 表现平稳，微调
self.logger.info(f"交易员 {trader_id} 表现平稳 (胜率: {win_rate:.2f}), 微调风险参数")

                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    # 应用学习结果到风险预算

self.logger.info(
f"学习完成: 交易员 {trader_id} 风险预算从 {current_budget:.4f} 调整为 {new_budget:.4f}"
)

                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                elif isinstance(trader_id_or_reward, (int, float)):
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    # 兼容模式：直接传入奖励值（用于trader_stable.py的调用）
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
