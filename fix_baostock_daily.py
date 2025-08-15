#!/usr/bin/env python3
"""
Baostock 日线数据修复脚本

修复问题：
1. 代码格式转换统一
2. 错误处理优化
3. 字段映射验证
4. 连接状态检查
"""

import os
import sys

import baostock as bs
import pandas as pd

# 添加项目根目录到路径
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from data.data_loader import DataLoader
from data.data_mapper import DataSourceMapper
from utils.log_config import get_logger

logger = get_logger(__name__)

class BaostockDailyFixer:
    """Baostock 日线数据修复工具"""

    def __init__(self):
        self.data_loader = DataLoader()
        self.data_mapper = DataSourceMapper()

    def _convert_symbol_to_baostock_format(self, symbol: str) -> str:
        """
        统一的代码格式转换函数
        :param symbol: 原始股票代码 (如 '000001', '600000')
        :return: Baostock 格式代码 (如 'sz.000001', 'sh.600000')
        """
        if symbol.startswith("sh.") or symbol.startswith("sz."):
            return symbol

        # 6开头的是上海股票
        if symbol.startswith("6"):
            return f"sh.{symbol}"
        # 其他的（0开头、3开头等）是深圳股票
        else:
            return f"sz.{symbol}"

    def test_baostock_connection(self) -> bool:
        """测试 Baostock 连接状态"""
        try:
            logger.info("测试 Baostock 连接...")
            # 尝试连接
            lg = bs.login()
            if lg.error_code != '0':
                logger.error(f"Baostock 连接失败: {lg.error_msg}")
                return False

            logger.info("Baostock 连接成功")

            # 测试一个简单的查询
            rs = bs.query_stock_basic()
            if rs.error_code != '0':
                logger.error(f"Baostock 查询测试失败: {rs.error_msg}")
                bs.logout()
                return False

            # 获取一小部分数据测试
            stock_list = rs.get_data()
            logger.info(f"Baostock 查询测试成功，获取到 {len(stock_list)} 只股票信息")

            bs.logout()
            return True

        except Exception as e:
            logger.error(f"Baostock 连接测试异常: {e}")
            return False

    def test_daily_data_retrieval(self, symbol: str = "000001",
                                start_date: str = "2024-01-01",
                                end_date: str = "2024-01-10") -> pd.DataFrame:
        """
        测试日线数据获取
        :param symbol: 测试股票代码
        :param start_date: 开始日期
        :param end_date: 结束日期
        :return: 获取的数据 DataFrame
        """
        try:
            logger.info(f"测试 Baostock 日线数据获取: {symbol}")

            # 连接 Baostock
            lg = bs.login()
            if lg.error_code != '0':
                logger.error(f"Baostock 连接失败: {lg.error_msg}")
                return pd.DataFrame()

            # 转换代码格式
            bs_symbol = self._convert_symbol_to_baostock_format(symbol)
            logger.info(f"转换后的股票代码: {bs_symbol}")

            # 获取日线数据
            rs = bs.query_history_k_data_plus(
                bs_symbol,
                "date,open,high,low,close,volume,amount",
                start_date=start_date,
                end_date=end_date,
                frequency="d",  # 日线
                adjustflag="3"  # 不复权
            )

            if rs.error_code != '0':
                logger.error(f"Baostock 数据查询失败: {rs.error_msg}")
                bs.logout()
                return pd.DataFrame()

            # 获取数据
            df = rs.get_data()
            logger.info(f"原始数据形状: {df.shape}")
            logger.info(f"原始数据列: {list(df.columns)}")

            if not df.empty:
                logger.info(f"数据示例:\n{df.head()}")

                # 数据类型转换
                try:
                    df["open"] = pd.to_numeric(df["open"], errors='coerce')
                    df["high"] = pd.to_numeric(df["high"], errors='coerce')
                    df["low"] = pd.to_numeric(df["low"], errors='coerce')
                    df["close"] = pd.to_numeric(df["close"], errors='coerce')
                    df["volume"] = pd.to_numeric(df["volume"], errors='coerce')
                    df["amount"] = pd.to_numeric(df["amount"], errors='coerce')

                    # 日期转换
                    df["date"] = pd.to_datetime(df["date"])

                    logger.info("数据类型转换成功")
                    logger.info(f"转换后数据示例:\n{df.head()}")

                except Exception as e:
                    logger.error(f"数据类型转换失败: {e}")
            else:
                logger.warning("获取到的数据为空")

            bs.logout()
            return df

        except Exception as e:
            logger.error(f"日线数据获取测试异常: {e}")
            bs.logout()
            return pd.DataFrame()

    def test_field_mapping(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        测试字段映射
        :param df: 原始数据
        :return: 映射后的数据
        """
        try:
            if df.empty:
                logger.warning("输入数据为空，跳过字段映射测试")
                return df

            logger.info("测试 Baostock 字段映射...")
            logger.info(f"映射前列名: {list(df.columns)}")

            # 使用数据映射器
            mapped_df = self.data_mapper.map_baostock_fields(df.copy())

            logger.info(f"映射后列名: {list(mapped_df.columns)}")
            logger.info(f"映射后数据示例:\n{mapped_df.head()}")

            return mapped_df

        except Exception as e:
            logger.error(f"字段映射测试异常: {e}")
            return df

    def test_data_loader_integration(self, symbol: str = "000001",
                                   start_date: str = "2024-01-01",
                                   end_date: str = "2024-01-10") -> pd.DataFrame:
        """
        测试通过 DataLoader 获取 Baostock 日线数据
        :param symbol: 测试股票代码
        :param start_date: 开始日期  
        :param end_date: 结束日期
        :return: 获取的数据 DataFrame
        """
        try:
            logger.info(f"测试通过 DataLoader 获取 Baostock 日线数据: {symbol}")

            # 强制使用 Baostock 源，并确保是日线数据
            df = self.data_loader.load_stock_data(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                source="baostock",
                frequency="daily"  # 明确指定日线
            )

            logger.info(f"DataLoader 获取数据形状: {df.shape}")
            if not df.empty:
                logger.info(f"DataLoader 获取数据列: {list(df.columns)}")
                logger.info(f"DataLoader 获取数据示例:\n{df.head()}")
            else:
                logger.warning("DataLoader 获取到的数据为空")

            return df

        except Exception as e:
            logger.error(f"DataLoader 集成测试异常: {e}")
            return pd.DataFrame()

    def run_comprehensive_test(self):
        """运行全面的 Baostock 日线数据测试"""
        logger.info("=" * 50)
        logger.info("开始 Baostock 日线数据全面测试")
        logger.info("=" * 50)

        # 1. 连接测试
        logger.info("\n1. 测试 Baostock 连接...")
        connection_ok = self.test_baostock_connection()
        if not connection_ok:
            logger.error("Baostock 连接失败，终止测试")
            return

        # 2. 直接数据获取测试
        logger.info("\n2. 测试直接数据获取...")
        test_symbols = ["000001", "600000", "000002"]
        for symbol in test_symbols:
            logger.info(f"\n测试股票: {symbol}")
            df = self.test_daily_data_retrieval(symbol)

            if not df.empty:
                # 3. 字段映射测试
                logger.info(f"\n3. 测试字段映射 ({symbol})...")
                mapped_df = self.test_field_mapping(df)
            else:
                logger.warning(f"股票 {symbol} 数据获取失败，跳过字段映射测试")

        # 4. DataLoader 集成测试
        logger.info("\n4. 测试 DataLoader 集成...")
        for symbol in test_symbols[:2]:  # 只测试前两只
            logger.info(f"\n测试股票: {symbol}")
            df = self.test_data_loader_integration(symbol)

        logger.info("\n" + "=" * 50)
        logger.info("Baostock 日线数据测试完成")
        logger.info("=" * 50)

def main():
    """主函数"""
    fixer = BaostockDailyFixer()
    fixer.run_comprehensive_test()

if __name__ == "__main__":
    main()
