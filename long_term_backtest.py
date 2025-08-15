import os
import time

from datetime import datetime, timedelta

import pandas as pd

from backtest.engine.backtest_engine import BacktestEngine
from data.data_loader import DataLoader
from strategies.trader_stable import ConservativeTrader
from utils.log_config import get_logger

# 配置日志
logger = get_logger("long_term_backtest")


class LongTermBacktest:
    """
    长期回测类，用于拉取3年历史数据并进行完整回测
    """

    def __init__(self, config=None):
        self.config = config or {
            "initial_capital": 1000000,
            "risk_params": {"max_drawdown": 0.15, "max_position": 0.3, "stop_loss": 0.08, "take_profit": 0.15},
            "tushare_token": os.environ.get("TUSHARE_TOKEN", ""),
            "symbols": ["000001.SH", "600519.SH", "000333.SZ"],  # 测试用的股票池
        }
        self.data_loader = DataLoader({"tushare_token": self.config["tushare_token"]})
        self.backtest_engine = BacktestEngine(initial_capital=self.config["initial_capital"])
        self.trader = ConservativeTrader(
            {"risk_params": self.config["risk_params"], "window_size": 60, "total_timesteps": 200000}
        )

    def fetch_3year_data(self, symbol, adjust="hfq"):
        """
        拉取3年历史数据，处理API限制和异常
        """
        end_date = datetime.now().strftime("%Y%m%d")
        start_date = (datetime.now() - timedelta(days=3 * 365)).strftime("%Y%m%d")
        logger.info(f"开始拉取{symbol} {start_date}至{end_date}的3年数据")

        # 由于Tushare有API调用限制，我们需要分时间段拉取
        # 这里演示如何智能处理大规模数据拉取
        try:
            # 先尝试使用缓存
            cached_data = self.data_loader.data_cache.get_cached_data(
            data_type="stock",
            stock_code=symbol,
            start_date=start_date,
            end_date=end_date,
            adjust=adjust,
            source="tushare",
            )
            if cached_data is not None:
                logger.info(f"从缓存加载{symbol}的3年数据成功")
                return cached_data

            # 分阶段拉取以避免API限制
            data_chunks = []
            current_start = start_date
            # 每次拉取6个月数据
            chunk_size = 180  # 约6个月

            while current_start < end_date:
                current_end = (datetime.strptime(current_start, "%Y%m%d") + timedelta(days=chunk_size)).strftime(
                    "%Y%m%d"
                )
                if current_end > end_date:
                    current_end = end_date

                logger.info(f"拉取{symbol} {current_start}至{current_end}的数据")
                # 使用带有重试和退避策略的数据加载方法
                chunk = self.data_loader.load_data_with_fallback(
                    symbol=symbol, start_date=current_start, end_date=current_end, adjust=adjust
                )
                data_chunks.append(chunk)

                # 更新下一个时间段
                current_start = (datetime.strptime(current_end, "%Y%m%d") + timedelta(days=1)).strftime("%Y%m%d")

                # 遵守API调用频率限制
                time.sleep(65)  # Tushare限制每分钟1次

            # 合并数据
            data = pd.concat(data_chunks)
            data.sort_index(inplace=True)
            logger.info(f"成功拉取{symbol}的3年数据，共{len(data)}行")

            # 保存到缓存
            self.data_loader.data_cache.save_data_to_cache(
            data_type="stock",
            stock_code=symbol,
            start_date=start_date,
            end_date=end_date,
            adjust=adjust,
            data=data,
            source="tushare",
            )
            logger.info(f"已缓存{symbol}的3年数据")
            return data
        except Exception as e:
            logger.error(f"拉取{symbol}的3年数据失败: {e}")
            raise

    def run_3year_backtest(self, symbol, adjust="hfq"):
        """
        运行3年数据回测
        """
        logger.info(f"开始对{symbol}进行3年数据回测")

        # 1. 拉取数据
        data = self.fetch_3year_data(symbol, adjust)

        # 2. 准备回测环境
        self.trader.prepare_data(symbol, data)
        try:
            # 加载预训练模型
            self.trader.load_model("clst_ppo", "conservative_trader_best_model.zip")
            logger.info("成功加载预训练模型")
        except Exception as e:
            logger.warning(f"加载预训练模型失败，将使用新模型: {e}")
            # 训练新模型
            self.trader.train_models(data)

        # 3. 运行回测
        result = self.backtest_engine.run_backtest(
            strategy_or_config=self.trader, data=data, commission=0.00015, slippage=0.0002
        )

        # 4. 生成报告
        report_path = self.backtest_engine.generate_report(
            report_name=f"{symbol}_3year_backtest_{datetime.now().strftime('%Y%m%d')}"
        )
        logger.info(f"回测报告已生成: {report_path}")

        # 5. 验证数据完整性和稳定性
        self._validate_data_quality(data)

        return result

    def _validate_data_quality(self, data):
        """
        验证数据质量
        """
        logger.info("开始验证数据质量")

        # 检查数据长度是否合理
        expected_days = 3 * 252  # 3年约756个交易日
        actual_days = len(data)
        logger.info(f"实际交易日数量: {actual_days}, 预期约: {expected_days}")

        if actual_days < expected_days * 0.8:
            logger.warning(f"数据可能不完整，仅包含{actual_days}个交易日")
        else:
            logger.info("数据长度符合预期")

        # 检查缺失值
        missing_values = data.isnull().sum().sum()
        if missing_values > 0:
            logger.warning(f"数据中存在{missing_values}个缺失值")
        else:
            logger.info("数据中无缺失值")

        # 检查异常值
        for column in ["open", "high", "low", "close", "volume"]:
            if column in data.columns:
                # 检查是否有0或负值
                zero_or_negative = (data[column] <= 0).sum()
                if zero_or_negative > 0:
                    logger.warning(f"{column}列中存在{zero_or_negative}个0或负值")

        logger.info("数据质量验证完成")

    def run_portfolio_backtest(self):
        """
        对股票池进行回测
        """
        results = {}
        for symbol in self.config["symbols"]:
            try:
                result = self.run_3year_backtest(symbol)
                results[symbol] = result
            except Exception as e:
                logger.error(f"对{symbol}的回测失败: {e}")
        return results


