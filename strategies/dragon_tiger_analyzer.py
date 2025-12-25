#!/usr/bin/env python3
"""龙虎榜分析服务

负责龙虎榜数据的深度分析，包括机构行为识别、资金流向分析、异常交易检测等
"""

import logging
from datetime import datetime
from typing import Any

import pandas as pd

from config import get_config
from zinfra.persistence.unified_data_manager import get_unified_data_manager

# 配置日志
logger = logging.getLogger(__name__)


class DragonTigerAnalyzer:
    """龙虎榜分析器

    提供龙虎榜数据的深度分析功能，包括：
    - 机构行为模式识别
    - 游资操作风格分析
    - 异常交易检测
    - 资金流向预测
    """

    def __init__(self, config: dict[str, Any] | None = None, data_manager=None):
        """初始化龙虎榜分析器

        Args:
            config: 配置字典
            data_manager: 数据管理器实例

        """
        # 获取配置
        config_obj = get_config()
        full_config = config_obj if config_obj is not None else {}
        trading_config = full_config.get("trading", {}) if full_config is not None else {}

        base_cfg = {
            "min_net_amount_threshold": trading_config.get(
                "min_net_amount_threshold",
                10000000,
            ),  # 1000万
            "large_trade_threshold": trading_config.get(
                "large_trade_threshold",
                50000000,
            ),  # 5000万
            "institutional_keywords": [
                "机构专用",
                "基金专用",
                "券商专用",
                "保险专用",
                "QFII专用",
                "社保基金",
                "养老金",
                "企业年金",
                "信托专用",
            ],
            "hot_money_keywords": [
                "营业部",
                "证券",
                "投资",
                "财富",
                "资产管理",
            ],
            "analysis_window": 20,  # 分析窗口期（天）
            "volatility_threshold": 0.05,  # 波动率阈值
            "turnover_threshold": 0.1,  # 换手率阈值
        }

        if config:
            base_cfg.update(config)
        self.config = base_cfg

        # 初始化数据管理器
        self.data_manager = data_manager or get_unified_data_manager()

        # 初始化审计日志
        self.audit_logger = None
        try:
            from zinfra.audit.audit_logger import get_audit_logger

            self.audit_logger = get_audit_logger()
        except ImportError:
            logger.warning("审计日志模块未找到，将跳过审计记录")

        logger.info("龙虎榜分析器初始化完成")

    def analyze_dragon_tiger_data(
        self,
        symbols: list[str],
        dragon_tiger_data: dict[str, Any],
        analysis_period: int = 20,
    ) -> dict[str, Any]:
        """分析龙虎榜数据

        Args:
            symbols: 股票代码列表
            dragon_tiger_data: 龙虎榜数据
            analysis_period: 分析周期（天数）

        Returns:
            Dict[str, Any]: 龙虎榜分析结果

        """
        try:
            logger.info(f"开始分析龙虎榜数据，股票数量: {len(symbols)}")

            # 提取龙虎榜关键数据
            list_data = dragon_tiger_data.get("list_data", pd.DataFrame())
            seat_data = dragon_tiger_data.get("seat_data", pd.DataFrame())

            if list_data.empty:
                logger.warning("龙虎榜数据为空")
                return self._empty_analysis_result(symbols)

            # 机构行为分析
            institutional_analysis = self._analyze_institutional_behavior(
                list_data,
                seat_data,
                analysis_period,
            )

            # 游资行为分析
            hot_money_analysis = self._analyze_hot_money_behavior(
                list_data,
                seat_data,
                analysis_period,
            )

            # 异常交易检测
            anomaly_detection = self._detect_trading_anomalies(
                list_data,
                analysis_period,
            )

            # 资金流向分析
            capital_flow_analysis = self._analyze_capital_flow_patterns(
                list_data,
                seat_data,
            )

            # 市场影响评估
            market_impact = self._assess_market_impact(
                list_data,
                symbols,
                analysis_period,
            )

            # 投资信号生成
            investment_signals = self._generate_dragon_tiger_signals(
                institutional_analysis,
                hot_money_analysis,
                anomaly_detection,
                capital_flow_analysis,
            )

            analysis_result = {
                "analysis_timestamp": datetime.now().isoformat(),
                "analysis_period": analysis_period,
                "symbols_analyzed": len(symbols),
                "data_coverage": {
                    "list_records": len(list_data),
                    "seat_records": len(seat_data) if not seat_data.empty else 0,
                    "date_range": self._get_date_range(list_data),
                },
                "institutional_analysis": institutional_analysis,
                "hot_money_analysis": hot_money_analysis,
                "anomaly_detection": anomaly_detection,
                "capital_flow_analysis": capital_flow_analysis,
                "market_impact": market_impact,
                "investment_signals": investment_signals,
                "risk_assessment": self._assess_dragon_tiger_risks(
                    institutional_analysis,
                    hot_money_analysis,
                    anomaly_detection,
                ),
            }

            # 记录审计日志
            if self.audit_logger:
                self.audit_logger.log_analysis(
                    analysis_type="dragon_tiger_list",
                    symbols=symbols,
                    result_summary={
                        "institutional_activity": institutional_analysis.get(
                            "activity_level",
                            "unknown",
                        ),
                        "hot_money_activity": hot_money_analysis.get(
                            "activity_level",
                            "unknown",
                        ),
                        "anomalies_detected": anomaly_detection.get(
                            "anomalies_count",
                            0,
                        ),
                    },
                )

            logger.info("龙虎榜分析完成")
            return analysis_result

        except Exception as e:
            logger.error(f"龙虎榜分析失败: {e}")
            return {
                "error": str(e),
                "analysis_timestamp": datetime.now().isoformat(),
                "symbols_analyzed": len(symbols),
            }

    def _analyze_institutional_behavior(
        self,
        list_data: pd.DataFrame,
        seat_data: pd.DataFrame,
        period: int,
    ) -> dict[str, Any]:
        """分析机构行为模式"""
        try:
            # 识别机构席位
            institutional_seats = self._identify_institutional_seats(seat_data)

            if institutional_seats.empty:
                return {
                    "activity_level": "low",
                    "net_trading": 0.0,
                    "trading_frequency": 0,
                    "behavior_pattern": "inactive",
                    "key_institutions": [],
                }

            # 计算机构净交易额
            institutional_net = (
                institutional_seats["buy_amount"].sum() - institutional_seats["sell_amount"].sum()
            )

            # 分析交易频率
            trading_frequency = len(institutional_seats)

            # 识别行为模式
            behavior_pattern = self._classify_institutional_pattern(
                institutional_seats,
                institutional_net,
            )

            # 识别关键机构
            key_institutions = self._identify_key_institutions(institutional_seats)

            # 评估活跃度
            activity_level = self._assess_institutional_activity(
                institutional_net,
                trading_frequency,
            )

            return {
                "activity_level": activity_level,
                "net_trading": float(institutional_net),
                "trading_frequency": trading_frequency,
                "behavior_pattern": behavior_pattern,
                "key_institutions": key_institutions,
                "average_trade_size": float(
                    institutional_seats["buy_amount"].mean()
                    + institutional_seats["sell_amount"].mean(),
                )
                / 2
                if not institutional_seats.empty
                else 0.0,
                "buy_sell_ratio": float(
                    institutional_seats["buy_amount"].sum()
                    / max(institutional_seats["sell_amount"].sum(), 1),
                ),
            }

        except Exception as e:
            logger.error(f"机构行为分析失败: {e}")
            return {"activity_level": "unknown", "error": str(e)}

    def _analyze_hot_money_behavior(
        self,
        list_data: pd.DataFrame,
        seat_data: pd.DataFrame,
        period: int,
    ) -> dict[str, Any]:
        """分析游资行为模式"""
        try:
            # 识别游资席位
            hot_money_seats = self._identify_hot_money_seats(seat_data)

            if hot_money_seats.empty:
                return {
                    "activity_level": "low",
                    "net_trading": 0.0,
                    "trading_style": "inactive",
                    "concentration": 0.0,
                    "top_players": [],
                }

            # 计算游资净交易额
            hot_money_net = (
                hot_money_seats["buy_amount"].sum() - hot_money_seats["sell_amount"].sum()
            )

            # 分析交易风格
            trading_style = self._classify_hot_money_style(hot_money_seats)

            # 计算集中度
            concentration = self._calculate_hot_money_concentration(hot_money_seats)

            # 识别顶级游资
            top_players = self._identify_top_hot_money(hot_money_seats)

            # 评估活跃度
            activity_level = self._assess_hot_money_activity(
                hot_money_net,
                len(hot_money_seats),
            )

            return {
                "activity_level": activity_level,
                "net_trading": float(hot_money_net),
                "trading_style": trading_style,
                "concentration": concentration,
                "top_players": top_players,
                "average_position_size": float(
                    hot_money_seats["buy_amount"].mean(),
                )
                if not hot_money_seats.empty
                else 0.0,
                "hit_rate": self._calculate_hot_money_hit_rate(hot_money_seats),
            }

        except Exception as e:
            logger.error(f"游资行为分析失败: {e}")
            return {"activity_level": "unknown", "error": str(e)}

    def _detect_trading_anomalies(
        self,
        list_data: pd.DataFrame,
        period: int,
    ) -> dict[str, Any]:
        """检测异常交易"""
        try:
            anomalies = []

            # 检测异常大额交易
            large_trades = list_data[list_data["net_amount"] > self.config["large_trade_threshold"]]

            for _, trade in large_trades.iterrows():
                anomalies.append(
                    {
                        "type": "large_trade",
                        "severity": "high",
                        "symbol": trade.get("symbol", "unknown"),
                        "amount": float(trade["net_amount"]),
                        "date": trade.get("trade_date", "unknown"),
                        "description": f"异常大额交易: {trade['net_amount']:,.0f}元",
                    }
                )

            # 检测异常换手率
            if "turnover_rate" in list_data.columns:
                high_turnover = list_data[
                    list_data["turnover_rate"] > self.config["turnover_threshold"]
                ]

                for _, trade in high_turnover.iterrows():
                    anomalies.append(
                        {
                            "type": "high_turnover",
                            "severity": "medium",
                            "symbol": trade.get("symbol", "unknown"),
                            "turnover_rate": float(trade["turnover_rate"]),
                            "date": trade.get("trade_date", "unknown"),
                            "description": f"异常高换手率: {trade['turnover_rate']:.2%}",
                        }
                    )

            # 检测连续上榜
            consecutive_listings = self._detect_consecutive_listings(list_data)
            anomalies.extend(consecutive_listings)

            return {
                "anomalies_count": len(anomalies),
                "anomaly_list": anomalies,
                "risk_level": self._assess_anomaly_risk_level(anomalies),
                "summary": self._summarize_anomalies(anomalies),
            }

        except Exception as e:
            logger.error(f"异常交易检测失败: {e}")
            return {"anomalies_count": 0, "anomaly_list": [], "error": str(e)}

    def _analyze_capital_flow_patterns(
        self,
        list_data: pd.DataFrame,
        seat_data: pd.DataFrame,
    ) -> dict[str, Any]:
        """分析资金流向模式"""
        try:
            # 计算总体资金流向
            total_buy = list_data["l_buy"].sum() if "l_buy" in list_data.columns else 0
            total_sell = list_data["l_sell"].sum() if "l_sell" in list_data.columns else 0
            net_flow = total_buy - total_sell

            # 分析流向趋势
            flow_trend = self._identify_capital_flow_trend(list_data)

            # 计算流向强度
            flow_intensity = self._calculate_flow_intensity(list_data)

            # 分析板块流向
            sector_flow = self._analyze_sector_flow(list_data)

            return {
                "net_flow": float(net_flow),
                "flow_direction": "inflow" if net_flow > 0 else "outflow",
                "flow_intensity": flow_intensity,
                "flow_trend": flow_trend,
                "sector_analysis": sector_flow,
                "buy_sell_ratio": float(total_buy / max(total_sell, 1)),
                "market_participation": len(list_data["symbol"].unique())
                if "symbol" in list_data.columns
                else 0,
            }

        except Exception as e:
            logger.error(f"资金流向分析失败: {e}")
            return {"net_flow": 0.0, "error": str(e)}

    def _assess_market_impact(
        self,
        list_data: pd.DataFrame,
        symbols: list[str],
        period: int,
    ) -> dict[str, Any]:
        """评估市场影响"""
        try:
            # 计算上榜股票数量占比
            listed_symbols = list_data["symbol"].unique() if "symbol" in list_data.columns else []
            coverage_rate = len(listed_symbols) / max(len(symbols), 1)

            # 评估价格影响
            price_impact = self._assess_price_impact(list_data)

            # 评估成交量影响
            volume_impact = self._assess_volume_impact(list_data)

            # 评估市场情绪影响
            sentiment_impact = self._assess_sentiment_impact(list_data)

            return {
                "coverage_rate": coverage_rate,
                "price_impact": price_impact,
                "volume_impact": volume_impact,
                "sentiment_impact": sentiment_impact,
                "overall_impact": self._calculate_overall_impact(
                    price_impact,
                    volume_impact,
                    sentiment_impact,
                ),
            }

        except Exception as e:
            logger.error(f"市场影响评估失败: {e}")
            return {"coverage_rate": 0.0, "error": str(e)}

    def _generate_dragon_tiger_signals(
        self,
        institutional_analysis: dict[str, Any],
        hot_money_analysis: dict[str, Any],
        anomaly_detection: dict[str, Any],
        capital_flow_analysis: dict[str, Any],
    ) -> dict[str, Any]:
        """生成龙虎榜投资信号"""
        try:
            signals = []

            # 基于机构行为生成信号
            if institutional_analysis.get("behavior_pattern") == "accumulation":
                signals.append(
                    {
                        "signal": "buy",
                        "strength": "medium",
                        "source": "institutional",
                        "reason": "机构持续吸筹",
                    }
                )
            elif institutional_analysis.get("behavior_pattern") == "distribution":
                signals.append(
                    {
                        "signal": "sell",
                        "strength": "medium",
                        "source": "institutional",
                        "reason": "机构持续派发",
                    }
                )

            # 基于游资行为生成信号
            hot_money_style = hot_money_analysis.get("trading_style", "unknown")
            if hot_money_style == "aggressive_buy":
                signals.append(
                    {
                        "signal": "buy",
                        "strength": "high",
                        "source": "hot_money",
                        "reason": "游资激进买入",
                    }
                )
            elif hot_money_style == "profit_taking":
                signals.append(
                    {
                        "signal": "sell",
                        "strength": "medium",
                        "source": "hot_money",
                        "reason": "游资获利了结",
                    }
                )

            # 基于资金流向生成信号
            net_flow = capital_flow_analysis.get("net_flow", 0)
            if net_flow > self.config["min_net_amount_threshold"]:
                signals.append(
                    {
                        "signal": "buy",
                        "strength": "medium",
                        "source": "capital_flow",
                        "reason": f"大额资金净流入: {net_flow:,.0f}元",
                    }
                )
            elif net_flow < -self.config["min_net_amount_threshold"]:
                signals.append(
                    {
                        "signal": "sell",
                        "strength": "medium",
                        "source": "capital_flow",
                        "reason": f"大额资金净流出: {abs(net_flow):,.0f}元",
                    }
                )

            # 异常检测风险警告
            risk_warnings = []
            anomaly_count = anomaly_detection.get("anomalies_count", 0)
            if anomaly_count > 3:
                risk_warnings.append("检测到多项异常交易，建议谨慎操作")

            return {
                "signals": signals,
                "overall_recommendation": self._synthesize_dragon_tiger_recommendation(signals),
                "confidence_level": self._calculate_signal_confidence(signals),
                "risk_warnings": risk_warnings,
                "key_factors": self._extract_key_factors(
                    institutional_analysis,
                    hot_money_analysis,
                    capital_flow_analysis,
                ),
            }

        except Exception as e:
            logger.error(f"生成龙虎榜投资信号失败: {e}")
            return {"signals": [], "overall_recommendation": "hold"}

    # 辅助方法实现
    def _empty_analysis_result(self, symbols: list[str]) -> dict[str, Any]:
        """返回空分析结果"""
        return {
            "analysis_timestamp": datetime.now().isoformat(),
            "symbols_analyzed": len(symbols),
            "data_coverage": {"list_records": 0, "seat_records": 0},
            "institutional_analysis": {"activity_level": "low"},
            "hot_money_analysis": {"activity_level": "low"},
            "anomaly_detection": {"anomalies_count": 0, "anomaly_list": []},
            "capital_flow_analysis": {"net_flow": 0.0},
            "market_impact": {"coverage_rate": 0.0},
            "investment_signals": {"signals": [], "overall_recommendation": "hold"},
        }

    def _identify_institutional_seats(self, seat_data: pd.DataFrame) -> pd.DataFrame:
        """识别机构席位"""
        if seat_data.empty or "seat_name" not in seat_data.columns:
            return pd.DataFrame()

        institutional_mask = seat_data["seat_name"].str.contains(
            "|".join(self.config["institutional_keywords"]),
            case=False,
            na=False,
        )
        return seat_data[institutional_mask]

    def _identify_hot_money_seats(self, seat_data: pd.DataFrame) -> pd.DataFrame:
        """识别游资席位"""
        if seat_data.empty or "seat_name" not in seat_data.columns:
            return pd.DataFrame()

        # 排除机构席位后的其他席位视为游资
        institutional_mask = seat_data["seat_name"].str.contains(
            "|".join(self.config["institutional_keywords"]),
            case=False,
            na=False,
        )
        return seat_data[~institutional_mask]

    def _classify_institutional_pattern(
        self,
        institutional_seats: pd.DataFrame,
        net_amount: float,
    ) -> str:
        """分类机构行为模式"""
        if net_amount > self.config["min_net_amount_threshold"]:
            return "accumulation"
        if net_amount < -self.config["min_net_amount_threshold"]:
            return "distribution"
        return "neutral"

    def _classify_hot_money_style(self, hot_money_seats: pd.DataFrame) -> str:
        """分类游资交易风格"""
        if hot_money_seats.empty:
            return "inactive"

        total_buy = hot_money_seats["buy_amount"].sum()
        total_sell = hot_money_seats["sell_amount"].sum()

        if total_buy > total_sell * 1.5:
            return "aggressive_buy"
        if total_sell > total_buy * 1.5:
            return "profit_taking"
        return "balanced"

    def _get_date_range(self, data: pd.DataFrame) -> dict[str, str]:
        """获取数据日期范围"""
        if data.empty or "trade_date" not in data.columns:
            return {"start_date": None, "end_date": None}

        dates = pd.to_datetime(data["trade_date"])
        return {
            "start_date": dates.min().strftime("%Y-%m-%d"),
            "end_date": dates.max().strftime("%Y-%m-%d"),
        }

    def _assess_dragon_tiger_risks(
        self,
        institutional_analysis: dict[str, Any],
        hot_money_analysis: dict[str, Any],
        anomaly_detection: dict[str, Any],
    ) -> dict[str, Any]:
        """评估龙虎榜风险"""
        risk_factors = []
        risk_score = 0.0

        # 异常交易风险
        anomaly_count = anomaly_detection.get("anomalies_count", 0)
        if anomaly_count > 0:
            risk_factors.append(f"检测到{anomaly_count}项异常交易")
            risk_score += anomaly_count * 0.1

        # 游资集中风险
        hot_money_concentration = hot_money_analysis.get("concentration", 0.0)
        if hot_money_concentration > 0.7:
            risk_factors.append("游资高度集中，存在操纵风险")
            risk_score += 0.3

        # 机构分歧风险
        institutional_pattern = institutional_analysis.get("behavior_pattern", "neutral")
        hot_money_style = hot_money_analysis.get("trading_style", "inactive")

        if institutional_pattern == "distribution" and hot_money_style == "aggressive_buy":
            risk_factors.append("机构与游资操作方向相反，存在分歧风险")
            risk_score += 0.2

        return {
            "risk_score": min(risk_score, 1.0),
            "risk_level": "high" if risk_score > 0.6 else "medium" if risk_score > 0.3 else "low",
            "risk_factors": risk_factors,
        }

    # 其他辅助方法的简化实现
    def _identify_key_institutions(self, institutional_seats: pd.DataFrame) -> list[str]:
        """识别关键机构"""
        if institutional_seats.empty:
            return []
        return institutional_seats.nlargest(5, "buy_amount")["seat_name"].tolist()

    def _assess_institutional_activity(self, net_amount: float, frequency: int) -> str:
        """评估机构活跃度"""
        if abs(net_amount) > self.config["large_trade_threshold"] or frequency > 10:
            return "high"
        if abs(net_amount) > self.config["min_net_amount_threshold"] or frequency > 3:
            return "medium"
        return "low"

    def _calculate_hot_money_concentration(self, hot_money_seats: pd.DataFrame) -> float:
        """计算游资集中度"""
        if hot_money_seats.empty:
            return 0.0

        total_amount = hot_money_seats["buy_amount"].sum()
        if total_amount == 0:
            return 0.0

        top_3_amount = hot_money_seats.nlargest(3, "buy_amount")["buy_amount"].sum()
        return top_3_amount / total_amount

    def _identify_top_hot_money(self, hot_money_seats: pd.DataFrame) -> list[str]:
        """识别顶级游资"""
        if hot_money_seats.empty:
            return []
        return hot_money_seats.nlargest(3, "buy_amount")["seat_name"].tolist()

    def _assess_hot_money_activity(self, net_amount: float, count: int) -> str:
        """评估游资活跃度"""
        if abs(net_amount) > self.config["large_trade_threshold"] or count > 20:
            return "high"
        if abs(net_amount) > self.config["min_net_amount_threshold"] or count > 5:
            return "medium"
        return "low"

    def _calculate_hot_money_hit_rate(self, hot_money_seats: pd.DataFrame) -> float:
        """计算游资胜率"""
        # 简化实现，实际需要结合后续价格表现
        return 0.6  # 默认胜率

    def _detect_consecutive_listings(self, list_data: pd.DataFrame) -> list[dict[str, Any]]:
        """检测连续上榜"""
        anomalies = []
        if "symbol" not in list_data.columns or "trade_date" not in list_data.columns:
            return anomalies

        # 按股票分组检测连续上榜
        for symbol, group in list_data.groupby("symbol"):
            if len(group) >= 3:  # 连续3天以上上榜
                anomalies.append(
                    {
                        "type": "consecutive_listing",
                        "severity": "medium",
                        "symbol": symbol,
                        "days": len(group),
                        "description": f"连续{len(group)}天上榜",
                    }
                )

        return anomalies

    def _assess_anomaly_risk_level(self, anomalies: list[dict[str, Any]]) -> str:
        """评估异常风险等级"""
        high_severity_count = sum(1 for a in anomalies if a.get("severity") == "high")
        if high_severity_count > 2:
            return "high"
        if len(anomalies) > 5:
            return "medium"
        return "low"

    def _summarize_anomalies(self, anomalies: list[dict[str, Any]]) -> dict[str, int]:
        """汇总异常情况"""
        summary = {}
        for anomaly in anomalies:
            anomaly_type = anomaly.get("type", "unknown")
            summary[anomaly_type] = summary.get(anomaly_type, 0) + 1
        return summary

    def _identify_capital_flow_trend(self, list_data: pd.DataFrame) -> str:
        """识别资金流向趋势"""
        if "net_amount" not in list_data.columns:
            return "unknown"

        recent_flows = list_data["net_amount"].tail(5)
        if recent_flows.mean() > 0:
            return "inflow_trend"
        if recent_flows.mean() < 0:
            return "outflow_trend"
        return "neutral_trend"

    def _calculate_flow_intensity(self, list_data: pd.DataFrame) -> float:
        """计算流向强度"""
        if "net_amount" not in list_data.columns:
            return 0.0

        return abs(list_data["net_amount"].mean()) / self.config["min_net_amount_threshold"]

    def _analyze_sector_flow(self, list_data: pd.DataFrame) -> dict[str, Any]:
        """分析板块流向"""
        # 简化实现，实际需要结合行业分类数据
        return {
            "sector_count": len(list_data["symbol"].unique())
            if "symbol" in list_data.columns
            else 0,
        }

    def _assess_price_impact(self, list_data: pd.DataFrame) -> float:
        """评估价格影响"""
        if "pct_chg" not in list_data.columns:
            return 0.0
        return abs(list_data["pct_chg"].mean())

    def _assess_volume_impact(self, list_data: pd.DataFrame) -> float:
        """评估成交量影响"""
        if "turnover_rate" not in list_data.columns:
            return 0.0
        return list_data["turnover_rate"].mean()

    def _assess_sentiment_impact(self, list_data: pd.DataFrame) -> float:
        """评估情绪影响"""
        # 基于上榜原因和涨跌幅评估情绪影响
        if "pct_chg" not in list_data.columns:
            return 0.0

        positive_count = (list_data["pct_chg"] > 0).sum()
        total_count = len(list_data)
        return positive_count / max(total_count, 1)

    def _calculate_overall_impact(
        self,
        price_impact: float,
        volume_impact: float,
        sentiment_impact: float,
    ) -> float:
        """计算综合影响"""
        return price_impact * 0.4 + volume_impact * 0.3 + sentiment_impact * 0.3

    def _synthesize_dragon_tiger_recommendation(self, signals: list[dict[str, Any]]) -> str:
        """综合龙虎榜推荐"""
        if not signals:
            return "hold"

        buy_signals = sum(1 for s in signals if s["signal"] == "buy")
        sell_signals = sum(1 for s in signals if s["signal"] == "sell")

        if buy_signals > sell_signals:
            return "buy"
        if sell_signals > buy_signals:
            return "sell"
        return "hold"

    def _calculate_signal_confidence(self, signals: list[dict[str, Any]]) -> float:
        """计算信号置信度"""
        if not signals:
            return 0.0

        strength_scores = {"high": 1.0, "medium": 0.7, "low": 0.4}
        total_score = sum(strength_scores.get(s.get("strength", "low"), 0.4) for s in signals)
        return min(total_score / len(signals), 1.0)

    def _extract_key_factors(
        self,
        institutional_analysis: dict[str, Any],
        hot_money_analysis: dict[str, Any],
        capital_flow_analysis: dict[str, Any],
    ) -> list[str]:
        """提取关键因素"""
        factors = []

        if institutional_analysis.get("activity_level") == "high":
            factors.append(f"机构活跃: {institutional_analysis.get('behavior_pattern', 'unknown')}")

        if hot_money_analysis.get("activity_level") == "high":
            factors.append(f"游资活跃: {hot_money_analysis.get('trading_style', 'unknown')}")

        net_flow = capital_flow_analysis.get("net_flow", 0)
        if abs(net_flow) > self.config["min_net_amount_threshold"]:
            factors.append(f"资金流向: {net_flow:,.0f}元")

        return factors
