#!/usr/bin/env python3
"""
交易系统试运行脚本

基于现有架构实现的最小可用交易流程：
数据加载 -> 股票筛选 -> 策略仲裁 -> 模拟交易 -> 结果分析

功能特点：
- 使用本地已有的股票数据（5484个文件，2023-2024年数据）
- 基于成交量和价格变化的智能股票筛选
- 多策略仲裁（动量、反转、稳健）
- 模拟交易执行和风险控制
- 详细的性能监控和结果输出
"""

import json
import sys

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

# 添加项目路径
sys.path.append('/app')
sys.path.append('/app/core')
sys.path.append('/app/strategies')

class TrialRunEngine:
    """试运行引擎"""
    
    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {
            'max_stocks': 10,
            'min_volume': 1000000,  # 最小成交量
            'lookback_days': 20,    # 回看天数
            'position_size': 10000, # 每个仓位大小
            'max_positions': 5      # 最大持仓数
        }
        self.results = {
            'start_time': datetime.now(),
            'data_stats': {},
            'selected_stocks': [],
            'strategies': [],
            'trades': [],
            'performance': {}
        }
        
    def load_market_data(self) -> Optional[pd.DataFrame]:
        """加载市场数据"""
        print("=== 第一步：加载市场数据 ===")
        
        data_dir = Path('/app/trad_data/unified/raw/stock/daily')
        if not data_dir.exists():
            print("✗ 数据目录不存在")
            return None
        
        # 获取所有CSV文件
        csv_files = list(data_dir.glob('*.csv'))
        total_files = len(csv_files)
        
        if total_files == 0:
            print("✗ 没有找到数据文件")
            return None
            
        print(f"发现 {total_files} 个股票数据文件")
        
        # 为了试运行效率，只加载部分数据
        sample_size = min(50, total_files)  # 最多50只股票
        selected_files = csv_files[:sample_size]
        
        data_list = []
        success_count = 0
        
        for csv_file in selected_files:
            try:
                df = pd.read_csv(csv_file)
                if not df.empty and len(df) >= 10:  # 至少10条记录
                    # 确保有symbol列
                    if 'symbol' not in df.columns:
                        symbol = csv_file.stem.split('_')[0]
                        df['symbol'] = symbol
                    
                    # 确保日期列格式正确
                    if 'date' in df.columns:
                        df['date'] = pd.to_datetime(df['date'])
                        # 只取最近的数据
                        df = df.tail(self.config['lookback_days'])
                    
                    data_list.append(df)
                    success_count += 1
                    
            except Exception as e:
                print(f"  警告：加载 {csv_file.name} 失败: {e}")
        
        if data_list:
            combined_data = pd.concat(data_list, ignore_index=True)
            
            # 数据统计
            self.results['data_stats'] = {
                'total_files': total_files,
                'loaded_files': success_count,
                'total_records': len(combined_data),
                'unique_stocks': combined_data['symbol'].nunique(),
                'date_range': {
                    'start': combined_data['date'].min().strftime('%Y-%m-%d'),
                    'end': combined_data['date'].max().strftime('%Y-%m-%d')
                }
            }
            
            print("✓ 数据加载成功")
            print(f"  - 成功加载: {success_count}/{sample_size} 个文件")
            print(f"  - 总记录数: {len(combined_data):,}")
            print(f"  - 股票数量: {combined_data['symbol'].nunique()}")
            print(f"  - 时间范围: {self.results['data_stats']['date_range']['start']} 到 {self.results['data_stats']['date_range']['end']}")
            
            return combined_data
        else:
            print("✗ 没有成功加载任何数据")
            return None
    
    def select_stocks(self, data: pd.DataFrame) -> List[str]:
        """股票筛选"""
        print("\n=== 第二步：智能股票筛选 ===")
        
        if data is None or data.empty:
            print("✗ 数据为空，跳过股票筛选")
            return []
        
        try:
            # 计算每只股票的关键指标
            stock_metrics = []
            
            for symbol in data['symbol'].unique():
                stock_data = data[data['symbol'] == symbol].sort_values('date')
                
                if len(stock_data) < 5:  # 数据太少
                    continue
                
                # 计算指标
                recent_data = stock_data.tail(10)
                
                metrics = {
                    'symbol': symbol,
                    'avg_volume': recent_data['volume'].mean() if 'volume' in recent_data.columns else 0,
                    'price_volatility': recent_data['close'].std() if 'close' in recent_data.columns else 0,
                    'price_trend': recent_data['close'].pct_change().mean() if 'close' in recent_data.columns else 0,
                    'latest_price': recent_data['close'].iloc[-1] if 'close' in recent_data.columns else 0,
                    'data_quality': len(stock_data) / self.config['lookback_days']  # 数据完整度
                }
                
                stock_metrics.append(metrics)
            
            # 转换为DataFrame便于筛选
            metrics_df = pd.DataFrame(stock_metrics)
            
            if metrics_df.empty:
                print("✗ 没有计算出有效指标")
                return []
            
            # 筛选条件
            filtered = metrics_df[
                (metrics_df['avg_volume'] >= self.config['min_volume']) &
                (metrics_df['data_quality'] >= 0.5) &  # 数据完整度至少50%
                (metrics_df['latest_price'] > 0)
            ]
            
            if filtered.empty:
                print("  警告：严格筛选后无股票，放宽条件...")
                # 放宽条件
                filtered = metrics_df[
                    (metrics_df['data_quality'] >= 0.3) &
                    (metrics_df['latest_price'] > 0)
                ].head(self.config['max_stocks'])
            
            # 按综合评分排序
            filtered['score'] = (
                filtered['avg_volume'] / filtered['avg_volume'].max() * 0.3 +
                abs(filtered['price_trend']) * 0.4 +
                filtered['data_quality'] * 0.3
            )
            
            selected = filtered.nlargest(self.config['max_stocks'], 'score')
            selected_stocks = selected['symbol'].tolist()
            
            self.results['selected_stocks'] = [
                {
                    'symbol': row['symbol'],
                    'score': row['score'],
                    'avg_volume': row['avg_volume'],
                    'price_trend': row['price_trend'],
                    'latest_price': row['latest_price']
                }
                for _, row in selected.iterrows()
            ]
            
            print(f"✓ 股票筛选完成，选中 {len(selected_stocks)} 只股票")
            for i, stock_info in enumerate(self.results['selected_stocks'][:5], 1):
                print(f"  {i}. {stock_info['symbol']}: 评分={stock_info['score']:.3f}, 趋势={stock_info['price_trend']:.4f}")
            
            return selected_stocks
            
        except Exception as e:
            print(f"✗ 股票筛选失败: {e}")
            return []
    
    def generate_strategies(self, selected_stocks: List[str], data: pd.DataFrame) -> List[Dict]:
        """策略生成与仲裁"""
        print("\n=== 第三步：策略生成与仲裁 ===")
        
        if not selected_stocks or data is None:
            print("✗ 前置条件不满足，跳过策略生成")
            return []
        
        strategies = []
        
        try:
            for symbol in selected_stocks:
                stock_data = data[data['symbol'] == symbol].sort_values('date')
                
                if stock_data.empty or len(stock_data) < 5:
                    continue
                
                # 获取最近数据进行分析
                recent_data = stock_data.tail(10)
                
                # 计算技术指标
                price_change = recent_data['close'].pct_change().mean()
                volatility = recent_data['close'].std() / recent_data['close'].mean()
                volume_trend = recent_data['volume'].pct_change().mean() if 'volume' in recent_data.columns else 0
                
                # 策略决策逻辑
                strategy_type = 'hold'
                signal = 'HOLD'
                confidence = 0.5
                
                # 动量策略
                if price_change > 0.02 and volume_trend > 0.1:
                    strategy_type = 'momentum'
                    signal = 'BUY'
                    confidence = min(0.9, 0.5 + abs(price_change) * 10)
                
                # 反转策略
                elif price_change < -0.02 and volatility < 0.05:
                    strategy_type = 'contrarian'
                    signal = 'BUY'
                    confidence = min(0.8, 0.5 + abs(price_change) * 8)
                
                # 卖出信号
                elif price_change < -0.03 or volatility > 0.1:
                    strategy_type = 'risk_control'
                    signal = 'SELL'
                    confidence = min(0.9, 0.6 + abs(price_change) * 5)
                
                strategy = {
                    'symbol': symbol,
                    'strategy_type': strategy_type,
                    'signal': signal,
                    'confidence': confidence,
                    'price_change': price_change,
                    'volatility': volatility,
                    'volume_trend': volume_trend,
                    'current_price': recent_data['close'].iloc[-1],
                    'timestamp': datetime.now()
                }
                
                strategies.append(strategy)
                
                print(f"  ✓ {symbol}: {strategy_type.upper()} -> {signal} (置信度: {confidence:.2f})")
            
            self.results['strategies'] = strategies
            
            # 统计策略分布
            strategy_counts = {}
            signal_counts = {}
            for s in strategies:
                strategy_counts[s['strategy_type']] = strategy_counts.get(s['strategy_type'], 0) + 1
                signal_counts[s['signal']] = signal_counts.get(s['signal'], 0) + 1
            
            print(f"\n✓ 策略生成完成，共 {len(strategies)} 个策略")
            print(f"  策略分布: {strategy_counts}")
            print(f"  信号分布: {signal_counts}")
            
            return strategies
            
        except Exception as e:
            print(f"✗ 策略生成失败: {e}")
            return []
    
    def execute_paper_trading(self, strategies: List[Dict]) -> List[Dict]:
        """模拟交易执行"""
        print("\n=== 第四步：模拟交易执行 ===")
        
        if not strategies:
            print("✗ 没有策略，跳过交易执行")
            return []
        
        trades = []
        portfolio_value = 100000  # 初始资金10万
        current_positions = 0
        
        try:
            for strategy in strategies:
                if strategy['signal'] in ['BUY', 'SELL'] and strategy['confidence'] > 0.6:
                    
                    # 风险控制：限制最大持仓数
                    if strategy['signal'] == 'BUY' and current_positions >= self.config['max_positions']:
                        print(f"  跳过 {strategy['symbol']} BUY：已达最大持仓数")
                        continue
                    
                    # 计算交易数量
                    if strategy['signal'] == 'BUY':
                        trade_value = min(self.config['position_size'], portfolio_value * 0.2)  # 最多20%仓位
                        quantity = int(trade_value / strategy['current_price'] / 100) * 100  # 整手交易
                    else:
                        quantity = 100  # 卖出固定数量
                    
                    if quantity > 0:
                        trade = {
                            'symbol': strategy['symbol'],
                            'action': strategy['signal'],
                            'strategy_type': strategy['strategy_type'],
                            'quantity': quantity,
                            'price': strategy['current_price'],
                            'value': quantity * strategy['current_price'],
                            'confidence': strategy['confidence'],
                            'timestamp': datetime.now(),
                            'trade_id': f"T{len(trades)+1:04d}"
                        }
                        
                        trades.append(trade)
                        
                        # 更新持仓和资金
                        if strategy['signal'] == 'BUY':
                            current_positions += 1
                            portfolio_value -= trade['value']
                        else:
                            current_positions = max(0, current_positions - 1)
                            portfolio_value += trade['value']
                        
                        print(f"  ✓ {trade['trade_id']}: {strategy['signal']} {trade['symbol']} {quantity}股 @ ¥{strategy['current_price']:.2f}")
            
            self.results['trades'] = trades
            
            # 交易统计
            if trades:
                buy_trades = [t for t in trades if t['action'] == 'BUY']
                sell_trades = [t for t in trades if t['action'] == 'SELL']
                total_buy_value = sum(t['value'] for t in buy_trades)
                total_sell_value = sum(t['value'] for t in sell_trades)
                
                print("\n✓ 模拟交易完成")
                print(f"  - 总交易数: {len(trades)}")
                print(f"  - 买入交易: {len(buy_trades)} 笔，价值: ¥{total_buy_value:,.2f}")
                print(f"  - 卖出交易: {len(sell_trades)} 笔，价值: ¥{total_sell_value:,.2f}")
                print(f"  - 剩余资金: ¥{portfolio_value:,.2f}")
                print(f"  - 当前持仓: {current_positions} 只股票")
            else:
                print("\n⚠ 没有生成任何交易")
            
            return trades
            
        except Exception as e:
            print(f"✗ 模拟交易执行失败: {e}")
            return []
    
    def analyze_performance(self) -> Dict:
        """性能分析"""
        print("\n=== 第五步：性能分析 ===")
        
        end_time = datetime.now()
        duration = (end_time - self.results['start_time']).total_seconds()
        
        performance = {
            'execution_time': duration,
            'data_processing_rate': self.results['data_stats'].get('total_records', 0) / max(duration, 1),
            'strategy_success_rate': 0,
            'trade_execution_rate': 0,
            'overall_score': 0
        }
        
        # 计算成功率
        if self.results['selected_stocks']:
            strategy_count = len(self.results['strategies'])
            stock_count = len(self.results['selected_stocks'])
            performance['strategy_success_rate'] = strategy_count / stock_count if stock_count > 0 else 0
        
        if self.results['strategies']:
            trade_count = len(self.results['trades'])
            strategy_count = len(self.results['strategies'])
            performance['trade_execution_rate'] = trade_count / strategy_count if strategy_count > 0 else 0
        
        # 综合评分
        performance['overall_score'] = (
            min(1.0, performance['strategy_success_rate']) * 0.3 +
            min(1.0, performance['trade_execution_rate']) * 0.3 +
            min(1.0, performance['data_processing_rate'] / 1000) * 0.2 +
            (1.0 if duration < 60 else 0.5) * 0.2
        )
        
        self.results['performance'] = performance
        self.results['end_time'] = end_time
        
        print("✓ 性能分析完成")
        print(f"  - 执行时间: {duration:.2f} 秒")
        print(f"  - 数据处理速度: {performance['data_processing_rate']:.0f} 条/秒")
        print(f"  - 策略成功率: {performance['strategy_success_rate']:.1%}")
        print(f"  - 交易执行率: {performance['trade_execution_rate']:.1%}")
        print(f"  - 综合评分: {performance['overall_score']:.2f}/1.00")
        
        return performance
    
    def generate_report(self) -> str:
        """生成试运行报告"""
        print("\n=== 生成试运行报告 ===")
        
        report_data = {
            'trial_run_summary': {
                'timestamp': self.results['start_time'].strftime('%Y-%m-%d %H:%M:%S'),
                'duration_seconds': (self.results['end_time'] - self.results['start_time']).total_seconds(),
                'overall_score': self.results['performance']['overall_score']
            },
            'data_statistics': self.results['data_stats'],
            'selected_stocks': self.results['selected_stocks'],
            'strategies': [{
                'symbol': s['symbol'],
                'strategy_type': s['strategy_type'],
                'signal': s['signal'],
                'confidence': s['confidence']
            } for s in self.results['strategies']],
            'trades': [{
                'trade_id': t['trade_id'],
                'symbol': t['symbol'],
                'action': t['action'],
                'quantity': t['quantity'],
                'price': t['price'],
                'value': t['value']
            } for t in self.results['trades']],
            'performance_metrics': self.results['performance']
        }
        
        # 保存报告
        report_file = f"/app/trial_run_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        
        try:
            with open(report_file, 'w', encoding='utf-8') as f:
                json.dump(report_data, f, ensure_ascii=False, indent=2, default=str)
            
            print(f"✓ 报告已保存: {report_file}")
            return report_file
            
        except Exception as e:
            print(f"✗ 报告保存失败: {e}")
            return ""
    
    def run_trial(self) -> bool:
        """执行完整的试运行流程"""
        print("🚀 开始交易系统试运行")
        print(f"启动时间: {self.results['start_time'].strftime('%Y-%m-%d %H:%M:%S')}")
        print("=" * 60)
        
        try:
            # 1. 加载数据
            data = self.load_market_data()
            if data is None:
                return False
            
            # 2. 股票筛选
            selected_stocks = self.select_stocks(data)
            if not selected_stocks:
                return False
            
            # 3. 策略生成
            strategies = self.generate_strategies(selected_stocks, data)
            if not strategies:
                return False
            
            # 4. 模拟交易
            trades = self.execute_paper_trading(strategies)
            
            # 5. 性能分析
            performance = self.analyze_performance()
            
            # 6. 生成报告
            report_file = self.generate_report()
            
            # 最终结果
            print("\n" + "=" * 60)
            success = performance['overall_score'] >= 0.6
            
            if success:
                print("🎉 试运行成功完成！")
                print(f"   综合评分: {performance['overall_score']:.2f}/1.00")
                print(f"   处理股票: {len(selected_stocks)} 只")
                print(f"   生成策略: {len(strategies)} 个")
                print(f"   执行交易: {len(trades)} 笔")
            else:
                print("⚠️  试运行完成，但性能有待提升")
                print(f"   综合评分: {performance['overall_score']:.2f}/1.00 (目标: ≥0.60)")
            
            if report_file:
                print(f"   详细报告: {report_file}")
            
            return success
            
        except Exception as e:
            print(f"\n❌ 试运行过程中发生错误: {e}")
            return False

def main():
    """主函数"""
    # 创建试运行引擎
    engine = TrialRunEngine({
        'max_stocks': 15,
        'min_volume': 500000,
        'lookback_days': 20,
        'position_size': 8000,
        'max_positions': 6
    })
    
    # 执行试运行
    success = engine.run_trial()
    
    # 退出码
    sys.exit(0 if success else 1)

if __name__ == '__main__':
    main()
