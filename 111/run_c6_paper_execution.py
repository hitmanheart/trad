#!/usr/bin/env python3
"""
C6 模拟撮合脚本
处理风控后的交易计划，进行模拟撮合、滑点、费用计算和对账
生成成交记录、投资组合快照和资金权益曲线
"""

import json
import logging
import uuid

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class PaperExecutionEngine:
    """模拟撮合引擎"""
    
    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        self.commission_rate = self.config.get('commission_rate', 0.00025)  # 万2.5手续费
        self.slippage_rate = self.config.get('slippage_rate', 0.0005)  # 万5滑点
        self.min_commission = self.config.get('min_commission', 5.0)  # 最低5元手续费
        
        # 交易规则
        self.lot_size = 100  # A股最小交易单位
        self.price_tick = 0.01  # 最小价格变动单位
        
        # 模拟市场数据（简化处理）
        self.market_prices = {}
        
    def load_market_data(self, symbols: List[str]) -> None:
        """加载市场数据（模拟）"""
        logger.info(f"加载市场数据，标的数量: {len(symbols)}")
        
        # 模拟价格数据
        for symbol in symbols:
            # 生成随机价格（实际应从数据源获取）
            base_price = np.random.uniform(10, 50)
            self.market_prices[symbol] = {
                'price': round(base_price, 2),
                'bid': round(base_price * 0.999, 2),
                'ask': round(base_price * 1.001, 2),
                'volume': np.random.randint(1000, 10000)
            }
            
        logger.info(f"市场数据加载完成，覆盖{len(self.market_prices)}只标的")
    
    def calculate_slippage(self, symbol: str, side: str, quantity: int) -> float:
        """计算滑点"""
        if symbol not in self.market_prices:
            return 0.0
            
        market_data = self.market_prices[symbol]
        base_price = market_data['price']
        
        # 简化滑点模型：基于交易量和方向
        volume_impact = min(quantity / market_data['volume'], 0.1)  # 最大10%冲击
        direction_multiplier = 1 if side == 'BUY' else -1
        
        slippage = base_price * self.slippage_rate * (1 + volume_impact) * direction_multiplier
        return round(slippage, 4)
    
    def calculate_commission(self, symbol: str, quantity: int, price: float) -> float:
        """计算手续费"""
        trade_value = quantity * price
        commission = trade_value * self.commission_rate
        return max(commission, self.min_commission)
    
    def execute_order(self, order: Dict) -> Dict:
        """执行单个订单"""
        symbol = order['symbol']
        action = order['action']
        target_weight = order['target_weight']
        
        # 模拟计算交易数量（简化处理）
        portfolio_value = 1000000  # 假设100万组合
        target_value = portfolio_value * target_weight
        
        if symbol not in self.market_prices:
            logger.warning(f"标的{symbol}无市场数据，跳过执行")
            return None
            
        market_data = self.market_prices[symbol]
        price = market_data['price']
        
        # 计算交易数量（向下取整到手数）
        if action in ['BUY', 'INCREASE']:
            quantity = int(target_value / price / self.lot_size) * self.lot_size
            side = 'BUY'
        elif action in ['SELL', 'DECREASE']:
            quantity = int(target_value / price / self.lot_size) * self.lot_size
            side = 'SELL'
        else:
            quantity = 0
            side = 'HOLD'
            
        if quantity == 0:
            return None
            
        # 计算滑点和手续费
        slippage = self.calculate_slippage(symbol, side, quantity)
        execution_price = price + slippage
        commission = self.calculate_commission(symbol, quantity, execution_price)
        
        # 生成成交记录
        fill = {
            'fill_id': str(uuid.uuid4()),
            'symbol': symbol,
            'side': side,
            'quantity': quantity,
            'price': round(execution_price, 2),
            'commission': round(commission, 2),
            'slippage': round(slippage, 4),
            'trade_value': round(quantity * execution_price, 2),
            'timestamp': datetime.now().isoformat(),
            'order_type': 'MARKET',
            'status': 'FILLED'
        }
        
        logger.info(f"执行订单: {symbol} {side} {quantity}股 @{execution_price:.2f}")
        return fill
    
    def execute_trading_plan(self, plan_df: pd.DataFrame) -> Tuple[List[Dict], Dict]:
        """执行交易计划"""
        logger.info(f"开始执行交易计划，订单数量: {len(plan_df)}")
        
        # 加载市场数据
        symbols = plan_df['symbol'].unique().tolist()
        self.load_market_data(symbols)
        
        fills = []
        execution_stats = {
            'total_orders': len(plan_df),
            'executed_orders': 0,
            'skipped_orders': 0,
            'total_commission': 0.0,
            'total_slippage': 0.0,
            'total_trade_value': 0.0
        }
        
        # 执行每个订单
        for _, order in plan_df.iterrows():
            fill = self.execute_order(order.to_dict())
            
            if fill:
                fills.append(fill)
                execution_stats['executed_orders'] += 1
                execution_stats['total_commission'] += fill['commission']
                execution_stats['total_slippage'] += abs(fill['slippage'])
                execution_stats['total_trade_value'] += fill['trade_value']
            else:
                execution_stats['skipped_orders'] += 1
        
        logger.info(f"交易计划执行完成，成交{execution_stats['executed_orders']}笔")
        return fills, execution_stats

