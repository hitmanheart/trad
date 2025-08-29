#!/usr/bin/env python3

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json
import logging
from datetime import datetime

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def diagnose_autogen_problems():
    """诊断自动策略生成中的问题"""
    logger.info("=== 开始诊断自动策略生成问题 ===")
    
    # 1. 检查搜索空间配置
    logger.info("1. 检查搜索空间配置...")
    try:
        with open('autogen/search_space.json', 'r') as f:
            search_space = json.load(f)
        logger.info(f"搜索空间配置: {search_space}")
        
        symbols = search_space.get('symbols', [])
        logger.info(f"配置的股票代码: {symbols}")
        
        if not symbols:
            logger.error("❌ 搜索空间中没有配置股票代码!")
            return False
            
    except FileNotFoundError:
        logger.error("❌ 搜索空间配置文件不存在: autogen/search_space.json")
        return False
    except Exception as e:
        logger.error(f"❌ 读取搜索空间配置失败: {e}")
        return False
    
    # 2. 测试数据加载
    logger.info("2. 测试数据加载...")
    try:
        from data.data_loader import DataLoader
        
        data_loader = DataLoader.get_instance()
        logger.info("✅ DataLoader初始化成功")
        
        # 测试加载股票数据
        test_symbol = symbols[0]  # 使用配置中的第一个股票
        start_date = '2023-01-01'
        end_date = '2023-12-31'
        
        logger.info(f"正在测试加载股票数据: {test_symbol}")
        
        # 尝试加载数据
        data = data_loader.load_stock_data(
            symbol=test_symbol,
            start_date=start_date,
            end_date=end_date
        )
        
        if data.empty:
            logger.error(f"❌ 股票 {test_symbol} 数据为空")
            
            # 详细诊断数据源问题
            logger.info("正在诊断数据源...")
            
            # 检查各个数据源
            sources = ['tushare', 'akshare', 'baostock']
            for source in sources:
                try:
                    logger.info(f"尝试从 {source} 加载数据...")
                    source_data = data_loader.load_stock_data(
                        symbol=test_symbol,
                        start_date=start_date,
                        end_date=end_date,
                        data_config={'source': source}
                    )
                    
                    if not source_data.empty:
                        logger.info(f"✅ {source} 数据源可用，数据量: {len(source_data)} 行")
                        logger.info(f"数据时间范围: {source_data.index.min()} 到 {source_data.index.max()}")
                        logger.info(f"数据列: {list(source_data.columns)}")
                    else:
                        logger.warning(f"⚠️ {source} 数据源返回空数据")
                        
                except Exception as e:
                    logger.error(f"❌ {source} 数据源加载失败: {e}")
            
            return False
        else:
            logger.info(f"✅ 成功加载数据，数据量: {len(data)} 行")
            logger.info(f"数据时间范围: {data.index.min()} 到 {data.index.max()}")
            logger.info(f"数据列: {list(data.columns)}")
            
    except Exception as e:
        logger.error(f"❌ 数据加载测试失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False
    
    # 3. 测试回测引擎
    logger.info("3. 测试回测引擎...")
    try:
        from backtest.engine.backtest_engine import BacktestEngine
        
        engine = BacktestEngine()
        logger.info("✅ BacktestEngine初始化成功")
        
        # 测试回测引擎的数据加载
        test_data = engine.load_data(
            symbol=test_symbol,
            start_date=start_date,
            end_date=end_date
        )
        
        if test_data.empty:
            logger.error(f"❌ 回测引擎加载数据为空: {test_symbol}")
            return False
        else:
            logger.info(f"✅ 回测引擎数据加载成功，数据量: {len(test_data)} 行")
            
    except Exception as e:
        logger.error(f"❌ 回测引擎测试失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False
    
    # 4. 测试策略生成器
    logger.info("4. 测试策略生成器...")
    try:
        from autogen.generator import StrategyGenerator
        
        generator = StrategyGenerator(search_space)
        logger.info("✅ StrategyGenerator初始化成功")
        
        # 生成一个测试策略
        test_strategy = generator.generate("test_strategy")
        logger.info(f"✅ 策略生成成功: {test_strategy}")
        
    except Exception as e:
        logger.error(f"❌ 策略生成器测试失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False
    
    # 5. 测试策略评估器
    logger.info("5. 测试策略评估器...")
    try:
        from autogen.evaluator import StrategyEvaluator
        
        evaluator = StrategyEvaluator(engine)
        logger.info("✅ StrategyEvaluator初始化成功")
        
        # 尝试评估测试策略
        logger.info("正在评估测试策略...")
        performance = evaluator.evaluate(test_strategy, start_date, end_date)
        
        logger.info(f"评估结果: {performance}")
        
        if performance.get('total_return', -1) == -1.0:
            logger.warning("⚠️ 策略回报率为-100%，可能存在问题")
        else:
            logger.info("✅ 策略评估完成")
            
    except Exception as e:
        logger.error(f"❌ 策略评估器测试失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False
    
    # 6. 检查生成的策略类
    logger.info("6. 检查生成的策略类...")
    try:
        from autogen.generated_strategy import GeneratedStrategy
        logger.info("✅ GeneratedStrategy类可以导入")
        
        # 检查基类
        from core.strategies.base import BaseStrategy
        logger.info("✅ BaseStrategy基类可以导入")
        
    except Exception as e:
        logger.error(f"❌ 策略类导入失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False
    
    logger.info("=== 诊断完成 ===")
    return True

if __name__ == "__main__":
    success = diagnose_autogen_problems()
    if success:
        print("🎉 诊断完成，未发现严重问题")
    else:
        print("❌ 发现问题，请查看日志详情")