import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json
import logging
from datetime import datetime

from autogen.generator import StrategyGenerator
from autogen.evaluator import StrategyEvaluator
from backtest.engine.backtest_engine import BacktestEngine
from config.config_manager import ConfigManager
from data.stock_pool_manager import StockPoolManager
from data.data_loader import DataLoader

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

def load_search_space(filepath: str) -> dict:
    """从 JSON 文件加载搜索空间。"""
    with open(filepath, 'r') as f:
        return json.load(f)

def main():
    """自动策略生成和评估的主流程。"""
    logging.info("开始自动策略生成和评估流程...")

    # 0. 初始化配置和数据加载器
    config_manager = ConfigManager()
    data_loader = DataLoader(config_manager=config_manager, start_incremental_update=False)
    stock_pool_manager = data_loader.stock_pool_manager

    # 1. 获取基础股票池
    logging.info("正在获取基础股票池...")
    try:
        stock_pool_df = stock_pool_manager.get_stock_pool()
        if stock_pool_df.empty:
            logging.error("获取的基础股票池为空，无法继续执行。")
            return
        stock_pool = stock_pool_df["ts_code"].tolist()
        logging.info(f"成功获取 {len(stock_pool)} 支股票到基础股票池。")
    except Exception as e:
        logging.error(f"获取股票池时发生错误: {e}")
        return

    # 2. 初始化组件
    search_space_path = 'autogen/search_space.json'
    search_space = load_search_space(search_space_path)
    
    # 将获取到的股票池注入到搜索空间
    search_space['symbols']['values'] = stock_pool
    
    generator = StrategyGenerator(search_space)
    
    # 假设 BacktestEngine 可以被直接初始化
    backtesting_engine = BacktestEngine()
    evaluator = StrategyEvaluator(backtesting_engine)

    # 3. 定义回测周期并预加载数据
    start_date = '2022-01-01'
    end_date = '2023-12-31'

    logging.info(f"开始为股票池中的 {len(stock_pool)} 支股票预加载数据...")
    all_data = {}
    for symbol in stock_pool:
        try:
            data = data_loader.load_stock_data(symbol, start_date, end_date)
            if not data.empty:
                all_data[symbol] = data
        except Exception as e:
            logging.warning(f"加载 {symbol} 数据时出错: {e}")
    
    if not all_data:
        logging.error("未能加载任何股票数据，无法继续执行。")
        return
        
    logging.info(f"已成功为 {len(all_data)} 支股票预加载数据。")

    # 4. 循环生成和评估策略
    num_strategies_to_generate = 5
    evaluation_results = []

    for i in range(num_strategies_to_generate):
        strategy_id = f"GeneratedStrategy_{datetime.now().strftime('%Y%m%d%H%M%S')}_{i}"
        logging.info(f"[{i+1}/{num_strategies_to_generate}] 正在生成策略: {strategy_id}")

        # 生成策略配置
        strategy_config = generator.generate(strategy_id)
        logging.info(f"策略配置生成完毕: {strategy_config}")

        # 评估策略
        logging.info(f"正在评估策略: {strategy_id}...")
        try:
            performance = evaluator.evaluate(strategy_config, start_date, end_date, all_data)
            logging.info(f"策略评估完成: {performance}")
            evaluation_results.append({
                'strategy_id': strategy_id,
                'config': strategy_config,
                'performance': performance
            })
        except Exception as e:
            logging.error(f"评估策略 {strategy_id} 时发生错误: {e}")

    # 5. 对结果进行排序并展示
    if evaluation_results:
        # 根据夏普比率对策略进行排序
        sorted_results = sorted(evaluation_results, key=lambda x: x['performance']['sharpe_ratio'], reverse=True)

        logging.info("\n--- 策略评估排行榜 ---")
        for result in sorted_results:
            perf = result['performance']
            logging.info(
                f"  策略 ID: {result['strategy_id']}, "
                f"总回报: {perf['total_return']:.2%}, "
                f"夏普比率: {perf['sharpe_ratio']:.2f}, "
                f"最大回撤: {perf['max_drawdown']:.2%}"
            )
    else:
        logging.warning("没有成功评估的策略。")

    logging.info("流程结束。")

if __name__ == "__main__":
    main()