import itertools
import logging
import sys
import traceback

from strategies.model_tester import ModelTester
from strategies.trader_stable import ConservativeTrader

# 配置日志 - 同时输出到文件和控制台
log_file = "test_errors.log"

# 创建文件处理器
file_handler = logging.FileHandler(log_file, encoding="utf-8")
file_handler.setLevel(logging.DEBUG)
file_formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
file_handler.setFormatter(file_formatter)

# 创建控制台处理器
console_handler = logging.StreamHandler(sys.stdout)
console_handler.setLevel(logging.INFO)
console_formatter = logging.Formatter("%(levelname)s - %(message)s")
console_handler.setFormatter(console_formatter)

# 配置根日志器
logger = logging.getLogger("5HourTestRunner")
logger.setLevel(logging.DEBUG)
logger.addHandler(file_handler)
logger.addHandler(console_handler)

# 验证日志配置
logger.debug(f"日志系统已初始化，日志文件路径: {log_file}")


class ModelTuner:
    """
    模型调优类，用于搜索最优参数组合
    """

    def __init__(self, trader_class):
        self.trader_class = trader_class
        self.best_params = None
        self.best_results = None

    def grid_search(self, param_grid, duration_hours=1):
        """
        网格搜索调优
        Args:
            param_grid: 参数网格
            duration_hours: 每个参数组合的测试时长(小时)
        Returns:
            最优参数和结果
        """
        # 生成所有参数组合
        param_names = list(param_grid.keys())
        param_values = list(param_grid.values())
        all_combinations = list(itertools.product(*param_values))

        logger.info(f"开始网格搜索，共{len(all_combinations)}个参数组合，每个组合测试{duration_hours}小时")

        for i, params in enumerate(all_combinations):
            param_dict = dict(zip(param_names, params))
            logger.info(f"测试参数组合 {i + 1}/{len(all_combinations)}: {param_dict}")

            # 创建交易员实例
            trader = self.trader_class(risk_params=param_dict)

            # 创建测试器
            tester = ModelTester(trader)

            # 运行测试
            results = tester.run_quick_test(duration_hours=duration_hours)

            # 更新最优参数
            if self.best_results is None or results["sharpe_ratio"] > self.best_results["sharpe_ratio"]:
                self.best_results = results
                self.best_params = param_dict
                logger.info(f"找到更优参数: {param_dict}, 夏普比率: {results['sharpe_ratio']:.2f}")

        logger.info(f"网格搜索完成，最优参数: {self.best_params}")
        logger.info(
            f"最优结果: 收益率={self.best_results['return_rate']:.2%}, 夏普比率={self.best_results['sharpe_ratio']:.2f}, 最大回撤={self.best_results['max_drawdown']:.2%}"
        )

        return self.best_params, self.best_results


if __name__ == "__main__":
    try:
        # 验证基本导入
        logger.info("开始验证基本导入和环境...")
        import akshare
        import stable_baselines3

        logger.info(f"akshare版本: {akshare.__version__}")
        logger.info(f"stable_baselines3版本: {stable_baselines3.__version__}")
        logger.info("基本导入验证成功")

        # 选项1: 直接运行5小时测试
        run_direct_test = True

        # 选项2: 先进行参数调优，再用最优参数运行5小时测试
        run_tuning = False

        if run_direct_test:
            logger.info("开始直接运行5小时测试...")
            # 创建交易员实例
            config = {"risk_params": {"max_drawdown": 0.1, "max_position": 0.2, "stop_loss": 0.05, "take_profit": 0.1}}
            trader = ConservativeTrader(config)
            # 加载SAC模型
            try:
                trader.load_model("sac", "sac_model")
                trader.best_model = trader.models["sac"]
                logger.info("成功加载SAC模型")
            except Exception as e:
                logger.error(f"加载SAC模型失败: {e!s}", exc_info=True)
                print(f"加载SAC模型失败: {e!s}", file=sys.stderr)
                # 尝试训练新的SAC模型
                logger.info("尝试训练新的SAC模型...")
                try:
                    data = trader.prepare_data("sh600519", "20180101", "20231231")
                    if data.empty:
                        logger.error("无法获取有效的训练数据")
                        raise ValueError("训练数据为空，无法继续")
                    ppo_model, sac_model = trader.train_models(data)
                    trader.best_model = trader.models["sac"]
                    logger.info("SAC模型训练完成")
                except Exception as train_e:
                    logger.error(f"SAC模型训练失败: {train_e!s}", exc_info=True)
                    print(f"SAC模型训练失败: {train_e!s}", file=sys.stderr)
                    raise
            # 创建测试器
            tester = ModelTester(trader)
            # 运行5小时测试
            results = tester.run_quick_test(duration_hours=5)
            # 打印结果
            logger.info("5小时测试结果:")
            logger.info(f"收益率: {results['return_rate']:.2%}")
            logger.info(f"夏普比率: {results['sharpe_ratio']:.2f}")
            logger.info(f"最大回撤: {results['max_drawdown']:.2%}")
            logger.info(f"总交易次数: {results['total_trades']}")
            logger.info(f"胜率: {results['win_rate']:.2%}")

        if run_tuning:
            logger.info("开始参数调优...")
            # 定义参数网格
            param_grid = {
                "max_drawdown": [0.08, 0.1, 0.12],
                "max_position": [0.15, 0.2, 0.25],
                "stop_loss": [0.04, 0.05, 0.06],
                "take_profit": [0.08, 0.1, 0.12],
            }
            # 创建调优器
            tuner = ModelTuner(ConservativeTrader)
            # 运行网格搜索 (每个组合测试1小时)
            best_params, best_results = tuner.grid_search(param_grid, duration_hours=1)
            # 使用最优参数运行5小时测试
            logger.info("使用最优参数运行5小时测试...")
            trader = ConservativeTrader(risk_params=best_params)
            # 加载SAC模型
            try:
                trader.load_model("sac", "sac_model")
                trader.best_model = trader.models["sac"]
                logger.info("成功加载SAC模型")
            except Exception as e:
                logger.error(f"加载SAC模型失败: {e!s}", exc_info=True)
                print(f"加载SAC模型失败: {e!s}", file=sys.stderr)
                # 尝试训练新的SAC模型
                logger.info("尝试训练新的SAC模型...")
                data = trader.prepare_data("sh600519", "20180101", "20231231")
                ppo_model, sac_model = trader.train_models(data)
                trader.best_model = trader.models["sac"]
            tester = ModelTester(trader)
            final_results = tester.run_quick_test(duration_hours=5)
            # 打印最终结果
            logger.info("使用最优参数的5小时测试结果:")
            logger.info(f"收益率: {final_results['return_rate']:.2%}")
            logger.info(f"夏普比率: {final_results['sharpe_ratio']:.2f}")
            logger.info(f"最大回撤: {final_results['max_drawdown']:.2%}")
            logger.info(f"总交易次数: {final_results['total_trades']}")
            logger.info(f"胜率: {final_results['win_rate']:.2%}")
    except Exception as e:
        logger.critical(f"程序执行失败: {e!s}", exc_info=True)
        print(f"程序执行失败: {e!s}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        exit(1)
