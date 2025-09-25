#!/usr/bin/env python3
"""
训练AI交易员模型的脚本
用于实际训练TrendTrader和OpportunisticTrader模型
"""

# 标准库导入
import sys

from datetime import datetime, timedelta
from pathlib import Path

# 第三方库导入
import numpy as np
import pandas as pd

# 项目内部导入
from core.logging.log_config import get_logger
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_trend import TrendTrader
from trad_data.loader.data_loader import DataLoader

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# from core.utils import get_trading_dates  # 函数不存在，暂时注释

def get_trading_dates(start_date: str, end_date: str) -> list:
    """生成交易日期列表（简单实现，使用工作日）"""
    return pd.bdate_range(start=start_date, end=end_date).strftime('%Y-%m-%d').tolist()

# 设置日志
logger = get_logger(__name__)

def load_training_data(symbols: list, start_date: str, end_date: str) -> pd.DataFrame:
    """
    加载训练数据
    
    Args:
        symbols: 股票代码列表
        start_date: 开始日期
        end_date: 结束日期
        
    Returns:
        训练数据DataFrame
    """
    try:
        data_loader = DataLoader()
        
        # 加载多只股票的数据并合并
        all_data = []
        for symbol in symbols[:5]:  # 限制为前5只股票以加快训练
            try:
                symbol_data = data_loader.load_stock_data(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date
                )
                if not symbol_data.empty:
                    symbol_data['symbol'] = symbol
                    all_data.append(symbol_data)
                    logger.info(f"加载股票 {symbol} 数据: {len(symbol_data)} 条记录")
            except Exception as e:
                logger.warning(f"加载股票 {symbol} 数据失败: {e}")
                continue
        
        if not all_data:
            logger.error("未能加载任何股票数据")
            return pd.DataFrame()
            
        # 合并所有数据
        combined_data = pd.concat(all_data, ignore_index=True)
        logger.info(f"总共加载了 {len(combined_data)} 条训练数据")
        
        return combined_data
        
    except Exception as e:
        logger.error(f"加载训练数据失败: {e}")
        return pd.DataFrame()

def create_sample_data() -> pd.DataFrame:
    """
    创建示例训练数据（如果无法加载真实数据）
    """
    # 生成60天的示例数据
    dates = pd.date_range(start='2024-01-01', periods=60, freq='D')
    
    data = []
    for i, date in enumerate(dates):
        # 模拟价格走势
        base_price = 100 + np.sin(i * 0.1) * 10
        volatility = 0.02
        
        open_price = base_price + np.random.normal(0, volatility * base_price)
        high_price = open_price + abs(np.random.normal(0, volatility * base_price))
        low_price = open_price - abs(np.random.normal(0, volatility * base_price))
        close_price = open_price + np.random.normal(0, volatility * base_price)
        volume = np.random.randint(1000000, 10000000)
        
        data.append({
            'date': date,
            'symbol': '000001.SZ',
            'open': open_price,
            'high': high_price,
            'low': low_price,
            'close': close_price,
            'volume': volume,
            'adj_close': close_price
        })
    
    df = pd.DataFrame(data)
    logger.info(f"创建了 {len(df)} 条示例训练数据")
    return df

def train_trend_trader(training_data: pd.DataFrame) -> bool:
    """
    训练趋势交易员
    
    Args:
        training_data: 训练数据
        
    Returns:
        训练是否成功
    """
    try:
        logger.info("开始训练TrendTrader...")
        
        # 创建趋势交易员实例
        trend_config = {
            "models": {
                "default_model_type": "PPO",
                "PPO": {
                    "policy": "MlpPolicy",
                    "verbose": 1
                }
            },
            "env": {
                "lookback_window": 20,
                "initial_balance": 100000,
                "transaction_cost": 0.001
            }
        }
        
        # TrendTrader只接受config参数
        trend_trader = TrendTrader(
            config=trend_config
        )
        
        # 准备数据 - TrendTrader需要stock_code, start_date, end_date参数
        prepared_data = trend_trader.prepare_data(
            stock_code="000001",
            start_date="2024-01-01",
            end_date="2024-03-31"
        )
        
        # 训练模型（使用较少的时间步以加快训练）
        trend_trader.train_model(prepared_data, total_timesteps=1000)
        
        # 保存模型
        trend_trader.save_model()
        
        logger.info("TrendTrader训练完成并已保存")
        return True
        
    except Exception as e:
        logger.error(f"TrendTrader训练失败: {e}")
        return False

