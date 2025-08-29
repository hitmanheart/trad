import json
import logging
import os
import time

from typing import Any, Dict, List, Optional

import openai

from config.config_utils import load_config

# 初始化日志
logger = logging.getLogger(__name__)


class GPTAssistant:
    """GPT-5助手类，用于集成OpenAI API提供AI辅助开发和炒股分析功能"""

    def __init__(self, config_path: str = "config/ai_assistant_config.json"):
        # 从环境变量加载API密钥
        self.api_key = os.getenv("OPENAI_API_KEY")
        # 加载配置
        self.config = load_config(config_path)

        # 设置模型、超时和重试次数
        self.model = self.config.get("model", "gpt-5")
        self.timeout = self.config.get("timeout", 30)
        self.max_retries = self.config.get("max_retries", 3)
        self.prompts = self.config.get("prompts", {})

        # 用于存储历史对话
        self.conversation_history = []

        if not self.api_key:
            logger.warning("未找到OPENAI_API_KEY环境变量，请设置后再使用GPT助手功能")
            # 设置模拟模式
            self.mock_mode = True
        else:
            openai.api_key = self.api_key
            self.mock_mode = False
            logger.info(f"GPT助手初始化成功，使用模型: {self.model}")

    def _get_prompt(self, task: str, sub_task: Optional[str] = None) -> Optional[str]:
        """从配置中获取提示"""
        if sub_task:
            return self.prompts.get(task, {}).get(sub_task)
        return self.prompts.get(task)

    def _call_api(self, messages: List[Dict[str, str]], max_tokens: int = 1000) -> Optional[str]:
        """内部方法，用于调用OpenAI API并处理重试逻辑"""
        if self.mock_mode:
            logger.warning("GPT助手处于模拟模式，返回示例响应")
            return "# 模拟GPT-5响应\n这是一个模拟的响应结果。在实际使用中，这里将显示真实的GPT-5生成内容。"

        retries = 0
        while retries < self.max_retries:
            try:
                response = openai.ChatCompletion.create(
                    model=self.model, messages=messages, max_tokens=max_tokens, timeout=self.timeout
                )
                content = response["choices"][0]["message"]["content"]
                # 保存对话历史
                self.conversation_history.extend(messages)
                self.conversation_history.append({"role": "assistant", "content": content})
                # 限制历史记录长度
                if len(self.conversation_history) > 10:
                    self.conversation_history = self.conversation_history[-10:]
                return content
            except Exception as e:
                retries += 1
                logger.error(f"API调用失败 (尝试 {retries}/{self.max_retries}): {e!s}")
                if retries >= self.max_retries:
                    return None
                time.sleep(2)  # 重试前等待2秒

    def stock_analysis(self, stock_data: Dict[str, Any], analysis_type: str = "technical") -> Optional[str]:
        """
        对股票数据进行分析
        :param stock_data: 股票数据，包含价格、成交量等信息
        :param analysis_type: 分析类型，可选值: 'technical'(技术分析), 'fundamental'(基本面分析), 'sentiment'(情绪分析)
        :return: 分析报告或None
        """
        if analysis_type not in ["technical", "fundamental", "sentiment"]:
            logger.error(f"无效的分析类型: {analysis_type}")
            return None

        try:
            # 准备提示信息
            data_str = json.dumps(stock_data, ensure_ascii=False)
            system_prompt = self._get_prompt("stock_analysis", "system")
            user_prompt_template = self._get_prompt("stock_analysis", analysis_type)
            if not system_prompt or not user_prompt_template:
                logger.error("无法加载股票分析的提示")
                return None

            user_prompt = user_prompt_template.format(data=data_str)

            # 调用API
            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ]
            )
            logger.info(f"成功生成{analysis_type}分析报告")
            return response
        except Exception as e:
            logger.error(f"股票分析失败: {e!s}")
            return None

    def code_completion(self, prompt: str, language: str = "python", max_tokens: int = 1000) -> Optional[str]:
        """
        请求GPT-5生成代码
        :param prompt: 代码提示
        :param language: 编程语言
        :param max_tokens: 最大生成token数
        :return: 生成的代码或None
        """
        try:
            system_prompt_template = self._get_prompt("code_completion", "system")
            if not system_prompt_template:
                logger.error("无法加载代码生成的提示")
                return None
            system_prompt = system_prompt_template.format(language=language)

            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
                max_tokens,
            )
            if response:
                logger.info(f"成功生成{language}代码")
            return response
        except Exception as e:
            logger.error(f"代码生成失败: {e!s}")
            return None

    def code_explanation(self, code: str, language: str = "python") -> Optional[str]:
        """
        请求GPT-5解释代码
        :param code: 要解释的代码
        :param language: 编程语言
        :return: 代码解释或None
        """
        try:
            system_prompt_template = self._get_prompt("code_explanation", "system")
            user_prompt_template = self._get_prompt("code_explanation", "user")
            if not system_prompt_template or not user_prompt_template:
                logger.error("无法加载代码解释的提示")
                return None

            system_prompt = system_prompt_template.format(language=language)
            user_prompt = user_prompt_template.format(language=language, code=code)

            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ]
            )
            if response:
                logger.info("成功生成代码解释")
            return response
        except Exception as e:
            logger.error(f"代码解释失败: {e!s}")
            return None

    def bug_fix(self, code: str, error_message: str = "", language: str = "python") -> Optional[str]:
        """
        请求GPT-5修复代码中的bug
        :param code: 有问题的代码
        :param error_message: 错误信息
        :param language: 编程语言
        :return: 修复后的代码或None
        """
        try:
            system_prompt_template = self._get_prompt("bug_fix", "system")
            user_prompt_template = self._get_prompt("bug_fix", "user")
            if not system_prompt_template or not user_prompt_template:
                logger.error("无法加载Bug修复的提示")
                return None

            system_prompt = system_prompt_template.format(language=language)
            user_prompt = user_prompt_template.format(language=language, error_message=error_message, code=code)

            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ]
            )
            if response:
                logger.info("成功修复代码bug")
            return response
        except Exception as e:
            logger.error(f"bug修复失败: {e!s}")
            return None

    def documentation(self, code: str, language: str = "python") -> Optional[str]:
        """
        为代码生成文档
        :param code: 代码
        :param language: 编程语言
        :return: 生成的文档或None
        """
        try:
            system_prompt_template = self._get_prompt("documentation", "system")
            user_prompt_template = self._get_prompt("documentation", "user")
            if not system_prompt_template or not user_prompt_template:
                logger.error("无法加载文档生成的提示")
                return None

            system_prompt = system_prompt_template.format(language=language)
            user_prompt = user_prompt_template.format(language=language, code=code)

            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ]
            )
            if response:
                logger.info("成功生成代码文档")
            return response
        except Exception as e:
            logger.error(f"文档生成失败: {e!s}")
            return None

    def strategy_optimization(self, strategy_code: str, performance_data: Dict[str, Any]) -> Optional[str]:
        """
        优化交易策略
        :param strategy_code: 策略代码
        :param performance_data: 策略表现数据
        :return: 优化后的策略代码和建议或None
        """
        try:
            performance_str = json.dumps(performance_data, ensure_ascii=False)
            system_prompt = self._get_prompt("strategy_optimization", "system")
            user_prompt_template = self._get_prompt("strategy_optimization", "user")
            if not system_prompt or not user_prompt_template:
                logger.error("无法加载策略优化的提示")
                return None

            user_prompt = user_prompt_template.format(strategy_code=strategy_code, performance_data=performance_str)

            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ]
            )
            if response:
                logger.info("成功优化交易策略")
            return response
        except Exception as e:
            logger.error(f"策略优化失败: {e!s}")
            return None

    def market_trend_analysis(self, market_data: Dict[str, Any]) -> Optional[str]:
        """
        分析市场趋势
        :param market_data: 市场数据
        :return: 市场趋势分析报告或None
        """
        try:
            data_str = json.dumps(market_data, ensure_ascii=False)
            system_prompt = self._get_prompt("market_trend_analysis", "system")
            user_prompt_template = self._get_prompt("market_trend_analysis", "user")
            if not system_prompt or not user_prompt_template:
                logger.error("无法加载市场趋势分析的提示")
                return None

            user_prompt = user_prompt_template.format(data=data_str)

            response = self._call_api(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ]
            )
            if response:
                logger.info("成功生成市场趋势分析报告")
            return response
        except Exception as e:
            logger.error(f"市场趋势分析失败: {e!s}")
            return None


# 单例模式实例化
_gpt_assistant = GPTAssistant()


def get_gpt_assistant() -> GPTAssistant:
    """获取GPT助手实例"""
    return _gpt_assistant
