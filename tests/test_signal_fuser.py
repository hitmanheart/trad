import unittest

from news.signal_fuser import SignalFuser


class TestSignalFuser(unittest.TestCase):
    """SignalFuser类的单元测试"""

    def setUp(self):
        """测试前的准备工作"""
        self.signal_fuser = SignalFuser()

    def test_fuse_signals(self):
        """测试信号融合功能"""
        # 测试正常情况
        base_signal = 0.5
        news_signal = 0.3
        result = self.signal_fuser.fuse_signals(base_signal, news_signal, "choppy")

        self.assertIsInstance(result, dict)
        self.assertIn("final_signal", result)
        self.assertIn("base_signal", result)
        self.assertIn("signal_contribution", result)
        self.assertIn("was_clipped", result)
        self.assertIn("audit_entry", result)

        # 验证计算结果
        self.assertEqual(result["base_signal"], base_signal)
        self.assertEqual(result["final_signal"], base_signal + result["signal_contribution"])

    def test_fuse_signals_with_clipping(self):
        """测试信号融合时的限幅功能"""
        # 测试超出上限的情况
        base_signal = 0.5
        news_signal = 1.0  # 较大的信号值
        result = self.signal_fuser.fuse_signals(base_signal, news_signal, "choppy")

        self.assertIsInstance(result, dict)
        self.assertIn("was_clipped", result)
        # 在某些市场状态下，大的信号可能会被限幅

    def test_get_audit_logs(self):
        """测试获取审计日志功能"""
        # 先执行一些信号融合操作
        self.signal_fuser.fuse_signals(0.5, 0.3, "choppy")
        self.signal_fuser.fuse_signals(0.2, -0.1, "trending")

        # 获取审计日志
        logs = self.signal_fuser.get_audit_logs()

        self.assertIsInstance(logs, list)
        self.assertGreaterEqual(len(logs), 2)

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

        # 验证日志已清空
        logs = self.signal_fuser.get_audit_logs()
        self.assertEqual(len(logs), 0)

    def test_get_clipping_stats(self):
        """测试获取限幅统计信息功能"""
        # 清空之前的日志
        self.signal_fuser.clear_audit_logs()

        # 执行一些信号融合操作
        self.signal_fuser.fuse_signals(0.5, 0.3, "choppy")
        self.signal_fuser.fuse_signals(0.2, -0.1, "trending")

        # 获取限幅统计
        stats = self.signal_fuser.get_clipping_stats()

        self.assertIsInstance(stats, dict)
        self.assertIn("total_signals", stats)
        self.assertIn("clipped_count", stats)
        self.assertIn("clip_rate", stats)
        self.assertEqual(stats["total_signals"], 2)

    def test_get_top_source_contributions(self):
        """测试获取来源贡献Top-N功能"""
        # 这是一个占位方法，简单测试其返回值类型
        result = self.signal_fuser.get_top_source_contributions()
        self.assertIsInstance(result, list)

    def test_get_policy_contribution_ratio(self):
        """测试获取政策类贡献占比功能"""
        # 这是一个占位方法，简单测试其返回值类型
        result = self.signal_fuser.get_policy_contribution_ratio()
        self.assertIsInstance(result, float)


if __name__ == "__main__":
    unittest.main()
