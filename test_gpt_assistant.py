import json
import logging
import os

from utils.ai_assistant import get_gpt_assistant
from utils.log_config import setup_logging


def test_gpt_assistant():
    """测试GPT助手功能"""
    # 初始化日志
    setup_logging()
    logger = logging.getLogger(__name__)

    # 获取GPT助手实例
    gpt = get_gpt_assistant()

    # 测试代码生成
    logger.info("测试代码生成功能")
    code = gpt.code_completion("编写一个计算股票移动平均线的函数")
    print("=== 生成的代码 ===")
    print(code)
    print("=================")

    # 测试代码解释
    logger.info("测试代码解释功能")
    test_code = """
def calculate_ma(data, window_size):
    return data['close'].rolling(window=window_size).mean()
"""
    explanation = gpt.code_explanation(test_code)
    print("=== 代码解释 ===")
    print(explanation)
    print("===============")

    # 测试bug修复
    logger.info("测试bug修复功能")
    buggy_code = """
def calculate_ma(data, window_size):
    return data.close.rolling(window=window_size).mean()
"""
    error_message = "'DataFrame' object has no attribute 'close'"
    fixed_code = gpt.bug_fix(buggy_code, error_message)
    print("=== 修复后的代码 ===")
    print(fixed_code)
    print("===================")

    # 测试文档生成
    logger.info("测试文档生成功能")
    doc_code = """

def calculate_ma(data, window_size):
    '''计算移动平均线'''
    return data['close'].rolling(window=window_size).mean()
"""
    doc = gpt.documentation(doc_code)
    print("=== 生成的文档 ===")
    print(doc)
    print("===================")

    # 测试股票技术分析
    logger.info("测试股票技术分析功能")
    stock_data = {
        "code": "600036.SH",
        "name": "招商银行",
        "date": "2025-08-09",
        "open": 38.5,
        "high": 39.2,
        "low": 38.1,
        "close": 38.8,
        "volume": 15600000,
        "ma5": 38.2,
        "ma10": 37.8,
        "ma20": 37.5,
        "rsi": 62.5,
        "macd": 0.8,
    }
    technical_analysis = gpt.stock_analysis(stock_data, "technical")
    print("=== 股票技术分析报告 ===")
    print(technical_analysis)
    print("========================")

    # 测试市场趋势分析
    logger.info("测试市场趋势分析功能")
    market_data = {
        "index": "000001.SH",
        "name": "上证指数",
        "date": "2025-08-09",
        "open": 3200.5,
        "high": 3230.2,
        "low": 3190.1,
        "close": 3220.8,
        "volume": 3560000000,
        "up_stocks": 1850,
        "down_stocks": 1250,
        "hot_sectors": ["金融", "科技", "消费"],
    }
    trend_analysis = gpt.market_trend_analysis(market_data)
    print("=== 市场趋势分析报告 ===")
    print(trend_analysis)
    print("========================")

    # 测试策略优化
    logger.info("测试策略优化功能")
    strategy_code = """
def moving_average_strategy(data, short_window=5, long_window=20):
    # 生成信号
    data['short_ma'] = data['close'].rolling(window=short_window).mean()
    data['long_ma'] = data['close'].rolling(window=long_window).mean()
    data['signal'] = 0
    data['signal'][short_window:] = np.where(
        data['short_ma'][short_window:] > data['long_ma'][short_window:], 1, 0
    )
    data['position'] = data['signal'].diff()
    return data
"""
    performance_data = {
        "total_return": 0.125,
        "max_drawdown": -0.083,
        "sharpe_ratio": 1.2,
        "win_rate": 0.58,
        "avg_win": 0.023,
        "avg_loss": -0.018,
        "trades": 45,
    }
    optimized_strategy = gpt.strategy_optimization(strategy_code, performance_data)
    print("=== 优化后的策略 ===")
    print(optimized_strategy)
    print("=====================")


