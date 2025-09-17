import os
import unittest
from unittest.mock import MagicMock, patch

from core.utils.ai_assistant import GPTAssistant, get_gpt_assistant


class TestGPTAssistant(unittest.TestCase):
    """测试GPTAssistant类"""

    def setUp(self):
        """测试前准备"""
        # 重置全局单例
        import core.utils.ai_assistant

        core.utils.ai_assistant._gpt_assistant = None

        # 模拟配置
        self.mock_config = {
            "model": "gpt-4-turbo",
            "timeout": 30,
            "max_retries": 3,
            "prompts": {
                "stock_analysis": {
                    "technical": "You are a technical analyst.",
                    "fundamental": "You are a fundamental analyst.",
                    "sentiment": "You are a sentiment analyst.",
                },
                "code_generation": {
                    "completion": "You are a code completion assistant.",
                    "explanation": "You are a code explanation assistant.",
                    "bug_fix": "You are a bug fixing assistant.",
                    "documentation": "You are a documentation assistant.",
                },
                "strategy_management": {
                    "optimization": "You are a strategy optimization assistant."
                },
                "market_analysis": {"trend": "You are a market trend analyst."},
            },
        }

    @patch("core.utils.ai_assistant.load_config")
    @patch.dict(os.environ, {}, clear=True)
    def test_init_mock_mode_no_api_key(self, mock_load_config):
        """测试没有API密钥时的mock模式初始化"""
        mock_load_config.return_value = self.mock_config

        assistant = GPTAssistant()

        self.assertTrue(assistant.mock_mode)
        self.assertEqual(assistant.model, "gpt-4-turbo")
        self.assertEqual(assistant.timeout, 30)
        self.assertEqual(assistant.max_retries, 3)
        self.assertEqual(assistant.conversation_history, [])

    @patch("core.utils.ai_assistant.load_config")
    @patch("core.utils.ai_assistant.OPENAI_AVAILABLE", True)
    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-api-key"})
    def test_init_with_api_key(self, mock_load_config):
        """测试有API密钥时的正常模式初始化"""
        mock_load_config.return_value = self.mock_config

        with patch("core.utils.ai_assistant.openai") as mock_openai:
            assistant = GPTAssistant()

            self.assertFalse(assistant.mock_mode)
            self.assertEqual(assistant.api_key, "test-api-key")
            mock_openai.api_key = "test-api-key"

    @patch("core.utils.ai_assistant.load_config")
    def test_init_custom_config_path(self, mock_load_config):
        """测试自定义配置路径"""
        mock_load_config.return_value = self.mock_config
        custom_path = "/custom/config.json"

        assistant = GPTAssistant(custom_path)

        mock_load_config.assert_called_once_with(custom_path)

    @patch("core.utils.ai_assistant.load_config")
    def test_get_prompt_with_subtask(self, mock_load_config):
        """测试获取带子任务的提示"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()

        prompt = assistant._get_prompt("stock_analysis", "technical")
        self.assertEqual(prompt, "You are a technical analyst.")

    @patch("core.utils.ai_assistant.load_config")
    def test_get_prompt_without_subtask(self, mock_load_config):
        """测试获取不带子任务的提示"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()

        prompt = assistant._get_prompt("stock_analysis")
        expected = {
            "technical": "You are a technical analyst.",
            "fundamental": "You are a fundamental analyst.",
            "sentiment": "You are a sentiment analyst.",
        }
        self.assertEqual(prompt, expected)

    @patch("core.utils.ai_assistant.load_config")
    def test_get_prompt_nonexistent(self, mock_load_config):
        """测试获取不存在的提示"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()

        prompt = assistant._get_prompt("nonexistent_task")
        self.assertIsNone(prompt)

    @patch("core.utils.ai_assistant.load_config")
    def test_call_api_mock_mode(self, mock_load_config):
        """测试mock模式下的API调用"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()
        assistant.mock_mode = True

        messages = [{"role": "user", "content": "test message"}]
        response = assistant._call_api(messages)

        self.assertIsNotNone(response)
        self.assertIn("模拟GPT-5响应", response)

    @patch("core.utils.ai_assistant.load_config")
    @patch("core.utils.ai_assistant.OPENAI_AVAILABLE", True)
    @patch("core.utils.ai_assistant.openai")
    def test_call_api_success(self, mock_openai, mock_load_config):
        """测试API调用成功"""
        mock_load_config.return_value = self.mock_config
        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message = {"content": "API response content"}
        mock_openai.ChatCompletion.create.return_value = mock_response

        assistant = GPTAssistant()
        assistant.mock_mode = False

        messages = [{"role": "user", "content": "test message"}]
        response = assistant._call_api(messages)

        self.assertEqual(response, "API response content")
        self.assertEqual(len(assistant.conversation_history), 1)
        self.assertEqual(assistant.conversation_history[0]["content"], "API response content")

    @patch("core.utils.ai_assistant.load_config")
    @patch("core.utils.ai_assistant.OPENAI_AVAILABLE", True)
    @patch("core.utils.ai_assistant.openai")
    @patch("time.sleep")
    def test_call_api_retry_logic(self, mock_sleep, mock_openai, mock_load_config):
        """测试API调用重试逻辑"""
        mock_load_config.return_value = self.mock_config
        mock_openai.ChatCompletion.create.side_effect = [
            Exception("API Error"),
            Exception("API Error"),
            Exception("API Error"),
        ]

        assistant = GPTAssistant()
        assistant.mock_mode = False

        messages = [{"role": "user", "content": "test message"}]
        response = assistant._call_api(messages)

        self.assertIsNone(response)
        self.assertEqual(mock_openai.ChatCompletion.create.call_count, 3)
        self.assertEqual(mock_sleep.call_count, 2)  # 只有前两次失败后会sleep

    @patch("core.utils.ai_assistant.load_config")
    @patch("core.utils.ai_assistant.OPENAI_AVAILABLE", True)
    @patch("core.utils.ai_assistant.openai")
    def test_conversation_history_limit(self, mock_openai, mock_load_config):
        """测试对话历史长度限制"""
        mock_load_config.return_value = self.mock_config
        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message = {"content": "API response"}
        mock_openai.ChatCompletion.create.return_value = mock_response

        assistant = GPTAssistant()
        assistant.mock_mode = False

        # 添加超过10条对话历史
        for i in range(15):
            assistant.conversation_history.append({"role": "assistant", "content": f"message {i}"})

        # 模拟API调用以触发历史记录清理
        messages = [{"role": "user", "content": "test"}]
        assistant._call_api(messages)

        # 验证历史记录被限制在10条以内
        self.assertLessEqual(len(assistant.conversation_history), 10)

    @patch("core.utils.ai_assistant.load_config")
    def test_stock_analysis_technical(self, mock_load_config):
        """测试技术分析"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()
        assistant.mock_mode = True

        stock_data = {"symbol": "AAPL", "price": 150.0, "volume": 1000000}
        response = assistant.stock_analysis(stock_data, "technical")

        self.assertIsNotNone(response)
        self.assertIn("模拟GPT-5响应", response)

    @patch("core.utils.ai_assistant.load_config")
    def test_stock_analysis_invalid_type(self, mock_load_config):
        """测试无效的分析类型"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()

        stock_data = {"symbol": "AAPL", "price": 150.0}
        response = assistant.stock_analysis(stock_data, "invalid_type")

        self.assertIsNone(response)

    @patch("core.utils.ai_assistant.load_config")
    def test_stock_analysis_no_prompt(self, mock_load_config):
        """测试没有提示的股票分析"""
        config_without_prompts = {"model": "gpt-4", "prompts": {}}
        mock_load_config.return_value = config_without_prompts
        assistant = GPTAssistant()

        stock_data = {"symbol": "AAPL", "price": 150.0}
        response = assistant.stock_analysis(stock_data, "technical")

        self.assertIsNone(response)

    @patch("core.utils.ai_assistant.load_config")
    def test_code_completion(self, mock_load_config):
        """测试代码补全"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()
        assistant.mock_mode = True

        prompt = "def fibonacci(n):"
        response = assistant.code_completion(prompt, "python", 500)

        self.assertIsNotNone(response)
        self.assertIn("模拟GPT-5响应", response)

    @patch("core.utils.ai_assistant.load_config")
    def test_code_explanation(self, mock_load_config):
        """测试代码解释"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()
        assistant.mock_mode = True

        code = "def hello(): return 'Hello, World!'"
        response = assistant.code_explanation(code, "python")

        self.assertIsNotNone(response)

    @patch("core.utils.ai_assistant.load_config")
    def test_bug_fix(self, mock_load_config):
        """测试Bug修复"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()
        assistant.mock_mode = True

        code = "def divide(a, b): return a / b"
        error_message = "ZeroDivisionError: division by zero"
        response = assistant.bug_fix(code, error_message, "python")

        self.assertIsNotNone(response)

    @patch("core.utils.ai_assistant.load_config")
    def test_documentation(self, mock_load_config):
        """测试文档生成"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()
        assistant.mock_mode = True

        code = "def add(a, b): return a + b"
        response = assistant.documentation(code, "python")

        self.assertIsNotNone(response)

    @patch("core.utils.ai_assistant.load_config")
    def test_strategy_optimization(self, mock_load_config):
        """测试策略优化"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()
        assistant.mock_mode = True

        strategy_code = "def trading_strategy(): pass"
        performance_data = {"return": 0.15, "sharpe_ratio": 1.2}
        response = assistant.strategy_optimization(strategy_code, performance_data)

        self.assertIsNotNone(response)

    @patch("core.utils.ai_assistant.load_config")
    def test_market_trend_analysis(self, mock_load_config):
        """测试市场趋势分析"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()
        assistant.mock_mode = True

        market_data = {"sp500": 4500, "vix": 20, "trend": "bullish"}
        response = assistant.market_trend_analysis(market_data)

        self.assertIsNotNone(response)

    @patch("core.utils.ai_assistant.load_config")
    def test_method_exception_handling(self, mock_load_config):
        """测试方法异常处理"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()

        # 模拟_call_api抛出异常
        with patch.object(assistant, "_call_api", side_effect=Exception("Test exception")):
            response = assistant.code_completion("test prompt")
            self.assertIsNone(response)

    def test_get_gpt_assistant_singleton(self):
        """测试单例模式"""
        with patch("core.utils.ai_assistant.load_config") as mock_load_config:
            mock_load_config.return_value = self.mock_config

            assistant1 = get_gpt_assistant()
            assistant2 = get_gpt_assistant()

            self.assertIs(assistant1, assistant2)

    @patch("core.utils.ai_assistant.load_config")
    def test_all_analysis_types(self, mock_load_config):
        """测试所有分析类型"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()
        assistant.mock_mode = True

        stock_data = {"symbol": "AAPL", "price": 150.0}

        for analysis_type in ["technical", "fundamental", "sentiment"]:
            response = assistant.stock_analysis(stock_data, analysis_type)
            self.assertIsNotNone(response, f"Failed for analysis type: {analysis_type}")

    @patch("core.utils.ai_assistant.load_config")
    def test_default_config_values(self, mock_load_config):
        """测试默认配置值"""
        minimal_config = {}
        mock_load_config.return_value = minimal_config

        assistant = GPTAssistant()

        self.assertEqual(assistant.model, "gpt-4-turbo")
        self.assertEqual(assistant.timeout, 30)
        self.assertEqual(assistant.max_retries, 3)
        self.assertEqual(assistant.prompts, {})

    @patch("core.utils.ai_assistant.load_config")
    def test_json_serialization_in_methods(self, mock_load_config):
        """测试方法中的JSON序列化"""
        mock_load_config.return_value = self.mock_config
        assistant = GPTAssistant()
        assistant.mock_mode = True

        # 测试包含复杂数据结构的数据
        complex_data = {"nested": {"value": 123}, "list": [1, 2, 3], "string": "test"}

        response = assistant.stock_analysis(complex_data, "technical")
        self.assertIsNotNone(response)

        response = assistant.market_trend_analysis(complex_data)
        self.assertIsNotNone(response)


if __name__ == "__main__":
    unittest.main()
