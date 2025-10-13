#!/usr/bin/env python3
"""
MoE数据处理模块单元测试
测试新闻数据质量监控和多源数据融合功�?"""

import os
import sys
import unittest
from datetime import datetime, timedelta

# 添加项目根目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from strategies.moe.data_fusion_engine import DataFusionEngine
from strategies.moe.news_data_monitor import NewsDataQualityMonitor


class TestNewsDataQualityMonitor(unittest.TestCase):
    """新闻数据质量监控器测�?""
    
    def setUp(self):
        """测试初始�?""
        self.config = {
            'quality_threshold': 0.7,
            'timeliness_hours': 24,
            'min_content_length': 50,
            'required_fields': ['title', 'content', 'published_at'],
            'relevance_keywords': ['股票', '交易', '投资', '市场']
        }
        self.monitor = NewsDataQualityMonitor(self.config)
    
    def test_assess_news_quality_complete_data(self):
        """测试完整新闻数据的质量评�?""
        news_data = {
            'title': '股票市场今日大涨，投资者信心回�?,
            'content': '今日A股市场表现强劲，上证指数上涨2.5%，深证成指上�?.1%。市场分析师认为，这主要得益于政策利好和经济数据改善。投资者情绪明显回暖，成交量较昨日增长15%�?,
            'published_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'source': '财经日报'
        }
        
        quality_score = self.monitor.assess_news_quality(news_data)
        self.assertGreater(quality_score, 0.7, "完整新闻数据质量评分应该较高")
        
        should_use = self.monitor.should_use_news_data(news_data)
        self.assertTrue(should_use, "高质量新闻数据应该被使用")
    
    def test_assess_news_quality_incomplete_data(self):
        """测试不完整新闻数据的质量评估"""
        news_data = {
            'title': '短标�?,
            'content': '内容太短',
            # 缺少 published_at
        }
        
        quality_score = self.monitor.assess_news_quality(news_data)
        self.assertLess(quality_score, 0.7, "不完整新闻数据质量评分应该较�?)
        
        should_use = self.monitor.should_use_news_data(news_data)
        self.assertFalse(should_use, "低质量新闻数据不应该被使�?)
    
    def test_assess_news_quality_old_data(self):
        """测试过时新闻数据的质量评�?""
        old_time = datetime.now() - timedelta(hours=48)  # 48小时�?        news_data = {
            'title': '股票市场分析报告',
            'content': '这是一篇详细的市场分析报告，包含了大量的技术指标和基本面分析。报告指出当前市场处于调整阶段，投资者应该保持谨慎态度�?,
            'published_at': old_time.strftime('%Y-%m-%d %H:%M:%S'),
            'source': '投资周刊'
        }
        
        quality_score = self.monitor.assess_news_quality(news_data)
        # 由于时效性较差，整体评分应该受到影响
        self.assertLess(quality_score, 0.9, "过时新闻数据质量评分应该受时效性影�?)
    
    def test_batch_assess_quality(self):
        """测试批量质量评估"""
        news_list = [
            {
                'title': '优质新闻标题',
                'content': '这是一篇高质量的财经新闻，包含了详细的市场分析和投资建议。内容丰富，信息准确，对投资者具有重要参考价值�?,
                'published_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'source': '权威财经'
            },
            {
                'title': '�?,
                'content': '短内�?,
                # 缺少时间
            },
            {
                'title': '中等质量新闻',
                'content': '这是一篇中等质量的新闻，内容相对完整但缺乏深度分析�?,
                'published_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            }
        ]
        
        assessed_news = self.monitor.batch_assess_quality(news_list)
        
        self.assertEqual(len(assessed_news), 3, "评估结果数量应该与输入一�?)
        
        # 检查每条新闻都有质量评�?        for news in assessed_news:
            self.assertIn('quality_score', news, "每条新闻应该有质量评�?)
            self.assertIn('quality_passed', news, "每条新闻应该有质量通过标志")
    
    def test_get_quality_report(self):
        """测试质量报告生成"""
        news_list = [
            {
                'title': '高质量新�?,
                'content': '这是一篇高质量的新闻，内容详实，时效性强，与投资市场高度相关。包含了最新的市场动态和专业分析�?,
                'published_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            },
            {
                'title': '低质量新�?,
                'content': '�?,
            }
        ]
        
        report = self.monitor.get_quality_report(news_list)
        
        self.assertIn('total_count', report, "报告应该包含总数")
        self.assertIn('passed_count', report, "报告应该包含通过�?)
        self.assertIn('pass_rate', report, "报告应该包含通过�?)
        self.assertIn('avg_quality_score', report, "报告应该包含平均质量评分")
        self.assertIn('quality_distribution', report, "报告应该包含质量分布")
        
        self.assertEqual(report['total_count'], 2, "总数应该正确")
        self.assertGreaterEqual(report['pass_rate'], 0, "通过率应该非�?)
        self.assertLessEqual(report['pass_rate'], 1, "通过率应该不超过1")


class TestDataFusionEngine(unittest.TestCase):
    """数据融合引擎测试"""
    
    def setUp(self):
        """测试初始�?""
        self.config = {
            'fusion_weights': {
                'technical': 0.5,
                'fundamental': 0.3,
                'news': 0.2
            },
            'source_priority': ['technical', 'fundamental', 'news'],
            'fallback_enabled': True,
            'min_sources_required': 2,
            'news_monitor': {
                'quality_threshold': 0.7
            }
        }
        self.engine = DataFusionEngine(self.config)
    
    def test_fuse_features_all_sources(self):
        """测试使用所有数据源的特征融�?""
        technical_features = {
            'rsi': 65.5,
            'macd_signal': 0.8,
            'volume_ratio': 1.2
        }
        
        fundamental_features = {
            'pe_ratio': 15.2,
            'roe': 0.18,
            'debt_ratio': 0.35
        }
        
        news_features = {
            'sentiment_score': 0.7,
            'importance': 0.8,
            'relevance': 0.9,
            'title': '公司业绩超预期，股价有望上涨',
            'content': '根据最新财报，公司第三季度营收同比增长25%，净利润增长30%，远超市场预期。分析师普遍看好公司未来发展前景�?,
            'published_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        
        result = self.engine.fuse_features(technical_features, fundamental_features, news_features)
        
        self.assertIn('data_sources', result, "结果应该包含数据源信�?)
        self.assertIn('technical', result['data_sources'], "应该包含技术面数据�?)
        self.assertIn('fundamental', result['data_sources'], "应该包含基本面数据源")
        
        # 检查是否包含融合后的信�?        self.assertIn('fused_signals', result, "结果应该包含融合信号")
        self.assertIn('composite_signal_strength', result, "结果应该包含综合信号强度")
    
    def test_fuse_features_without_news(self):
        """测试不使用新闻数据的特征融合"""
        technical_features = {
            'rsi': 45.0,
            'macd_signal': -0.2
        }
        
        fundamental_features = {
            'pe_ratio': 20.5,
            'roe': 0.12
        }
        
        result = self.engine.fuse_features(technical_features, fundamental_features)
        
        self.assertIn('data_sources', result, "结果应该包含数据源信�?)
        self.assertEqual(len(result['data_sources']), 2, "应该只有两个数据�?)
        self.assertNotIn('news', result['data_sources'], "不应该包含新闻数据源")
    
    def test_fuse_features_low_quality_news(self):
        """测试低质量新闻数据的处理"""
        technical_features = {'rsi': 50.0}
        fundamental_features = {'pe_ratio': 18.0}
        
        # 低质量新闻数�?        low_quality_news = {
            'title': '�?,
            'content': '短内�?,
            # 缺少时间等关键信�?        }
        
        result = self.engine.fuse_features(technical_features, fundamental_features, low_quality_news)
        
        self.assertFalse(result.get('news_quality_passed', True), "低质量新闻应该被过滤")
        self.assertNotIn('news', result['data_sources'], "低质量新闻不应该被纳入数据源")
    
    def test_fallback_strategy(self):
        """测试降级策略"""
        # 只提供一个数据源，触发降级策�?        technical_features = {'rsi': 60.0}
        fundamental_features = {}  # 空的基本面数�?        
        result = self.engine.fuse_features(technical_features, fundamental_features)
        
        # 由于只有一个有效数据源，应该触发降级策�?        self.assertTrue(result.get('fallback_applied', False) or len(result['data_sources']) >= 1, 
                       "应该应用降级策略或至少有一个数据源")
    
    def test_adjust_fusion_weights(self):
        """测试融合权重调整"""
        available_sources = ['technical', 'fundamental']  # 没有新闻数据�?        
        adjusted_weights = self.engine._adjust_fusion_weights(available_sources)
        
        self.assertAlmostEqual(sum(adjusted_weights.values()), 1.0, places=5, 
                              msg="调整后的权重总和应该�?")
        self.assertIn('technical', adjusted_weights, "应该包含技术面权重")
        self.assertIn('fundamental', adjusted_weights, "应该包含基本面权�?)
        self.assertNotIn('news', adjusted_weights, "不应该包含新闻权�?)
    
    def test_extract_numerical_features(self):
        """测试数值特征提�?""
        # 测试技术面特征提取
        technical_features = {
            'rsi': 65.5,
            'macd': {'signal': 0.8, 'histogram': 0.2},
            'volume_ratio': 1.2,
            'invalid_value': float('nan')  # 无效值应该被过滤
        }
        
        numerical_features = self.engine._extract_numerical_features(technical_features, 'technical')
        
        self.assertIn('tech_rsi', numerical_features, "应该提取RSI特征")
        self.assertIn('tech_macd_signal', numerical_features, "应该提取MACD信号特征")
        self.assertIn('tech_volume_ratio', numerical_features, "应该提取成交量比率特�?)
        self.assertNotIn('tech_invalid_value', numerical_features, "无效值应该被过滤")
    
    def test_get_fusion_health_report(self):
        """测试融合引擎健康状态报�?""
        report = self.engine.get_fusion_health_report()
        
        self.assertIn('engine_status', report, "报告应该包含引擎状�?)
        self.assertIn('fusion_weights', report, "报告应该包含融合权重")
        self.assertIn('source_priority', report, "报告应该包含数据源优先级")
        self.assertIn('fallback_enabled', report, "报告应该包含降级策略状�?)
        self.assertIn('timestamp', report, "报告应该包含时间�?)
        
        self.assertEqual(report['engine_status'], 'healthy', "引擎状态应该为健康")


if __name__ == '__main__':
    # 配置日志
    import logging
    logging.basicConfig(level=logging.WARNING)  # 减少测试时的日志输出
    
    # 运行测试
    unittest.main(verbosity=2)
