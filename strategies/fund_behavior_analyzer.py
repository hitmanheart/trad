import logging
from datetime import datetime, timedelta
from typing import Any

import pandas as pd
from sklearn.cluster import DBSCAN
from sklearn.preprocessing import StandardScaler

from config import get_config
from contracts.fund_behavior_analysis_contract import (
    MONGODB_COLLECTION_NAME,
    FundBehaviorAnalysisOutput,
    validate_output,
)
from zinfra.persistence.unified_data_manager import get_unified_data_manager

# 配置日志
logger = logging.getLogger(__name__)


class FundBehaviorAnalyzer:
    """资金行为分析官增强版，负责识别机构、游资和外资的资金动向、行为模式及影响力度，
    整合融资融券、沪深港通、港股通和大宗交易数据，提供估值、成长和盈利能力分析
    """

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        data_processor=None,
        data_manager=None,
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
            eps=self.config["cluster_eps"],
            min_samples=self.config["cluster_min_samples"],
        )

        # 初始化数据管理器，用于获取资金数据
        self.data_manager = data_manager or get_unified_data_manager()

        self.behavior_patterns = {
            "accumulation": "机构持续吸籌模式",
            "distribution": "机构持续派发模式",
            "short_term_speculation": "游资短线炒作模式",
            "arb_taking": "套利模式",
            "foreign_investment": "外资流入模式",
            "margin_expansion": "融资融券扩张模式",
            "block_trade_accumulation": "大宗交易吸籌模式",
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
        """识别资金流向，整合融资融券和沪深港通等数据，返回多维度汇总"""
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
                symbol=symbol,
                start_date=start_date,
                end_date=trigger_date,
            )

            # 检查数据是否为空
            is_empty = False
            if (
                fund_data is None
                or (isinstance(fund_data, pd.DataFrame) and fund_data.empty)
                or (
                    isinstance(fund_data, dict)
                    and not any(
                        df is not None and isinstance(df, pd.DataFrame) and not df.empty
                        for df in fund_data.values()
                    )
                )
            ):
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
            transaction_data,
            margin_data,
            block_trade_data,
            hsgt_data,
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
                main_force_flow,
                retail_flow,
                foreign_flow,
                institutional_flow,
            )

            # 计算资金流强度和趋势
            flow_intensity = self._calculate_flow_intensity(enhanced_flow_data)
            flow_trend = self._identify_flow_trend(enhanced_flow_data, analysis_period)

            # 生成资金流情绪指标
            sentiment_indicators = self._generate_flow_sentiment_indicators(
                flow_patterns,
                flow_intensity,
            )

            # 识别异常资金流动
            anomaly_detection = self._detect_flow_anomalies(enhanced_flow_data)

            # 预测资金流趋势
            flow_prediction = self._predict_flow_trend(
                enhanced_flow_data,
                analysis_period,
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
                    flow_patterns,
                    sentiment_indicators,
                    flow_prediction,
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
                    main_force,
                    retail,
                    foreign,
                    institutional,
                ),
                "consensus_level": self._calculate_consensus_level(
                    main_force,
                    retail,
                    foreign,
                    institutional,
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

            slope = (n * sum_xy - sum_x * sum_y) / (n * sum_x2 - sum_x**2)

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
                flow_patterns.get("main_force_pattern", "unknown"),
                0.5,
            )
            retail_score = pattern_scores.get(
                flow_patterns.get("retail_pattern", "unknown"),
                0.5,
            )
            foreign_score = pattern_scores.get(
                flow_patterns.get("foreign_pattern", "unknown"),
                0.5,
            )
            institutional_score = pattern_scores.get(
                flow_patterns.get("institutional_pattern", "unknown"),
                0.5,
            )

            # 加权综合情绪分数
            composite_score = (
                main_force_score * 0.4  # 主力资金权重40%
                + institutional_score * 0.3  # 机构资金权重30%
                + foreign_score * 0.2  # 外资权重20%
                + retail_score * 0.1  # 散户资金权重10%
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
                anomalies.append(
                    {
                        "type": "extreme_flow",
                        "severity": "high",
                        "description": f"异常{'流入' if net_flow > 0 else '流出'}: {net_flow:.2%}",
                    }
                )

            # 检测流向突变
            flow_change = enhanced_flow_data.get("flow_change_rate", 0.0)
            if abs(flow_change) > 0.5:  # 50%以上变化
                anomalies.append(
                    {
                        "type": "flow_reversal",
                        "severity": "medium",
                        "description": f"资金流向突变: {flow_change:.2%}",
                    }
                )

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
                signals.append(
                    {
                        "signal": "buy",
                        "strength": "strong",
                        "reason": "强烈看涨情绪且资金流共识度高",
                    }
                )
            elif sentiment_score < 0.3 and confidence > 0.6:
                signals.append(
                    {
                        "signal": "sell",
                        "strength": "strong",
                        "reason": "强烈看跌情绪且资金流共识度高",
                    }
                )

            # 基于流向分歧生成信号
            divergence = flow_patterns.get("flow_divergence", {})
            if divergence.get("divergence_level") == "high":
                signals.append(
                    {
                        "signal": "hold",
                        "strength": "medium",
                        "reason": "资金流分歧较大，建议观望",
                    }
                )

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

    # ========== P1增强：资金流行为模式识别（核心功能）==========

    def detect_behavior_pattern(
        self,
        symbol: str,
        moneyflow_data: pd.DataFrame,
        lhb_data: pd.DataFrame | None = None,
        price_data: pd.DataFrame | None = None,
        analysis_days: int = 10,
    ) -> dict:
        """检测资金流行为模式（核心方法）

        基于多维度数据综合判断主力行为意图：
        - 吸籌（accumulation）：主力持续流入，价格横盘或缓涨
        - 洗盘（washout）：价格下跌但主力未流出，快速恢复
        - 出货（distribution）：主力持续流出，价格滞涨或下跌
        - 拉升（markup）：主力流入，价格快速上涨

        Args:
            symbol: 股票代码
            moneyflow_data: 资金流数据（必须包含net_mf_amount, buy_lg_amount等）
            lhb_data: 龙虎榜数据（可选，用于识别游资/机构行为）
            price_data: 价格数据（可选，用于价格趋势分析）
            analysis_days: 分析天数（默认10天）

        Returns:
            dict: {
                "pattern": str,  # 模式类型
                "confidence": float,  # 置信度（0-1）
                "duration_days": int,  # 持续天数
                "intensity": str,  # 强度：strong/medium/weak
                "evidence": dict,  # 证据链
            }
        """
        try:
            if moneyflow_data.empty:
                return {
                    "pattern": "unknown",
                    "confidence": 0.0,
                    "duration_days": 0,
                    "intensity": "weak",
                    "evidence": {"error": "资金流数据为空"},
                }

            # 确保数据按日期排序
            if "trade_date" in moneyflow_data.columns:
                moneyflow_data = moneyflow_data.sort_values("trade_date")

            # 只分析最近N天
            recent_data = moneyflow_data.tail(analysis_days).copy()

            # 1. 计算资金流指标
            net_mf_amounts = recent_data.get("net_mf_amount", pd.Series(dtype=float))
            _ = recent_data.get("buy_lg_amount", pd.Series(dtype=float))
            _ = recent_data.get("sell_lg_amount", pd.Series(dtype=float))

            # 主力净流入（大单+超大单）
            main_net_flow = net_mf_amounts.sum() if not net_mf_amounts.empty else 0
            main_inflow_days = (net_mf_amounts > 0).sum() if not net_mf_amounts.empty else 0
            main_outflow_days = (net_mf_amounts < 0).sum() if not net_mf_amounts.empty else 0

            # 2. 计算价格指标（如果有价格数据）
            price_trend = "unknown"
            price_change_pct = 0.0
            if price_data is not None and not price_data.empty and "close" in price_data.columns:
                recent_price = price_data.tail(analysis_days)
                if len(recent_price) >= 2:
                    price_change_pct = (
                        (recent_price["close"].iloc[-1] - recent_price["close"].iloc[0])
                        / recent_price["close"].iloc[0]
                        * 100
                    )
                    if price_change_pct > 5:
                        price_trend = "uptrend"
                    elif price_change_pct < -5:
                        price_trend = "downtrend"
                    else:
                        price_trend = "sideways"

            # 3. 检测吸籌模式
            accumulation_result = self._detect_accumulation_pattern(
                main_net_flow, main_inflow_days, price_trend, price_change_pct, analysis_days
            )

            # 4. 检测洗盘模式
            washout_result = self._detect_washout_pattern(
                recent_data, main_net_flow, price_trend, price_change_pct
            )

            # 5. 检测出货模式
            distribution_result = self._detect_distribution_pattern(
                main_net_flow, main_outflow_days, price_trend, price_change_pct, analysis_days
            )

            # 6. 检测拉升模式
            markup_result = self._detect_markup_pattern(
                main_net_flow, main_inflow_days, price_trend, price_change_pct
            )

            # 7. 整合龙虎榜数据（如果有）
            lhb_evidence = {}
            if lhb_data is not None and not lhb_data.empty:
                lhb_evidence = self._analyze_lhb_pattern(lhb_data)

            # 8. 选择置信度最高的模式
            candidates = [
                accumulation_result,
                washout_result,
                distribution_result,
                markup_result,
            ]
            best_pattern = max(candidates, key=lambda x: x["confidence"])

            # 9. 整合证据
            best_pattern["evidence"].update(lhb_evidence)
            best_pattern["evidence"]["main_net_flow"] = f"{main_net_flow:,.0f}元"
            best_pattern["evidence"]["price_change"] = f"{price_change_pct:+.2f}%"
            best_pattern["evidence"]["analysis_period"] = f"{analysis_days}天"

            logger.info(
                f"[{symbol}] 检测到行为模式：{best_pattern['pattern']} "
                f"(置信度：{best_pattern['confidence']:.2f})"
            )

            return best_pattern

        except Exception as e:
            logger.error(f"检测资金流行为模式失败: {e}", exc_info=True)
            return {
                "pattern": "unknown",
                "confidence": 0.0,
                "duration_days": 0,
                "intensity": "weak",
                "evidence": {"error": str(e)},
            }

    def _detect_accumulation_pattern(
        self,
        main_net_flow: float,
        main_inflow_days: int,
        price_trend: str,
        price_change_pct: float,
        total_days: int,
    ) -> dict:
        """检测吸籌模式：主力持续流入 + 价格横盘或缓涨"""
        confidence = 0.0
        evidence = {}

        # 规则1：主力净流入为正
        if main_net_flow > 0:
            confidence += 0.3
            evidence["rule1"] = f"主力净流入{main_net_flow:,.0f}元"
        else:
            return {
                "pattern": "accumulation",
                "confidence": 0.0,
                "duration_days": 0,
                "intensity": "weak",
                "evidence": {"rule1": "主力净流出，不符合吸籌特征"},
            }

        # 规则2：流入天数占比 > 60%
        inflow_ratio = main_inflow_days / total_days if total_days > 0 else 0
        if inflow_ratio > 0.6:
            confidence += 0.3
            evidence["rule2"] = f"主力流入天数占比{inflow_ratio:.1%}（>{60}%）"
        else:
            evidence["rule2"] = f"主力流入天数占比{inflow_ratio:.1%}（不足60%）"

        # 规则3：价格横盘或缓涨（-5% ~ +10%）
        if -5 < price_change_pct < 10:
            confidence += 0.3
            evidence["rule3"] = f"价格{price_trend}，涨幅{price_change_pct:+.2f}%，符合吸籌特征"
        else:
            evidence["rule3"] = f"价格涨幅{price_change_pct:+.2f}%，偏离吸籌区间"

        # 规则4：主力流入金额较大（> 500万）
        if main_net_flow > 5_000_000:
            confidence += 0.1
            evidence["rule4"] = "主力流入金额较大"

        # 判断强度
        if confidence >= 0.8:
            intensity = "strong"
        elif confidence >= 0.5:
            intensity = "medium"
        else:
            intensity = "weak"

        return {
            "pattern": "accumulation",
            "confidence": min(confidence, 1.0),
            "duration_days": main_inflow_days,
            "intensity": intensity,
            "evidence": evidence,
        }

    def _detect_washout_pattern(
        self,
        recent_data: pd.DataFrame,
        main_net_flow: float,
        price_trend: str,
        price_change_pct: float,
    ) -> dict:
        """检测洗盘模式：价格快速下跌 + 主力未流出 + 快速恢复"""
        confidence = 0.0
        evidence = {}

        # 规则1：价格下跌（-3% ~ -10%）
        if -10 < price_change_pct < -3:
            confidence += 0.3
            evidence["rule1"] = f"价格下跌{price_change_pct:.2f}%，符合洗盘幅度"
        else:
            return {
                "pattern": "washout",
                "confidence": 0.0,
                "duration_days": 0,
                "intensity": "weak",
                "evidence": {"rule1": f"价格变化{price_change_pct:.2f}%，不符合洗盘特征"},
            }

        # 规则2：主力资金未大幅流出（净流出 < -300万 不算洗盘，算出货）
        if main_net_flow > -3_000_000:
            confidence += 0.4
            evidence["rule2"] = f"主力净流入{main_net_flow:,.0f}元，未大幅流出，符合洗盘"
        else:
            evidence["rule2"] = f"主力大幅流出{main_net_flow:,.0f}元，不符合洗盘"

        # 规则3：检查V型反转（如果有多日数据）
        if len(recent_data) >= 5:
            # 找最低点
            if "close" in recent_data.columns:
                min_idx = recent_data["close"].idxmin()
                min_pos = recent_data.index.get_loc(min_idx)
                # 如果最低点在中间位置（不是最后），说明有反转
                if min_pos < len(recent_data) - 2:
                    confidence += 0.2
                    evidence["rule3"] = "检测到V型反转，符合洗盘后拉升"
                else:
                    evidence["rule3"] = "暂未反转，洗盘可能继续"

        # 判断强度
        if confidence >= 0.7:
            intensity = "strong"
        elif confidence >= 0.4:
            intensity = "medium"
        else:
            intensity = "weak"

        return {
            "pattern": "washout",
            "confidence": min(confidence, 1.0),
            "duration_days": len(recent_data),
            "intensity": intensity,
            "evidence": evidence,
        }

    def _detect_distribution_pattern(
        self,
        main_net_flow: float,
        main_outflow_days: int,
        price_trend: str,
        price_change_pct: float,
        total_days: int,
    ) -> dict:
        """检测出货模式：主力持续流出 + 价格滞涨或下跌"""
        confidence = 0.0
        evidence = {}

        # 规则1：主力净流出为负
        if main_net_flow < 0:
            confidence += 0.3
            evidence["rule1"] = f"主力净流出{abs(main_net_flow):,.0f}元"
        else:
            return {
                "pattern": "distribution",
                "confidence": 0.0,
                "duration_days": 0,
                "intensity": "weak",
                "evidence": {"rule1": "主力净流入，不符合出货特征"},
            }

        # 规则2：流出天数占比 > 60%
        outflow_ratio = main_outflow_days / total_days if total_days > 0 else 0
        if outflow_ratio > 0.6:
            confidence += 0.3
            evidence["rule2"] = f"主力流出天数占比{outflow_ratio:.1%}（>60%）"
        else:
            evidence["rule2"] = f"主力流出天数占比{outflow_ratio:.1%}（不足60%）"

        # 规则3：价格下跌或滞涨（-15% ~ +5%）
        if -15 < price_change_pct < 5:
            confidence += 0.3
            evidence["rule3"] = f"价格{price_trend}，变化{price_change_pct:+.2f}%，符合出货特征"
        else:
            evidence["rule3"] = f"价格涨幅{price_change_pct:+.2f}%，偏离出货区间"

        # 规则4：主力流出金额较大（< -500万）
        if main_net_flow < -5_000_000:
            confidence += 0.1
            evidence["rule4"] = "主力流出金额较大"

        # 判断强度
        if confidence >= 0.8:
            intensity = "strong"
        elif confidence >= 0.5:
            intensity = "medium"
        else:
            intensity = "weak"

        return {
            "pattern": "distribution",
            "confidence": min(confidence, 1.0),
            "duration_days": main_outflow_days,
            "intensity": intensity,
            "evidence": evidence,
        }

    def _detect_markup_pattern(
        self,
        main_net_flow: float,
        main_inflow_days: int,
        price_trend: str,
        price_change_pct: float,
    ) -> dict:
        """检测拉升模式：主力流入 + 价格快速上涨"""
        confidence = 0.0
        evidence = {}

        # 规则1：主力净流入为正
        if main_net_flow > 0:
            confidence += 0.2
            evidence["rule1"] = f"主力净流入{main_net_flow:,.0f}元"
        else:
            return {
                "pattern": "markup",
                "confidence": 0.0,
                "duration_days": 0,
                "intensity": "weak",
                "evidence": {"rule1": "主力净流出，不符合拉升特征"},
            }

        # 规则2：价格快速上涨（> 10%）
        if price_change_pct > 10:
            confidence += 0.5
            evidence["rule2"] = f"价格快速上涨{price_change_pct:+.2f}%，符合拉升特征"
        else:
            evidence["rule2"] = f"价格涨幅{price_change_pct:+.2f}%，不足拉升标准"

        # 规则3：主力流入金额较大（> 1000万）
        if main_net_flow > 10_000_000:
            confidence += 0.2
            evidence["rule3"] = "主力流入金额巨大"
        else:
            evidence["rule3"] = "主力流入金额一般"

        # 规则4：主力持续流入
        if main_inflow_days >= 3:
            confidence += 0.1
            evidence["rule4"] = f"主力持续流入{main_inflow_days}天"

        # 判断强度
        if confidence >= 0.8:
            intensity = "strong"
        elif confidence >= 0.5:
            intensity = "medium"
        else:
            intensity = "weak"

        return {
            "pattern": "markup",
            "confidence": min(confidence, 1.0),
            "duration_days": main_inflow_days,
            "intensity": intensity,
            "evidence": evidence,
        }

    def _analyze_lhb_pattern(self, lhb_data: pd.DataFrame) -> dict:
        """分析龙虎榜数据，识别游资/机构行为（增强版）

        支持两种数据格式：
        1. top_list格式：基础龙虎榜数据（net_amount, l_buy, l_sell等）
        2. top_inst格式：机构交易明细（exalter席位名称）
        """
        evidence = {}

        try:
            # 格式1：机构交易明细（top_inst）- 有席位名称
            if "exalter" in lhb_data.columns:
                evidence.update(self._analyze_lhb_seats(lhb_data))

            # 格式2：基础龙虎榜（top_list）- 有净买入金额
            if "net_amount" in lhb_data.columns and "l_buy" in lhb_data.columns:
                evidence.update(self._analyze_lhb_aggregate(lhb_data))

            # 如果都没有，返回空
            if not evidence:
                evidence["lhb_status"] = "数据格式不支持"

        except Exception as e:
            logger.warning(f"分析龙虎榜数据失败: {e}")
            evidence["lhb_error"] = str(e)

        return evidence

    def _analyze_lhb_seats(self, lhb_data: pd.DataFrame) -> dict:
        """分析龙虎榜席位明细（top_inst格式）"""
        evidence = {}

        # 游资席位特征：营业部名称中包含"证券"、"路"等
        hot_money_keywords = ["证券", "路", "大道", "街"]
        institution_keywords = ["机构专用", "机构席位"]

        # 知名游资席位（可扩展）
        famous_hot_money = {
            "东方财富证券拉萨团结路": "章盟主",
            "中国银河证券绍兴": "绍兴帮",
            "华泰证券深圳益田路荣超商务中心": "赵老哥",
            "国泰君安证券顾北路": "瑞鹤仙",
        }

        hot_money_buy = 0
        hot_money_sell = 0
        institution_buy = 0
        institution_sell = 0

        hot_money_seats = []
        institution_seats = []

        for _, row in lhb_data.iterrows():
            exalter = str(row.get("exalter", ""))
            buy_amount = row.get("buy", 0) or 0
            sell_amount = row.get("sell", 0) or 0
            net_amount = buy_amount - sell_amount

            is_hot_money = any(kw in exalter for kw in hot_money_keywords)
            is_institution = any(kw in exalter for kw in institution_keywords)

            # 识别知名游资
            famous_name = None
            for seat_name, nickname in famous_hot_money.items():
                if seat_name in exalter:
                    famous_name = nickname
                    break

            if is_institution:
                institution_buy += buy_amount
                institution_sell += sell_amount
                institution_seats.append(
                    {
                        "seat": exalter[:20] + "..." if len(exalter) > 20 else exalter,
                        "net": net_amount,
                    }
                )
            elif is_hot_money:
                hot_money_buy += buy_amount
                hot_money_sell += sell_amount
                hot_money_seats.append(
                    {
                        "seat": exalter[:20] + "..." if len(exalter) > 20 else exalter,
                        "net": net_amount,
                        "famous": famous_name,
                    }
                )

        evidence["lhb_hot_money_net"] = f"游资净买入{(hot_money_buy - hot_money_sell):,.0f}元"
        evidence["lhb_institution_net"] = f"机构净买入{(institution_buy - institution_sell):,.0f}元"
        evidence["lhb_hot_money_seats"] = len(hot_money_seats)
        evidence["lhb_institution_seats"] = len(institution_seats)

        # 判断主力类型
        if institution_buy > hot_money_buy * 1.5:
            evidence["lhb_主力类型"] = "机构主导"
        elif hot_money_buy > institution_buy * 1.5:
            evidence["lhb_主力类型"] = "游资主导"
        else:
            evidence["lhb_主力类型"] = "混合资金"

        # 如果有知名游资参与
        famous_participants = [s["famous"] for s in hot_money_seats if s.get("famous")]
        if famous_participants:
            evidence["lhb_知名游资"] = ", ".join(famous_participants)

        return evidence

    def _analyze_lhb_aggregate(self, lhb_data: pd.DataFrame) -> dict:
        """分析龙虎榜汇总数据（top_list格式）"""
        evidence = {}

        # 汇总统计
        total_net_amount = lhb_data["net_amount"].sum()
        total_l_buy = lhb_data["l_buy"].sum()
        total_l_sell = lhb_data["l_sell"].sum()

        evidence["lhb_total_net"] = f"龙虎榜总净买入{total_net_amount:,.0f}元"
        evidence["lhb_total_buy"] = f"龙虎榜总买入{total_l_buy:,.0f}元"
        evidence["lhb_total_sell"] = f"龙虎榜总卖出{total_l_sell:,.0f}元"

        # 分析上榜原因
        if "reason" in lhb_data.columns:
            reasons = lhb_data["reason"].value_counts().to_dict()
            top_reason = max(reasons, key=reasons.get) if reasons else "未知"
            evidence["lhb_上榜原因"] = top_reason

            # 判断上榜性质
            if "涨幅" in top_reason or "涨停" in top_reason:
                evidence["lhb_性质"] = "放量上涨"
            elif "跌幅" in top_reason or "跌停" in top_reason:
                evidence["lhb_性质"] = "放量下跌"
            elif "换手" in top_reason:
                evidence["lhb_性质"] = "高换手"
            elif "振幅" in top_reason or "偏离" in top_reason:
                evidence["lhb_性质"] = "异常波动"
            else:
                evidence["lhb_性质"] = "其他"

        # 净买入强度判断
        if total_net_amount > 10_000_000:
            evidence["lhb_买入强度"] = "强力买入"
        elif total_net_amount > 5_000_000:
            evidence["lhb_买入强度"] = "适度买入"
        elif total_net_amount > 0:
            evidence["lhb_买入强度"] = "弱势买入"
        elif total_net_amount > -5_000_000:
            evidence["lhb_买入强度"] = "弱势卖出"
        elif total_net_amount > -10_000_000:
            evidence["lhb_买入强度"] = "适度卖出"
        else:
            evidence["lhb_买入强度"] = "强力卖出"

        return evidence

    # ========== P1-3：输出格式标准化和MongoDB存储 ==========

    def analyze_and_store(
        self,
        symbol: str,
        trigger_date: str | None = None,
        store_to_db: bool = True,
    ) -> FundBehaviorAnalysisOutput:
        """分析资金行为并存储到MongoDB（标准化输出）

        这是对外提供的主要接口，OpponentAnalyzer将调用此方法

        Args:
            symbol: 股票代码
            trigger_date: 触发日期
            store_to_db: 是否存储到MongoDB

        Returns:
            标准化的分析结果（符合FundBehaviorAnalysisOutput契约）
        """
        try:
            # 1. 获取资金数据并进行基础分析
            basic_analysis = self.get_fund_data_and_analyze(symbol, trigger_date)

            # 2. 标准化输出格式
            standardized_output = self._standardize_output(basic_analysis)

            # 3. 验证输出格式
            is_valid, error_msg = validate_output(standardized_output)
            if not is_valid:
                logger.error(f"输出格式验证失败: {error_msg}")
                raise ValueError(f"输出格式不符合契约: {error_msg}")

            # 4. 存储到MongoDB
            if store_to_db and standardized_output["data_status"] == "success":
                self._store_to_mongodb(standardized_output)

            return standardized_output

        except Exception as e:
            logger.error(f"分析并存储失败: {e}", exc_info=True)
            # 返回错误格式的标准输出
            return {
                "symbol": symbol,
                "analysis_date": trigger_date or datetime.now().strftime("%Y-%m-%d"),
                "data_status": "error",
                "capital_flow": None,
                "behavior_pattern": None,
                "lhb_signals": None,
                "northbound_flow": None,
                "data_range": None,
                "error": str(e),
                "message": None,
                "created_at": datetime.now().isoformat(),
            }

    def _standardize_output(self, basic_analysis: dict) -> FundBehaviorAnalysisOutput:
        """将基础分析结果转换为标准化输出格式"""
        # 提取基础字段
        symbol = basic_analysis.get("symbol", "")
        analysis_date = basic_analysis.get("analysis_date", "")
        data_status = basic_analysis.get("data_status", "error")

        # 构造标准输出
        standardized: FundBehaviorAnalysisOutput = {
            "symbol": symbol,
            "analysis_date": analysis_date,
            "data_status": data_status,
            "capital_flow": None,
            "behavior_pattern": None,
            "lhb_signals": None,
            "northbound_flow": None,
            "data_range": basic_analysis.get("data_range"),
            "error": basic_analysis.get("error"),
            "message": basic_analysis.get("message"),
            "created_at": datetime.now().isoformat(),
        }

        # 如果分析成功，填充详细数据
        if data_status == "success":
            # 资金流数据
            if "capital_flow" in basic_analysis:
                standardized["capital_flow"] = basic_analysis["capital_flow"]

            # 行为模式（如果已经进行了模式检测）
            if "behavior_pattern" in basic_analysis:
                standardized["behavior_pattern"] = basic_analysis["behavior_pattern"]

            # 龙虎榜信号
            if "lhb_signals" in basic_analysis:
                standardized["lhb_signals"] = basic_analysis["lhb_signals"]

            # 北向资金
            if "northbound_flow" in basic_analysis:
                standardized["northbound_flow"] = basic_analysis["northbound_flow"]

        return standardized

    def _store_to_mongodb(self, output: FundBehaviorAnalysisOutput) -> bool:
        """存储分析结果到MongoDB

        Args:
            output: 标准化的分析结果

        Returns:
            是否成功存储
        """
        try:
            from pymongo import ASCENDING, DESCENDING, MongoClient
            from pymongo.errors import PyMongoError

            # 获取MongoDB连接
            mongo_client = MongoClient("mongodb://mongo:27017/")
            db = mongo_client["trad_db"]
            collection = db[MONGODB_COLLECTION_NAME]

            # 创建索引（如果不存在）
            try:
                collection.create_index([("symbol", ASCENDING)])
                collection.create_index([("analysis_date", DESCENDING)])
                collection.create_index([("symbol", ASCENDING), ("analysis_date", DESCENDING)])
                collection.create_index([("behavior_pattern.pattern", ASCENDING)])
                collection.create_index([("created_at", DESCENDING)])
                logger.debug("MongoDB索引已创建或已存在")
            except Exception as e:
                logger.warning(f"创建MongoDB索引失败（可能已存在）: {e}")

            # 插入数据（如果已存在相同symbol+date，则更新）
            filter_query = {
                "symbol": output["symbol"],
                "analysis_date": output["analysis_date"],
            }

            result = collection.update_one(
                filter_query,
                {"$set": output},
                upsert=True,
            )

            if result.upserted_id:
                logger.info(
                    f"[{output['symbol']}] 资金行为分析结果已插入MongoDB"
                    f"（ID: {result.upserted_id}）"
                )
            elif result.modified_count > 0:
                logger.info(f"[{output['symbol']}] 资金行为分析结果已更新MongoDB")
            else:
                logger.debug(f"[{output['symbol']}] 资金行为分析结果无变化")

            return True

        except PyMongoError as e:
            logger.error(f"MongoDB存储失败: {e}")
            return False
        except Exception as e:
            logger.error(f"存储到MongoDB时发生未知错误: {e}", exc_info=True)
            return False

    def get_latest_analysis(self, symbol: str) -> FundBehaviorAnalysisOutput | None:
        """从MongoDB获取最新的分析结果

        Args:
            symbol: 股票代码

        Returns:
            最新的分析结果，如果不存在则返回None
        """
        try:
            from pymongo import MongoClient

            mongo_client = MongoClient("mongodb://mongo:27017/")
            db = mongo_client["trad_db"]
            collection = db[MONGODB_COLLECTION_NAME]

            result = collection.find_one(
                {"symbol": symbol, "data_status": "success"},
                sort=[("analysis_date", -1)],
            )

            if result:
                # 移除MongoDB的_id字段
                result.pop("_id", None)
                logger.info(f"[{symbol}] 从MongoDB获取最新分析结果: {result['analysis_date']}")
                return result
            else:
                logger.info(f"[{symbol}] MongoDB中未找到分析结果")
                return None

        except Exception as e:
            logger.error(f"从MongoDB获取分析结果失败: {e}")
            return None
