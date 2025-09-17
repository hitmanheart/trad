"""市场环境判断器测试"""

import tempfile
from unittest.mock import MagicMock, patch

import numpy as np

from core.market_env_judge import MarketEnvJudge, quick_test


class TestMarketEnvJudge:
    """测试市场环境判断器"""

    def setup_method(self):
        """设置测试环境"""
        self.judge = MarketEnvJudge(kmeans_clusters=4, freq="D")

    def test_init_default_parameters(self):
        """测试默认参数初始化"""
        judge = MarketEnvJudge()
        assert judge.freq == "D"
        assert judge.state_map == {0: "bull", 1: "bear", 2: "sideways", 3: "volatile"}

    def test_init_custom_parameters(self):
        """测试自定义参数初始化"""
        judge = MarketEnvJudge(kmeans_clusters=3, freq="15T")
        assert judge.freq == "15T"
        assert judge.state_map == {0: "bull", 1: "bear", 2: "sideways", 3: "volatile"}

    def test_predict_state_insufficient_data(self):
        """测试数据不足时的预测"""
        # 创建少于20行的数据
        market_data = np.random.rand(10, 6) * 100

        result = self.judge.predict_state(market_data)

        assert result["state"] == "sideways"
        assert "Insufficient data" in result["reason"]
        assert result["freq"] == "D"

    def test_predict_state_sufficient_data(self):
        """测试数据充足时的预测"""
        # 创建25行数据，模拟市场数据
        market_data = np.random.rand(25, 6) * 100
        # 设置收盘价（第4列，索引3）
        market_data[:, 3] = 100 + np.sin(np.arange(25) / 4) * 10

        result = self.judge.predict_state(market_data)

        assert "state" in result
        assert result["state"] in ["bull", "bear", "sideways", "volatile"]
        assert "price_change" in result
        assert "volatility" in result
        assert result["freq"] == "D"

    def test_predict_state_bull_market(self):
        """测试牛市预测（无KMeans时的回退逻辑）"""
        # 模拟强烈上涨趋势
        market_data = np.zeros((25, 6))
        market_data[:, 3] = np.linspace(100, 120, 25)  # 20%上涨

        # 使用没有KMeans的判断器
        judge = MarketEnvJudge()
        judge.kmeans = None

        result = judge.predict_state(market_data)

        assert result["state"] == "bull"
        assert float(result["price_change"]) > 0.05

    def test_predict_state_bear_market(self):
        """测试熊市预测（无KMeans时的回退逻辑）"""
        # 模拟强烈下跌趋势
        market_data = np.zeros((25, 6))
        market_data[:, 3] = np.linspace(100, 80, 25)  # 20%下跌

        # 使用没有KMeans的判断器
        judge = MarketEnvJudge()
        judge.kmeans = None

        result = judge.predict_state(market_data)

        assert result["state"] == "bear"
        assert float(result["price_change"]) < -0.05

    def test_predict_state_volatile_market(self):
        """测试波动市场预测（无KMeans时的回退逻辑）"""
        # 模拟高波动性市场
        market_data = np.zeros((25, 6))
        # 创建高波动但总体变化较小的价格序列
        prices = [100]
        for i in range(24):
            # 使用对称的波动幅度，确保总体价格变化接近0但波动率高
            change = 0.06 if i % 2 == 0 else -0.06  # 对称波动，总体趋势平缓
            prices.append(prices[-1] * (1 + change))
        # 调整最后几个价格确保总体变化在合理范围内
        final_adjustment = (100 - prices[-1]) / prices[-1] * 0.5
        prices[-1] = prices[-1] * (1 + final_adjustment)
        market_data[:, 3] = prices

        # 使用没有KMeans的判断器
        judge = MarketEnvJudge()
        judge.kmeans = None

        result = judge.predict_state(market_data)

        # 应该被识别为波动或横盘（取决于总体价格变化）
        assert result["state"] in ["volatile", "sideways"]
        assert float(result["volatility"]) > 0

    def test_predict_state_sideways_market(self):
        """测试横盘市场预测（无KMeans时的回退逻辑）"""
        # 模拟横盘市场
        market_data = np.zeros((25, 6))
        market_data[:, 3] = 100 + np.random.normal(0, 1, 25)  # 小幅随机波动

        # 使用没有KMeans的判断器
        judge = MarketEnvJudge()
        judge.kmeans = None

        result = judge.predict_state(market_data)

        # 小幅波动应该被识别为横盘
        assert result["state"] == "sideways"
        assert abs(float(result["price_change"])) < 0.05
        assert float(result["volatility"]) < 0.03

    @patch("core.market_env_judge.KMeans")
    def test_predict_state_with_kmeans(self, mock_kmeans_class):
        """测试使用KMeans的预测"""
        # 模拟KMeans
        mock_kmeans = MagicMock()
        mock_kmeans.fit_predict.return_value = [1]  # 返回熊市聚类
        mock_kmeans.n_clusters = 1  # 设置聚类数量
        mock_kmeans_class.return_value = mock_kmeans

        judge = MarketEnvJudge()
        judge.kmeans = mock_kmeans

        market_data = np.random.rand(25, 6) * 100
        market_data[:, 3] = np.linspace(110, 100, 25)  # 价格下跌趋势

        result = judge.predict_state(market_data)

        assert result["state"] == "bear"  # 对应聚类1
        mock_kmeans.fit_predict.assert_called_once()

    def test_get_fallback_strategy(self):
        """测试回退策略"""
        strategy = self.judge.get_fallback_strategy()
        assert strategy == "sideways"

    def test_save_model_without_kmeans(self):
        """测试没有KMeans时的模型保存"""
        judge = MarketEnvJudge()
        judge.kmeans = None

        with tempfile.NamedTemporaryFile() as tmp_file:
            # 应该不抛出异常
            judge.save_model(tmp_file.name)

    @patch("core.market_env_judge.joblib")
    def test_save_model_with_kmeans(self, mock_joblib):
        """测试有KMeans时的模型保存"""
        mock_kmeans = MagicMock()
        judge = MarketEnvJudge()
        judge.kmeans = mock_kmeans

        with tempfile.NamedTemporaryFile() as tmp_file:
            judge.save_model(tmp_file.name)

            mock_joblib.dump.assert_called_once_with(
                {"kmeans": mock_kmeans, "version": "v0.1.0"}, tmp_file.name
            )

    @patch("core.market_env_judge.joblib")
    def test_save_model_error_handling(self, mock_joblib):
        """测试模型保存错误处理"""
        mock_joblib.dump.side_effect = Exception("Save error")

        judge = MarketEnvJudge()
        judge.kmeans = MagicMock()

        with patch("builtins.print") as mock_print:
            with tempfile.NamedTemporaryFile() as tmp_file:
                judge.save_model(tmp_file.name)

                mock_print.assert_called_once()
                assert "Error saving model" in str(mock_print.call_args)

    def test_load_model_without_joblib(self):
        """测试没有joblib时的模型加载"""
        judge = MarketEnvJudge()

        with patch("core.market_env_judge.joblib", None):
            with tempfile.NamedTemporaryFile() as tmp_file:
                judge.load_model(tmp_file.name)
                assert judge.kmeans is None

    @patch("core.market_env_judge.joblib")
    def test_load_model_success(self, mock_joblib):
        """测试成功加载模型"""
        mock_kmeans = MagicMock()
        mock_joblib.load.return_value = {"kmeans": mock_kmeans, "version": "v0.1.0"}

        judge = MarketEnvJudge()

        with tempfile.NamedTemporaryFile() as tmp_file:
            judge.load_model(tmp_file.name)

            assert judge.kmeans == mock_kmeans
            mock_joblib.load.assert_called_once_with(tmp_file.name)

    @patch("core.market_env_judge.joblib")
    def test_load_model_file_not_found(self, mock_joblib):
        """测试文件不存在时的模型加载"""
        mock_joblib.load.side_effect = FileNotFoundError("File not found")

        judge = MarketEnvJudge()

        with patch("builtins.print") as mock_print:
            judge.load_model("nonexistent_file.pkl")

            assert judge.kmeans is None
            mock_print.assert_called_once()
            assert "Error loading model" in str(mock_print.call_args)

    @patch("core.market_env_judge.joblib")
    def test_load_model_import_error(self, mock_joblib):
        """测试导入错误时的模型加载"""
        mock_joblib.load.side_effect = ImportError("Import error")

        judge = MarketEnvJudge()

        with patch("builtins.print") as mock_print:
            judge.load_model("some_file.pkl")

            assert judge.kmeans is None
            mock_print.assert_called_once()
            assert "Error loading model" in str(mock_print.call_args)


