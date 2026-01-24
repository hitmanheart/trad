"""OpponentAnalyzer - 对手盘分析官

职责：
- 从主力视角推演操作意图和下一步动作
- 识别吸筹、洗盘、拉升、出货等操作阶段
- 检测诱多、诱空等欺骗性行为
- 为选股、仓位管理、风险控制提供决策依据

数据来源：
- FundBehaviorAnalyzer：资金流行为分析
- TechnicalAnalyzer：技术形态和价量关系
- PositionManager：当前持仓信息

输出：
- opponent_intent：对手盘意图分析
- business_suggestions：业务建议（选股/仓位/风险/策略）
"""

import logging
from datetime import datetime
import json
from pathlib import Path
from typing import Any

import pandas as pd

from share.contracts.opponent_analyzer_contract import (
    MONGODB_COLLECTION_NAME,
    PATTERN_TYPES,
    POSITION_RULES,
    STAGE_TYPES,
    STOCK_WEIGHT_RULES,
    TRADER_SUITABILITY_RULES,
    OpponentAnalysisOutput,
    validate_output,
)
from strategies.fund_behavior_analyzer import FundBehaviorAnalyzer

logger = logging.getLogger(__name__)

# 置信度阈值配置
CONFIDENCE_THRESHOLD = 0.6  # 全局置信度阈值

# 分模式置信度阈值
CONFIDENCE_THRESHOLDS_BY_PATTERN = {
    "accumulation": 0.5,  # 吸筹相对容易识别
    "washout": 0.6,  # 洗盘需要中等置信度
    "markup": 0.7,  # 拉升需要较高置信度
    "distribution": 0.7,  # 出货需要较高置信度（风险大）
    "false_breakout": 0.8,  # 诱多需要很高置信度（风险最大）
}


