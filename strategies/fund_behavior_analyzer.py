import logging
from datetime import datetime, timedelta
from typing import Any

import pandas as pd
from sklearn.cluster import DBSCAN
from sklearn.preprocessing import StandardScaler

from config import get_config
from zinfra.persistence.unified_data_manager import get_unified_data_manager

# 配置日志
logger = logging.getLogger(__name__)


class FundBehaviorAnalyzer:
    """资金行为分析官增强版，负责识别机构、游资和外资的资金动向、行为模式及影响力度，
    整合融资融券、沪深港通、港股通和大宗交易数据，提供估值、成长和盈利能力分析
    """

    def __init__(
        self, config: dict[str, Any] | None = None, data_processor=None, data_manager=None,
    ):
        """初始化资金行为分析官增强版
        :param config: 配置字典
        :param data_processor: 数据处理器实例
        :param data_manager: 数据管理器实例，用于获取资金数据
        """
        # 获取配置管理器实例
        config_obj = get_config()
        full_config = config_obj if config_obj is not None else {}
        trading_config = full_config.get("trading", {}) if full_config is not None else {}

        base_cfg = {
            "large_order_threshold": trading_config.get("large_order_threshold", 0.005),
            "cluster_eps": 0.5,
            "cluster_min_samples": 5,
            "impact_window": 5,
            "margin_threshold": 1.5,  # 融资融券预警阈值
            "block_trade_discount_threshold": 0.95,  # 大宗交易折价阈值
        }
        if config:
            base_cfg.update(config)
        self.config = base_cfg
        self.scaler = StandardScaler()
        self.cluster_model = DBSCAN(
            eps=self.config["cluster_eps"], min_samples=self.config["cluster_min_samples"],
        )

        # 初始化数据管理器，用于获取资金数据
        self.data_manager = data_manager or get_unified_data_manager()

        self.behavior_patterns = {
            "accumulation": "机构持续吸筹模式",
            "distribution": "机构持续派发模式",
            "short_term_speculation": "游资短线炒作模式",
            "arb_taking": "套利模式",
            "foreign_investment": "外资流入模式",
            "margin_expansion": "融资融券扩张模式",
            "block_trade_accumulation": "大宗交易吸筹模式",
            "unknown": "未知模式",
        }
        self.capital_types = {0: "散户资金", 1: "游资资金", 2: "机构资金", 3: "外资"}
        self.data_processor = data_processor
        logger.info("资金行为分析模块初始化完成")

    def identify_capital_flow(
        self,
        transaction_data: pd.DataFrame,
        margin_data: pd.DataFrame | None = None,
        block_trade_data: pd.DataFrame | None = None,
        hsgt_data: pd.DataFrame | None = None,
    ) -> dict:
        """识别资金流向，整合融资融券和沪深港通等数据，返回多维度汇总
        """
        if transaction_data.empty:
            return {
                "total_flow": {"net_flow": 0.0, "flow_ratio": 0.0},
                "large_order_flow": [],
                "margin_analysis": {},
                "block_trade_analysis": {},
                "hsgt_analysis": {},
            }

        # 计算净流入流出
        if "in_flow" in transaction_data.columns and "out_flow" in transaction_data.columns:
            transaction_data["net_flow"] = (
                transaction_data["in_flow"] - transaction_data["out_flow"]
            )
        else:
            transaction_data["net_flow"] = 0

        def calculate_amount_ratio(row):
            """计算成交额与市值比例，优先使用 amount 字段"""
            market_cap = row.get("market_cap", 0)
            if market_cap == 0:
                return 0
            if pd.notna(row.get("amount")):
                return row["amount"] / (market_cap * 1e8)  # amount单位为元，市值单位为亿元
            if pd.notna(row.get("volume")) and pd.notna(row.get("close")):
                return (row["volume"] * row["close"]) / (market_cap * 1e8)
            return 0

        transaction_data["amount_ratio"] = transaction_data.apply(calculate_amount_ratio, axis=1)
        transaction_data["is_large_order"] = (
            transaction_data["amount_ratio"] >= self.config["large_order_threshold"]
        )

        large_orders = transaction_data[transaction_data["is_large_order"]]
        large_order_flow = []
        for _, row in large_orders.iterrows():
            large_order_flow.append(
                {
                    "capital_type": row.get("capital_type", 0),
                    "net_flow": row["net_flow"],
                    "amount_ratio": row["amount_ratio"],
                    "timestamp": row.get("timestamp", ""),
                },
            )

        margin_analysis = self._analyze_margin_data(margin_data) if margin_data is not None else {}
        block_trade_analysis = (
            self._analyze_block_trade_data(block_trade_data) if block_trade_data is not None else {}
        )
        hsgt_analysis = self._analyze_hsgt_data(hsgt_data) if hsgt_data is not None else {}

        return {
            "large_order_flow": large_order_flow,
            "margin_analysis": margin_analysis,
            "block_trade_analysis": block_trade_analysis,
            "hsgt_analysis": hsgt_analysis,
        }

    def _analyze_margin_data(self, margin_data: pd.DataFrame) -> dict:
        """分析融资融券数据"""
        try:
            if "rzye" in margin_data.columns and "rqye" in margin_data.columns:
                latest_margin_balance = margin_data["rzye"].iloc[-1] + margin_data["rqye"].iloc[-1]
                margin_change = latest_margin_balance - (
                    margin_data["rzye"].iloc[-2] + margin_data["rqye"].iloc[-2]
                )
                return {
                    "latest_balance": latest_margin_balance,
                    "balance_change": margin_change,
                    "trend": "增长" if margin_change > 0 else "下降",
                }
            return {}
        except Exception as e:
            logger.warning(f"融资融券数据分析失败: {e}")
            return {"error": "数据分析失败"}

    def _analyze_block_trade_data(self, block_trade_data: pd.DataFrame) -> dict:
        """分析大宗交易数据"""
        try:
            if "discount_rate" in block_trade_data.columns:
                avg_discount = block_trade_data["discount_rate"].mean()
                return {
                    "total_trades": len(block_trade_data),
                    "average_discount": avg_discount,
                }
            return {"total_trades": len(block_trade_data)}
        except Exception as e:
            logger.warning(f"大宗交易数据分析失败: {e}")
            return {"error": "数据分析失败"}

    def _analyze_hsgt_data(self, hsgt_data: pd.DataFrame) -> dict:
        """分析沪深港通数据"""
        try:
            if "net_amount" in hsgt_data.columns:
                net_inflow = hsgt_data["net_amount"].sum()
                return {"net_inflow": net_inflow}
            return {}
        except Exception as e:
            logger.warning(f"沪深港通数据分析失败: {e}")
            return {"error": "数据分析失败"}

    def get_fund_data_and_analyze(self, symbol: str, trigger_date: str | None = None) -> dict:
        """获取资金数据并进行分析的统一入口

        :param symbol: 股票代码
        :param trigger_date: 触发日期，默认为当前日期
        :return: 资金行为分析结果
        """
        try:
            # 确定触发日期
            if trigger_date is None:
                trigger_date = datetime.now().strftime("%Y-%m-%d")

            # 使用配置化时间窗口计算开始日期
            try:
                from config.time_window_config import calculate_date_range

                start_date_dt, _ = calculate_date_range("fund_behavior_analysis", trigger_date)
                start_date = (
                    start_date_dt.strftime("%Y-%m-%d")
                    if start_date_dt
                    else (datetime.now() - timedelta(days=365)).strftime("%Y-%m-%d")
                )
                logger.debug(f"使用配置化时间窗口: {start_date} - {trigger_date}")
            except Exception as e:
                # 向后兼容：配置加载失败时使用默认值
                logger.warning(f"时间窗口配置加载失败，使用默认值: {e}")
                trigger_dt = datetime.strptime(trigger_date, "%Y-%m-%d")
                start_date = (trigger_dt - timedelta(days=3 * 365)).strftime("%Y-%m-%d")

            logger.info(f"开始获取{symbol}的资金数据，时间范围：{start_date} 到 {trigger_date}")

            # 获取资金数据
            fund_data = self.data_manager.get_fund_data(
                symbol=symbol, start_date=start_date, end_date=trigger_date,
            )

            # 检查数据是否为空
            is_empty = False
            if fund_data is None or (isinstance(fund_data, pd.DataFrame) and fund_data.empty) or (isinstance(fund_data, dict) and not any(
                df is not None and isinstance(df, pd.DataFrame) and not df.empty
                for df in fund_data.values()
            )):
                is_empty = True

            if is_empty:
                logger.warning(f"未获取到{symbol}的资金数据")
                return {
                    "symbol": symbol,
                    "analysis_date": trigger_date,
                    "data_status": "no_data",
                    "message": "未获取到资金数据",
                }

            # 计算记录数
            records_count = 0
            if isinstance(fund_data, pd.DataFrame):
                records_count = len(fund_data)
            elif isinstance(fund_data, dict):
                records_count = sum(
                    len(df)
                    for df in fund_data.values()
                    if df is not None and isinstance(df, pd.DataFrame)
                )

            logger.info(f"成功获取{symbol}的资金数据，共{records_count}条记录")

            # 从资金数据中分离不同类型的数据
            # 注意：这里假设fund_data包含了所有类型的资金数据
            # 实际实现中可能需要根据数据结构进行调整
            transaction_data = pd.DataFrame()
            margin_data = None
            block_trade_data = None
            hsgt_data = None

            if isinstance(fund_data, dict):
                transaction_data = fund_data.get("transaction", pd.DataFrame())
                margin_data = fund_data.get("margin", None)
                block_trade_data = fund_data.get("block_trade", None)
                hsgt_data = fund_data.get("hsgt", None)
            elif isinstance(fund_data, pd.DataFrame):
                # 如果fund_data是单一DataFrame，则作为transaction_data处理
                transaction_data = fund_data
                margin_data = None
                block_trade_data = None
                hsgt_data = None

            # 进行资金行为分析
            analysis_result = self.identify_capital_flow(
                transaction_data=transaction_data,
                margin_data=margin_data,
                block_trade_data=block_trade_data,
                hsgt_data=hsgt_data,
            )

            # 添加数据获取信息
            analysis_result.update(
                {
                    "symbol": symbol,
                    "data_range": {
                        "start_date": start_date,
                        "end_date": trigger_date,
                        "records_count": records_count,
                    },
                    "analysis_date": trigger_date,
                    "data_status": "success",
                },
            )

            return analysis_result

        except Exception as e:
            logger.error(f"获取资金数据并分析失败: {e}")
            return {
                "symbol": symbol,
                "analysis_date": trigger_date or datetime.now().strftime("%Y-%m-%d"),
                "data_status": "error",
                "error": str(e),
            }

    def analyze(
        self,
        transaction_data: pd.DataFrame,
        margin_data: pd.DataFrame | None = None,
        block_trade_data: pd.DataFrame | None = None,
        hsgt_data: pd.DataFrame | None = None,
    ) -> dict:
        """统一分析入口，供 FundEventListener 调用。
        此方法封装了 identify_capital_flow，未来可在此处整合更多分析维度。
        注意：此方法保持向后兼容，用于直接传入数据的场景
        如需获取资金数据并分析，请使用get_fund_data_and_analyze方法
        """
        return self.identify_capital_flow(
            transaction_data, margin_data, block_trade_data, hsgt_data,
        )

    def analyze_enhanced_money_flow(
        self,
        symbols: list[str],
        enhanced_flow_data: dict[str, Any],
        analysis_period: int = 20,
    ) -> dict[str, Any]:
        """分析增强资金流数据
        
        基于增强资金流数据进行深度分析，包括主力资金、散户资金、外资流向等
        
        Args:
            symbols: 股票代码列表
            enhanced_flow_data: 增强资金流数据
            analysis_period: 分析周期（天数）
            
        Returns:
            Dict[str, Any]: 增强资金流分析结果

        """
        try:
            logger.info(f"开始分析增强资金流数据，股票数量: {len(symbols)}")

            # 提取增强资金流关键指标
            main_force_flow = enhanced_flow_data.get("main_force_flow", {})
            retail_flow = enhanced_flow_data.get("retail_flow", {})
            foreign_flow = enhanced_flow_data.get("foreign_flow", {})
            institutional_flow = enhanced_flow_data.get("institutional_flow", {})

            # 分析各类资金流向模式
            flow_patterns = self._analyze_flow_patterns(
                main_force_flow, retail_flow, foreign_flow, institutional_flow,
            )

            # 计算资金流强度和趋势
            flow_intensity = self._calculate_flow_intensity(enhanced_flow_data)
            flow_trend = self._identify_flow_trend(enhanced_flow_data, analysis_period)

            # 生成资金流情绪指标
            sentiment_indicators = self._generate_flow_sentiment_indicators(
                flow_patterns, flow_intensity,
            )

            # 识别异常资金流动
            anomaly_detection = self._detect_flow_anomalies(enhanced_flow_data)

            # 预测资金流趋势
            flow_prediction = self._predict_flow_trend(
                enhanced_flow_data, analysis_period,
            )

            analysis_result = {
                "analysis_timestamp": datetime.now().isoformat(),
                "analysis_period": analysis_period,
                "symbols_analyzed": len(symbols),
                "flow_patterns": flow_patterns,
                "flow_metrics": {
                    "intensity": flow_intensity,
                    "trend": flow_trend,
                    "sentiment_score": sentiment_indicators.get("composite_score", 0.0),
                },
                "sentiment_indicators": sentiment_indicators,
                "anomaly_detection": anomaly_detection,
                "flow_prediction": flow_prediction,
                "investment_signals": self._generate_investment_signals(
                    flow_patterns, sentiment_indicators, flow_prediction,
                ),
            }

            # 记录审计日志
            if hasattr(self, "audit_logger") and self.audit_logger:
                self.audit_logger.log_analysis(
                    analysis_type="enhanced_money_flow",
                    symbols=symbols,
                    result_summary=analysis_result["flow_metrics"],
                )

            logger.info("增强资金流分析完成")
            return analysis_result

        except Exception as e:
            logger.error(f"增强资金流分析失败: {e}")
            return {
                "error": str(e),
                "analysis_timestamp": datetime.now().isoformat(),
                "symbols_analyzed": len(symbols),
            }

    def _analyze_flow_patterns(
        self,
        main_force: dict,
        retail: dict,
        foreign: dict,
        institutional: dict,
    ) -> dict[str, Any]:
        """分析各类资金流向模式"""
        try:
            patterns = {
                "main_force_pattern": self._classify_flow_pattern(main_force),
                "retail_pattern": self._classify_flow_pattern(retail),
                "foreign_pattern": self._classify_flow_pattern(foreign),
                "institutional_pattern": self._classify_flow_pattern(institutional),
                "flow_divergence": self._detect_flow_divergence(
                    main_force, retail, foreign, institutional,
                ),
                "consensus_level": self._calculate_consensus_level(
                    main_force, retail, foreign, institutional,
                ),
            }

            return patterns

        except Exception as e:
            logger.error(f"资金流模式分析失败: {e}")
            return {}

    def _classify_flow_pattern(self, flow_data: dict) -> str:
        """分类单一资金流模式"""
        if not flow_data:
            return "unknown"

        net_flow = flow_data.get("net_flow", 0.0)
        flow_volatility = flow_data.get("volatility", 0.0)
        flow_persistence = flow_data.get("persistence", 0.0)

        # 基于净流入、波动性和持续性分类
        if net_flow > 0.05 and flow_persistence > 0.7:
            return "strong_inflow"
        if net_flow > 0.02 and flow_volatility < 0.3:
            return "steady_inflow"
        if net_flow < -0.05 and flow_persistence > 0.7:
            return "strong_outflow"
        if net_flow < -0.02 and flow_volatility < 0.3:
            return "steady_outflow"
        if flow_volatility > 0.5:
            return "volatile_trading"
        return "neutral"

    def _detect_flow_divergence(
        self,
        main_force: dict,
        retail: dict,
        foreign: dict,
        institutional: dict,
    ) -> dict[str, Any]:
        """检测资金流分歧"""
        flows = [
            main_force.get("net_flow", 0.0),
            retail.get("net_flow", 0.0),
            foreign.get("net_flow", 0.0),
            institutional.get("net_flow", 0.0),
        ]

        # 计算流向分歧程度
        positive_flows = sum(1 for f in flows if f > 0.01)
        negative_flows = sum(1 for f in flows if f < -0.01)

        divergence_score = abs(positive_flows - negative_flows) / len(flows)

        return {
            "divergence_score": divergence_score,
            "divergence_level": "high" if divergence_score > 0.5 else "low",
            "flow_directions": {
                "positive_count": positive_flows,
                "negative_count": negative_flows,
            },
        }

    def _calculate_consensus_level(
        self,
        main_force: dict,
        retail: dict,
        foreign: dict,
        institutional: dict,
    ) -> float:
        """计算资金流共识水平"""
        flows = [
            main_force.get("net_flow", 0.0),
            retail.get("net_flow", 0.0),
            foreign.get("net_flow", 0.0),
            institutional.get("net_flow", 0.0),
        ]

        # 计算流向一致性
        same_direction_count = 0
        total_pairs = 0

        for i in range(len(flows)):
            for j in range(i + 1, len(flows)):
                total_pairs += 1
                if (flows[i] > 0 and flows[j] > 0) or (flows[i] < 0 and flows[j] < 0):
                    same_direction_count += 1

        return same_direction_count / total_pairs if total_pairs > 0 else 0.0

    def _calculate_flow_intensity(self, enhanced_flow_data: dict) -> float:
        """计算资金流强度"""
        try:
            total_volume = enhanced_flow_data.get("total_volume", 0.0)
            active_volume = enhanced_flow_data.get("active_volume", 0.0)

            if total_volume == 0:
                return 0.0

            # 活跃资金占比作为强度指标
            intensity = active_volume / total_volume
            return min(intensity, 1.0)

        except Exception as e:
            logger.error(f"计算资金流强度失败: {e}")
            return 0.0

    def _identify_flow_trend(self, enhanced_flow_data: dict, period: int) -> str:
        """识别资金流趋势"""
        try:
            historical_flows = enhanced_flow_data.get("historical_net_flows", [])

            if len(historical_flows) < period:
                return "insufficient_data"

            recent_flows = historical_flows[-period:]

            # 计算趋势斜率
            x = list(range(len(recent_flows)))
            y = recent_flows

            # 简单线性回归计算趋势
            n = len(x)
            sum_x = sum(x)
            sum_y = sum(y)
            sum_xy = sum(x[i] * y[i] for i in range(n))
            sum_x2 = sum(x[i] ** 2 for i in range(n))

            slope = (n * sum_xy - sum_x * sum_y) / (n * sum_x2 - sum_x ** 2)

            if slope > 0.001:
                return "uptrend"
            if slope < -0.001:
                return "downtrend"
            return "sideways"

        except Exception as e:
            logger.error(f"识别资金流趋势失败: {e}")
            return "unknown"

    def _generate_flow_sentiment_indicators(
        self,
        flow_patterns: dict,
        flow_intensity: float,
    ) -> dict[str, Any]:
        """生成资金流情绪指标"""
        try:
            # 基于流向模式计算情绪分数
            pattern_scores = {
                "strong_inflow": 0.9,
                "steady_inflow": 0.7,
                "neutral": 0.5,
                "steady_outflow": 0.3,
                "strong_outflow": 0.1,
                "volatile_trading": 0.4,
                "unknown": 0.5,
            }

            # 计算各类资金情绪分数
            main_force_score = pattern_scores.get(
                flow_patterns.get("main_force_pattern", "unknown"), 0.5,
            )
            retail_score = pattern_scores.get(
                flow_patterns.get("retail_pattern", "unknown"), 0.5,
            )
            foreign_score = pattern_scores.get(
                flow_patterns.get("foreign_pattern", "unknown"), 0.5,
            )
            institutional_score = pattern_scores.get(
                flow_patterns.get("institutional_pattern", "unknown"), 0.5,
            )

            # 加权综合情绪分数
            composite_score = (
                main_force_score * 0.4 +      # 主力资金权重40%
                institutional_score * 0.3 +   # 机构资金权重30%
                foreign_score * 0.2 +         # 外资权重20%
                retail_score * 0.1            # 散户资金权重10%
            )

            # 强度调整
            intensity_adjusted_score = composite_score * (0.5 + flow_intensity * 0.5)

            return {
                "composite_score": intensity_adjusted_score,
                "individual_scores": {
                    "main_force": main_force_score,
                    "retail": retail_score,
                    "foreign": foreign_score,
                    "institutional": institutional_score,
                },
                "sentiment_level": self._classify_sentiment_level(intensity_adjusted_score),
                "confidence": flow_patterns.get("consensus_level", 0.0),
            }

        except Exception as e:
            logger.error(f"生成资金流情绪指标失败: {e}")
            return {"composite_score": 0.5, "sentiment_level": "neutral"}

    def _classify_sentiment_level(self, score: float) -> str:
        """分类情绪水平"""
        if score >= 0.8:
            return "very_bullish"
        if score >= 0.6:
            return "bullish"
        if score >= 0.4:
            return "neutral"
        if score >= 0.2:
            return "bearish"
        return "very_bearish"

    def _detect_flow_anomalies(self, enhanced_flow_data: dict) -> dict[str, Any]:
        """检测资金流异常"""
        try:
            anomalies = []

            # 检测异常大额流入/流出
            net_flow = enhanced_flow_data.get("net_flow", 0.0)
            flow_std = enhanced_flow_data.get("flow_std", 0.0)

            if abs(net_flow) > 3 * flow_std:  # 3倍标准差异常
                anomalies.append({
                    "type": "extreme_flow",
                    "severity": "high",
                    "description": f"异常{'流入' if net_flow > 0 else '流出'}: {net_flow:.2%}",
                })

            # 检测流向突变
            flow_change = enhanced_flow_data.get("flow_change_rate", 0.0)
            if abs(flow_change) > 0.5:  # 50%以上变化
                anomalies.append({
                    "type": "flow_reversal",
                    "severity": "medium",
                    "description": f"资金流向突变: {flow_change:.2%}",
                })

            return {
                "anomalies_detected": len(anomalies),
                "anomaly_list": anomalies,
                "risk_level": "high" if len(anomalies) > 2 else "low",
            }

        except Exception as e:
            logger.error(f"检测资金流异常失败: {e}")
            return {"anomalies_detected": 0, "anomaly_list": []}

    def _predict_flow_trend(
        self,
        enhanced_flow_data: dict,
        period: int,
    ) -> dict[str, Any]:
        """预测资金流趋势"""
        try:
            # 基于历史数据和当前模式预测未来趋势
            current_trend = self._identify_flow_trend(enhanced_flow_data, period)
            flow_momentum = enhanced_flow_data.get("momentum", 0.0)

            # 简单趋势延续预测
            if current_trend == "uptrend" and flow_momentum > 0.1:
                prediction = "continued_inflow"
                confidence = 0.7
            elif current_trend == "downtrend" and flow_momentum < -0.1:
                prediction = "continued_outflow"
                confidence = 0.7
            else:
                prediction = "trend_reversal_possible"
                confidence = 0.4

            return {
                "predicted_trend": prediction,
                "confidence": confidence,
                "time_horizon": f"{period}days",
                "key_factors": [
                    f"当前趋势: {current_trend}",
                    f"动量指标: {flow_momentum:.3f}",
                ],
            }

        except Exception as e:
            logger.error(f"预测资金流趋势失败: {e}")
            return {"predicted_trend": "unknown", "confidence": 0.0}

    def _generate_investment_signals(
        self,
        flow_patterns: dict,
        sentiment_indicators: dict,
        flow_prediction: dict,
    ) -> dict[str, Any]:
        """生成投资信号"""
        try:
            signals = []

            # 基于情绪指标生成信号
            sentiment_score = sentiment_indicators.get("composite_score", 0.5)
            confidence = sentiment_indicators.get("confidence", 0.0)

            if sentiment_score > 0.7 and confidence > 0.6:
                signals.append({
                    "signal": "buy",
                    "strength": "strong",
                    "reason": "强烈看涨情绪且资金流共识度高",
                })
            elif sentiment_score < 0.3 and confidence > 0.6:
                signals.append({
                    "signal": "sell",
                    "strength": "strong",
                    "reason": "强烈看跌情绪且资金流共识度高",
                })

            # 基于流向分歧生成信号
            divergence = flow_patterns.get("flow_divergence", {})
            if divergence.get("divergence_level") == "high":
                signals.append({
                    "signal": "hold",
                    "strength": "medium",
                    "reason": "资金流分歧较大，建议观望",
                })

            return {
                "signals": signals,
                "overall_recommendation": self._synthesize_recommendation(signals),
                "risk_warning": self._generate_risk_warnings(flow_patterns, sentiment_indicators),
            }

        except Exception as e:
            logger.error(f"生成投资信号失败: {e}")
            return {"signals": [], "overall_recommendation": "hold"}

    def _synthesize_recommendation(self, signals: list) -> str:
        """综合推荐意见"""
        if not signals:
            return "hold"

        buy_signals = sum(1 for s in signals if s["signal"] == "buy")
        sell_signals = sum(1 for s in signals if s["signal"] == "sell")

        if buy_signals > sell_signals:
            return "buy"
        if sell_signals > buy_signals:
            return "sell"
        return "hold"

    def _generate_risk_warnings(
        self,
        flow_patterns: dict,
        sentiment_indicators: dict,
    ) -> list[str]:
        """生成风险警告"""
        warnings = []

        # 检查极端情绪
        sentiment_score = sentiment_indicators.get("composite_score", 0.5)
        if sentiment_score > 0.9:
            warnings.append("市场情绪过于乐观，注意回调风险")
        elif sentiment_score < 0.1:
            warnings.append("市场情绪过于悲观，可能存在超跌反弹")

        # 检查资金流分歧
        divergence_level = flow_patterns.get("flow_divergence", {}).get("divergence_level")
        if divergence_level == "high":
            warnings.append("各类资金流向分歧较大，市场方向不明确")

        return warnings
