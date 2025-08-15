import random

import numpy as np
import pandas as pd

from sklearn.preprocessing import StandardScaler

from strategies.base_trader import BaseTrader
from strategies.reinforcement_learning import RLAgent
from strategies.risk_manager_strategy import RiskManager
from strategies.stock_selector import StockSelector
from utils.logger import Logger


class ExplorerTrader(BaseTrader):
    """探索型交易员：无固定风格，自主探索创新交易策略"""

    def __init__(self, config=None):
        super().__init__(config)
        self.logger = Logger("ExplorerTrader")
        self.risk_manager = RiskManager()
        # 环境阈值映射器
        self.env_threshold_mapper = (
            self.risk_manager.env_threshold_mapper if hasattr(self.risk_manager, "env_threshold_mapper") else None
        )
        self.strategy_explorer = StrategyExplorer()
        self.stock_selector = StockSelector(config)
        self.best_strategy = None
        self.performance_metrics = {}
        self.innovation_threshold = config.get("innovation_threshold", 0.7)
        self.exploration_rate = config.get("exploration_rate", 0.3)
        # 自由探索机制参数
        self.free_exploration_prob = config.get("free_exploration_prob", 0.2)  # 随机探索概率
        self.exploration_depth = config.get("exploration_depth", 5)  # 探索深度
        self.explored_strategies = []  # 已探索策略记录
        # 初始化强化学习代理
        self.state_size = 5  # open, high, low, close, volume
        self.action_size = 3  # buy, sell, hold
        self.rl_agent = RLAgent(self.state_size, self.action_size, config)
        self.current_stock = None
        self.sector_boosts = {}  # 存储板块加成系数

    def initialize(self):
        """初始化探索型交易员"""
        self.logger.info("Initializing ExplorerTrader")
        # 初始化策略探索器
        self.strategy_explorer.initialize()
        # 加载历史最优策略（如果存在）
        self.load_best_strategy()
        self.logger.info("ExplorerTrader initialized successfully")

    def make_decision(self, market_data):
        """
        根据市场数据做出交易决策
        结合策略探索、自由探索和强化学习进行决策
        """
        # 风险管理检查
        if not self.risk_manager.check_risk_conditions(market_data):
            return self.generate_empty_decision()

        # 定期获取板块加成系数
        if self.env_threshold_mapper and random.random() < 0.1:  # 10%概率更新
            try:
                self.sector_boosts = self.env_threshold_mapper.get_sector_boosts()
                self.logger.info(f"更新板块加成系数: {self.sector_boosts}")
            except Exception as e:
                self.logger.error(f"获取板块加成系数失败: {e}")

        # 使用选股官选择适合探索的股票
        selected_stocks = self.stock_selector.select_stocks_for_trader("explorer", market_data)
        if not selected_stocks:
            self.logger.warning("选股官未选择任何股票，使用默认决策")
            return self.generate_empty_decision()

        # 为简化实现，这里只选择第一只股票进行交易决策
        self.current_stock = selected_stocks[0]

        # 决定是否进行自由探索
        if random.random() < self.free_exploration_prob:
            self.logger.info(f"进行自由探索，股票: {self.current_stock}")
            decision = self.free_exploration(market_data)
        else:
            # 准备状态
            state = self._prepare_state(market_data)

            # 使用强化学习代理做出决策
            action = self.rl_agent.act(state)

            # 将动作转换为交易决策
            decision = self._action_to_decision(action, market_data)

        return decision

    def free_exploration(self, market_data):
        """
        自由探索机制：随机生成和测试新策略
        """
        # 生成随机策略参数
        exploration_params = {
            "lookback_period": random.randint(5, 30),
            "threshold_buy": random.uniform(0.01, 0.1),
            "threshold_sell": random.uniform(-0.1, -0.01),
            "position_size": random.uniform(0.05, 0.2),
        }

        # 记录探索的策略
        self.explored_strategies.append({"params": exploration_params, "timestamp": pd.Timestamp.now()})

        # 使用探索的策略生成决策
        decision = self._generate_exploration_decision(market_data, exploration_params)

        return decision

    def _generate_exploration_decision(self, market_data, params):
        """
        根据探索参数生成交易决策
        """
        decision = {
            "action": "hold",
            "amount": 0,
            "price": market_data["close"].iloc[-1],
            "confidence": 0.3,  # 探索决策的置信度较低
            "stock_code": self.current_stock,
            "exploration": True,
        }

        # 计算简单的技术指标作为探索依据
        lookback = params["lookback_period"]
        if len(market_data) >= lookback:
            # 计算收益率
            returns = market_data["close"].pct_change().iloc[-lookback:]
            avg_return = returns.mean()

            # 应用板块加成（如果有）
            current_sector = "technology"  # 示例板块，实际应动态获取
            sector_boost = self.sector_boosts.get(current_sector, 1.0)  # 默认为1.0（无加成）
            adjusted_position_size = min(params["position_size"] * sector_boost, 0.3)  # 限制最大仓位为30%

            # 根据平均收益决定买卖
            if avg_return > params["threshold_buy"]:
                decision["action"] = "buy"
                decision["amount"] = self.balance * adjusted_position_size / market_data["close"].iloc[-1]
                decision["confidence"] = min(avg_return * 10, 0.7)  # 最大置信度为0.7
                self.logger.info(
                    f"探索买入: {self.current_stock}, 仓位: {adjusted_position_size:.2%}, 板块加成: {sector_boost:.2f}"
                )
            elif avg_return < params["threshold_sell"]:
                decision["action"] = "sell"
                # 假设持有该股票，卖出全部
                decision["amount"] = self.risk_manager.get_current_position(self.current_stock) or 0
                decision["confidence"] = min(abs(avg_return) * 10, 0.7)
                self.logger.info(f"探索卖出: {self.current_stock}")

        return decision

    def _prepare_state(self, market_data):
        """
        准备强化学习的状态
        """
        # 提取最近的市场数据
        recent_data = market_data[["open", "high", "low", "close", "volume"]].iloc[-1].values
        # 标准化
        scaler = StandardScaler()
        state = scaler.fit_transform(recent_data.reshape(1, -1))
        return state

    def _action_to_decision(self, action, market_data):
        """
        将强化学习动作转换为交易决策
        """
        decision = {
            "action": "hold",
            "amount": 0,
            "price": market_data["close"].iloc[-1],
            "confidence": 0.0,
            "stock_code": self.current_stock,
        }

        if action == 0:  # buy
            decision["action"] = "buy"
            decision["amount"] = self.calculate_position_size(market_data, "buy")
            decision["confidence"] = 0.8
        elif action == 1:  # sell
            decision["action"] = "sell"
            decision["amount"] = self.calculate_position_size(market_data, "sell")
            decision["confidence"] = 0.8

        return decision

    def learn_from_experience(self, state, action, reward, next_state, done, is_failure=False):
        """
        从经验中学习
        :param is_failure: 是否标记为失败经验
        """
        self.rl_agent.remember(state, action, reward, next_state, done, is_failure)
        self.rl_agent.replay()

    def train_daily(self, market_data):
        """
        每日训练流程
        """
        self.logger.info("Starting daily training")

        # 1. 获取过去5天的数据
        # 假设market_data已经包含了所需的历史数据

        # 2. 进行多轮训练
        for round_num in range(3):  # 每日至少3轮训练
            self.logger.info(f"Training round {round_num + 1}/3")
            # 在每轮训练中，遍历所有可用数据
            for i in range(1, len(market_data)):
                state = self._prepare_state(market_data.iloc[:i])
                action = self.rl_agent.act(state)
                next_state = self._prepare_state(market_data.iloc[: i + 1])

                # 计算奖励
                reward = self._calculate_reward(market_data.iloc[i], action)

                # 判断是否结束
                done = i == len(market_data) - 1

                # 判断是否为失败动作
                is_failure = reward < -0.5  # 设定一个阈值

                # 学习
                self.learn_from_experience(state, action, reward, next_state, done, is_failure)

        # 3. 更新目标网络
        self.rl_agent.update_target_model()

        # 4. 保存模型
        self.rl_agent.save(f"models/explorer_trader_{pd.Timestamp.now().strftime('%Y%m%d')}.h5")

        self.logger.info("Daily training completed")

    def _calculate_reward(self, data, action):
        """
        计算奖励
        """
        # 简化的奖励计算，实际应用中应该更复杂
        price_change = data["close"] - data["open"]
        if action == 0:  # buy
            return price_change / data["open"]
        elif action == 1:  # sell
            return -price_change / data["open"]
        else:  # hold
            return 0

    def execute_strategy(self, strategy, market_data):
        """执行给定策略并生成交易决策"""
        # 预处理市场数据
        processed_data = self.preprocess_data(market_data)
        # 应用策略生成信号
        signals = strategy.apply(processed_data)
        # 转换信号为交易决策
        decision = self.signals_to_decision(signals, market_data)
        return decision

    def evaluate_strategy(self, strategy, market_data, decision):
        """评估策略表现"""
        # 回测策略效果
        backtest_result = self.backtest_strategy(strategy, market_data, decision)
        # 计算性能指标
        metrics = {
            "profitability": backtest_result["profitability"],
            "risk_adjusted_return": backtest_result["risk_adjusted_return"],
            "innovation_score": self.calculate_innovation_score(strategy),
            "max_drawdown": backtest_result["max_drawdown"],
            "win_rate": backtest_result["win_rate"],
        }
        return metrics

    def is_better_strategy(self, new_metrics):
        """判断新策略是否优于当前最优策略"""
        if not self.performance_metrics:
            return True

        # 综合考虑盈利能力、风险调整回报和创新分数
        profitability_score = new_metrics["profitability"] > self.performance_metrics["profitability"] * 0.9
        risk_score = new_metrics["risk_adjusted_return"] > self.performance_metrics["risk_adjusted_return"] * 0.9
        innovation_score = new_metrics["innovation_score"] > self.innovation_threshold

        return profitability_score and risk_score and innovation_score

    def calculate_innovation_score(self, strategy):
        """计算策略的创新分数"""
        # 与已知策略库比较，计算相似度
        similarity_scores = [
            self.strategy_similarity(strategy, known_strategy)
            for known_strategy in self.strategy_explorer.known_strategies
        ]
        # 创新分数 = 1 - 最大相似度
        if not similarity_scores:
            return 1.0
        return 1.0 - max(similarity_scores)

    def load_best_strategy(self):
        """加载历史最优策略"""
        try:
            # 这里应该有实际的加载逻辑
            self.logger.info("Loaded best strategy from history")
        except Exception as e:
            self.logger.warning(f"Failed to load best strategy: {e}")
            self.best_strategy = None

    def save_best_strategy(self):
        """保存当前最优策略"""
        try:
            # 这里应该有实际的保存逻辑
            self.logger.info("Saved best strategy to history")
        except Exception as e:
            self.logger.error(f"Failed to save best strategy: {e}")

    def preprocess_data(self, market_data):
        """预处理市场数据"""
        # 标准化处理
        scaler = StandardScaler()
        features = market_data[["open", "high", "low", "close", "volume"]].values
        scaled_features = scaler.fit_transform(features)
        return scaled_features

    def signals_to_decision(self, signals, market_data):
        """
        将策略信号转换为交易决策
        """
        # 根据信号生成具体的交易决策
        decision = {
            "action": "hold",
            "amount": 0,
            "price": market_data["close"].iloc[-1],
            "confidence": 0.0,
            "stock_code": getattr(self, "current_stock", "unknown"),
        }

        if signals[-1] > 0.7:
            decision["action"] = "buy"
            decision["amount"] = self.calculate_position_size(market_data, "buy")
            decision["confidence"] = min(signals[-1], 1.0)
        elif signals[-1] < -0.7:
            decision["action"] = "sell"
            decision["amount"] = self.calculate_position_size(market_data, "sell")
            decision["confidence"] = min(abs(signals[-1]), 1.0)

        return decision

    def backtest_strategy(self, strategy, market_data, decision):
        """回测策略效果"""
        # 简化的回测逻辑，实际应用中应该更复杂
        return {
            "profitability": np.random.uniform(0.1, 0.5),
            "risk_adjusted_return": np.random.uniform(0.05, 0.3),
            "max_drawdown": np.random.uniform(0.1, 0.3),
            "win_rate": np.random.uniform(0.4, 0.7),
        }

    def calculate_position_size(self, market_data, action):
        """计算仓位大小"""
        # 基于风险管理计算合适的仓位大小
        risk_capital = self.risk_manager.calculate_risk_capital()
        risk_per_trade = self.risk_manager.risk_per_trade
        atr = self.calculate_atr(market_data)

        # 修复ATR为0或NaN的情况
        if atr == 0 or pd.isna(atr):
            # 使用价格的1%作为备用ATR
            current_price = market_data["close"].iloc[-1]
            atr = current_price * 0.01

        position_size = (risk_capital * risk_per_trade) / atr
        return max(1, int(position_size))

    def calculate_atr(self, market_data, period=14):
        """计算平均真实波幅"""
        if len(market_data) < period:
            return 0

        high = market_data["high"].astype(float)
        low = market_data["low"].astype(float)
        close = market_data["close"].astype(float).shift(1)

        tr1 = (high - low).abs()
        tr2 = (high - close).abs()
        tr3 = (low - close).abs()

        tr = pd.DataFrame({"tr1": tr1, "tr2": tr2, "tr3": tr3}).max(axis=1)
        atr_series = tr.rolling(window=period, min_periods=period).mean()
        atr = atr_series.iloc[-1]
        # 如果仍为NaN，返回0由上层兜底
        return 0 if pd.isna(atr) else float(atr)


