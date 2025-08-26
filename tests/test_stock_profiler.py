import unittest
import pandas as pd
import numpy as np
from data.stock_profiler import StockProfiler

class TestStockProfiler(unittest.TestCase):
    """
    测试 StockProfiler 类的功能。
    """

    def setUp(self):
        """
        设置测试环境，初始化 StockProfiler 和样本数据。
        """
        self.profiler = StockProfiler()
        
        # 创建一个更多样化的样本 DataFrame
        data = {
            'high': np.linspace(100, 150, 100),
            'low': np.linspace(90, 140, 100),
            'close': np.linspace(95, 145, 100),
            'atr': np.concatenate([np.full(14, np.nan), np.linspace(1, 10, 86)]),
            'kdj_k': np.concatenate([np.full(9, np.nan), np.linspace(20, 85, 91)]),
            'kdj_d': np.concatenate([np.full(9, np.nan), np.linspace(15, 80, 91)]),
            'kdj_j': np.concatenate([np.full(9, np.nan), np.linspace(25, 105, 91)]),
            'roc': np.concatenate([np.full(12, np.nan), np.linspace(-5, 15, 88)]),
            'cci': np.concatenate([np.full(14, np.nan), np.linspace(-150, 150, 86)])
        }
        self.stock_data = pd.DataFrame(data)
        self.stock_data['atr'].iloc[50] = 15  # 强波动
        self.stock_data['atr'].iloc[51] = 0.5 # 弱波动
        
        self.stock_data['kdj_j'].iloc[60] = 105 # 超买
        self.stock_data['kdj_j'].iloc[61] = -5  # 超卖
        self.stock_data['kdj_k'].iloc[62] = 70
        self.stock_data['kdj_d'].iloc[62] = 60
        self.stock_data['kdj_j'].iloc[62] = 80 # 强势多头
        
        self.stock_data['roc'].iloc[70] = 11  # 动能强劲
        self.stock_data['roc'].iloc[71] = -6  # 动能衰退
        
        self.stock_data['cci'].iloc[80] = 110 # 市场过热
        self.stock_data['cci'].iloc[81] = -110# 市场过冷


    def test_profile_volatility(self):
        """测试波动性画像生成"""
        # 1. 高波动性
        data_high = self.stock_data.copy()
        data_high['atr'].iloc[-1] = self.stock_data['atr'].quantile(0.9) + 1
        profile = self.profiler._profile_volatility(data_high, {"tags": [], "scores": {}})
        self.assertIn("高波动", profile["tags"])
        self.assertEqual(profile["scores"]["volatility"], "high")

        # 2. 低波动性
        data_low = self.stock_data.copy()
        data_low['atr'].iloc[-1] = self.stock_data['atr'].quantile(0.1) - 1
        profile = self.profiler._profile_volatility(data_low, {"tags": [], "scores": {}})
        self.assertIn("低波动", profile["tags"])
        self.assertEqual(profile["scores"]["volatility"], "low")
        
        # 3. 中等波动性
        data_medium = self.stock_data.copy()
        data_medium['atr'].iloc[-1] = self.stock_data['atr'].quantile(0.5)
        profile = self.profiler._profile_volatility(data_medium, {"tags": [], "scores": {}})
        self.assertNotIn("高波动", profile["tags"])
        self.assertNotIn("低波动", profile["tags"])
        self.assertEqual(profile["scores"]["volatility"], "medium")

    def test_profile_trend_strength(self):
        """测试趋势强度画像生成"""
        # 1. 强势多头
        data_strong_up = self.stock_data.copy()
        data_strong_up['kdj_k'].iloc[-1] = 75
        data_strong_up['kdj_d'].iloc[-1] = 65
        data_strong_up['kdj_j'].iloc[-1] = 85 # J > K > D, K > 70
        profile = self.profiler._profile_trend_strength(data_strong_up, {"tags": [], "scores": {}})
        self.assertIn("趋势强劲", profile["tags"])
        self.assertEqual(profile["scores"]["trend"], "strong_up")

        # 2. 震荡行情
        data_shock = self.stock_data.copy()
        data_shock['kdj_k'].iloc[-1] = 50
        data_shock['kdj_d'].iloc[-1] = 55
        data_shock['kdj_j'].iloc[-1] = 45
        profile = self.profiler._profile_trend_strength(data_shock, {"tags": [], "scores": {}})
        self.assertNotIn("趋势强劲", profile["tags"])
        self.assertEqual(profile["scores"]["trend"], "shock")

    def test_profile_momentum(self):
        """测试动量画像生成"""
        # 1. 动能强劲
        data_strong = self.stock_data.copy()
        data_strong['roc'].iloc[-1] = 11
        profile = self.profiler._profile_momentum(data_strong, {"tags": [], "scores": {}})
        self.assertIn("动能强劲", profile["tags"])
        self.assertEqual(profile["scores"]["momentum"], "strong")

        # 2. 动能衰退
        data_weak = self.stock_data.copy()
        data_weak['roc'].iloc[-1] = -6
        profile = self.profiler._profile_momentum(data_weak, {"tags": [], "scores": {}})
        self.assertIn("动能衰退", profile["tags"])
        self.assertEqual(profile["scores"]["momentum"], "weak")
        
        # 3. 动能中性
        data_neutral = self.stock_data.copy()
        data_neutral['roc'].iloc[-1] = 5
        profile = self.profiler._profile_momentum(data_neutral, {"tags": [], "scores": {}})
        self.assertNotIn("动能强劲", profile["tags"])
        self.assertNotIn("动能衰退", profile["tags"])
        self.assertEqual(profile["scores"]["momentum"], "neutral")

    def test_profile_market_sentiment(self):
        """测试市场情绪画像生成"""
        # 1. 市场过热
        data_overbought = self.stock_data.copy()
        data_overbought['cci'].iloc[-1] = 150
        profile = self.profiler._profile_market_sentiment(data_overbought, {"tags": [], "scores": {}})
        self.assertIn("市场过热", profile["tags"])
        self.assertEqual(profile["scores"]["sentiment"], "overbought")

        # 2. 市场过冷
        data_oversold = self.stock_data.copy()
        data_oversold['cci'].iloc[-1] = -150
        profile = self.profiler._profile_market_sentiment(data_oversold, {"tags": [], "scores": {}})
        self.assertIn("市场过冷", profile["tags"])
        self.assertEqual(profile["scores"]["sentiment"], "oversold")

    def test_generate_profile_integration(self):
        """集成测试 generate_profile 方法"""
        # 构造一个符合所有“强”条件的最新数据点
        latest_data = {
            'atr': self.stock_data['atr'].quantile(0.9) + 1, # 高波动
            'kdj_k': 71, 'kdj_d': 60, 'kdj_j': 80, # 趋势强劲 (K>70)
            'roc': 11, # 动能强劲
            'cci': 110, # 市场过热
        }
        
        # 创建一个新的DataFrame，只包含最后一行我们构造的数据
        # 注意：为了让quantile等方法正常工作，需要一个序列
        temp_df = self.stock_data.copy()
        last_index = temp_df.index[-1]
        for key, value in latest_data.items():
            temp_df.loc[last_index, key] = value
            
        profile = self.profiler.generate_profile(temp_df)

        self.assertIn("高波动", profile["tags"])
        self.assertIn("趋势强劲", profile["tags"])
        self.assertIn("动能强劲", profile["tags"])
        self.assertIn("市场过热", profile["tags"])
        
        self.assertEqual(profile["scores"]["volatility"], "high")
        self.assertEqual(profile["scores"]["trend"], "strong_up")
        self.assertEqual(profile["scores"]["momentum"], "strong")
        self.assertEqual(profile["scores"]["sentiment"], "overbought")

if __name__ == '__main__':
    unittest.main()