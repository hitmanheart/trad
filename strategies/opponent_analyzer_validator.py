"""OpponentAnalyzer回测验证器

实现T+N准确率验证，评估OpponentAnalyzer的预测准确性
用于持续优化规则权重和置信度阈值
"""

import logging
from datetime import datetime, timedelta
from typing import Any

import pandas as pd
from pymongo import ASCENDING, DESCENDING, MongoClient

from zinfra.config.mongo_settings import DEFAULT_MONGO_URI_SLASH, resolve_mongo_uri

logger = logging.getLogger(__name__)


class OpponentAnalyzerValidator:
    """OpponentAnalyzer回测验证器

    验证逻辑：
    - T日预测："吸筹后期"建议"积极建仓"
    - T+N验证：检查后N日实际价格变化
    - 准确率统计：正确预测次数 / 总预测次数
    """

    def __init__(
        self,
        opponent_analyzer,
        data_loader,
        validation_window: int = 3,  # T+3验证窗口
        mongodb_uri: str | None = None,
    ):
        """初始化验证器

        Args:
            opponent_analyzer: OpponentAnalyzer实例
            data_loader: 数据加载器
            validation_window: 验证窗口（T+N天）
            mongodb_uri: MongoDB连接URI
        """
        self.opponent_analyzer = opponent_analyzer
        self.data_loader = data_loader
        self.validation_window = validation_window

        # MongoDB连接
        resolved_mongodb_uri = mongodb_uri or resolve_mongo_uri(default=DEFAULT_MONGO_URI_SLASH)
        self.mongo_client = MongoClient(resolved_mongodb_uri)
        self.db = self.mongo_client["trad_db"]
        self.accuracy_collection = self.db["opponent_analysis_accuracy"]

        # 创建索引
        self._create_indexes()

        logger.info(f"OpponentAnalyzerValidator初始化完成 (验证窗口T+{validation_window})")

    def _create_indexes(self):
        """创建MongoDB索引"""
        try:
            self.accuracy_collection.create_index([("symbol", ASCENDING)])
            self.accuracy_collection.create_index([("prediction_date", DESCENDING)])
            self.accuracy_collection.create_index([("validation_date", DESCENDING)])
            self.accuracy_collection.create_index([("pattern", ASCENDING)])
            self.accuracy_collection.create_index([("prediction_correct", ASCENDING)])
        except Exception as e:
            logger.warning(f"创建索引失败: {e}")

    def validate_historical_predictions(
        self,
        start_date: str,
        end_date: str,
        symbols: list[str] | None = None,
    ) -> dict[str, Any]:
        """回测历史预测的准确率

        Args:
            start_date: 开始日期（YYYY-MM-DD）
            end_date: 结束日期（YYYY-MM-DD）
            symbols: 股票代码列表（None表示全部）

        Returns:
            准确率统计结果
        """
        logger.info(f"开始回测验证：{start_date} ~ {end_date}")

        results: dict[str, Any] = {
            "overall": {"correct": 0, "total": 0, "accuracy": 0.0},
            "by_pattern": {},
            "by_stage": {},
            "validation_details": [],
        }

        # 从MongoDB获取历史分析结果
        analysis_collection = self.db["opponent_analysis"]

        query = {
            "analysis_date": {
                "$gte": start_date,
                "$lte": end_date,
            },
            "analysis_status": "success",
        }

        if symbols:
            query["symbol"] = {"$in": symbols}

        historical_analyses = analysis_collection.find(query).sort("analysis_date", 1)

        for analysis in historical_analyses:
            try:
                validation_result = self._validate_single_prediction(analysis)

                if validation_result:
                    # 更新统计
                    results["overall"]["total"] += 1
                    if validation_result["prediction_correct"]:
                        results["overall"]["correct"] += 1

                    # 按模式统计
                    pattern = validation_result["pattern"]
                    if pattern not in results["by_pattern"]:
                        results["by_pattern"][pattern] = {"correct": 0, "total": 0}

                    results["by_pattern"][pattern]["total"] += 1
                    if validation_result["prediction_correct"]:
                        results["by_pattern"][pattern]["correct"] += 1

                    # 按阶段统计
                    stage = validation_result["stage"]
                    if stage not in results["by_stage"]:
                        results["by_stage"][stage] = {"correct": 0, "total": 0}

                    results["by_stage"][stage]["total"] += 1
                    if validation_result["prediction_correct"]:
                        results["by_stage"][stage]["correct"] += 1

                    results["validation_details"].append(validation_result)

            except Exception as e:
                logger.error(f"验证失败 [{analysis['symbol']}] {analysis['analysis_date']}: {e}")

        # 计算准确率
        if results["overall"]["total"] > 0:
            results["overall"]["accuracy"] = (
                results["overall"]["correct"] / results["overall"]["total"]
            )

        for pattern in results["by_pattern"]:
            total = results["by_pattern"][pattern]["total"]
            if total > 0:
                results["by_pattern"][pattern]["accuracy"] = (
                    results["by_pattern"][pattern]["correct"] / total
                )

        for stage in results["by_stage"]:
            total = results["by_stage"][stage]["total"]
            if total > 0:
                results["by_stage"][stage]["accuracy"] = (
                    results["by_stage"][stage]["correct"] / total
                )

        logger.info(
            f"回测完成：总计{results['overall']['total']}条，"
            f"准确率{results['overall']['accuracy']:.1%}"
        )

        return results

    def _validate_single_prediction(self, analysis: dict) -> dict[str, Any] | None:
        """验证单个预测

        Args:
            analysis: 历史分析结果

        Returns:
            验证结果字典，如果无法验证则返回None
        """
        symbol = analysis["symbol"]
        prediction_date = analysis["analysis_date"]
        opponent_intent = analysis.get("opponent_intent")

        if not opponent_intent:
            return None

        pattern = opponent_intent["pattern"]
        stage = opponent_intent.get("stage", "unknown")
        confidence = opponent_intent["confidence"]

        # 获取T+N的实际价格
        future_price_data = self._get_future_price(symbol, prediction_date)

        if future_price_data is None or future_price_data.empty:
            return None

        # 判断预测是否正确
        is_correct = self._is_prediction_correct(
            pattern,
            stage,
            future_price_data,
        )

        # 计算实际价格变化
        actual_price_change_pct = (
            future_price_data.iloc[-1]["close"] / future_price_data.iloc[0]["close"] - 1
        ) * 100

        validation_date = (
            datetime.strptime(prediction_date, "%Y-%m-%d") + timedelta(days=self.validation_window)
        ).strftime("%Y-%m-%d")

        validation_result = {
            "symbol": symbol,
            "prediction_date": prediction_date,
            "validation_date": validation_date,
            "pattern": pattern,
            "stage": stage,
            "confidence": confidence,
            "suggested_action": analysis.get("business_suggestions", {})
            .get("stock_selection", {})
            .get("action", "unknown"),
            "actual_price_change_pct": actual_price_change_pct,
            "prediction_correct": is_correct,
            "accuracy_contribution": 1.0 if is_correct else 0.0,
            "created_at": datetime.now().isoformat(),
        }

        # 存储到MongoDB
        try:
            self.accuracy_collection.insert_one(validation_result)
        except Exception as e:
            logger.error(f"存储验证结果失败: {e}")

        return validation_result

    def _get_future_price(
        self,
        symbol: str,
        prediction_date: str,
    ) -> pd.DataFrame | None:
        """获取T+N的未来价格

        Args:
            symbol: 股票代码
            prediction_date: 预测日期

        Returns:
            未来价格数据
        """
        try:
            start_date = datetime.strptime(prediction_date, "%Y-%m-%d")
            end_date = start_date + timedelta(
                days=self.validation_window + 10
            )  # 多取几天防止节假日

            price_data = self.data_loader.load_stock_daily(
                symbol=symbol,
                start_date=start_date.strftime("%Y%m%d"),
                end_date=end_date.strftime("%Y%m%d"),
            )

            if price_data is None or price_data.empty:
                return None

            # 只保留validation_window天
            return price_data.head(self.validation_window + 1)

        except Exception as e:
            logger.error(f"获取未来价格失败 [{symbol}]: {e}")
            return None

    def _is_prediction_correct(
        self,
        pattern: str,
        stage: str,
        future_price_data: pd.DataFrame,
    ) -> bool:
        """判断预测是否正确

        根据不同模式设置不同的验证标准：
        - accumulation(吸筹) → 期望上涨
        - washout(洗盘) → 期望V型反转
        - markup(拉升) → 期望继续上涨
        - distribution(出货) → 期望下跌
        - false_breakout(诱多) → 期望下跌

        Args:
            pattern: 对手盘模式
            stage: 操作阶段
            future_price_data: 未来价格数据

        Returns:
            是否正确
        """
        if len(future_price_data) < 2:
            return False

        # 计算价格变化
        price_change_pct = (
            future_price_data.iloc[-1]["close"] / future_price_data.iloc[0]["close"] - 1
        ) * 100

        # 验证规则
        if pattern == "accumulation":
            # 吸筹：后期应该上涨
            if stage in ["mid_to_late", "late"]:
                return price_change_pct > 3  # 涨幅>3%
            else:
                return price_change_pct > 0  # 至少不跌

        elif pattern == "washout":
            # 洗盘：应该反弹
            return price_change_pct > 2  # 涨幅>2%

        elif pattern == "markup":
            # 拉升：初中期应继续涨，后期可能回调
            if stage in ["early", "mid"]:
                return price_change_pct > 0
            else:
                return True  # 后期不做要求

        elif pattern == "distribution":
            # 出货：应该下跌
            return price_change_pct < -2  # 跌幅>2%

        elif pattern == "false_breakout":
            # 诱多：应该下跌
            return price_change_pct < -3  # 跌幅>3%

        else:
            # unknown：无法验证
            return False

    def get_accuracy_report(
        self,
        days_back: int = 30,
    ) -> dict[str, Any]:
        """获取最近N天的准确率报告

        Args:
            days_back: 回溯天数

        Returns:
            准确率报告
        """
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days_back)

        query = {
            "validation_date": {
                "$gte": start_date.strftime("%Y-%m-%d"),
                "$lte": end_date.strftime("%Y-%m-%d"),
            },
        }

        validations = list(self.accuracy_collection.find(query))

        if not validations:
            return {
                "period": f"最近{days_back}天",
                "total": 0,
                "accuracy": 0.0,
                "by_pattern": {},
            }

        # 统计
        total = len(validations)
        correct = sum(1 for v in validations if v["prediction_correct"])

        by_pattern: dict[str, dict[str, int | float]] = {}
        for v in validations:
            pattern = v["pattern"]
            if pattern not in by_pattern:
                by_pattern[pattern] = {"correct": 0, "total": 0}

            by_pattern[pattern]["total"] += 1
            if v["prediction_correct"]:
                by_pattern[pattern]["correct"] += 1

        # 计算准确率
        for pattern in by_pattern:
            p_total = by_pattern[pattern]["total"]
            if p_total > 0:
                by_pattern[pattern]["accuracy"] = by_pattern[pattern]["correct"] / p_total

        report = {
            "period": f"最近{days_back}天",
            "total": total,
            "correct": correct,
            "accuracy": correct / total if total > 0 else 0.0,
            "by_pattern": by_pattern,
            "latest_validations": validations[-10:],  # 最近10条
        }

        return report
