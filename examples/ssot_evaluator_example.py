import os

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from core.evaluation import RewardMechanism, SSOTEvaluator


def generate_sample_data(n_days: int = 100) -> pd.DataFrame:
    """生成示例数据"""
    dates = [datetime.now() - timedelta(days=i) for i in range(n_days)]
    dates.reverse()
    return pd.DataFrame(
        {
            "date": dates,
            "close": np.cumsum(np.random.randn(n_days)) + 100,
            "volume": np.random.randint(1000, 10000, n_days),
        }
    )


def simple_momentum_strategy(data: pd.DataFrame, lookback_period: int = 20) -> Dict[str, Any]:
    """简单动量策略"""
    # 计算收益率
    data["returns"] = data["close"].pct_change()

    # 计算动量信号
    data["momentum"] = data["close"] / data["close"].shift(lookback_period) - 1

    # 生成交易信号：动量大于0则买入，否则卖出
    data["signal"] = np.where(data["momentum"] > 0, 1, -1)

    # 计算策略收益率
    data["strategy_returns"] = data["signal"].shift(1) * data["returns"]

    # 计算累计收益率
    data["cumulative_returns"] = (1 + data["strategy_returns"]).cumprod()

    # 计算基本指标
    total_return = data["cumulative_returns"].iloc[-1] - 1
    sharpe_ratio = (
        np.mean(data["strategy_returns"]) / np.std(data["strategy_returns"]) * np.sqrt(252)
        if np.std(data["strategy_returns"]) > 0
        else 0
    )

    # 计算最大回撤
    rolling_max = data["cumulative_returns"].cummax()
    drawdown = (data["cumulative_returns"] - rolling_max) / rolling_max
    max_drawdown = drawdown.min()

    # 计算胜率
    wins = data["strategy_returns"][data["strategy_returns"] > 0].count()
    total_trades = data["strategy_returns"].count()
    win_rate = wins / total_trades if total_trades > 0 else 0

    # 计算总利润和总亏损
    total_profit = data["strategy_returns"][data["strategy_returns"] > 0].sum()
    total_loss = data["strategy_returns"][data["strategy_returns"] < 0].sum()

    return {
        "total_return": total_return,
        "sharpe_ratio": sharpe_ratio,
        "max_drawdown": max_drawdown,
        "win_rate": win_rate,
        "wins": wins,
        "total_trades": total_trades,
        "total_profit": total_profit,
        "total_loss": total_loss,
        "returns": data["strategy_returns"].dropna().tolist(),
        "portfolio_value": 10000 * (1 + total_return),
        "initial_balance": 10000,
    }


def mean_reversion_strategy(data: pd.DataFrame, lookback_period: int = 20) -> Dict[str, Any]:
    """均值回归策略"""
    # 计算收益率
    data["returns"] = data["close"].pct_change()

    # 计算均线
    data["ma"] = data["close"].rolling(window=lookback_period).mean()

    # 计算乖离率
    data["deviation"] = (data["close"] - data["ma"]) / data["ma"]

    # 生成交易信号：乖离率小于-0.02则买入，大于0.02则卖出
    data["signal"] = np.where(data["deviation"] < -0.02, 1, np.where(data["deviation"] > 0.02, -1, 0))

    # 计算策略收益率
    data["strategy_returns"] = data["signal"].shift(1) * data["returns"]

    # 计算累计收益率
    data["cumulative_returns"] = (1 + data["strategy_returns"]).cumprod()

    # 计算基本指标
    total_return = data["cumulative_returns"].iloc[-1] - 1
    sharpe_ratio = (
        np.mean(data["strategy_returns"]) / np.std(data["strategy_returns"]) * np.sqrt(252)
        if np.std(data["strategy_returns"]) > 0
        else 0
    )

    # 计算最大回撤
    rolling_max = data["cumulative_returns"].cummax()
    drawdown = (data["cumulative_returns"] - rolling_max) / rolling_max
    max_drawdown = drawdown.min()

    # 计算胜率
    wins = data["strategy_returns"][data["strategy_returns"] > 0].count()
    total_trades = data["strategy_returns"].count()
    win_rate = wins / total_trades if total_trades > 0 else 0

    # 计算总利润和总亏损
    total_profit = data["strategy_returns"][data["strategy_returns"] > 0].sum()
    total_loss = data["strategy_returns"][data["strategy_returns"] < 0].sum()

    return {
        "total_return": total_return,
        "sharpe_ratio": sharpe_ratio,
        "max_drawdown": max_drawdown,
        "win_rate": win_rate,
        "wins": wins,
        "total_trades": total_trades,
        "total_profit": total_profit,
        "total_loss": total_loss,
        "returns": data["strategy_returns"].dropna().tolist(),
        "portfolio_value": 10000 * (1 + total_return),
        "initial_balance": 10000,
    }


