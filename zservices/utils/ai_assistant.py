import json
import time
from collections.abc import Mapping
from functools import cache

from zinfra.logging import get_logger

try:
    import openai

    OPENAI_AVAILABLE = True
except ImportError:
    openai = None
    OPENAI_AVAILABLE = False

# Assuming config.config_utils is a valid module for loading config.
# If not, this might need to be adjusted based on project structure.
from config.config_utils import load_config
from zinfra.config.secret_provider import get_secret_provider

logger = get_logger(__name__)


def _config_mapping(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        return {}
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _config_string(value: object, default: str) -> str:
    return value if isinstance(value, str) else default


def _config_number(value: object, default: int | float) -> int | float:
    return value if isinstance(value, int | float) else default


def _config_int(value: object, default: int) -> int:
    return value if isinstance(value, int) else default


class GPTAssistant:
    """GPT-5助手，用于集成OpenAI API提供AI辅助开发和炒股分析功能"""

    def __init__(self, config_path: str = "config/ai_assistant_config.json") -> None:
        self.api_key = get_secret_provider().get_optional("OPENAI_API_KEY", default="")
        self.config = load_config(config_path)
        self.model = _config_string(self.config.get("model"), "gpt-4-turbo")
        self.timeout = _config_number(self.config.get("timeout"), 30)
        self.max_retries = _config_int(self.config.get("max_retries"), 3)
        self.prompts = _config_mapping(self.config.get("prompts"))
        self.conversation_history: list[dict[str, str]] = []

        # 检查是否有API密钥和openai模块
        if self.api_key and OPENAI_AVAILABLE:
            openai.api_key = self.api_key
            self.mock_mode = False
        else:
            self.mock_mode = True
            if not OPENAI_AVAILABLE:
                logger.warning("OpenAI模块不可用，GPT助手将 fail-fast（不提供模拟响应）")
            elif not self.api_key:
                logger.warning("未找到OpenAI API密钥，GPT助手将 fail-fast（不提供模拟响应）")

        logger.info("GPT助手初始化成功，使用模型: %s", self.model)

    def _get_prompt(self, task: str, sub_task: str | None = None) -> str | None:
        """从配置中获取提示"""
        task_prompt = self.prompts.get(task)
        if sub_task:
            return _config_string(_config_mapping(task_prompt).get(sub_task), "") or None
        return _config_string(task_prompt, "") or None

    def _call_api(self, messages: list[dict[str, str]], max_tokens: int = 1000) -> str | None:
        """内部方法, 用于调用OpenAI API并处理重试逻辑"""
        if self.mock_mode or not OPENAI_AVAILABLE:
            logger.error("GPT助手不可用：未配置 OpenAI（已禁止返回模拟响应）")
            return None

        retries = 0
        while retries < self.max_retries:
            try:
                response = openai.ChatCompletion.create(
                    model=self.model,
                    messages=messages,
                    max_tokens=max_tokens,
                    timeout=self.timeout,
                )
                content = response.choices[0].message["content"].strip()
                self.conversation_history.append({"role": "assistant", "content": content})
                if len(self.conversation_history) > 10:
                    self.conversation_history = self.conversation_history[-10:]
                return content
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                retries += 1
                logger.error("API调用失败 (尝试 %d/%d): %s", retries, self.max_retries, e)
                if retries >= self.max_retries:
                    time.sleep(2)  # 重试前等待
                return None
        return None

    def stock_analysis(
        self,
        stock_data: Mapping[str, object],
        analysis_type: str = "technical",
    ) -> str | None:
        if analysis_type not in ["technical", "fundamental", "sentiment"]:
            logger.error("无效的分析类型: %s", analysis_type)
            return None

        try:
            system_prompt = self._get_prompt("stock_analysis", analysis_type)
            if not system_prompt:
                logger.error("无法加载股票分析的提示")
                return None

            user_prompt = (
                f"请对以下股票数据进行{analysis_type}分析:\n{json.dumps(stock_data, indent=2)}"
            )

            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )

            if response:
                logger.info("成功生成%s分析报告", analysis_type)
            return response

        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("股票分析失败: %s", e)
            return None

    def code_completion(
        self,
        prompt: str,
        language: str = "python",
        max_tokens: int = 1000,
    ) -> str | None:
        try:
            system_prompt = self._get_prompt("code_generation", "completion")
            if not system_prompt:
                logger.error("无法加载代码生成的提示")
                return None

            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
                max_tokens,
            )

            if response:
                logger.info("成功生成%s代码", language)
            return response

        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("代码生成失败: %s", e)
            return None

    def code_explanation(self, code: str, language: str = "python") -> str | None:
        try:
            system_prompt = self._get_prompt("code_generation", "explanation")
            if not system_prompt:
                logger.error("无法加载代码解释的提示")
                return None

            user_prompt = f"请解释以下{language} 代码:\n```\n{code}\n```"

            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )

            if response:
                logger.info("成功生成代码解释")
            return response

        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("代码解释失败: %s", e)
            return None

    def bug_fix(self, code: str, error_message: str = "", language: str = "python") -> str | None:
        try:
            system_prompt = self._get_prompt("code_generation", "bug_fix")
            if not system_prompt:
                logger.error("无法加载Bug修复的提示")
                return None

            user_prompt = (
                f"请修复以下{language} 代码中的错误. \n"
                f"错误信息: {error_message}\n代码:\n```\n{code}\n```"
            )

            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )

            if response:
                logger.info("成功修复代码bug")
            return response

        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("bug修复失败: %s", e)
            return None

    def documentation(self, code: str, language: str = "python") -> str | None:
        try:
            system_prompt = self._get_prompt("code_generation", "documentation")
            if not system_prompt:
                logger.error("无法加载文档生成的提示")
                return None

            user_prompt = f"请为以下 {language} 代码生成文档:\n```\n{code}\n```"

            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )

            if response:
                logger.info("成功生成代码文档")
            return response

        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("文档生成失败: %s", e)
            return None

    def strategy_optimization(
        self,
        strategy_code: str,
        performance_data: Mapping[str, object],
    ) -> str | None:
        try:
            system_prompt = self._get_prompt("strategy_management", "optimization")
            if not system_prompt:
                logger.error("无法加载策略优化的提示")
                return None

            user_prompt = (
                f"请基于以下表现数据优化交易策略代码\n"
                f"表现数据: {json.dumps(performance_data, indent=2)}\n"
                f"策略代码:\n```python\n{strategy_code}\n```"
            )

            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )

            if response:
                logger.info("成功优化交易策略")
            return response

        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("策略优化失败: %s", e)
            return None

    def market_trend_analysis(self, market_data: Mapping[str, object]) -> str | None:
        try:
            system_prompt = self._get_prompt("market_analysis", "trend")
            if not system_prompt:
                logger.error("无法加载市场趋势分析的提示")
                return None

            user_prompt = f"请根据以下市场数据分析当前市场趋势\n{json.dumps(market_data, indent=2)}"

            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )

            if response:
                logger.info("成功生成市场趋势分析报告")
            return response

        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("市场趋势分析失败: %s", e)
            return None


@cache
def get_gpt_assistant() -> GPTAssistant:
    """获取GPT助手实例"""
    return GPTAssistant()