class StrategyExplorer:
    """策略探索器：生成和管理创新交易策略"""

    def __init__(self):
        self.known_strategies = []
        self.strategy_components = {
            "indicators": ["SMA", "EMA", "RSI", "MACD", "BB", "KDJ", "ATR"],
            "patterns": ["breakout", "trend_following", "mean_reversion", "momentum", "volatility"],
            "timeframes": ["1min", "5min", "15min", "30min", "1h", "1d"],
            "filters": ["volume", "volatility", "trend_strength", "liquidity"],
        }

    def initialize(self):
        """初始化策略探索器"""
        # 可以在这里加载已知策略库

    def generate_new_strategy(self):
        """生成新的交易策略"""
        # 随机组合策略组件
        indicator = np.random.choice(self.strategy_components["indicators"])
        pattern = np.random.choice(self.strategy_components["patterns"])
        timeframe = np.random.choice(self.strategy_components["timeframes"])
        filter = np.random.choice(self.strategy_components["filters"])

        # 创建策略实例
        strategy = GenericStrategy(indicator, pattern, timeframe, filter)
        return strategy

    def add_known_strategy(self, strategy):
        """添加已知策略到库中"""
        self.known_strategies.append(strategy)


class GenericStrategy:
    """通用策略类：根据不同组件组合生成具体策略"""

    def __init__(self, indicator, pattern, timeframe, filter):
        self.indicator = indicator
        self.pattern = pattern
        self.timeframe = timeframe
        self.filter = filter
        self.params = self.generate_params()

    def generate_params(self):
        """生成策略参数"""
        params = {
            "indicator_param1": np.random.randint(5, 50),
            "indicator_param2": np.random.randint(10, 100) if np.random.random() > 0.5 else None,
            "pattern_threshold": np.random.uniform(0.1, 0.9),
            "filter_value": np.random.uniform(0.1, 0.9),
        }
        return params

    def apply(self, data):
        """应用策略到数据并生成信号"""
        # 使用确定性规则生成信号，保证相同输入输出一致
        # data 是 preprocess_data 返回的标准化特征矩阵 (n, 5)，使用收盘价所在列（第4列）做简单动量信号
        if isinstance(data, pd.DataFrame):
            arr = data.values
        else:
            arr = np.asarray(data)
        if arr.ndim == 2 and arr.shape[1] >= 4:
            close_series = arr[:, 3]
            # 简单动量：当前与过去窗口的差分
            window = max(3, int(self.params.get("indicator_param1", 10)))
            # 构造差分信号，前 window 位用0填充
            diff = np.zeros_like(close_series)
            if len(close_series) > window:
                diff[window:] = close_series[window:] - close_series[:-window]
            # 归一化到 [-1,1]
            if diff.max() != diff.min():
                signals = 2 * (diff - diff.min()) / (diff.max() - diff.min()) - 1
            else:
                signals = np.zeros_like(diff)
        else:
            # 回退：使用第一列
            series = arr[:, 0] if arr.ndim == 2 else arr
            diff = np.diff(series, prepend=series[0])
            if diff.max() != diff.min():
                signals = 2 * (diff - diff.min()) / (diff.max() - diff.min()) - 1
            else:
                signals = np.zeros_like(diff)
        return signals


# 测试代码
if __name__ == "__main__":
    # 创建测试配置
    test_config = {"innovation_threshold": 0.7, "exploration_rate": 0.3}

    # 初始化探索型交易员
    explorer_trader = ExplorerTrader(test_config)
    explorer_trader.initialize()

    # 创建测试市场数据
    dates = pd.date_range(start="2023-01-01", end="2023-01-10", freq="D")
    test_data = pd.DataFrame(
        {
            "open": np.random.uniform(100, 200, size=len(dates)),
            "high": np.random.uniform(100, 200, size=len(dates)),
            "low": np.random.uniform(100, 200, size=len(dates)),
            "close": np.random.uniform(100, 200, size=len(dates)),
            "volume": np.random.uniform(100000, 1000000, size=len(dates)),
        },
        index=dates,
    )

    # 生成交易决策
    decision = explorer_trader.make_decision(test_data)
    print(f"Generated trading decision: {decision}")

    # 评估策略
    strategy = explorer_trader.strategy_explorer.generate_new_strategy()
    signals = strategy.apply(explorer_trader.preprocess_data(test_data))
    metrics = explorer_trader.evaluate_strategy(strategy, test_data, decision)
    print(f"Strategy evaluation metrics: {metrics}")