if __name__ == "__main__":
    logger.info("启动3年数据拉取和回测脚本")

    # 为什么需要单独创建这个脚本？
    logger.info("\n===== 为什么需要单独创建脚本进行3年数据拉取和回测？ =====")
    logger.info("1. 现有项目功能限制：")
    logger.info("   - run_strategy.py 仅支持短期测试(默认5小时)，不适合长期回测")
    logger.info("   - backtest_engine.py 是类库而非可执行脚本，需要被调用")
    logger.info("   - 没有统一入口处理完整的长期数据拉取+回测流程")

    logger.info("2. 长期数据拉取的特殊性：")
    logger.info("   - 需处理API频率限制(Tushare每分钟1次)")
    logger.info("   - 需实现断点续传和数据缓存")
    logger.info("   - 需验证数据完整性和稳定性")

    logger.info("3. 回测的复杂性：")
    logger.info("   - 需配置多种参数(初始资金、风险控制、交易成本等)")
    logger.info("   - 需长时间运行并监控")
    logger.info("   - 需生成详细报告和可视化")

    logger.info("4. 专业化需求：")
    logger.info("   - 分离短期测试和长期回测关注点")
    logger.info("   - 便于定期执行和自动化")
    logger.info("   - 减少对主程序的干扰")
    logger.info("=============================================\n")

    backtest = LongTermBacktest()
    # 运行单个股票回测
    backtest.run_3year_backtest("600519.SH")  # 贵州茅台
    # 或者运行股票池回测
    # backtest.run_portfolio_backtest()
    logger.info("3年数据拉取和回测脚本执行完毕")
