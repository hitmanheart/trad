"""
SignalFuser类的单元测试
"""

import unittest

from news.signal_fuser import SignalFuser


class TestSignalFuser(unittest.TestCase):
    """SignalFuser类的单元测试"""

    def setUp(self):
        """测试前的准备工作"""
        self.signal_fuser = SignalFuser()
        self.signal_fuser.clear_audit_logs()  # 确保每个测试开始时日志是干净的

    def test_fuse_signals(self):
        """测试信号融合功能"""
        base_signal = 0.6
        news_signal = 0.2
        market_regime = "trending"
        result = self.signal_fuser.fuse_signals(base_signal, news_signal, market_regime)

        # 测试正常情况
        self.assertIsInstance(result, dict)
        self.assertIn("final_signal", result)
        self.assertIn("base_signal", result)
        self.assertIn("news_contribution", result)
        self.assertIn("was_clipped", result)
        self.assertIn("audit_entry", result)

        # 验证计算结果
        self.assertEqual(result["base_signal"], base_signal)
        # 假设融合逻辑是简单的加权，具体应根据实际情况调整
        expected_contribution = self.signal_fuser.calculate_news_contribution(
            news_signal, market_regime
        )
        self.assertAlmostEqual(result["news_contribution"], expected_contribution)
        self.assertAlmostEqual(result["final_signal"], base_signal + expected_contribution)
        self.assertFalse(result["was_clipped"])

    def test_fuse_signals_with_clipping(self):
        """测试信号融合时的限幅功能"""
        # 测试超出上限的情况
        base_signal = 0.9
        news_signal = 0.5  # 一个较大的新闻信号
        market_regime = "volatile"
        result = self.signal_fuser.fuse_signals(base_signal, news_signal, market_regime)

        self.assertIsInstance(result, dict)
        self.assertTrue(result["was_clipped"])  # 在某些市场状态下，大的信号可能会被限幅
        self.assertLessEqual(result["final_signal"], self.signal_fuser.max_signal)

    def test_get_audit_logs(self):
        """测试获取审计日志功能"""
        # 先执行一些信号融合操作
        self.signal_fuser.fuse_signals(0.5, 0.3, "choppy")
        self.signal_fuser.fuse_signals(0.2, -0.1, "trending")

        # 获取审计日志
        logs = self.signal_fuser.get_audit_logs()
        self.assertIsInstance(logs, list)
        self.assertEqual(len(logs), 2)

        # 验证日志内容
        for log in logs:
            self.assertIn("timestamp", log)
            self.assertIn("market_regime", log)
            self.assertIn("base_signal", log)
            self.assertIn("news_signal", log)
            self.assertIn("final_signal", log)

    def test_clear_audit_logs(self):
        """测试清空审计日志功能"""
        # 先添加一些日志
        self.signal_fuser.fuse_signals(0.5, 0.3, "choppy")
        self.signal_fuser.fuse_signals(0.2, -0.1, "trending")

        # 清空日志
        self.signal_fuser.clear_audit_logs()
        logs = self.signal_fuser.get_audit_logs()

        # 验证日志已清空
        self.assertEqual(len(logs), 0)

    def test_get_clipping_stats(self):
        """测试获取限幅统计信息功能"""
        # 执行一些信号融合操作，其中一个会被限幅
        self.signal_fuser.fuse_signals(0.9, 0.5, "volatile")  # clipped
        self.signal_fuser.fuse_signals(0.2, -0.1, "trending")  # not clipped

        # 获取限幅统计
        stats = self.signal_fuser.get_clipping_stats()
        self.assertIsInstance(stats, dict)
        self.assertIn("total_signals", stats)
        self.assertIn("clipped_count", stats)
        self.assertIn("clip_rate", stats)
        self.assertEqual(stats["total_signals"], 2)
        self.assertEqual(stats["clipped_count"], 1)
        self.assertAlmostEqual(stats["clip_rate"], 0.5)

    def test_get_top_source_contributions(self):
        """测试获取来源贡献Top-N功能"""
        # 这是一个占位方法，需要SignalFuser实现相关逻辑后才能编写有效测试
        # 假设fuse_signals可以接收一个source参数
        # self.signal_fuser.fuse_signals(0.5, 0.3, "choppy", source="source_A")
        # self.signal_fuser.fuse_signals(0.2, 0.4, "trending", source="source_B")
        # self.signal_fuser.fuse_signals(0.1, 0.1, "choppy", source="source_A")
        # contributions = self.signal_fuser.get_top_source_contributions(n=1)
        # self.assertEqual(contributions[0]["source"], "source_A")
        pass

    def test_get_policy_contribution_ratio(self):
        """测试获取政策类贡献占比功能"""
        # 这是一个占位方法，需要SignalFuser实现相关逻辑后才能编写有效测试
        # 假设fuse_signals可以接收一个category参数
        # self.signal_fuser.fuse_signals(0.5, 0.3, "choppy", category="policy")
        # self.signal_fuser.fuse_signals(0.2, 0.4, "trending", category="market")
        # ratio = self.signal_fuser.get_policy_contribution_ratio()
        # self.assertIsInstance(ratio, float)
        pass


if __name__ == "__main__":
    unittest.main()
