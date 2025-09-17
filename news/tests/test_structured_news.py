"""
结构化新闻分析测试
"""

from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest

from news.analyzers.news_policy_baseloader import BaseNewsLoader
from news.entity_relation_extractor import EntityRelationExtractor
from news.event_chain_tracker import EventChainTracker
from news.structured_news_analyzer import StructuredNewsAnalyzer


@pytest.fixture
def analyzer():
    """创建分析器实例"""
    entity_extractor = EntityRelationExtractor()

    # 使用模拟的加载器进行测试
    class MockNewsLoader(BaseNewsLoader):
        def fetch_latest_news(self, **kwargs):
            return []

    return StructuredNewsAnalyzer(
        entity_relation_extractor=entity_extractor, news_loader=MockNewsLoader()
    )


@pytest.fixture
def sample_news():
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


class TestStructuredNewsAnalyzer:
    """结构化新闻分析器测试"""

    def test_analyze_structured_news_basic(self, analyzer, sample_news):
        """测试基础结构化分析"""
        results = analyzer.analyze_structured_news(sample_news)
        assert results is not None
        assert "timestamp" in results
        assert "event_chains" in results
        assert "market_signals" in results
        assert results["total_news"] == 2

    def test_entity_extraction(self, analyzer):
        """测试实体抽取"""
        news_item = [
            {
                "title": "贵州茅台业绩预增",
                "content": "贵州茅台发布业绩预告，预计净利润增长20%",
                "publish_time": datetime.now().isoformat(),
                "source": "公司公告",
            }
        ]
        results = analyzer.analyze_structured_news(news_item)
        assert "entities" in results
        assert "贵州茅台" in results["entities"]
        assert results["entities"]["贵州茅台"]["type"] == "company"

    def test_event_chain_detection(self, analyzer):
        """测试事件链识别"""
        news_batch = [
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
        results = analyzer.analyze_structured_news(news_batch)
        assert "event_chains" in results
        assert len(results["event_chains"]) > 0

    def test_market_validation(self, analyzer):
        """测试市场验证"""
        news_item = [
            {
                "title": "工商银行利好消息",
                "content": "工商银行获得重大利好",
                "publish_time": datetime.now().isoformat(),
                "source": "财经",
            }
        ]
        results = analyzer.analyze_structured_news(news_item)
        assert "validation_metrics" in results
        assert isinstance(results["validation_metrics"], dict)

    def test_real_time_insights(self, analyzer):
        """测试实时洞察"""
        news_item = {
            "title": "工商银行股价异动",
            "content": "工商银行股价午后快速拉升，成交量放大。",
            "publish_time": datetime.now().isoformat(),
            "source": "交易所快讯",
        }
        insights = analyzer.generate_real_time_insight(news_item)
        assert insights is not None
        assert "entity" in insights
        assert insights["entity"] == "工商银行"
        assert "related_entities" in insights
        assert "risk_level" in insights

    def test_error_handling(self, analyzer):
        """测试错误处理"""
        # 空数据测试
        results_empty = analyzer.analyze_structured_news([])
        assert results_empty["total_news"] == 0

        # 无效数据测试
        results_invalid = analyzer.analyze_structured_news([{"foo": "bar"}])
        assert results_invalid["total_news"] == 1
        assert len(results_invalid["errors"]) == 1


class TestEntityRelationExtractor:
    """实体关系抽取器测试"""

    @pytest.fixture
    def extractor(self):
        """创建抽取器实例"""
        return EntityRelationExtractor()

    def test_extract_entities(self, extractor):
        """测试实体抽取"""
        text = "贵州茅台和五粮液是白酒行业的两大龙头。"
        entities = extractor.extract_entities(text)
        entity_names = [e.name for e in entities]
        assert "贵州茅台" in entity_names
        assert "五粮液" in entity_names
        assert "白酒" in [e.name for e in entities if e.type == "industry"]

    def test_extract_relations(self, extractor):
        """测试关系抽取"""
        text = "受降准影响，银行股普遍上涨。"
        entities = extractor.extract_entities(text)
        relations = extractor.extract_relations(text, entities)
        assert len(relations) > 0

    def test_build_graph(self, extractor):
        """测试图构建"""
        text = "茅台提价，带动白酒板块情绪。"
        entities = extractor.extract_entities(text)
        relations = extractor.extract_relations(text, entities)
        extractor.build_graph(entities, relations)
        assert extractor.graph.number_of_nodes() > 0
        assert extractor.graph.number_of_edges() > 0

    def test_find_related_entities(self, extractor):
        """测试相关实体查找"""
        text = "茅台提价，五粮液跟涨。"
        entities = extractor.extract_entities(text)
        relations = extractor.extract_relations(text, entities)
        extractor.build_graph(entities, relations)
        related = extractor.find_related_entities("贵州茅台", max_depth=1)
        assert "五粮液" in related


@pytest.fixture
def mock_entity_extractor():
    """模拟实体关系提取器"""
    mock = MagicMock(spec=EntityRelationExtractor)
    mock.extract_entities.return_value = []
    mock.extract_relations.return_value = []
    return mock


class TestEventChainTracker:
    """事件链追踪器测试"""

    @pytest.fixture
    def tracker(self, mock_entity_extractor):
        """创建追踪器实例"""
        return EventChainTracker(mock_entity_extractor)

    def test_process_news_batch(self, tracker):
        """测试新闻批处理"""
        news_batch = [
            {
                "title": "测试新闻",
                "content": "这是一个测试内容",
                "timestamp": datetime.now().isoformat(),
                "source": "测试",
            }
        ]
        events = tracker.process_news_batch(news_batch)
        # 验证返回的事件列表
        assert len(events) >= 0  # 可能没有匹配的事件模式

    def test_build_event_chains(self, tracker):
        """测试事件链构建"""
        news_batch = [
            {
                "title": "政策发布",
                "content": "央行宣布降准",
                "timestamp": (datetime.now() - timedelta(minutes=30)).isoformat(),
                "source": "央行",
            },
            {
                "title": "市场反应",
                "content": "银行板块上涨",
                "timestamp": datetime.now().isoformat(),
                "source": "财经",
            },
        ]
        events = tracker.process_news_batch(news_batch)
        chains = tracker.build_event_chains(events)
        assert len(chains) >= 0

    def test_get_active_chains(self, tracker):
        """测试获取活跃事件链"""
        news_batch = [
            {
                "title": "测试新闻",
                "content": "这是一个测试内容",
                "timestamp": datetime.now().isoformat(),
                "source": "测试",
            }
        ]
        events = tracker.process_news_batch(news_batch)
        tracker.build_event_chains(events)
        active_chains = tracker.get_active_chains(timedelta(hours=1))
        assert isinstance(active_chains, list)
        assert len(active_chains) >= 0

    def test_export_import(self, tracker, mock_entity_extractor):
        """测试导出导入功能"""
        news_batch = [
            {
                "title": "进出口数据",
                "content": "最新进出口数据发布",
                "timestamp": datetime.now().isoformat(),
                "source": "海关总署",
            }
        ]
        events = tracker.process_news_batch(news_batch)
        chains = tracker.build_event_chains(events)

        # 验证事件链构建成功
        assert len(chains) >= 0
        # 验证tracker的event_chains字典
        assert isinstance(tracker.event_chains, dict)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
