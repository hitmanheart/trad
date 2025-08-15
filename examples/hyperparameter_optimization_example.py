import numpy as np
import pandas as pd

from strategies.hyperparameter_optimizer import HyperparameterOptimizer
from strategies.market_env_judge import MarketEnvJudge


# 示例：创建自定义环境
class TradingEnv:
    def __init__(self, data=None):
        self.data = (
            data
            if data is not None
            else pd.DataFrame(np.random.randn(200, 5), columns=["open", "high", "low", "close", "volume"])
        )
        self.current_step = 0
        self.max_steps = len(self.data) - 1
        self.market_state = "normal"

    def reset(self):
        self.current_step = 0
        return self.data.iloc[self.current_step].values

    def step(self, action):
        self.current_step += 1
        done = self.current_step >= self.max_steps
        reward = (
            self.data.iloc[self.current_step]["close"] - self.data.iloc[self.current_step - 1]["close"]
        ) / self.data.iloc[self.current_step - 1]["close"]
        # 根据动作调整奖励
        if action == 1:  # 买入
            reward *= 1.5
        elif action == 0:  # 卖出
            reward *= 0.5
        return self.data.iloc[self.current_step].values, reward, done, {}

    def get_market_data(self):
        return self.data

    def set_market_state(self, state):
        self.market_state = state


# 示例：创建自定义策略
class MovingAverageStrategy:
    def __init__(self, params=None):
        self.params = params or {"short_window": 10, "long_window": 30, "threshold": 0.01}

    def make_decision(self, obs):
        # 这里简化处理，实际应用中需要使用完整的数据计算均线
        # 模拟均线交叉策略
        if obs[3] > self.params["threshold"]:
            return 1  # 买入
        elif obs[3] < -self.params["threshold"]:
            return 0  # 卖出
        else:
            return 2  # 持有

    def update_parameters(self, params):
        self.params.update(params)


# 创建环境和策略的工厂函数
def env_creator():
    return TradingEnv()


def strategy_creator(params=None):
    return MovingAverageStrategy(params)


# 定义参数空间
param_space = {
    "short_window": {"type": "int", "low": 5, "high": 20},
    "long_window": {"type": "int", "low": 20, "high": 50},
    "threshold": {"type": "float", "low": 0.001, "high": 0.02},
    "trading_fee": {"type": "float", "low": 0.0001, "high": 0.001},
    "risk_aversion": {"type": "categorical", "choices": [0.5, 1.0, 1.5]},
}

# 创建市场环境评估器
market_judge = MarketEnvJudge()

# 创建进化优化框架
# 注意：实际使用时需要正确配置进化框架
# evolutionary_framework = AIEvolutionaryFramework(...)

# 创建超参数优化器
optimizer = HyperparameterOptimizer(
    env_creator=env_creator,
    strategy_creator=strategy_creator,
    param_space=param_space,
    market_judge=market_judge,
    # evolutionary_framework=evolutionary_framework
)

# 设置优化配置
optimizer.setup_hyperparameter_optimization(
    objective_type="sharpe", direction="maximize", pruner_type="asha", sampler_type="tpe", market_adaptive=True
)

# 执行优化
print("开始超参数优化...")
best_params, best_score = optimizer.optimize(n_trials=50, n_jobs=4)

# 输出结果
print("优化完成！")
print(f"最佳分数: {best_score:.4f}")
print("最佳参数:")
for key, value in best_params.items():
    print(f"  {key}: {value}")

# 生成优化报告
report = optimizer.get_optimization_report()
print("\n优化报告摘要:")
print(f"试验次数: {report['n_trials']}")
print(f"优化目标: {report['objective_type']}")
print(f"优化方向: {report['direction']}")