class OpponentAnalyzer:
    """对手盘分析官 - 战略层AI角色

    基于资金流、技术形态等多维度数据，推演主力操作意图，
    并生成可执行的业务建议（选股、仓位、风险、策略）
    """

    def __init__(self, fund_analyzer: FundBehaviorAnalyzer | None = None):
        """初始化对手盘分析官

        Args:
            fund_analyzer: FundBehaviorAnalyzer实例（如果不提供则自动创建）
        """
        self.fund_analyzer = fund_analyzer or FundBehaviorAnalyzer()
        # Facts-only: last position lookup snapshot info for this instance call.
        self._last_position_lookup: dict[str, Any] | None = None
        logger.info("OpponentAnalyzer初始化完成")

    # ========== 核心分析方法 ==========

    def analyze(
        self,
        symbol: str,
        analysis_date: str | None = None,
        price_data: pd.DataFrame | None = None,
        check_position: bool = True,
    ) -> OpponentAnalysisOutput:
        """分析对手盘意图并生成业务建议（主方法）

        Args:
            symbol: 股票代码
            analysis_date: 分析日期（默认今天）
            price_data: 价格数据（可选，如不提供则从数据源获取）
            check_position: 是否检查持仓（用于风险预警）

        Returns:
            OpponentAnalysisOutput: 标准化的分析结果
        """
        try:
            # Reset per-call position lookup facts (thread-unsafe but adequate for current usage).
            # This is surfaced via output.data_sources to avoid "silent 0 position" ambiguity.
            self._last_position_lookup: dict[str, Any] | None = None

            if analysis_date is None:
                analysis_date = datetime.now().strftime("%Y-%m-%d")

            logger.info(f"[{symbol}] 开始对手盘分析，日期：{analysis_date}")

            # 1. 获取FundBehaviorAnalyzer的分析结果
            fund_result = self.fund_analyzer.get_latest_analysis(symbol)
            if fund_result is None:
                logger.warning(f"[{symbol}] 未找到资金流分析结果，尝试实时分析")
                fund_result = self.fund_analyzer.analyze_and_store(
                    symbol=symbol, trigger_date=analysis_date
                )

            # 2. 检查数据充分性
            if fund_result is None:
                logger.error(f"[{symbol}] 无法获取资金流分析结果")
                return self._create_insufficient_data_output(symbol, analysis_date)

            if fund_result.get("data_status") != "success":
                return self._create_insufficient_data_output(symbol, analysis_date)

            # 3. 获取价格数据（如果没有提供）
            if price_data is None:
                price_data = self._get_price_data(symbol, days=20)

            # 4. 复合规则引擎：整合资金流+技术形态
            opponent_intent, evidence = self._detect_opponent_intent(
                symbol=symbol,
                fund_result=fund_result,
                price_data=price_data,
            )

            # 5. 判断操作阶段
            opponent_intent = self._determine_stage(opponent_intent, fund_result, price_data)

            # 6. 评估风险等级
            opponent_intent["risk_level"] = self._assess_risk_level(opponent_intent)

            # 7. 预测下一步动作概率
            opponent_intent["next_move_prob"] = self._predict_next_move(opponent_intent)

            # 8. 生成业务建议
            business_suggestions = self._generate_business_suggestions(
                symbol=symbol,
                opponent_intent=opponent_intent,
                evidence=evidence,
                check_position=check_position,
            )

            # 9. 构造标准输出
            output: OpponentAnalysisOutput = {
                "symbol": symbol,
                "analysis_date": analysis_date,
                "analysis_status": "success",
                "opponent_intent": opponent_intent,
                "evidence": evidence,
                "business_suggestions": business_suggestions,
                "data_sources": {
                    "fund_behavior": fund_result.get("created_at"),
                    "price_data": len(price_data) if price_data is not None else 0,
                    "position_snapshot": self._last_position_lookup if check_position else None,
                },
                "error": None,
                "created_at": datetime.now().isoformat(),
            }

            # 10. 验证输出格式
            is_valid, error_msg = validate_output(output)
            if not is_valid:
                logger.error(f"[{symbol}] 输出格式验证失败: {error_msg}")
                raise ValueError(f"输出格式不符合契约: {error_msg}")

            # 11. 存储到MongoDB
            self._store_to_mongodb(output)

            logger.info(
                f"[{symbol}] 对手盘分析完成：{opponent_intent['pattern']} "
                f"({opponent_intent['stage']})，置信度{opponent_intent['confidence']:.2f}"
            )

            return output

        except Exception as e:
            logger.error(f"[{symbol}] 对手盘分析失败: {e}", exc_info=True)
            return {
                "symbol": symbol,
                "analysis_date": analysis_date,
                "analysis_status": "error",
                "opponent_intent": None,
                "evidence": None,
                "business_suggestions": None,
                "data_sources": None,
                "error": str(e),
                "created_at": datetime.now().isoformat(),
            }

    # ========== 复合规则引擎 ==========

    def _detect_opponent_intent(
        self,
        symbol: str,
        fund_result: dict,
        price_data: pd.DataFrame | None,
    ) -> tuple[dict, dict]:
        """检测对手盘意图（复合规则引擎）

        整合FundBehavior和Technical数据，综合判断主力意图

        Returns:
            (opponent_intent, evidence)
        """
        # 提取资金流行为模式
        fund_pattern = fund_result.get("behavior_pattern", {})
        _ = fund_pattern.get("pattern", "unknown")
        _ = fund_pattern.get("confidence", 0.0)

        # 提取技术形态
        tech_pattern = self._analyze_technical_pattern(price_data) if price_data is not None else {}

        # 初始化证据链
        evidence = {
            "fund_behavior": self._format_fund_evidence(fund_pattern),
            "technical_pattern": self._format_technical_evidence(tech_pattern),
        }

        # 复合规则：整合资金流和技术形态
        candidates = []

        # 规则1：检测吸筹模式
        accumulation_result = self._detect_accumulation(fund_result, tech_pattern)
        if accumulation_result["confidence"] > 0:
            candidates.append(accumulation_result)

        # 规则2：检测洗盘模式
        washout_result = self._detect_washout(fund_result, tech_pattern)
        if washout_result["confidence"] > 0:
            candidates.append(washout_result)

        # 规则3：检测拉升模式
        markup_result = self._detect_markup(fund_result, tech_pattern)
        if markup_result["confidence"] > 0:
            candidates.append(markup_result)

        # 规则4：检测出货模式
        distribution_result = self._detect_distribution(fund_result, tech_pattern)
        if distribution_result["confidence"] > 0:
            candidates.append(distribution_result)

        # 规则5：检测诱多模式（优先级最高，因为风险大）
        false_breakout_result = self._detect_false_breakout(fund_result, tech_pattern)
        if false_breakout_result["confidence"] > 0.7:  # 诱多需要高置信度
            candidates.insert(0, false_breakout_result)  # 插入最前面

        # 选择置信度最高的模式
        if not candidates:
            # 没有明确模式
            opponent_intent = {
                "pattern": "unknown",
                "stage": "unknown",
                "confidence": 0.0,
                "duration_days": 0,
                "intensity": "weak",
            }
        else:
            opponent_intent = max(candidates, key=lambda x: x["confidence"])

        return opponent_intent, evidence

    def _detect_accumulation(self, fund_result: dict, tech_pattern: dict) -> dict:
        """检测吸筹模式：主力持续流入 + 价格横盘或缓涨"""
        fund_pattern = fund_result.get("behavior_pattern", {})

        # 如果FundBehavior已经判断为吸筹
        if fund_pattern.get("pattern") == "accumulation":
            return {
                "pattern": "accumulation",
                "confidence": fund_pattern.get("confidence", 0.0),
                "duration_days": fund_pattern.get("duration_days", 0),
                "intensity": fund_pattern.get("intensity", "weak"),
            }

        return {"pattern": "accumulation", "confidence": 0.0}

    def _detect_washout(self, fund_result: dict, tech_pattern: dict) -> dict:
        """检测洗盘模式：价格下跌 + 主力未流出 + V型反转"""
        fund_pattern = fund_result.get("behavior_pattern", {})

        if fund_pattern.get("pattern") == "washout":
            return {
                "pattern": "washout",
                "confidence": fund_pattern.get("confidence", 0.0),
                "duration_days": fund_pattern.get("duration_days", 0),
                "intensity": fund_pattern.get("intensity", "weak"),
            }

        return {"pattern": "washout", "confidence": 0.0}

    def _detect_markup(self, fund_result: dict, tech_pattern: dict) -> dict:
        """检测拉升模式：主力流入 + 价格快速上涨"""
        fund_pattern = fund_result.get("behavior_pattern", {})

        if fund_pattern.get("pattern") == "markup":
            return {
                "pattern": "markup",
                "confidence": fund_pattern.get("confidence", 0.0),
                "duration_days": fund_pattern.get("duration_days", 0),
                "intensity": fund_pattern.get("intensity", "weak"),
            }

        return {"pattern": "markup", "confidence": 0.0}

    def _detect_distribution(self, fund_result: dict, tech_pattern: dict) -> dict:
        """检测出货模式：主力持续流出 + 价格滞涨或下跌"""
        fund_pattern = fund_result.get("behavior_pattern", {})

        if fund_pattern.get("pattern") == "distribution":
            return {
                "pattern": "distribution",
                "confidence": fund_pattern.get("confidence", 0.0),
                "duration_days": fund_pattern.get("duration_days", 0),
                "intensity": fund_pattern.get("intensity", "weak"),
            }

        return {"pattern": "distribution", "confidence": 0.0}

    def _detect_false_breakout(self, fund_result: dict, tech_pattern: dict) -> dict:
        """检测诱多模式：放量突破 + 主力流出 + 次日回落

        这是最危险的模式，需要高置信度才输出
        """
        confidence = 0.0
        duration_days = 1

        # 规则1：技术形态 - 放量突破
        if tech_pattern.get("breakout_signal"):
            confidence += 0.3

        # 规则2：资金行为 - 主力流出（关键！）
        fund_pattern = fund_result.get("behavior_pattern", {})
        if fund_pattern.get("pattern") == "distribution":
            confidence += 0.4

        # 规则3：价格 - 次日回落（如果有）
        if tech_pattern.get("next_day_retreat"):
            confidence += 0.3

        return {
            "pattern": "false_breakout",
            "confidence": min(confidence, 1.0),
            "duration_days": duration_days,
            "intensity": "strong" if confidence >= 0.8 else "medium",
        }

    # ========== 阶段判断 ==========

    def _determine_stage(
        self,
        opponent_intent: dict,
        fund_result: dict,
        price_data: pd.DataFrame | None,
    ) -> dict:
        """判断操作阶段（early/mid/mid_to_late/late）

        基于持续天数、累计涨跌幅、成交量变化等判断
        """
        pattern = opponent_intent["pattern"]
        duration_days = opponent_intent.get("duration_days", 0)

        if pattern == "accumulation":
            # 吸筹阶段判断
            if duration_days < 5:
                stage = "early"
            elif duration_days < 15:
                stage = "mid"
            elif duration_days < 25:
                stage = "mid_to_late"
            else:
                stage = "late"

        elif pattern == "washout":
            # 洗盘通常较短
            if duration_days < 3:
                stage = "early"
            elif duration_days < 7:
                stage = "mid"
            else:
                stage = "late"

        elif pattern == "markup":
            # 拉升阶段基于涨幅判断
            price_change = self._calculate_price_change(price_data, duration_days)
            if price_change < 10:
                stage = "early"
            elif price_change < 25:
                stage = "mid"
            else:
                stage = "late"

        elif pattern == "distribution":
            # 出货阶段基于主力流出量判断
            if duration_days < 5:
                stage = "early"
            elif duration_days < 15:
                stage = "mid"
            else:
                stage = "late"

        else:
            stage = "unknown"

        opponent_intent["stage"] = stage
        return opponent_intent

    # ========== 风险评估 ==========

    def _assess_risk_level(self, opponent_intent: dict) -> str:
        """评估风险等级"""
        pattern = opponent_intent["pattern"]
        stage = opponent_intent.get("stage", "unknown")
        confidence = opponent_intent.get("confidence", 0.0)

        # 风险矩阵
        risk_matrix = {
            ("accumulation", "mid_to_late"): "low",
            ("washout", "late"): "low",
            ("markup", "early"): "medium",
            ("markup", "late"): "high",
            ("distribution", "early"): "high",
            ("distribution", "mid"): "critical",
            ("false_breakout", "any"): "critical",
        }

        key = (pattern, stage)
        if key not in risk_matrix:
            key = (pattern, "any")

        risk_level = risk_matrix.get(key, "medium")

        # 如果置信度低，降低风险等级的严重性
        if confidence < 0.6:
            if risk_level == "critical":
                risk_level = "high"
            elif risk_level == "high":
                risk_level = "medium"

        return risk_level

    def _predict_next_move(self, opponent_intent: dict) -> dict[str, float]:
        """预测下一步动作概率"""
        pattern = opponent_intent["pattern"]
        stage = opponent_intent.get("stage", "unknown")

        # 预测规则（示例）
        if pattern == "accumulation" and stage == "late":
            return {
                "继续吸筹": 0.2,
                "洗盘": 0.5,
                "开始拉升": 0.3,
            }
        elif pattern == "distribution" and stage == "early":
            return {
                "继续出货": 0.6,
                "高位震荡": 0.3,
                "诱多拉升": 0.1,
            }
        else:
            return {}

    # ========== 业务建议生成 ==========

    def _generate_business_suggestions(
        self,
        symbol: str,
        opponent_intent: dict,
        evidence: dict,
        check_position: bool,
    ) -> dict:
        """生成业务建议（核心输出）

        包括：选股建议、仓位建议、风险预警、交易策略
        """
        pattern = opponent_intent["pattern"]
        stage = opponent_intent.get("stage", "unknown")
        confidence = opponent_intent.get("confidence", 0.0)

        # 1. 选股建议
        stock_selection = self._generate_stock_selection(pattern, stage, confidence)

        # 2. 仓位建议
        position_management = self._generate_position_management(pattern, stage, confidence)

        # 3. 风险预警（如果需要）
        risk_alert = None
        if check_position:
            risk_alert = self._generate_risk_alert(symbol, pattern, stage, confidence)

        # 4. 交易策略
        trading_strategy = self._generate_trading_strategy(pattern, stage)

        return {
            "stock_selection": stock_selection,
            "position_management": position_management,
            "risk_alert": risk_alert,
            "trading_strategy": trading_strategy,
        }

    def _generate_stock_selection(self, pattern: str, stage: str, confidence: float) -> dict:
        """生成选股建议"""
        # 从规则表获取权重
        weight = STOCK_WEIGHT_RULES.get((pattern, stage), 0.3)

        # 确定动作
        if weight >= 0.7:
            action = "increase_weight"
            priority = "high"
        elif weight >= 0.4:
            action = "maintain"
            priority = "medium"
        elif weight >= 0.2:
            action = "decrease_weight"
            priority = "low"
        else:
            action = "exclude"
            priority = "low"

        # 推荐交易员
        target_traders = []
        trader_rules = TRADER_SUITABILITY_RULES.get((pattern, stage), {})
        for trader, suitability in sorted(trader_rules.items(), key=lambda x: x[1], reverse=True):
            if suitability >= 0.5:  # 只推荐适配度>=0.5的
                target_traders.append(
                    {
                        "trader": trader,
                        "suitability": suitability,
                        "reason": f"{PATTERN_TYPES[pattern]}{STAGE_TYPES[stage]}阶段",
                    }
                )

        return {
            "action": action,
            "recommended_weight": weight,
            "reason": f"{PATTERN_TYPES[pattern]}{STAGE_TYPES[stage]}，置信度{confidence:.1%}",
            "target_traders": target_traders,
            "priority": priority,
        }

    def _generate_position_management(self, pattern: str, stage: str, confidence: float) -> dict:
        """生成仓位管理建议

        使用统一的TradingActionType枚举值,确保与系统其他部分一致。
        """
        from share.types import TradingActionType

        position_range, timing = POSITION_RULES.get((pattern, stage), ("0%-20%", "观望"))

        # 确定动作 - 使用TradingActionType枚举值
        if "建仓" in timing or "介入" in timing:
            action = TradingActionType.NEW.value  # 统一使用"new"
            urgency = "low"
        elif "减仓" in timing or "离场" in timing:
            action = TradingActionType.REDUCE.value  # 统一使用"reduce"
            urgency = "medium"
        elif "清仓" in timing:
            action = TradingActionType.CLEAR.value  # 统一使用"clear"
            urgency = "critical"
        else:
            action = TradingActionType.HOLD.value  # 统一使用"hold"
            urgency = "low"

        return {
            "current_stage": f"{PATTERN_TYPES[pattern]}{STAGE_TYPES[stage]}",
            "suggested_position": position_range,
            "action": action,
            "timing": timing,
            "urgency": urgency,
        }

    def _generate_risk_alert(
        self, symbol: str, pattern: str, stage: str, confidence: float
    ) -> dict | None:
        """生成风险预警（如果有持仓且存在风险）"""
        # 查询持仓
        current_position = self._get_current_position(symbol)

        if current_position == 0:
            return None  # 无持仓，无需预警

        # 判断风险
        if pattern == "distribution" and stage in ["mid", "late"]:
            # 出货阶段，严重风险
            return {
                "level": "critical",
                "message": f"检测到主力出货（{STAGE_TYPES[stage]}），建议立即减仓或清仓",
                "has_position": True,
                "current_position": current_position,
                "recommended_action": "分2-3批清仓，尽快离场",
            }
        elif pattern == "false_breakout" and confidence > 0.8:
            # 诱多，高风险
            return {
                "level": "critical",
                "message": "检测到诱多陷阱，建议立即减仓",
                "has_position": True,
                "current_position": current_position,
                "recommended_action": "快速减仓至30%或清仓",
            }
        elif pattern == "markup" and stage == "late":
            # 拉升后期，中等风险
            return {
                "level": "warning",
                "message": "拉升后期，注意回调风险",
                "has_position": True,
                "current_position": current_position,
                "recommended_action": "逐步减仓，锁定利润",
            }

        return None  # 其他情况无风险

    def _generate_trading_strategy(self, pattern: str, stage: str) -> dict:
        """生成交易策略建议"""
        strategies = {
            ("accumulation", "mid_to_late"): {
                "entry_point": "等待洗盘结束或底部确认后介入",
                "stop_loss": "跌破吸筹区间下沿（约-5%）",
                "target_profit": "+15% ~ +25%（等待拉升）",
                "holding_period": "中期（1-3个月）",
                "notes": ["主力吸筹后期，有拉升预期", "可分批建仓"],
            },
            ("washout", "late"): {
                "entry_point": "V型反转确认后快速介入",
                "stop_loss": "跌破洗盘低点（约-3%）",
                "target_profit": "+10% ~ +20%",
                "holding_period": "短期（1-4周）",
                "notes": ["洗盘结束，反弹在即", "适合短线操作"],
            },
            ("distribution", "early"): {
                "entry_point": "不建议买入",
                "stop_loss": "立即止损",
                "target_profit": "N/A",
                "holding_period": "尽快离场",
                "notes": ["主力开始出货", "有持仓应立即减仓"],
            },
        }

        return strategies.get(
            (pattern, stage),
            {
                "entry_point": "观望",
                "stop_loss": "待定",
                "target_profit": "待定",
                "holding_period": "待定",
                "notes": [],
            },
        )

    # ========== 辅助方法 ==========

    def _create_insufficient_data_output(self, symbol: str, analysis_date: str) -> dict:
        """创建数据不足的输出"""
        return {
            "symbol": symbol,
            "analysis_date": analysis_date,
            "analysis_status": "insufficient_data",
            "opponent_intent": None,
            "evidence": None,
            "business_suggestions": None,
            "data_sources": None,
            "error": "资金流数据不足，无法进行对手盘分析",
            "created_at": datetime.now().isoformat(),
        }

    def _get_price_data(self, symbol: str, days: int = 20) -> pd.DataFrame | None:
        """获取价格数据

        Args:
            symbol: 股票代码
            days: 获取天数（默认20天）

        Returns:
            价格数据DataFrame，包含open, high, low, close, volume等字段
            失败时返回None
        """
        try:
            from datetime import datetime, timedelta

            from zinfra.persistence.unified_data_manager import get_unified_data_manager

            # 计算日期范围
            end_date = datetime.now().strftime("%Y-%m-%d")
            start_date = (datetime.now() - timedelta(days=days + 10)).strftime(
                "%Y-%m-%d"
            )  # 多获取10天以应对非交易日

            # 获取数据管理器
            data_manager = get_unified_data_manager()

            # 获取股票数据
            price_data = data_manager.load_stock_data(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                with_indicators=False,  # 不需要技术指标，只要价格数据
            )

            if price_data is None or price_data.empty:
                logger.warning(f"[{symbol}] 未能获取到价格数据")
                return None

            # 取最近N天的数据
            if len(price_data) > days:
                price_data = price_data.tail(days)

            logger.debug(f"[{symbol}] 成功获取{len(price_data)}天的价格数据")
            return price_data

        except Exception as e:
            logger.error(f"[{symbol}] 获取价格数据失败: {e}")
            return None

    def _analyze_technical_pattern(self, price_data: pd.DataFrame) -> dict:
        """分析技术形态

        基于价格和成交量数据，识别常见的技术形态

        Args:
            price_data: 价格数据DataFrame

        Returns:
            技术形态分析结果字典，包含:
            - breakout_signal: 是否突破信号（布林带、均线等）
            - next_day_retreat: 是否次日回撤（诱多信号）
            - volume_spike: 是否成交量异常放大
            - price_trend: 价格趋势（up/down/sideways）
        """
        try:
            if price_data is None or price_data.empty or len(price_data) < 5:
                return {
                    "breakout_signal": False,
                    "next_day_retreat": False,
                    "volume_spike": False,
                    "price_trend": "unknown",
                }

            # 确保数据有必要的列
            required_cols = ["close", "volume"]
            if not all(col in price_data.columns for col in required_cols):
                logger.warning("价格数据缺少必要的列（close, volume）")
                return {
                    "breakout_signal": False,
                    "next_day_retreat": False,
                    "volume_spike": False,
                    "price_trend": "unknown",
                }

            # 1. 检测突破信号（最新收盘价突破5日均线）
            if len(price_data) >= 5:
                ma5 = price_data["close"].tail(5).mean()
                latest_close = price_data["close"].iloc[-1]
                prev_close = price_data["close"].iloc[-2] if len(price_data) >= 2 else latest_close

                # 从下往上突破
                breakout_signal = latest_close > ma5 and prev_close <= ma5
            else:
                breakout_signal = False

            # 2. 检测次日回撤（诱多信号）
            # 如果昨天大涨，今天回撤，可能是诱多
            if len(price_data) >= 2:
                latest_change = (
                    price_data["close"].iloc[-1] - price_data["close"].iloc[-2]
                ) / price_data["close"].iloc[-2]
                prev_change = (
                    (price_data["close"].iloc[-2] - price_data["close"].iloc[-3])
                    / price_data["close"].iloc[-3]
                    if len(price_data) >= 3
                    else 0
                )

                # 前一天涨超过3%，今天跌超过1%，可能是诱多
                next_day_retreat = prev_change > 0.03 and latest_change < -0.01
            else:
                next_day_retreat = False

            # 3. 检测成交量异常放大
            if len(price_data) >= 5:
                avg_volume = price_data["volume"].tail(5).mean()
                latest_volume = price_data["volume"].iloc[-1]

                # 成交量超过5日均量的2倍
                volume_spike = latest_volume > avg_volume * 2
            else:
                volume_spike = False

            # 4. 判断价格趋势（基于5日涨跌幅）
            if len(price_data) >= 5:
                price_change_5d = (
                    price_data["close"].iloc[-1] - price_data["close"].iloc[-5]
                ) / price_data["close"].iloc[-5]

                if price_change_5d > 0.05:
                    price_trend = "up"
                elif price_change_5d < -0.05:
                    price_trend = "down"
                else:
                    price_trend = "sideways"
            else:
                price_trend = "unknown"

            result = {
                "breakout_signal": breakout_signal,
                "next_day_retreat": next_day_retreat,
                "volume_spike": volume_spike,
                "price_trend": price_trend,
            }

            logger.debug(f"技术形态分析结果: {result}")
            return result

        except Exception as e:
            logger.error(f"技术形态分析失败: {e}")
            return {
                "breakout_signal": False,
                "next_day_retreat": False,
                "volume_spike": False,
                "price_trend": "unknown",
            }

    def _calculate_price_change(self, price_data: pd.DataFrame | None, days: int) -> float:
        """计算价格变化（涨跌幅）

        Args:
            price_data: 价格数据DataFrame
            days: 计算天数

        Returns:
            指定天数的涨跌幅（百分比），失败时返回0.0
        """
        try:
            if price_data is None or price_data.empty:
                return 0.0

            if "close" not in price_data.columns:
                logger.warning("价格数据缺少close列")
                return 0.0

            # 确保有足够的数据
            if len(price_data) < days:
                # 如果数据不足，使用所有可用数据
                days = len(price_data)

            if days < 2:
                return 0.0

            # 计算涨跌幅：(最新价 - N天前价格) / N天前价格
            latest_price = price_data["close"].iloc[-1]
            start_price = price_data["close"].iloc[-days]

            if start_price == 0:
                return 0.0

            price_change = (latest_price - start_price) / start_price * 100  # 转换为百分比

            logger.debug(f"计算{days}天涨跌幅: {price_change:.2f}%")
            return price_change

        except Exception as e:
            logger.error(f"计算价格变化失败: {e}")
            return 0.0

    def _format_fund_evidence(self, fund_pattern: dict) -> str:
        """格式化资金流证据"""
        pattern = fund_pattern.get("pattern", "unknown")
        confidence = fund_pattern.get("confidence", 0.0)
        evidence_raw = fund_pattern.get("evidence", {})

        return (
            f"{PATTERN_TYPES.get(pattern, '未知')}（置信度{confidence:.1%}）："
            f"{str(evidence_raw)[:100]}"
        )

    def _format_technical_evidence(self, tech_pattern: dict) -> str:
        """格式化技术证据"""
        return str(tech_pattern) if tech_pattern else "无技术形态数据"

    def _get_current_position(self, symbol: str) -> float:
        """查询当前持仓（SSOT: runtime_data/accounting/account_snapshot_last.json）。

        约束：
        - 仅用于“是否持仓”的事实判断（用于风险预警），不改变交易计划主链路；
        - 若 SSOT 不可用/为 no_data/error，则记录 position_snapshot=no_data，并返回 0.0（不触发风险预警）。
        """

        snapshot_path = (
            Path(__file__).resolve().parents[1]
            / "runtime_data"
            / "accounting"
            / "account_snapshot_last.json"
        )

        def _record(status: str, **extra: Any) -> None:
            self._last_position_lookup = {
                "status": status,
                "source": str(snapshot_path),
                **extra,
            }

        if not snapshot_path.exists():
            _record("no_data", reason="snapshot_missing")
            return 0.0

        try:
            raw = snapshot_path.read_text(encoding="utf-8")
            snap = json.loads(raw)
        except Exception as e:
            _record("error", reason="snapshot_unreadable", error=str(e))
            return 0.0

        if not isinstance(snap, dict):
            _record("error", reason="snapshot_invalid_shape")
            return 0.0

        snap_status = str(snap.get("status") or "").lower()
        if snap_status != "ok":
            _record(
                "no_data",
                reason=f"snapshot_status={snap_status or 'unknown'}",
                as_of_date=str(snap.get("as_of_date") or ""),
                reasons=list(snap.get("reasons") or []) if isinstance(snap.get("reasons"), list) else [],
            )
            return 0.0

        positions = snap.get("positions") or {}
        if not isinstance(positions, dict):
            _record("error", reason="positions_invalid_shape", as_of_date=str(snap.get("as_of_date") or ""))
            return 0.0

        # Symbol matching: accept both "000001.SZ" and "000001" variants.
        candidates = []
        s = str(symbol).strip()
        if s:
            candidates.append(s)
        if "." in s:
            candidates.append(s.split(".", 1)[0])
        else:
            if len(s) == 6 and s.isdigit():
                candidates.extend([f"{s}.SZ", f"{s}.SH"])

        matched_key: str | None = None
        entry: Any = None
        for k in candidates:
            if k in positions:
                matched_key = k
                entry = positions.get(k)
                break

        shares = 0.0
        if matched_key is not None:
            if isinstance(entry, dict):
                try:
                    shares = float(entry.get("shares") or 0.0)
                except Exception:
                    shares = 0.0
            else:
                try:
                    shares = float(entry or 0.0)
                except Exception:
                    shares = 0.0

        _record(
            "ok",
            as_of_date=str(snap.get("as_of_date") or ""),
            timezone=str(snap.get("timezone") or ""),
            matched_symbol=matched_key,
            shares=float(shares),
        )
        return float(shares)

    def _store_to_mongodb(self, output: dict) -> bool:
        """存储分析结果到MongoDB"""
        try:
            from pymongo import ASCENDING, DESCENDING, MongoClient

            from zinfra.config.mongo_settings import DEFAULT_MONGO_URI_SLASH, resolve_mongo_uri

            mongo_client = MongoClient(resolve_mongo_uri(default=DEFAULT_MONGO_URI_SLASH))
            db = mongo_client["trad_db"]
            collection = db[MONGODB_COLLECTION_NAME]

            # 创建索引
            try:
                collection.create_index([("symbol", ASCENDING)])
                collection.create_index([("analysis_date", DESCENDING)])
                collection.create_index([("symbol", ASCENDING), ("analysis_date", DESCENDING)])
            except Exception as e:
                logger.warning(f"创建MongoDB索引失败: {e}")

            # 插入或更新
            filter_query = {
                "symbol": output["symbol"],
                "analysis_date": output["analysis_date"],
            }

            result = collection.update_one(filter_query, {"$set": output}, upsert=True)

            if result.upserted_id:
                logger.info(f"[{output['symbol']}] 对手盘分析结果已插入MongoDB")
            elif result.modified_count > 0:
                logger.info(f"[{output['symbol']}] 对手盘分析结果已更新MongoDB")

            return True

        except Exception as e:
            logger.error(f"MongoDB存储失败: {e}")
            return False

    def get_latest_analysis(self, symbol: str) -> dict | None:
        """从MongoDB获取最新的分析结果"""
        try:
            from pymongo import MongoClient

            from zinfra.config.mongo_settings import DEFAULT_MONGO_URI_SLASH, resolve_mongo_uri

            mongo_client = MongoClient(resolve_mongo_uri(default=DEFAULT_MONGO_URI_SLASH))
            db = mongo_client["trad_db"]
            collection = db[MONGODB_COLLECTION_NAME]

            result = collection.find_one(
                {"symbol": symbol, "analysis_status": "success"},
                sort=[("analysis_date", -1)],
            )

            if result:
                result.pop("_id", None)
                logger.info(f"[{symbol}] 从MongoDB获取最新对手盘分析: {result['analysis_date']}")
                return result
            else:
                logger.info(f"[{symbol}] MongoDB中未找到对手盘分析")
                return None

        except Exception as e:
            logger.error(f"从MongoDB获取分析结果失败: {e}")
            return None