def main():
    """主函数"""
    print("SSOT-Evaluation 库使用示例")
    print("=========================")

    # 生成示例数据
    print("1. 生成示例数据...")
    data = generate_sample_data(200)
    print(f"   数据生成完成，共 {len(data)} 行\n")

    # 初始化奖励机制
    print("2. 初始化奖励机制...")
    reward_mechanism = RewardMechanism()
    print("   奖励机制初始化完成，默认权重:")
    for name, weight in reward_mechanism.weights.items():
        print(f"   - {name}: {weight}")
    print()

    # 初始化评估器
    print("3. 初始化评估器...")
    evaluator = SSOTEvaluator(reward_mechanism)
    print("   评估器初始化完成\n")

    # 运行动量策略
    print("4. 运行动量策略...")
    momentum_results = simple_momentum_strategy(data)
    print("   动量策略运行完成，结果:")
    print(f"   - 总回报: {momentum_results['total_return']:.4f}")
    print(f"   - 夏普比率: {momentum_results['sharpe_ratio']:.4f}")
    print(f"   - 最大回撤: {momentum_results['max_drawdown']:.4f}")
    print(f"   - 胜率: {momentum_results['win_rate']:.4f}\n")

    # 运行均值回归策略
    print("5. 运行均值回归策略...")
    mean_reversion_results = mean_reversion_strategy(data)
    print("   均值回归策略运行完成，结果:")
    print(f"   - 总回报: {mean_reversion_results['total_return']:.4f}")
    print(f"   - 夏普比率: {mean_reversion_results['sharpe_ratio']:.4f}")
    print(f"   - 最大回撤: {mean_reversion_results['max_drawdown']:.4f}")
    print(f"   - 胜率: {mean_reversion_results['win_rate']:.4f}\n")

    # 评估策略
    print("6. 评估策略...")
    momentum_evaluation = evaluator.evaluate_strategy("动量策略", momentum_results)
    mean_reversion_evaluation = evaluator.evaluate_strategy("均值回归策略", mean_reversion_results)
    print("   策略评估完成，奖励得分:")
    print(f"   - 动量策略: {momentum_evaluation['reward_score']:.4f}")
    print(f"   - 均值回归策略: {mean_reversion_evaluation['reward_score']:.4f}\n")

    # 获取策略排名
    print("7. 获取策略排名...")
    ranking = evaluator.get_strategy_ranking()
    print("   策略排名完成:")
    for i, (name, score) in enumerate(ranking, 1):
        print(f"   {i}. {name}: {score:.4f}")
    print()

    # 执行显著性检验
    print("8. 执行显著性检验...")
    test_results = evaluator.perform_significance_test("动量策略", "均值回归策略", "total_return")
    print("   显著性检验完成:")
    print(f"   - t统计量: {test_results['t_stat']:.4f}")
    print(f"   - p值: {test_results['p_value']:.4f}")
    print(f"   - Cohen's d: {test_results['cohen_d']:.4f}\n")

    # 生成评估报告
    print("9. 生成评估报告...")
    report_path = os.path.join("results", "evaluation_report.md")
    os.makedirs("results", exist_ok=True)
    success = evaluator.generate_report(report_path)
    if success:
        print(f"   评估报告已生成: {report_path}")
    else:
        print("   评估报告生成失败")


if __name__ == "__main__":
    main()