def train_opportunistic_trader(training_data: pd.DataFrame) -> bool:
    """
    训练激进交易员
    
    Args:
        training_data: 训练数据
        
    Returns:
        训练是否成功
    """
    try:
        logger.info("开始训练OpportunisticTrader...")
        
        # 创建激进交易员实例
        opp_config = {
            "model": {
                "algorithm": "PPO",
                "total_timesteps": 1000,  # 使用较少的时间步以加快训练
                "train_params": {
                    "ppo": {
                        "learning_rate": 0.0003
                    }
                }
            },
            "env": {
                "lookback_window": 20,
                "initial_balance": 100000,
                "transaction_cost": 0.001
            }
        }
        
        # OpportunisticTrader接受config和kwargs
        opp_trader = OpportunisticTrader(
            config=opp_config,
            trader_id="opportunistic_001"
        )
        
        # 准备数据 - OpportunisticTrader需要stock_code, start_date, end_date参数
        prepared_data = opp_trader.prepare_data(
            stock_code="000001",
            start_date="2024-01-01",
            end_date="2024-03-31"
        )
        
        # 训练模型
        opp_trader.train_model(prepared_data)
        
        # 保存模型
        opp_trader.save_model()
        
        logger.info("OpportunisticTrader训练完成并已保存")
        return True
        
    except Exception as e:
        logger.error(f"OpportunisticTrader训练失败: {e}")
        return False

def main():
    """
    主函数：训练AI交易员模型
    """
    logger.info("开始AI交易员模型训练...")
    
    # 尝试加载候选池数据
    candidates_file = project_root / "_audit_out" / "artifacts" / "candidates.parquet"
    
    if candidates_file.exists():
        try:
            candidates_df = pd.read_parquet(candidates_file)
            symbols = candidates_df['symbol'].tolist()[:10]  # 取前10只股票
            logger.info(f"从候选池加载了 {len(symbols)} 只股票用于训练")
            
            # 设置训练数据时间范围（最近3个月）
            end_date = datetime.now().strftime('%Y-%m-%d')
            start_date = (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')
            
            # 加载训练数据
            training_data = load_training_data(symbols, start_date, end_date)
            
        except Exception as e:
            logger.warning(f"加载候选池数据失败: {e}，将使用示例数据")
            training_data = create_sample_data()
    else:
        logger.info("候选池文件不存在，使用示例数据进行训练")
        training_data = create_sample_data()
    
    if training_data.empty:
        logger.error("无法获取训练数据，训练终止")
        return False
    
    # 训练结果统计
    results = {
        'trend_trader': False,
        'opportunistic_trader': False
    }
    
    # 训练趋势交易员
    results['trend_trader'] = train_trend_trader(training_data)
    
    # 训练激进交易员
    results['opportunistic_trader'] = train_opportunistic_trader(training_data)
    
    # 输出训练结果
    logger.info("=== 训练结果汇总 ===")
    logger.info(f"TrendTrader训练: {'成功' if results['trend_trader'] else '失败'}")
    logger.info(f"OpportunisticTrader训练: {'成功' if results['opportunistic_trader'] else '失败'}")
    
    success_count = sum(results.values())
    logger.info(f"总体训练成功率: {success_count}/2 ({success_count/2*100:.1f}%)")
    
    return success_count == 2

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
