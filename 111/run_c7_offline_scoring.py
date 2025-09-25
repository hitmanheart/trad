#!/usr/bin/env python3
"""
C7 复盘评分脚本
基于C6模拟撮合的结果，生成复盘评分报告
"""

import json

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd


class OfflineScorer:
    """离线复盘评分器"""
    
    def __init__(self, run_dir: Path):
        self.run_dir = Path(run_dir)
        self.c6_dir = self.run_dir / "C6_paper_exec"
        self.c7_dir = self.run_dir / "C7_offline_score"
        self.c7_dir.mkdir(exist_ok=True)
        
        # 加载C6的输出文件
        self.fills_df = None
        self.portfolio_snapshots_df = None
        self.cash_equity_curve_df = None
        
    def load_c6_results(self):
        """加载C6模拟撮合的结果"""
        print("加载C6模拟撮合结果...")
        
        # 加载成交记录
        fills_file = self.c6_dir / "fills.parquet"
        if fills_file.exists():
            self.fills_df = pd.read_parquet(fills_file)
            print(f"加载成交记录: {len(self.fills_df)} 条")
        else:
            print("未找到成交记录文件")
            self.fills_df = pd.DataFrame()
            
        # 加载投资组合快照
        snapshots_file = self.c6_dir / "portfolio_snapshots.parquet"
        if snapshots_file.exists():
            self.portfolio_snapshots_df = pd.read_parquet(snapshots_file)
            print(f"加载投资组合快照: {len(self.portfolio_snapshots_df)} 条")
        else:
            print("未找到投资组合快照文件")
            self.portfolio_snapshots_df = pd.DataFrame()
            
        # 加载资金权益曲线
        equity_file = self.c6_dir / "cash_equity_curve.parquet"
        if equity_file.exists():
            self.cash_equity_curve_df = pd.read_parquet(equity_file)
            print(f"加载资金权益曲线: {len(self.cash_equity_curve_df)} 条")
        else:
            print("未找到资金权益曲线文件")
            self.cash_equity_curve_df = pd.DataFrame()
            
    def calculate_performance_metrics(self):
        """计算性能指标"""
        print("计算性能指标...")
        
        metrics = {
            "total_return": 0.0,
            "annualized_return": 0.0,
            "volatility": 0.0,
            "sharpe_ratio": 0.0,
            "max_drawdown": 0.0,
            "calmar_ratio": 0.0,
            "win_rate": 0.0,
            "profit_factor": 0.0,
            "num_trades": 0,
            "avg_trade_return": 0.0
        }
        
        # 基于权益曲线计算指标
        if not self.cash_equity_curve_df.empty and 'total_value' in self.cash_equity_curve_df.columns:
            equity_series = self.cash_equity_curve_df['total_value']
            
            if len(equity_series) > 1:
                # 总收益率
                initial_equity = equity_series.iloc[0]
                final_equity = equity_series.iloc[-1]
                metrics["total_return"] = (final_equity - initial_equity) / initial_equity
                
                # 计算日收益率
                returns = equity_series.pct_change().dropna()
                
                if len(returns) > 0:
                    # 年化收益率 (假设252个交易日)
                    metrics["annualized_return"] = (1 + metrics["total_return"]) ** (252 / len(returns)) - 1
                    
                    # 波动率
                    metrics["volatility"] = returns.std() * np.sqrt(252)
                    
                    # 夏普比率 (假设无风险利率2%)
                    risk_free_rate = 0.02
                    if metrics["volatility"] > 0:
                        metrics["sharpe_ratio"] = (
                            metrics["annualized_return"] - risk_free_rate
                        ) / metrics["volatility"]
                    
                    # 最大回撤
                    rolling_max = equity_series.expanding().max()
                    drawdown = (equity_series - rolling_max) / rolling_max
                    metrics["max_drawdown"] = drawdown.min()
                    
                    # Calmar比率
                    if metrics["max_drawdown"] < 0:
                        metrics["calmar_ratio"] = metrics["annualized_return"] / abs(metrics["max_drawdown"])
        
        # 基于交易记录计算指标
        if not self.fills_df.empty:
            metrics["num_trades"] = len(self.fills_df)
            
            # 如果有盈亏信息
            if 'profit' in self.fills_df.columns:
                profits = self.fills_df['profit']
                winning_trades = profits[profits > 0]
                losing_trades = profits[profits < 0]
                
                if len(profits) > 0:
                    metrics["win_rate"] = len(winning_trades) / len(profits)
                    metrics["avg_trade_return"] = profits.mean()
                    
                    # 盈亏比
                    if len(winning_trades) > 0 and len(losing_trades) > 0:
                        avg_win = winning_trades.mean()
                        avg_loss = abs(losing_trades.mean())
                        metrics["profit_factor"] = avg_win / avg_loss
        
        return metrics
    
    def analyze_strategy_health(self):
        """分析策略健康度"""
        print("分析策略健康度...")
        
        health_metrics = {
            "execution_rate": 0.0,  # 执行率
            "position_turnover": 0.0,  # 换手率
            "cash_utilization": 0.0,  # 资金利用率
            "risk_exposure": 0.0,  # 风险敞口
            "diversification_score": 0.0,  # 分散化得分
            "stability_score": 0.0  # 稳定性得分
        }
        
        # 计算执行率
        if not self.fills_df.empty:
            # 假设所有订单都应该被执行
            health_metrics["execution_rate"] = 1.0 if len(self.fills_df) > 0 else 0.0
        
        # 计算资金利用率
        if not self.cash_equity_curve_df.empty and 'cash' in self.cash_equity_curve_df.columns:
            cash_series = self.cash_equity_curve_df['cash']
            total_equity_series = self.cash_equity_curve_df['total_value']
            
            if len(cash_series) > 0 and len(total_equity_series) > 0:
                avg_cash_ratio = (cash_series / total_equity_series).mean()
                health_metrics["cash_utilization"] = 1.0 - avg_cash_ratio
        
        # 计算稳定性得分 (基于权益曲线的平滑度)
        if not self.cash_equity_curve_df.empty and 'total_value' in self.cash_equity_curve_df.columns:
            equity_series = self.cash_equity_curve_df['total_value']
            returns = equity_series.pct_change().dropna()
            
            if len(returns) > 1:
                # 使用收益率的变异系数来衡量稳定性
                cv = returns.std() / abs(returns.mean()) if returns.mean() != 0 else float('inf')
                health_metrics["stability_score"] = max(0, 1 - cv / 10)  # 归一化到0-1
        
        return health_metrics
    
    def identify_top_failures(self):
        """识别主要失败点"""
        print("识别主要失败点...")
        
        failures = []
        
        # 检查是否有交易执行
        if self.fills_df.empty:
            failures.append({
                "type": "execution_failure",
                "description": "没有任何交易被执行",
                "severity": "high",
                "impact": "无法产生收益",
                "suggestion": "检查交易信号生成和风控设置"
            })
        
        # 检查资金利用率
        if not self.cash_equity_curve_df.empty and 'cash' in self.cash_equity_curve_df.columns:
            cash_series = self.cash_equity_curve_df['cash']
            total_equity_series = self.cash_equity_curve_df['total_value']
            
            if len(cash_series) > 0 and len(total_equity_series) > 0:
                avg_cash_ratio = (cash_series / total_equity_series).mean()
                if avg_cash_ratio > 0.9:  # 90%以上资金闲置
                    failures.append({
                        "type": "low_utilization",
                        "description": f"资金利用率过低: {(1-avg_cash_ratio)*100:.1f}%",
                        "severity": "medium",
                        "impact": "资金效率低下",
                        "suggestion": "调整仓位管理策略，提高资金利用率"
                    })
        
        # 检查收益表现
        metrics = self.calculate_performance_metrics()
        if metrics["total_return"] < -0.05:  # 亏损超过5%
            failures.append({
                "type": "poor_performance",
                "description": f"总收益率为负: {metrics['total_return']*100:.2f}%",
                "severity": "high",
                "impact": "策略表现不佳",
                "suggestion": "重新评估策略逻辑和参数设置"
            })
        
        return failures
    
    def generate_daily_report(self):
        """生成日报"""
        print("生成日报...")
        
        metrics = self.calculate_performance_metrics()
        health = self.analyze_strategy_health()
        failures = self.identify_top_failures()
        
        report_content = f"""# 交易系统复盘日报

**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

## 1. 执行概况

- **总交易数**: {metrics['num_trades']}
- **执行率**: {health['execution_rate']*100:.1f}%
- **资金利用率**: {health['cash_utilization']*100:.1f}%

## 2. 收益表现

- **总收益率**: {metrics['total_return']*100:.2f}%
- **年化收益率**: {metrics['annualized_return']*100:.2f}%
- **夏普比率**: {metrics['sharpe_ratio']:.2f}
- **最大回撤**: {metrics['max_drawdown']*100:.2f}%
- **Calmar比率**: {metrics['calmar_ratio']:.2f}

## 3. 交易质量

- **胜率**: {metrics['win_rate']*100:.1f}%
- **盈亏比**: {metrics['profit_factor']:.2f}
- **平均交易收益**: {metrics['avg_trade_return']:.4f}

## 4. 策略健康度

- **稳定性得分**: {health['stability_score']:.2f}
- **分散化得分**: {health['diversification_score']:.2f}

## 5. 主要问题

"""
        
        if failures:
            for i, failure in enumerate(failures, 1):
                report_content += f"""### 问题 {i}: {failure['description']}
- **严重程度**: {failure['severity']}
- **影响**: {failure['impact']}
- **建议**: {failure['suggestion']}

"""
        else:
            report_content += "无重大问题发现。\n\n"
        
        report_content += "## 6. 总结\n\n"
        
        if metrics['total_return'] > 0:
            report_content += "策略在本次回测中表现良好，建议继续优化参数。\n"
        else:
            report_content += "策略表现需要改进，建议重新评估策略逻辑。\n"
        
        # 保存日报
        report_file = self.c7_dir / "daily_report.md"
        with open(report_file, 'w', encoding='utf-8') as f:
            f.write(report_content)
        
        print(f"日报已保存: {report_file}")
        return report_file
    
    def save_results(self):
        """保存复盘结果"""
        print("保存复盘结果...")
        
        # 保存策略健康度
        health_metrics = self.analyze_strategy_health()
        health_file = self.c7_dir / "strategy_health.json"
        with open(health_file, 'w', encoding='utf-8') as f:
            json.dump(health_metrics, f, indent=2, ensure_ascii=False)
        
        # 保存主要失败点
        failures = self.identify_top_failures()
        failures_file = self.c7_dir / "top_failures.json"
        with open(failures_file, 'w', encoding='utf-8') as f:
            json.dump(failures, f, indent=2, ensure_ascii=False)
        
        # 保存性能指标
        metrics = self.calculate_performance_metrics()
        metrics_file = self.c7_dir / "performance_metrics.json"
        with open(metrics_file, 'w', encoding='utf-8') as f:
            json.dump(metrics, f, indent=2, ensure_ascii=False)
        
        print(f"复盘结果已保存到: {self.c7_dir}")
        
        return {
            "health_file": health_file,
            "failures_file": failures_file,
            "metrics_file": metrics_file
        }


def main():
    """主函数"""
    print("=== C7 复盘评分 ===")
    
    # 设置运行目录
    run_dir = Path("runs/test_run_20250909_1450")
    
    if not run_dir.exists():
        print(f"错误: 运行目录不存在 {run_dir}")
        return
    
    # 初始化评分器
    scorer = OfflineScorer(run_dir)
    
    try:
        # 加载C6结果
        scorer.load_c6_results()
        
        # 生成日报
        scorer.generate_daily_report()
        
        # 保存结果
        result_files = scorer.save_results()
        
        print("\n=== 复盘评分完成 ===")
        print(f"输出目录: {scorer.c7_dir}")
        print("生成文件:")
        print("  - daily_report.md")
        print("  - strategy_health.json")
        print("  - top_failures.json")
        print("  - performance_metrics.json")
        
    except Exception as e:
        print(f"复盘评分失败: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()