# 模拟GPT助手响应（如果未设置API密钥）
class MockGPTAssistant:
    def __init__(self):
        self.mock_mode = True
        print("未设置OPENAI_API_KEY环境变量，使用模拟响应")

    def code_completion(self, prompt, language="python", max_tokens=1000):
        return f"# 模拟生成的代码: {prompt}\ndef calculate_ma(data, window_size):\n    return data['close'].rolling(window=window_size).mean()\n"

    def code_explanation(self, code, language="python"):
        return f"# 模拟代码解释: 这是一段{language}代码，实现了计算股票移动平均线的功能。\n该函数接收股票数据和窗口大小作为输入，\n返回一个包含移动平均线的Series对象。"

    def bug_fix(self, code, error_message="", language="python"):
        return f'# 模拟修复的代码:\n{code.replace("data.close", 'data["close"]')}\n# 修复说明: 将data.close改为data["close"]以正确访问DataFrame列\n# 错误信息: {error_message}'

    def documentation(self, code, language="python"):
        return "# 模拟生成的文档:\n## calculate_ma 函数\n\n### 功能说明\n计算股票收盘价的移动平均线\n\n### 参数\n- data: pandas DataFrame, 包含股票数据，必须包含'close'列\n- window_size: int, 移动平均线的窗口大小\n\n### 返回值\n- pandas Series, 包含计算得到的移动平均线\n\n### 示例\n```python\nimport pandas as pd\n\n# 创建示例数据\ndata = pd.DataFrame({\n    'close': [10, 11, 12, 13, 14, 15]\n})\n\n# 计算5日均线\nma5 = calculate_ma(data, 5)\nprint(ma5)\n```\n"

    def stock_analysis(self, stock_data, analysis_type="technical"):
        analysis_types = {"technical": "技术分析", "fundamental": "基本面分析", "sentiment": "情绪分析"}
        return f"# 模拟{analysis_types[analysis_type]}报告\n股票代码: {stock_data['code']}\n股票名称: {stock_data['name']}\n分析日期: {stock_data['date']}\n\n## 主要发现\n1. 价格走势: 近期呈上升趋势\n2. 关键指标: {stock_data}\n3. 建议: 持有\n\n(此为模拟响应，真实分析需使用有效的OpenAI API密钥)\n"

    def market_trend_analysis(self, market_data):
        return f"# 模拟市场趋势分析报告\n指数代码: {market_data['index']}\n指数名称: {market_data['name']}\n分析日期: {market_data['date']}\n\n## 市场概况\n- 指数走势: 上涨\n- 成交量: {market_data['volume']}\n- 上涨家数: {market_data['up_stocks']}\n- 下跌家数: {market_data['down_stocks']}\n\n## 热点板块\n{', '.join(market_data['hot_sectors'])}板块表现活跃\n\n## 趋势判断\n短期市场有望继续震荡上行\n\n(此为模拟响应，真实分析需使用有效的OpenAI API密钥)\n"

    def strategy_optimization(self, strategy_code, performance_data):
        return f"# 模拟策略优化建议\n\n## 原策略表现\n{json.dumps(performance_data, ensure_ascii=False, indent=2)}\n\n## 优化建议\n1. 参数调整: 建议将short_window调整为7，long_window调整为25\n2. 止损机制: 添加 trailing stop 止损策略\n3. 过滤条件: 结合RSI指标避免追高\n\n## 优化后策略代码\n{strategy_code}\n\n(此为模拟响应，真实优化需使用有效的OpenAI API密钥)\n"


# 修改get_gpt_assistant函数，使其在没有API密钥时返回模拟助手
def get_gpt_assistant():
    if not os.getenv("OPENAI_API_KEY"):
        return MockGPTAssistant()
    else:
        from utils.ai_assistant import GPTAssistant

        return GPTAssistant()


if __name__ == "__main__":
    test_gpt_assistant()
