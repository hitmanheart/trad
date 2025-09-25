#!/usr/bin/env python3
"""
C4 融合/调度脚本
基于C3角色策略生成融合后的交易计划
"""

import json

from datetime import datetime
from pathlib import Path
from typing import Any, Dict

import pandas as pd


def load_strategies(c3_dir: Path) -> Dict[str, pd.DataFrame]:
    """加载C3策略数据"""
    strategies = {}
    
    # 加载趋势策略
    trend_file = c3_dir / 'strategies_trend.parquet'
    if trend_file.exists():
        strategies['trend'] = pd.read_parquet(trend_file)
        print(f'加载趋势策略: {len(strategies["trend"])} 条记录')
    
    # 加载机会型策略
    opportunistic_file = c3_dir / 'strategies_opportunistic.parquet'
    if opportunistic_file.exists():
        strategies['opportunistic'] = pd.read_parquet(opportunistic_file)
        print(f'加载机会型策略: {len(strategies["opportunistic"])} 条记录')
    
    # 加载合并策略
    combined_file = c3_dir / 'strategies_combined.parquet'
    if combined_file.exists():
        strategies['combined'] = pd.read_parquet(combined_file)
        print(f'加载合并策略: {len(strategies["combined"])} 条记录')
    
    return strategies

def calculate_fusion_weights(strategies: Dict[str, pd.DataFrame]) -> pd.DataFrame:
    """计算融合权重"""
    if 'combined' in strategies:
        base_df = strategies['combined'].copy()
    else:
        # 如果没有合并策略，手动合并
        all_strategies = []
        for name, df in strategies.items():
            df_copy = df.copy()
            df_copy['source_strategy'] = name
            all_strategies.append(df_copy)
        base_df = pd.concat(all_strategies, ignore_index=True)
    
    # 确保必要的列存在
    if 'target_weight' not in base_df.columns:
        base_df['target_weight'] = 0.02  # 默认权重2%
    if 'confidence' not in base_df.columns:
        base_df['confidence'] = 0.8  # 默认置信度80%
    
    # 应用融合逻辑
    fusion_plan = []
    
    for symbol in base_df['symbol'].unique():
        symbol_strategies = base_df[base_df['symbol'] == symbol]
        
        # 计算加权平均权重
        total_confidence = symbol_strategies['confidence'].sum()
        if total_confidence > 0:
            weighted_target = (
                symbol_strategies['target_weight'] * symbol_strategies['confidence']
            ).sum() / total_confidence
        else:
            weighted_target = symbol_strategies['target_weight'].mean()
        
        # 确定最终动作
        buy_signals = (symbol_strategies['signal'] == 'buy').sum()
        sell_signals = (symbol_strategies['signal'] == 'sell').sum()
        hold_signals = (symbol_strategies['signal'] == 'hold').sum()
        
        if buy_signals > sell_signals:
            action = 'buy'
        elif sell_signals > buy_signals:
            action = 'sell'
        else:
            action = 'hold'
        
        # 生成理由
        rationale_parts = []
        if buy_signals > 0:
            rationale_parts.append(f'{buy_signals}个买入信号')
        if sell_signals > 0:
            rationale_parts.append(f'{sell_signals}个卖出信号')
        if hold_signals > 0:
            rationale_parts.append(f'{hold_signals}个持有信号')
        
        rationale = (
            f"融合决策: {', '.join(rationale_parts)}，"
            f"平均置信度{symbol_strategies['confidence'].mean():.2f}"
        )
        
        fusion_plan.append({
            'symbol': symbol,
            'action': action,
            'target_weight': min(1.0, max(0.0, weighted_target)),  # 确保在[0,1]范围内
            'rationale': rationale,
            'confidence': symbol_strategies['confidence'].mean(),
            'strategy_count': len(symbol_strategies)
        })
    
    return pd.DataFrame(fusion_plan)

