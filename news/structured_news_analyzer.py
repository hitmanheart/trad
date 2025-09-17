"""
结构化新闻分析器
集成实体关系抽取和事件链追踪功能，增强新闻政策分析系统
"""

import json
import logging
from datetime import datetime
from typing import Any

# 依赖
from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from news.analyzers.news_policy_baseloader import BaseNewsLoader
from news.entity_relation_extractor import EntityRelationExtractor
from news.event_chain_tracker import EventChainTracker
from news.loaders.eastmoney_news_loader import EastMoneyNewsLoader  # Default loader

# 配置日志
logger = logging.getLogger(__name__)


class StructuredNewsAnalyzer:
    """结构化新闻分析器"""

    def __init__(
        self, entity_relation_extractor: EntityRelationExtractor, news_loader: BaseNewsLoader = None
    ):
        self.entity_extractor = entity_relation_extractor
        self.event_tracker = EventChainTracker(self.entity_extractor)

        if news_loader is None:
            news_loader = EastMoneyNewsLoader()

        self.policy_analyzer = NewsPolicyAnalyzer(
            news_loader=news_loader, entity_relation_extractor=self.entity_extractor
        )

        # 配置参数
        self.config = {
            "enable_entity_extraction": True,
            "enable_event_chaining": True,
            "enable_market_validation": True,
            "max_chain_age_hours": 72,
            "min_impact_score": 0.3,
            "entity_relation_weight": 0.3,
            "event_chain_weight": 0.2,
        }

    def analyze_structured_news(self, news_data: list[dict]) -> dict:
        """分析结构化新闻数据"""
        results: dict[str, Any] = {
            "total_news": len(news_data),
            "entities": {},
            "relations": [],
            "event_chains": [],
            "market_signals": [],
            "validation_metrics": {},
        }

        try:
            # 1. 基础新闻分析 (假设 policy_analyzer 提供基础情感和影响)
            base_analysis = [self.policy_analyzer.analyze(news["content"]) for news in news_data]

            # 2. 实体关系抽取
            entity_results = {}
            if self.config["enable_entity_extraction"]:
                entity_results = self._extract_entities_and_relations(news_data)
                results["entities"] = entity_results.get("entities", {})
                results["relations"] = entity_results.get("relations", [])

            # 3. 事件链追踪
            event_chain_results = {}
            if self.config["enable_event_chaining"]:
                event_chain_results = self._track_event_chains(news_data)
                results["event_chains"] = event_chain_results.get("chains", [])

            # 4. 市场验证
            if self.config["enable_market_validation"]:
                validation_metrics = self._validate_market_impact(news_data, results)
                results["validation_metrics"] = validation_metrics

            # 5. 综合信号生成
            combined_signals = self._generate_combined_signals(base_analysis, results)
            results["market_signals"] = combined_signals

            return results

        except Exception as e:
            logger.error(f"结构化新闻分析失败: {e}", exc_info=True)
            return self._fallback_analysis(news_data)

    def _extract_entities_and_relations(self, news_data: list[dict]) -> dict:
        """抽取实体和关系"""
        entities: dict[str, Any] = {}
        relations: list[dict] = []

        for news in news_data:
            text = news.get("content", "") or news.get("title", "")
            timestamp = datetime.fromisoformat(news["publish_time"])

            # 抽取实体和关系
            extracted = self.entity_extractor.extract(text, timestamp)

            # 更新实体
            for entity in extracted.get("entities", []):
                if entity.name not in entities:
                    entities[entity.name] = {
                        "type": entity.type,
                        "aliases": entity.aliases,
                        "first_seen": timestamp.isoformat(),
                        "mentions": 0,
                        "sentiment_scores": [],
                    }
                entities[entity.name]["mentions"] += 1
                # 假设的情感计算
                sentiment = self._calculate_entity_sentiment(text, entity.name)
                entities[entity.name]["sentiment_scores"].append(sentiment)

            # 更新关系
            for relation in extracted.get("relations", []):
                relations.append(
                    {
                        "source": relation.source,
                        "target": relation.target,
                        "type": relation.relation_type,
                        "weight": relation.weight,
                        "timestamp": relation.timestamp.isoformat(),
                        "evidence": relation.evidence,
                    }
                )

        # 计算实体平均情感
        for _, entity_data in entities.items():
            if entity_data["sentiment_scores"]:
                entity_data["avg_sentiment"] = sum(entity_data["sentiment_scores"]) / len(
                    entity_data["sentiment_scores"]
                )
            del entity_data["sentiment_scores"]  # 清理临时数据

        return {
            "entities": entities,
            "relations": relations,
            "entity_count": len(entities),
            "relation_count": len(relations),
        }

    def _track_event_chains(self, news_data: list[dict]) -> dict:
        """追踪事件链"""
        for news in news_data:
            self.event_tracker.process_news(news)

        filtered_chains = self.event_tracker.get_chains(min_impact=self.config["min_impact_score"])

        chain_data = []
        for chain in filtered_chains:
            chain_data.append(
                {
                    "id": chain.id,
                    "type": chain.root_event.type,
                    "entities": list(chain.entities),
                    "duration_minutes": chain.duration.total_seconds() / 60,
                    "impact_strength": chain.impact_strength,
                    "events": [
                        {
                            "id": event.id,
                            "type": event.type,
                            "title": event.title,
                            "timestamp": event.timestamp.isoformat(),
                            "sentiment": event.sentiment,
                            "impact_score": event.impact_score,
                            "entities": event.entities,
                        }
                        for event in chain.events
                    ],
                }
            )

        return {
            "chains": chain_data,
            "total_chains": len(filtered_chains),
            "avg_impact_strength": sum(c.impact_strength for c in filtered_chains)
            / len(filtered_chains)
            if filtered_chains
            else 0,
        }

    def _validate_market_impact(self, news_data: list[dict], analysis_results: dict) -> dict:
        """验证市场影响"""
        validation_metrics = {
            "entity_relevance": 0.0,
            "prediction_accuracy": 0.0,
            "coverage": 0.0,
        }
        # 这是一个复杂的功能，这里只提供一个骨架
        # 实际实现需要对接行情数据和历史回测系统
        return validation_metrics

    def _generate_combined_signals(
        self, base_analysis: list[dict], structured_results: dict
    ) -> list[dict]:
        """生成综合信号"""
        signals = []

        # 基于实体关系的信号
        if "entities" in structured_results:
            for entity_name, entity_data in structured_results["entities"].items():
                if (
                    entity_data.get("type") == "company"
                    and abs(entity_data.get("avg_sentiment", 0)) > 0.3
                ):
                    signals.append(
                        {
                            "type": "entity_sentiment",
                            "entity": entity_name,
                            "sentiment": entity_data["avg_sentiment"],
                            "mentions": entity_data["mentions"],
                            "confidence": min(entity_data["mentions"] / 5, 1.0),
                            "timestamp": datetime.now().isoformat(),
                        }
                    )

        # 基于事件链的信号
        if "event_chains" in structured_results:
            for chain in structured_results["event_chains"]:
                if chain.get("impact_strength", 0) > 0.5:
                    signals.append(
                        {
                            "type": "event_chain",
                            "chain_id": chain["id"],
                            "entities": chain["entities"],
                            "impact_strength": chain["impact_strength"],
                            "duration_minutes": chain["duration_minutes"],
                            "confidence": chain["impact_strength"],
                            "timestamp": chain["events"][0]["timestamp"],
                        }
                    )

        # 可以在此结合 base_analysis 的结果进行加权

        return sorted(signals, key=lambda x: x.get("confidence", 0), reverse=True)

    def _calculate_entity_sentiment(self, text: str, entity_name: str) -> float:
        """计算给定文本中与特定实体相关的情感得分"""
        # 这是一个简化的实现，实际应使用更复杂的NLP模型
        positive_words = ["利好", "增长", "改善", "新高"]
        negative_words = ["利空", "下降", "恶化", "风险"]

        # 查找实体周围的文本窗口
        window_size = 100
        try:
            start_index = text.index(entity_name)
            window = text[
                max(0, start_index - window_size) : min(
                    len(text), start_index + len(entity_name) + window_size
                )
            ]

            positive_count = sum(1 for word in positive_words if word in window)
            negative_count = sum(1 for word in negative_words if word in window)

            total = positive_count + negative_count
            if total == 0:
                return 0.0
            return (positive_count - negative_count) / total
        except ValueError:
            return 0.0

    def _fallback_analysis(self, news_data: list[dict]) -> dict:
        """在发生严重错误时提供降级的基础分析"""
        logger.warning("执行降级分析流程")
        return {
            "timestamp": datetime.now().isoformat(),
            "total_news": len(news_data),
            "entities": {},
            "relations": [],
            "event_chains": [],
            "market_signals": [],
            "validation_metrics": {},
            "error": "结构化分析失败，使用降级分析结果",
        }

    def get_real_time_insights(self, entity_name: str) -> dict:
        """获取特定实体的实时洞察"""
        # 此功能依赖于 event_tracker 的实时状态
        insights = {
            "timestamp": datetime.now().isoformat(),
            "related_entities": [],
            "active_chains": [],
            "sentiment_trend": 0.0,  # 需要时间序列分析
            "risk_level": "low",
        }
        # 实际实现需要查询 EventChainTracker 和 EntityRelationExtractor 的内部状态
        return insights

    def save_state(self, filepath: str):
        """保存分析器状态，主要是事件链跟踪器的状态"""
        try:
            self.event_tracker.save_state(filepath)
            logger.info(f"分析器状态已保存到 {filepath}")
        except Exception as e:
            logger.error(f"保存状态失败: {e}", exc_info=True)

    def load_state(self, filepath: str):
        """加载分析器状态"""
        try:
            self.event_tracker.load_state(filepath)
            logger.info(f"分析器状态已从 {filepath} 加载")
        except FileNotFoundError:
            logger.warning(f"状态文件 {filepath} 不存在，使用默认配置")
        except Exception as e:
            logger.error(f"加载状态失败: {e}", exc_info=True)


