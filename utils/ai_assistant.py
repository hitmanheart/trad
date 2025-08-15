import json
import logging
import os
import time

from typing import Any, Dict, List, Optional

import openai

# 初始化日志
logger = logging.getLogger(__name__)


class GPTAssistant:
    """GPT-5助手类，用于集成OpenAI API提供AI辅助开发和炒股分析功能"""

    def __init__(self):
        # 从环境变量加载API密钥
        self.api_key = os.getenv("OPENAI_API_KEY")
        # 设置默认模型
        self.model = os.getenv("GPT_MODEL", "gpt-5")
        # 设置超时
        self.timeout = int(os.getenv("GPT_TIMEOUT", "30"))
        # 重试次数
        self.max_retries = int(os.getenv("GPT_MAX_RETRIES", "3"))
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
            analysis_prompts = {
                "technical": f"请对以下股票技术数据进行分析，包括趋势判断、支撑阻力位和交易信号:\n{data_str}",
                "fundamental": f"请对以下股票基本面数据进行分析，包括财务状况、行业地位和增长前景:\n{data_str}",
                "sentiment": f"请对以下股票相关信息进行情绪分析，包括市场情绪、新闻影响和投资者信心:\n{data_str}",
            }

            # 调用API
            response = self._call_api(
                [
                    {"role": "system", "content": "你是一个资深股票分析师，擅长各种分析方法。"},
                    {"role": "user", "content": analysis_prompts[analysis_type]},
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
            response = self._call_api(
                [
                    {
                        "role": "system",
                        "content": f"你是一个精通{language}的高级开发工程师，尤其擅长量化交易系统开发。",
                    },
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
            response = self._call_api(
                [
                    {
                        "role": "system",
                        "content": f"你是一个精通{language}的高级开发工程师，擅长清晰解释复杂代码，尤其熟悉量化交易算法。",
                    },
                    {"role": "user", "content": f"请解释以下{language}代码:\n{code}"},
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
            prompt = f"请修复以下{language}代码中的bug。"
            if error_message:
                prompt += f"错误信息: {error_message}\n"
            prompt += f"代码:\n{code}"

            response = self._call_api(
                [
                    {
                        "role": "system",
                        "content": f"你是一个精通{language}的高级开发工程师，擅长调试和修复代码问题，尤其熟悉量化交易系统。",
                    },
                    {"role": "user", "content": prompt},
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
            response = self._call_api(
                [
                    {
                        "role": "system",
                        "content": f"你是一个精通{language}的高级开发工程师，擅长编写清晰、详细的代码文档。",
                    },
                    {"role": "user", "content": f"请为以下{language}代码生成详细文档:\n{code}"},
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
            response = self._call_api(
                [
                    {"role": "system", "content": "你是一个资深量化交易策略专家，擅长优化交易策略并提高其性能。"},
                    {
                        "role": "user",
                        "content": f"请根据以下表现数据优化交易策略代码:\n策略代码:\n{strategy_code}\n\n表现数据:\n{performance_str}",
                    },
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
            response = self._call_api(
                [
                    {"role": "system", "content": "你是一个资深市场分析师，擅长判断市场趋势和热点板块。"},
                    {"role": "user", "content": f"请分析以下市场数据，判断整体趋势和潜在热点:\n{data_str}"},
                ]
            )
            if response:
                logger.info("成功生成市场趋势分析报告")
            return response
        except Exception as e:
            logger.error(f"市场趋势分析失败: {e!s}")
            return None
        except Exception as e:
            logger.error(f"代码bug修复失败: {e!s}")
            return None

    def documentation(self, code: str, language: str = "python") -> Optional[str]:
        """
        请求GPT-5为代码生成文档
        :param code: 要生成文档的代码
        :param language: 编程语言
        :return: 生成的文档或None
        """
        if not self.api_key:
            logger.error("API密钥未设置，无法使用文档生成功能")
            return None

        try:
            response = openai.ChatCompletion.create(
                model="gpt-5",
                messages=[
                    {"role": "system", "content": f"你是一个精通{language}的高级开发工程师，擅长编写清晰详细的文档。"},
                    {"role": "user", "content": f"请为以下{language}代码生成详细文档:\n{code}"},
                ],
            )
            doc = response["choices"][0]["message"]["content"]
            logger.info("成功生成代码文档")
            return doc
        except Exception as e:
            logger.error(f"文档生成失败: {e!s}")
            return None


# 单例模式实例化
_gpt_assistant = GPTAssistant()


def get_gpt_assistant() -> GPTAssistant:
    """获取GPT助手实例"""
    return _gpt_assistant
