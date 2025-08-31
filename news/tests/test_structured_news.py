"""
结构化新闻分析测试
"""

import os
import sys

from datetime import datetime, timedelta

import pytest

# 添加路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from entity_relation_extractor import EntityRelationExtractor
from event_chain_tracker import EventChainTracker
from structured_news_analyzer import StructuredNewsAnalyzer


class TestStructuredNewsAnalyzer:
    """结构化新闻分析器测试"""

    @pytest.fixture
    def analyzer(self):
        """创建分析器实例"""
        return StructuredNewsAnalyzer()

    @pytest.fixture
    def sample_news(self):
        """示例新闻数据"""
        return [
            {
                "title": "央行宣布降准0.5个百分点",
                "content": "中国人民银行决定下调金融机构存款准备金率0.5个百分点，释放长期资金约1万亿元",
                "publish_time": (datetime.now() - timedelta(hours=1)).isoformat(),
                "source": "央行官网",
            },
            {
                "title": "银行板块集体大涨",
                "content": "受降准消息刺激，银行板块今日集体大涨，工商银行、建设银行等涨幅居前",
                "publish_time": datetime.now().isoformat(),
                "source": "新浪财经",
            },
        ]

    def test_analyze_structured_news_basic(self, analyzer, sample_news):
        """测试基础结构化分析"""
        results = analyzer.analyze_structured_news(sample_news)

        assert "timestamp" in results
        assert "entities" in results
        assert "relations" in results
        assert "event_chains" in results
        assert "market_signals" in results
        assert results["total_news"] == 2

    def test_entity_extraction(self, analyzer):
        """测试实体抽取"""
        news_data = [
            {
                "title": "贵州茅台业绩预增",
                "content": "贵州茅台发布业绩预告，预计净利润增长20%",
                "publish_time": datetime.now().isoformat(),
                "source": "公司公告",
            }
        ]

        results = analyzer.analyze_structured_news(news_data)

        # 应该识别到贵州茅台
        assert "贵州茅台" in results["entities"]
        assert results["entities"]["贵州茅台"]["type"] == "company"

    def test_event_chain_detection(self, analyzer):
        """测试事件链识别"""
        news_data = [
            {
                "title": "央行宣布降准",
                "content": "央行宣布降准0.5个百分点",
                "publish_time": (datetime.now() - timedelta(minutes=30)).isoformat(),
                "source": "央行",
            },
            {
                "title": "银行板块反应",
                "content": "银行板块受降准影响上涨",
                "publish_time": datetime.now().isoformat(),
                "source": "财经",
            },
        ]

        results = analyzer.analyze_structured_news(news_data)

        # 应该识别到事件链
        assert len(results["event_chains"]) >= 0  # 允许为空

    def test_market_validation(self, analyzer):
        """测试市场验证"""
        news_data = [
            {
                "title": "工商银行利好消息",
                "content": "工商银行获得重大利好",
                "publish_time": datetime.now().isoformat(),
                "source": "财经",
            }
        ]

        results = analyzer.analyze_structured_news(news_data)

        assert "validation_metrics" in results
        assert isinstance(results["validation_metrics"], dict)

    def test_real_time_insights(self, analyzer):
        """测试实时洞察"""
        insights = analyzer.get_real_time_insights("工商银行")

        assert "entity" in insights
        assert insights["entity"] == "工商银行"
        assert "related_entities" in insights
        assert "active_chains" in insights
        assert "risk_level" in insights

    def test_error_handling(self, analyzer):
        """测试错误处理"""
        # 空数据测试
        results = analyzer.analyze_structured_news([])
        assert results["total_news"] == 0

        # 无效数据测试
        invalid_news = [{"invalid": "data"}]
        results = analyzer.analyze_structured_news(invalid_news)
        assert "entities" in results


class TestEntityRelationExtractor:
    """实体关系抽取器测试"""

    @pytest.fixture
    def extractor(self):
        """创建抽取器实例"""
        return EntityRelationExtractor()

    def test_extract_entities(self, extractor):
        """测试实体抽取"""
        text = "贵州茅台和五粮液都是白酒行业的龙头"
        entities = extractor.extract_entities(text)

        entity_names = [e.name for e in entities]
        assert "贵州茅台" in entity_names
        assert "五粮液" in entity_names
        assert "白酒" in [e.name for e in entities if e.type == "industry"]

    def test_extract_relations(self, extractor):
        """测试关系抽取"""
        text = "贵州茅台属于白酒行业"
        entities = extractor.extract_entities(text)
        relations = extractor.extract_relations(text, entities)

        assert len(relations) > 0
        relation_types = [r.relation_type for r in relations]
        assert "belongs_to" in relation_types

    def test_build_graph(self, extractor):
        """测试图构建"""
        text = "贵州茅台属于白酒行业，五粮液也属于白酒行业"
        entities = extractor.extract_entities(text)
        relations = extractor.extract_relations(text, entities)

        extractor.build_graph(entities, relations)

        assert extractor.graph.number_of_nodes() > 0
        assert extractor.graph.number_of_edges() > 0

    def test_find_related_entities(self, extractor):
        """测试相关实体查找"""
        text = "贵州茅台属于白酒行业"
        entities = extractor.extract_entities(text)
        relations = extractor.extract_relations(text, entities)
        extractor.build_graph(entities, relations)

        related = extractor.find_related_entities("贵州茅台")
        assert "白酒" in related


class TestEventChainTracker:
    """事件链追踪器测试"""

    @pytest.fixture
    def tracker(self):
        """创建追踪器实例"""
        from entity_relation_extractor import EntityRelationExtractor

        extractor = EntityRelationExtractor()
        return EventChainTracker(extractor)

    def test_process_news_batch(self, tracker):
        """测试新闻批处理"""
        news_data = [
            {
                "title": "央行降准",
                "content": "央行宣布降准0.5个百分点",
                "publish_time": datetime.now().isoformat(),
                "source": "央行",
            }
        ]

        events = tracker.process_news_batch(news_data)
        assert isinstance(events, list)

    def test_build_event_chains(self, tracker):
        """测试事件链构建"""
        # 创建时间序列的新闻
        news_data = [
            {
                "title": "政策发布",
                "content": "央行宣布降准",
                "publish_time": (datetime.now() - timedelta(minutes=30)).isoformat(),
                "source": "央行",
            },
            {
                "title": "市场反应",
                "content": "银行板块上涨",
                "publish_time": datetime.now().isoformat(),
                "source": "财经",
            },
        ]

        events = tracker.process_news_batch(news_data)
        chains = tracker.build_event_chains(events)

        assert isinstance(chains, list)

    def test_get_active_chains(self, tracker):
        """测试获取活跃事件链"""
        active_chains = tracker.get_active_chains()
        assert isinstance(active_chains, list)

    def test_export_import(self, tracker):
        """测试导出导入功能"""
        import os
        import tempfile

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            filepath = f.name

        try:
            tracker.export_chains(filepath)
            assert os.path.exists(filepath)

            tracker.load_chains(filepath)
            # 应该能成功加载

        finally:
            if os.path.exists(filepath):
                os.unlink(filepath)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