class TestQuickTest:
    """测试快速测试函数"""

    @patch("builtins.print")
    def test_quick_test_execution(self, mock_print):
        """测试快速测试执行"""
        result = quick_test()

        # 验证返回结果格式
        assert isinstance(result, dict)
        assert "state" in result
        assert result["state"] in ["bull", "bear", "sideways", "volatile"]

        # 验证打印输出
        assert mock_print.call_count >= 2  # 至少有开始和结果两次打印

        # 检查打印内容
        print_calls = [str(call) for call in mock_print.call_args_list]
        assert any("Running quick test" in call for call in print_calls)
        assert any("Prediction result" in call for call in print_calls)

    def test_quick_test_data_format(self):
        """测试快速测试的数据格式"""
        with patch("numpy.random.rand") as mock_rand:
            # 模拟固定的随机数据
            mock_rand.return_value = np.ones((25, 6)) * 50

            with patch("builtins.print"):
                result = quick_test()

            # 验证结果包含必要字段
            required_fields = ["state", "price_change", "volatility", "freq"]
            for field in required_fields:
                assert field in result

            # 验证数据类型
            assert isinstance(result["state"], str)
            assert isinstance(result["price_change"], str)
            assert isinstance(result["volatility"], str)
            assert result["freq"] == "D"