def apply_risk_constraints(plan_df: pd.DataFrame) -> pd.DataFrame:
    """应用风险约束"""
    # 总权重约束（不超过95%）
    total_weight = plan_df['target_weight'].sum()
    if total_weight > 0.95:
        scale_factor = 0.95 / total_weight
        plan_df['target_weight'] *= scale_factor
        print(f'应用总权重约束，缩放因子: {scale_factor:.3f}')
    
    # 单个股票权重约束（不超过10%）
    max_single_weight = 0.10
    over_weight_mask = plan_df['target_weight'] > max_single_weight
    if over_weight_mask.any():
        plan_df.loc[over_weight_mask, 'target_weight'] = max_single_weight
        print(f'调整{over_weight_mask.sum()}只股票的权重至{max_single_weight:.1%}')
    
    # 最小权重过滤（低于0.5%的设为0）
    min_weight = 0.005
    small_weight_mask = plan_df['target_weight'] < min_weight
    if small_weight_mask.any():
        plan_df.loc[small_weight_mask, 'target_weight'] = 0.0
        plan_df.loc[small_weight_mask, 'action'] = 'hold'
        print(f'过滤{small_weight_mask.sum()}只权重过小的股票')
    
    return plan_df

def generate_fusion_stats(plan_df: pd.DataFrame, strategies: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    """生成融合统计报告"""
    stats = {
        'timestamp': datetime.now().isoformat(),
        'total_symbols': len(plan_df),
        'total_weight': float(plan_df['target_weight'].sum()),
        'action_distribution': {
            'buy': int((plan_df['action'] == 'buy').sum()),
            'hold': int((plan_df['action'] == 'hold').sum()),
            'sell': int((plan_df['action'] == 'sell').sum())
        },
        'weight_stats': {
            'mean_weight': float(plan_df['target_weight'].mean()),
            'max_weight': float(plan_df['target_weight'].max()),
            'min_weight': float(
                plan_df[plan_df['target_weight'] > 0]['target_weight'].min()
            ) if (plan_df['target_weight'] > 0).any() else 0.0
        },
        'confidence_stats': {
            'mean_confidence': float(plan_df['confidence'].mean()),
            'min_confidence': float(plan_df['confidence'].min()),
            'max_confidence': float(plan_df['confidence'].max())
        },
        'source_strategies': {
            name: len(df) for name, df in strategies.items()
        },
        'fusion_success': True
    }
    
    return stats

def main():
    # 获取最新的test_run目录
    test_run_dir = Path('/app/runs')
    latest_run = sorted(test_run_dir.glob('test_run_*'))[-1]
    
    c3_dir = latest_run / 'C3_role_strategies'
    c4_dir = latest_run / 'C4_arbiter'
    c4_dir.mkdir(parents=True, exist_ok=True)
    
    print('开始C4融合/调度任务')
    print('输入目录:', str(c3_dir))
    print('输出目录:', str(c4_dir))
    
    # 加载策略数据
    strategies = load_strategies(c3_dir)
    if not strategies:
        print('错误: 未找到任何策略数据')
        return False
    
    # 计算融合权重
    print('\n计算融合权重...')
    fusion_plan = calculate_fusion_weights(strategies)
    
    # 应用风险约束
    print('\n应用风险约束...')
    fusion_plan = apply_risk_constraints(fusion_plan)
    
    # 保存融合计划
    plan_file = c4_dir / 'plan.parquet'
    fusion_plan.to_parquet(plan_file, index=False)
    print(f'\n融合计划保存至: {plan_file}')
    
    # 生成统计报告
    stats = generate_fusion_stats(fusion_plan, strategies)
    stats_file = c4_dir / 'fusion_stats.json'
    with open(stats_file, 'w', encoding='utf-8') as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    
    print(f'融合统计保存至: {stats_file}')
    
    # 打印结果摘要
    print('\nC4融合/调度完成')
    print('融合结果摘要:')
    print(f'- 总股票数: {stats["total_symbols"]}')
    print(f'- 总权重: {stats["total_weight"]:.1%}')
    print(f'- 买入信号: {stats["action_distribution"]["buy"]}')
    print(f'- 持有信号: {stats["action_distribution"]["hold"]}')
    print(f'- 卖出信号: {stats["action_distribution"]["sell"]}')
    print(f'- 平均权重: {stats["weight_stats"]["mean_weight"]:.2%}')
    print(f'- 最大权重: {stats["weight_stats"]["max_weight"]:.2%}')
    print(f'- 平均置信度: {stats["confidence_stats"]["mean_confidence"]:.2f}')
    
    return True

if __name__ == '__main__':
    success = main()
    exit(0 if success else 1)
