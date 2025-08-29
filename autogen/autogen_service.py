import time
from .search_space import get_default_search_space
from .strategy_generator import StrategyGenerator
from .evaluator import StrategyEvaluator

class AutogenService:
    """
    自动策略生成服务。
    该服务通过持续生成、评估和选择，来发现有潜力的交易策略。
    """

    def __init__(self, backtesting_engine, strategy_manager):
        """
        初始化自动生成服务。
        
        :param backtesting_engine: 用于回测策略的引擎。
        :param strategy_manager: 用于管理和注册新策略的管理器。
        """
        self.search_space = get_default_search_space()
        self.generator = StrategyGenerator(self.search_space)
        self.evaluator = StrategyEvaluator(backtesting_engine)
        self.strategy_manager = strategy_manager
        self.best_strategies = []

    def run_generation_loop(self, generations: int = 10, population_size: int = 20, top_k: int = 5):
        """
        运行策略生成和评估的主循环。

        :param generations: 要运行的代数。
        :param population_size: 每代生成的策略数量。
        :param top_k: 每代结束后选出的最优策略数量。
        """
        print("--- 开始策略自动生成 ---")
        for gen in range(generations):
            start_time = time.time()
            print(f"\n--- 第 {gen + 1}/{generations} 代 ---")
            
            # 1. 生成一代新的策略
            population = [self.generator.generate_random_strategy(name=f"gen_{gen+1}_pop_{i+1}") for i in range(population_size)]
            
            # 2. 评估每个策略
            evaluated_population = []
            for i, strategy_config in enumerate(population):
                print(f"  评估中 ({i + 1}/{population_size}): {strategy_config['name']}")
                # 注意：这里的回测周期应该是固定的、用于比较的样本内数据
                performance = self.evaluator.evaluate(strategy_config, '2022-01-01', '2022-12-31')
                evaluated_population.append((strategy_config, performance))
            
            # 3. 根据性能排序并筛选
            # 我们以夏普比率作为主要排序标准，越高越好
            evaluated_population.sort(key=lambda x: x[1]['sharpe_ratio'], reverse=True)
            
            # 4. 选出最优的 K 个策略
            self.best_strategies = evaluated_population[:top_k]
            
            end_time = time.time()
            print(f"\n--- 第 {gen + 1} 代完成 (耗时: {end_time - start_time:.2f}秒) ---")
            print("本代最优策略:")
            for config, perf in self.best_strategies:
                print(f"  - {config['name']}: 夏普比率 = {perf['sharpe_ratio']:.2f}, 总回报 = {perf['total_return']:.2%}")

        print("\n--- 策略生成结束 ---")
        return self.best_strategies

    def register_best_strategy_as_challenger(self, environment: str = 'production'):
        """
        将当前找到的最佳策略注册为挑战者。
        """
        if not self.best_strategies:
            print("错误：没有可注册的最佳策略。请先运行生成循环。")
            return

        best_one = self.best_strategies[0][0]
        print(f"\n正在将最佳策略 {best_one['name']} 注册为环境 '{environment}' 的挑战者...")
        
        try:
            self.strategy_manager.add_challenger_strategy(environment, best_one)
            print("策略已成功注册为挑战者。")
        except Exception as e:
            print(f"注册挑战者时出错: {e}")

# 示例用法
if __name__ == '__main__':
    # 模拟依赖项
    class MockBacktestingEngine:
        def run(self, strategy_config, start_date, end_date):
            import numpy as np
            days = (np.datetime64(end_date) - np.datetime64(start_date)).astype('timedelta64[D]').astype(int)
            random_returns = np.random.normal(loc=0.0005, scale=0.01, size=days)
            portfolio_values = [100000]
            for r in random_returns:
                portfolio_values.append(portfolio_values[-1] * (1 + r))
            return portfolio_values

    class MockStrategyManager:
        def add_challenger_strategy(self, env, config):
            print(f"策略 {config['id']} 已添加到环境 '{env}' 的挑战者列表。")

    # 初始化并运行服务
    autogen_svc = AutogenService(
        backtesting_engine=MockBacktestingEngine(),
        strategy_manager=MockStrategyManager()
    )
    autogen_svc.run_generation_loop(generations=5, population_size=10, top_k=3)
    autogen_svc.register_best_strategy_as_challenger()