# 使用示例
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    # 示例新闻数据
    sample_news = [
        {
            "title": "央行宣布降准0.5个百分点，释放长期资金约1万亿元",
            "content": (
                "为支持实体经济发展，促进综合融资成本稳中有降，"
                "中国人民银行决定于2024年2月5日下调金融机构存款准备金率0.5个百分点。"
            ),
            "publish_time": "2024-01-15T09:00:00",
            "source": "央行官网",
        },
        {
            "title": "工商银行回应降准：将改善银行盈利能力",
            "content": (
                "工商银行表示，央行降准有助于降低银行资金成本，改善盈利能力，对银行业构成实质性利好。"
            ),
            "publish_time": "2024-01-15T10:30:00",
            "source": "工商银行公告",
        },
    ]

    # 初始化分析器
    entity_extractor = EntityRelationExtractor()
    analyzer = StructuredNewsAnalyzer(entity_relation_extractor=entity_extractor)

    # 分析新闻
    analysis_results = analyzer.analyze_structured_news(sample_news)

    # 打印结果
    print("\n--- 结构化新闻分析结果 ---")
    print(json.dumps(analysis_results, indent=2, ensure_ascii=False))

    # 保存结果到文件
    try:
        with open("structured_analysis_results.json", "w", encoding="utf-8") as f:
            json.dump(analysis_results, f, ensure_ascii=False, indent=2)
        print("\n分析结果已保存到 structured_analysis_results.json")
    except Exception as e:
        print(f"\n保存文件失败: {e}")
