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

import pandas as pd

from contracts.opponent_analyzer_contract import (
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
            if fund_result["data_status"] != "success":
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
        """生成仓位管理建议"""
        position_range, timing = POSITION_RULES.get((pattern, stage), ("0%-20%", "观望"))

        # 确定动作
        if "建仓" in timing or "介入" in timing:
            action = "gradual_build"
            urgency = "low"
        elif "减仓" in timing or "离场" in timing:
            action = "reduce_gradually"
            urgency = "medium"
        elif "清仓" in timing:
            action = "clear"
            urgency = "critical"
        else:
            action = "hold"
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
                "stop_loss_price": None,  # TODO: 计算止损价
            }
        elif pattern == "false_breakout" and confidence > 0.8:
            # 诱多，高风险
            return {
                "level": "critical",
                "message": "检测到诱多陷阱，建议立即减仓",
                "has_position": True,
                "current_position": current_position,
                "recommended_action": "快速减仓至30%或清仓",
                "stop_loss_price": None,
            }
        elif pattern == "markup" and stage == "late":
            # 拉升后期，中等风险
            return {
                "level": "warning",
                "message": "拉升后期，注意回调风险",
                "has_position": True,
                "current_position": current_position,
                "recommended_action": "逐步减仓，锁定利润",
                "stop_loss_price": None,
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
        """获取价格数据（TODO: 实现）"""
        # TODO: 从数据管理器获取价格数据
        return None

    def _analyze_technical_pattern(self, price_data: pd.DataFrame) -> dict:
        """分析技术形态（TODO: 增强）"""
        # TODO: 实现技术形态分析
        return {
            "breakout_signal": False,
            "next_day_retreat": False,
        }

    def _calculate_price_change(self, price_data: pd.DataFrame | None, days: int) -> float:
        """计算价格变化（TODO: 实现）"""
        # TODO: 计算指定天数的涨跌幅
        return 0.0

    def _format_fund_evidence(self, fund_pattern: dict) -> str:
        """格式化资金流证据"""
        pattern = fund_pattern.get("pattern", "unknown")
        confidence = fund_pattern.get("confidence", 0.0)
        evidence_raw = fund_pattern.get("evidence", {})

        return (f"{PATTERN_TYPES.get(pattern, '未知')}（置信度{confidence:.1%}）："
                f"{str(evidence_raw)[:100]}")

    def _format_technical_evidence(self, tech_pattern: dict) -> str:
        """格式化技术证据"""
        return str(tech_pattern) if tech_pattern else "无技术形态数据"

    def _get_current_position(self, symbol: str) -> float:
        """查询当前持仓（TODO: 实现）"""
        # TODO: 从PositionManager查询持仓
        return 0.0  # 暂时返回0

    def _store_to_mongodb(self, output: dict) -> bool:
        """存储分析结果到MongoDB"""
        try:
            from pymongo import ASCENDING, DESCENDING, MongoClient

            mongo_client = MongoClient("mongodb://mongo:27017/")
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

            mongo_client = MongoClient("mongodb://mongo:27017/")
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
