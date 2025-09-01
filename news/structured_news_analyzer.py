"""
结构化新闻分析器
集成实体关系抽取和事件链追踪功能，增强新闻政策分析系统
"""

import json
import logging

from datetime import datetime
from typing import Dict, List

from .analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from .entity_relation_extractor import EntityRelationExtractor
from .event_chain_tracker import EventChainTracker

# 配置日志
logger = logging.getLogger(__name__)


class StructuredNewsAnalyzer:
    """结构化新闻分析器"""

    def __init__(self):
        self.entity_extractor = EntityRelationExtractor()
        self.event_tracker = EventChainTracker(self.entity_extractor)
        self.policy_analyzer = NewsPolicyAnalyzer()

        # 配置参数
        self.config = {
            "enable_entity_extraction": True,
            "enable_event_chaining": True,
            "enable_market_validation": True,
            "max_chain_age_hours": 2,
            "min_impact_score": 0.3,
            "entity_relation_weight": 0.3,
            "event_chain_weight": 0.2,
        }

    def analyze_structured_news(self, news_data: List[Dict]) -> Dict:
        """分析结构化新闻数据"""
        results = {
            "timestamp": datetime.now().isoformat(),
            "total_news": len(news_data),
            "entities": {},
            "relations": [],
            "event_chains": [],
            "market_signals": [],
            "validation_metrics": {},
        }

        try:
            # 1. 基础新闻分析
            base_analysis = self.policy_analyzer.analyze_news_batch(news_data)

            # 2. 实体关系抽取
            if self.config["enable_entity_extraction"]:
                entity_results = self._extract_entities_and_relations(news_data)
                results["entities"] = entity_results["entities"]
                results["relations"] = entity_results["relations"]

            # 3. 事件链追踪
            if self.config["enable_event_chaining"]:
                chain_results = self._track_event_chains(news_data)
                results["event_chains"] = chain_results["chains"]

            # 4. 市场验证
            if self.config["enable_market_validation"]:
                validation_results = self._validate_market_impact(news_data, results)
                results["validation_metrics"] = validation_results

            # 5. 综合信号生成
            combined_signals = self._generate_combined_signals(base_analysis, results)
            results["market_signals"] = combined_signals

            return results

        except Exception as e:
            logger.error(f"结构化新闻分析失败: {e!s}")
            return self._fallback_analysis(news_data)

    def _extract_entities_and_relations(self, news_data: List[Dict]) -> Dict:
        """抽取实体和关系"""
        entities = {}
        relations = []

        for news in news_data:
            content = news.get("title", "") + " " + news.get("content", "")
            timestamp = datetime.fromisoformat(news.get("publish_time", datetime.now().isoformat()))

            # 抽取实体
            extracted_entities = self.entity_extractor.extract_entities(content, timestamp)
            for entity in extracted_entities:
                if entity.name not in entities:
                    entities[entity.name] = {
                        "type": entity.type,
                        "aliases": entity.aliases,
                        "first_seen": timestamp.isoformat(),
                        "mentions": 0,
                        "sentiment_scores": [],
                    }

                entities[entity.name]["mentions"] += 1
                sentiment = self._calculate_entity_sentiment(content, entity.name)
                entities[entity.name]["sentiment_scores"].append(sentiment)

            # 抽取关系
            extracted_relations = self.entity_extractor.extract_relations(content, extracted_entities, timestamp)
            for relation in extracted_relations:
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
        for _entity_name, entity_data in entities.items():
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

    def _track_event_chains(self, news_data: List[Dict]) -> Dict:
        """追踪事件链"""
        # 处理新闻为事件
        events = self.event_tracker.process_news_batch(news_data)

        # 构建事件链
        chains = self.event_tracker.build_event_chains(events)

        # 过滤低质量链
        filtered_chains = [chain for chain in chains if chain.impact_strength >= self.config["min_impact_score"]]

        # 转换为可序列化格式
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
            "avg_impact_strength": sum(c.impact_strength for c in filtered_chains) / len(filtered_chains)
            if filtered_chains
            else 0,
        }

    def _validate_market_impact(self, news_data: List[Dict], analysis_results: Dict) -> Dict:
        """验证市场影响"""
        validation_metrics = {
            "entity_accuracy": 0.0,
            "chain_relevance": 0.0,
            "prediction_accuracy": 0.0,
            "coverage": 0.0,
        }

        try:
            # 实体识别准确率
            if analysis_results["entities"]:
                # 简单验证：检查实体是否在已知股票池中
                known_companies = {
                    "贵州茅台",
                    "五粮液",
                    "宁德时代",
                    "比亚迪",
                    "恒瑞医药",
                    "药明康德",
                    "中信证券",
                    "工商银行",
                    "建设银行",
                    "农业银行",
                }

                recognized_entities = set(analysis_results["entities"].keys())
                matched_entities = recognized_entities & known_companies

                validation_metrics["entity_accuracy"] = len(matched_entities) / len(known_companies)

            # 事件链覆盖率
            if analysis_results["event_chains"]:
                total_entities = len(analysis_results["entities"])
                chained_entities = set()

                for chain in analysis_results["event_chains"]:
                    chained_entities.update(chain["entities"])

                validation_metrics["chain_relevance"] = len(chained_entities) / max(total_entities, 1)

            # 预测准确率（基于历史模式）
            if analysis_results["event_chains"]:
                # 计算事件链的预测成功率
                successful_predictions = 0
                total_predictions = 0

                for chain in analysis_results["event_chains"]:
                    if len(chain["events"]) >= 2:
                        # 简单验证：检查事件链是否按预期发展
                        event_types = [e["type"] for e in chain["events"]]
                        expected_sequence = ["policy_release", "market_reaction", "company_response"]

                        if any(et in event_types for et in expected_sequence):
                            successful_predictions += 1
                        total_predictions += 1

                if total_predictions > 0:
                    validation_metrics["prediction_accuracy"] = successful_predictions / total_predictions

            # 整体覆盖率
            news_with_entities = sum(
                1 for news in news_data if any(entity in str(news) for entity in analysis_results["entities"])
            )
            validation_metrics["coverage"] = news_with_entities / len(news_data) if news_data else 0

        except Exception as e:
            logger.warning(f"市场验证计算失败: {e!s}")

        return validation_metrics

    def _generate_combined_signals(self, base_analysis: Dict, structured_results: Dict) -> List[Dict]:
        """生成综合信号"""
        signals = []

        # 基于实体关系的信号
        for entity_name, entity_data in structured_results["entities"].items():
            if entity_data["type"] == "company" and abs(entity_data.get("avg_sentiment", 0)) > 0.3:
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
        for chain in structured_results["event_chains"]:
            if chain["impact_strength"] > 0.5:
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

        # 结合基础分析
        for signal in signals:
            if "base_score" in base_analysis:
                signal["combined_score"] = base_analysis["base_score"] * 0.7 + signal.get("confidence", 0.5) * 0.3

        return sorted(signals, key=lambda x: x.get("confidence", 0), reverse=True)

    def _calculate_entity_sentiment(self, text: str, entity_name: str) -> float:
        """计算实体相关情感"""
        # 简单的实体情感计算
        positive_words = ["利好", "上涨", "大涨", "涨停", "突破", "受益", "增长", "提升"]
        negative_words = ["利空", "下跌", "大跌", "跌停", "破位", "受损", "减少", "下降"]

        # 查找实体附近的情感词
        entity_pos = text.find(entity_name)
        if entity_pos == -1:
            return 0.0

        # 在实体前后100字符范围内查找情感词
        context_start = max(0, entity_pos - 50)
        context_end = min(len(text), entity_pos + len(entity_name) + 50)
        context = text[context_start:context_end]

        positive_count = sum(1 for word in positive_words if word in context)
        negative_count = sum(1 for word in negative_words if word in context)

        total = positive_count + negative_count
        if total == 0:
            return 0.0

        return (positive_count - negative_count) / total

    def _fallback_analysis(self, news_data: List[Dict]) -> Dict:
        """降级分析"""
        return {
            "timestamp": datetime.now().isoformat(),
            "total_news": len(news_data),
            "entities": {},
            "relations": [],
            "event_chains": [],
            "market_signals": [],
            "validation_metrics": {},
            "error": "结构化分析失败，使用基础分析",
        }

    def get_real_time_insights(self, entity_name: str) -> Dict:
        """获取实体实时洞察"""
        insights = {
            "entity": entity_name,
            "timestamp": datetime.now().isoformat(),
            "related_entities": [],
            "active_chains": [],
            "sentiment_trend": 0.0,
            "risk_level": "low",
        }

        try:
            # 查找相关实体
            related = self.entity_extractor.find_related_entities(entity_name)
            insights["related_entities"] = related[:10]  # 限制返回数量

            # 获取活跃事件链
            active_chains = self.event_tracker.get_active_chains()
            entity_chains = [c for c in active_chains if entity_name in c.entities]

            insights["active_chains"] = [
                {
                    "id": chain.id,
                    "type": chain.root_event.type,
                    "impact_strength": chain.impact_strength,
                    "duration_minutes": chain.duration.total_seconds() / 60,
                }
                for chain in entity_chains[:5]
            ]

            # 计算风险等级
            if entity_chains:
                max_impact = max(c.impact_strength for c in entity_chains)
                if max_impact > 0.8:
                    insights["risk_level"] = "high"
                elif max_impact > 0.5:
                    insights["risk_level"] = "medium"
                else:
                    insights["risk_level"] = "low"

        except Exception as e:
            logger.warning(f"获取实时洞察失败: {e!s}")

        return insights

    def save_state(self, filepath: str):
        """保存分析器状态"""
        state = {"config": self.config, "timestamp": datetime.now().isoformat()}

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)

    def load_state(self, filepath: str):
        """加载分析器状态"""
        try:
            with open(filepath, encoding="utf-8") as f:
                state = json.load(f)
                self.config.update(state.get("config", {}))
        except FileNotFoundError:
            logger.warning(f"状态文件 {filepath} 不存在，使用默认配置")


# 使用示例
if __name__ == "__main__":
    analyzer = StructuredNewsAnalyzer()

    # 示例新闻数据
    sample_news = [
        {
            "title": "央行宣布降准0.5个百分点，释放长期资金约1万亿元",
            "content": "中国人民银行决定于2024年1月15日下调金融机构存款准备金率0.5个百分点，预计将释放长期资金约1万亿元，利好银行板块。",
            "publish_time": "2024-01-15T09:00:00",
            "source": "央行官网",
        },
        {
            "title": "工商银行回应降准：将改善银行盈利能力",
            "content": "工商银行表示，央行降准有助于降低银行资金成本，改善盈利能力，对银行业构成实质性利好。",
            "publish_time": "2024-01-15T10:30:00",
            "source": "工商银行公告",
        },
    ]

    # 分析新闻
    results = analyzer.analyze_structured_news(sample_news)

    print("结构化新闻分析结果:")
    print(f"识别实体: {results['entity_count']} 个")
    print(f"识别关系: {results['relation_count']} 条")
    print(f"事件链: {len(results['event_chains'])} 条")
    print(f"市场信号: {len(results['market_signals'])} 个")

    # 保存结果
    with open("trad_data/news/structured_analysis.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