class PortfolioTracker:
    """投资组合跟踪器"""
    
    def __init__(self, initial_cash: float = 1000000.0):
        self.initial_cash = initial_cash
        self.cash = initial_cash
        self.positions = {}  # {symbol: quantity}
        self.snapshots = []
        
    def update_from_fills(self, fills: List[Dict]) -> None:
        """根据成交记录更新投资组合"""
        logger.info(f"更新投资组合，成交记录数量: {len(fills)}")
        
        for fill in fills:
            symbol = fill['symbol']
            side = fill['side']
            quantity = fill['quantity']
            trade_value = fill['trade_value']
            commission = fill['commission']
            
            # 更新持仓
            if symbol not in self.positions:
                self.positions[symbol] = 0
                
            if side == 'BUY':
                self.positions[symbol] += quantity
                self.cash -= (trade_value + commission)
            elif side == 'SELL':
                self.positions[symbol] -= quantity
                self.cash += (trade_value - commission)
        
        # 清理零持仓
        self.positions = {k: v for k, v in self.positions.items() if v != 0}
        
        logger.info(f"投资组合更新完成，持仓标的数: {len(self.positions)}, 剩余现金: {self.cash:.2f}")
    
    def create_snapshot(self, market_prices: Dict) -> Dict:
        """创建投资组合快照"""
        timestamp = datetime.now()
        
        # 计算持仓市值
        position_values = {}
        total_position_value = 0.0
        
        for symbol, quantity in self.positions.items():
            if symbol in market_prices:
                price = market_prices[symbol]['price']
                value = quantity * price
                position_values[symbol] = {
                    'quantity': quantity,
                    'price': price,
                    'value': value
                }
                total_position_value += value
        
        total_value = self.cash + total_position_value
        
        snapshot = {
            'timestamp': timestamp.isoformat(),
            'cash': round(self.cash, 2),
            'position_value': round(total_position_value, 2),
            'total_value': round(total_value, 2),
            'return_rate': round((total_value - self.initial_cash) / self.initial_cash, 4),
            'positions': position_values,
            'position_count': len(self.positions)
        }
        
        self.snapshots.append(snapshot)
        return snapshot

