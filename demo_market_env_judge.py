import os
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# 添加项目根目录到Python路径
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "."))
if project_root not in sys.path:
    sys.path.append(project_root)

# 导入MarketEnvJudge
from strategies.market_env_judge import MarketEnvJudge

# 设置中文字体
plt.rcParams["font.family"] = ["SimHei", "WenQuanYi Micro Hei", "Heiti TC"]
plt.rcParams["axes.unicode_minus"] = False  # 解决负号显示问题


# 生成模拟数据
def generate_sample_data():
    # 日线数据
    dates_daily = pd.date_range(start="2023-01-01", end="2023-12-31", freq="B")
    n_daily = len(dates_daily)

    stock_data_daily = pd.DataFrame(
        {
            "trade_date": dates_daily,
            "close": np.random.normal(100, 10, n_daily),
            "volume": np.random.randint(1000000, 10000000, n_daily),
            "volatility": np.random.normal(2, 0.5, n_daily),
            "macd": np.random.normal(0, 1, n_daily),
            "rsi": np.random.randint(30, 70, n_daily),
            "market_index": np.random.normal(3000, 100, n_daily),
        }
    )

    # 宏观经济数据
    macro_data = pd.DataFrame(
        {
            "trade_date": dates_daily,
            "gdp_growth": np.random.normal(0.5, 0.1, n_daily),
            "inflation": np.random.normal(2, 0.5, n_daily),
            "interest_rate": np.random.normal(3, 0.5, n_daily),
        }
    )

    # 行业数据
    industry_data = pd.DataFrame(
        {
            "trade_date": dates_daily,
            "tech_sector": np.random.normal(100, 15, n_daily),
            "finance_sector": np.random.normal(100, 10, n_daily),
            "healthcare_sector": np.random.normal(100, 12, n_daily),
        }
    )

    # 概念数据
    concept_names = ["AI", "新能源", "消费", "医药", "科技"]
    concept_data = []
    for name in concept_names:
        close_prices = np.random.normal(100, 20, n_daily)
        concept_df = pd.DataFrame(
            {
                "trade_date": dates_daily,
                "concept_name": name,
                "close": close_prices,
                "volume": np.random.randint(500000, 5000000, n_daily),
                "pct_chg": np.diff(close_prices, prepend=close_prices[0]) / close_prices * 100,
            }
        )
        concept_data.append(concept_df)
    concept_data = pd.concat(concept_data, ignore_index=True)

    # 15分钟数据
    dates_15min = pd.date_range(start="2023-12-01", end="2023-12-31", freq="15T")
    # 仅保留交易时间
    dates_15min = dates_15min[
        (dates_15min.hour >= 9) & (dates_15min.hour < 15) | ((dates_15min.hour == 15) & (dates_15min.minute == 0))
    ]
    n_15min = len(dates_15min)

    stock_data_15min = pd.DataFrame(
        {
            "trade_time": dates_15min,
            "close": np.random.normal(100, 5, n_15min),
            "volume": np.random.randint(500000, 5000000, n_15min),
            "volatility": np.random.normal(1, 0.3, n_15min),
            "market_index": np.random.normal(3000, 50, n_15min),
        }
    )

    return stock_data_daily, macro_data, industry_data, concept_data, stock_data_15min


# 可视化市场环境判断结果
def visualize_results(market_env_judge, stock_data_daily, concept_data, stock_data_15min):
    # 1. 判断市场状态
    market_state, confidence, state_prob = market_env_judge.judge_market_state(
        stock_data_daily.tail(20), concept_data, macro_data.tail(20), industry_data.tail(20)
    )

    print(f"当前市场状态: {market_state}")
    print(f"置信度: {confidence:.2f}")
    print("市场状态概率分布:")
    for state, prob in state_prob.items():
        print(f"  {state}: {prob:.2f}")

    # 绘制市场状态概率分布图
    fig, ax = plt.subplots(figsize=(10, 6))
    states = list(state_prob.keys())
    probs = list(state_prob.values())
    ax.bar(states, probs, color=["green", "red", "yellow", "blue", "gray"])
    ax.set_title("市场状态概率分布")
    ax.set_xlabel("市场状态")
    ax.set_ylabel("概率")
    ax.set_ylim(0, 1)
    plt.savefig("market_state_prob.png")
    print("市场状态概率分布图已保存为 market_state_prob.png")

    # 2. 分析概念热度
    concept_heat = market_env_judge.analyze_concept_heat(concept_data)
    latest_date = concept_heat["trade_date"].max()
    latest_heat = concept_heat[concept_heat["trade_date"] == latest_date]

    print("\n最新概念热度排名:")
    latest_heat_sorted = latest_heat.sort_values("heat_score", ascending=False)
    for _, row in latest_heat_sorted.iterrows():
        print(f"  {row['concept_name']}: 热度得分 {row['heat_score']:.2f}, 热度等级 {row['heat_level']}")

    # 绘制概念热度图
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.bar(latest_heat_sorted["concept_name"], latest_heat_sorted["heat_score"], color="orange")
    ax.set_title(f"概念热度 - {latest_date.strftime('%Y-%m-%d')}")
    ax.set_xlabel("概念名称")
    ax.set_ylabel("热度得分")
    plt.savefig("concept_heat.png")
    print("概念热度图已保存为 concept_heat.png")

    # 3. 生成15分钟信号
    signals_15min = market_env_judge.generate_15min_signals(stock_data_15min)

    print("\n15分钟信号生成完成，最新5个信号:")
    print(signals_15min.tail(5))

    # 绘制15分钟信号图
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.plot(signals_15min["trade_time"], signals_15min["close"], label="收盘价")
    buy_signals = signals_15min[signals_15min["signal"] == "buy"]
    sell_signals = signals_15min[signals_15min["signal"] == "sell"]
    ax.scatter(buy_signals["trade_time"], buy_signals["close"], marker="^", color="g", label="买入信号")
    ax.scatter(sell_signals["trade_time"], sell_signals["close"], marker="v", color="r", label="卖出信号")
    ax.set_title("15分钟交易信号")
    ax.set_xlabel("时间")
    ax.set_ylabel("价格")
    ax.legend()
    plt.xticks(rotation=45)
    plt.tight_layout()
    plt.savefig("15min_signals.png")
    print("15分钟信号图已保存为 15min_signals.png")

    # 4. 分析市场环境
    market_env = market_env_judge.analyze_market_environment(stock_data_daily.tail(20), concept_data)

    print("\n市场环境分析结果:")
    for env_type, prob in market_env.items():
        print(f"  {env_type}: {prob:.2f}")


if __name__ == "__main__":
    print("开始演示MarketEnvJudge功能...")

    # 生成样本数据
    stock_data_daily, macro_data, industry_data, concept_data, stock_data_15min = generate_sample_data()
    print("样本数据生成完成")

    # 初始化MarketEnvJudge
    market_env_judge = MarketEnvJudge()
    print("MarketEnvJudge初始化完成")

    # 训练模型
    print("开始训练日线模型...")
    market_env_judge.train(stock_data_daily, macro_data, industry_data)
    print("日线模型训练完成")

    print("开始训练15分钟模型...")
    market_env_judge.train_15min_model(stock_data_15min)
    print("15分钟模型训练完成")

    # 保存模型
    model_path = os.path.join(project_root, "models", "market_env_judge_demo")
    os.makedirs(model_path, exist_ok=True)
    market_env_judge.save_model(model_path)
    print(f"模型已保存到 {model_path}")

    # 可视化结果
    visualize_results(market_env_judge, stock_data_daily, concept_data, stock_data_15min)

    print("MarketEnvJudge功能演示完成")