def main():
    """主函数"""
    logger.info("开始C6模拟撮合任务")
    
    # 设置路径
    base_dir = Path("/app")
    c5_dir = base_dir / "runs" / "test_run_20250909_1450" / "C5_risk"
    c6_dir = base_dir / "runs" / "test_run_20250909_1450" / "C6_paper_exec"
    c6_dir.mkdir(parents=True, exist_ok=True)
    
    try:
        # 1. 加载风控后的交易计划
        plan_file = c5_dir / "plan_after_risk.parquet"
        if not plan_file.exists():
            logger.error(f"风控后交易计划文件不存在: {plan_file}")
            return
            
        plan_df = pd.read_parquet(plan_file)
        logger.info(f"加载风控后交易计划: {len(plan_df)}条记录")
        
        # 2. 初始化执行引擎
        execution_config = {
            'commission_rate': 0.00025,
            'slippage_rate': 0.0005,
            'min_commission': 5.0
        }
        
        engine = PaperExecutionEngine(execution_config)
        
        # 3. 执行交易计划
        fills, execution_stats = engine.execute_trading_plan(plan_df)
        
        # 4. 更新投资组合
        portfolio = PortfolioTracker(initial_cash=850000.0)  # 使用C5的现金数据
        portfolio.update_from_fills(fills)
        
        # 5. 创建投资组合快照
        snapshot = portfolio.create_snapshot(engine.market_prices)
        
        # 6. 保存结果
        # 保存成交记录
        if fills:
            fills_df = pd.DataFrame(fills)
            fills_file = c6_dir / "fills.parquet"
            fills_df.to_parquet(fills_file, index=False)
            logger.info(f"成交记录已保存: {fills_file}")
        
        # 保存投资组合快照（处理空positions结构）
        snapshot_for_save = snapshot.copy()
        if not snapshot_for_save['positions']:
            # 如果positions为空，添加占位符避免Parquet保存错误
            snapshot_for_save['positions'] = {'_placeholder': {'quantity': 0, 'price': 0.0, 'value': 0.0}}
        
        # 将positions转换为JSON字符串以便保存
        snapshot_for_save['positions_json'] = json.dumps(snapshot_for_save['positions'], ensure_ascii=False)
        del snapshot_for_save['positions']  # 删除原始positions字段
        
        snapshots_df = pd.DataFrame([snapshot_for_save])
        snapshots_file = c6_dir / "portfolio_snapshots.parquet"
        snapshots_df.to_parquet(snapshots_file, index=False)
        logger.info(f"投资组合快照已保存: {snapshots_file}")
        
        # 保存资金权益曲线（简化版）
        equity_curve = pd.DataFrame([
            {
                'date': datetime.now().date(),
                'cash': snapshot['cash'],
                'position_value': snapshot['position_value'],
                'total_value': snapshot['total_value'],
                'return_rate': snapshot['return_rate']
            }
        ])
        equity_file = c6_dir / "cash_equity_curve.parquet"
        equity_curve.to_parquet(equity_file, index=False)
        logger.info(f"资金权益曲线已保存: {equity_file}")
        
        # 保存执行统计
        stats_file = c6_dir / "execution_stats.json"
        with open(stats_file, 'w', encoding='utf-8') as f:
            json.dump(execution_stats, f, indent=2, ensure_ascii=False)
        logger.info(f"执行统计已保存: {stats_file}")
        
        # 7. 输出摘要
        logger.info("\n=== C6模拟撮合结果摘要 ===")
        logger.info(f"总订单数: {execution_stats['total_orders']}")
        logger.info(f"成交订单数: {execution_stats['executed_orders']}")
        logger.info(f"跳过订单数: {execution_stats['skipped_orders']}")
        logger.info(f"总交易金额: {execution_stats['total_trade_value']:,.2f}元")
        logger.info(f"总手续费: {execution_stats['total_commission']:,.2f}元")
        logger.info(f"总滑点成本: {execution_stats['total_slippage']:,.4f}元")
        logger.info(f"投资组合总值: {snapshot['total_value']:,.2f}元")
        logger.info(f"收益率: {snapshot['return_rate']:.2%}")
        logger.info(f"持仓标的数: {snapshot['position_count']}")
        
        logger.info("C6模拟撮合任务完成")
        
    except Exception as e:
        logger.error(f"C6模拟撮合任务失败: {e}")
        raise

if __name__ == "__main__":
    main()
