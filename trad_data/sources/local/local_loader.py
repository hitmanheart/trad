#!/usr/bin/env python3
"""本地数据加载器
从本地CSV文件直接读取股票数据，避免依赖API
"""

import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

from zinfra.base import BaseDataLoader

logger = logging.getLogger(__name__)


class LocalLoader(BaseDataLoader):
    """本地数据加载器
    直接从本地CSV文件读取股票数据
    """

    def __init__(self, data_root: str = None):
        """初始化本地数据加载器

        Args:
            data_root: 数据根目录，默认为项目的trad_data/unified/raw目录

        """
        # 正确调用父类构造函数，传递 name 参数
        super().__init__(name="LocalLoader", config={}, logger=logger)

        if data_root is None:
            # 获取项目根目录
            current_file = Path(__file__)
            project_root = current_file.parent.parent.parent.parent
            data_root = project_root / "trad_data" / "unified" / "raw"

        self.data_root = Path(data_root)
        self.stock_daily_dir = self.data_root / "stock" / "daily"

        logger.info(f"LocalLoader initialized with data_root: {self.data_root}")

    def _load_data(self, source: str | Path, **kwargs) -> pd.DataFrame:
        """实现抽象方法：从本地文件加载数据

        Args:
            source: 数据源路径
            **kwargs: 额外参数（如 start_date, end_date）

        Returns:
            加载的数据 DataFrame

        """
        # 直接调用现有的加载逻辑
        symbol = kwargs.get("symbol", str(source))
        start_date = kwargs.get("start_date")
        end_date = kwargs.get("end_date")

        return self._load_from_source(symbol, start_date, end_date, **kwargs)

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> pd.DataFrame | None:
        """从本地CSV文件加载数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            股票数据DataFrame

        """
        try:
            # 查找对应的CSV文件
            csv_files = list(self.stock_daily_dir.glob(f"{symbol}_*_daily.csv"))
            if not csv_files:
                logger.warning(f"未找到股票 {symbol} 的数据文件")
                return None

            # 取第一个匹配的文件
            csv_file = csv_files[0]

            # 读取CSV文件
            df = pd.read_csv(csv_file)

            # 日期过滤
            if "trade_date" in df.columns:
                df["trade_date"] = pd.to_datetime(df["trade_date"])

                if start_date:
                    start_date = pd.to_datetime(start_date)
                    df = df[df["trade_date"] >= start_date]

                if end_date:
                    end_date = pd.to_datetime(end_date)
                    df = df[df["trade_date"] <= end_date]

            logger.info(f"从本地加载股票 {symbol} 数据，共 {len(df)} 条记录")
            return df

        except Exception as e:
            logger.error(f"从本地加载股票 {symbol} 数据失败: {e}")
            return None

    def _cleanup_old_stock_basic_files(
        self,
        basic_dir: Path,
        all_files: list[Path],
        latest_file: Path,
    ) -> None:
        """清理超过10天的旧股票基础信息文件

        Args:
            basic_dir: 基础数据目录
            all_files: 所有stock_basic_*.csv文件列表
            latest_file: 最新的文件，不会被删除

        """
        try:
            from datetime import datetime, timedelta

            # 计算10天前的时间戳
            cutoff_time = datetime.now() - timedelta(days=10)
            cutoff_timestamp = cutoff_time.timestamp()

            deleted_count = 0
            for file in all_files:
                # 跳过最新文件
                if file == latest_file:
                    continue

                # 检查文件修改时间
                file_mtime = file.stat().st_mtime
                if file_mtime < cutoff_timestamp:
                    try:
                        file.unlink()
                        deleted_count += 1
                        logger.info(f"Deleted old stock basic file: {file.name}")
                    except Exception as e:
                        logger.warning(f"Failed to delete old file {file.name}: {e}")

            if deleted_count > 0:
                logger.info(
                    f"Cleaned up {deleted_count} old stock basic files (older than 10 days)"
                )

        except Exception as e:
            logger.warning(f"Failed to cleanup old stock basic files: {e}")

    def load_stock_basic(self) -> pd.DataFrame:
        """从本地文件加载股票基本信息
        优先读取basic目录下的最新stock_basic_*.csv文件，如果不存在则从daily目录扫描
        自动清理超过10天的旧文件

        Returns:
            包含股票基本信息的DataFrame

        """
        try:
            # 首先尝试读取basic目录下的stock_basic_*.csv文件
            basic_dir = self.data_root / "stock" / "basic"
            logger.info("🔍 [LocalLoader] 开始加载股票基本信息")
            logger.info(f"🔍 [LocalLoader] 数据根目录: {self.data_root}")
            logger.info(f"🔍 [LocalLoader] 基础数据目录: {basic_dir}")

            # 查找所有 stock_basic_*.csv 文件
            if basic_dir.exists():
                logger.info("🔍 [LocalLoader] 基础数据目录存在，查找 stock_basic_*.csv 文件")
                stock_basic_files = list(basic_dir.glob("stock_basic_*.csv"))
                logger.info(
                    f"🔍 [LocalLoader] 找到 {len(stock_basic_files)} 个文件: {[f.name for f in stock_basic_files]}"
                )

                if stock_basic_files:
                    # 按文件修改时间排序，获取最新的文件
                    latest_file = max(stock_basic_files, key=lambda f: f.stat().st_mtime)
                    logger.info(f"🔍 [LocalLoader] 选择最新文件: {latest_file.name}")


                    logger.info(f"Loading stock basic info from: {latest_file}")
                    df = pd.read_csv(latest_file)
                    logger.info(f"🔍 [LocalLoader] CSV 读取完成，行数: {len(df)}")

                    if not df.empty:
                        logger.info(f"Successfully loaded {len(df)} stocks from {latest_file.name}")
                        logger.info(f"🔍 [LocalLoader] DataFrame 列名: {df.columns.tolist()}")

                        # 自动清理超过10天的旧文件
                        self._cleanup_old_stock_basic_files(
                            basic_dir, stock_basic_files, latest_file
                        )

                        logger.info(f"✅ [LocalLoader] 成功返回包含 {len(df)} 只股票的 DataFrame")
                        return df
                    logger.warning(f"Basic file is empty: {latest_file}")
                else:
                    logger.info(
                        f"No stock_basic_*.csv files found in {basic_dir}, "
                        "falling back to daily directory scan"
                    )
            else:
                logger.info(
                    f"Basic directory not found: {basic_dir}, falling back to daily directory scan",
                )

            # 回退方案：扫描daily目录下的所有CSV文件
            if not self.stock_daily_dir.exists():
                logger.error(f"Stock daily directory not found: {self.stock_daily_dir}")
                return pd.DataFrame()

            # 扫描daily目录及其子目录下的所有CSV文件
            csv_files = list(self.stock_daily_dir.glob("**/*.csv"))
            if not csv_files:
                logger.warning(f"No CSV files found in {self.stock_daily_dir}")
                return pd.DataFrame()

            logger.info(f"Found {len(csv_files)} stock data files, extracting info from filenames")

            # 从文件名提取股票代码
            stock_info = []
            for csv_file in csv_files:
                try:
                    # 文件名格式: 000001.SZ_2023-01-04_2024-12-31_daily.csv
                    filename = csv_file.stem
                    parts = filename.split("_")
                    if len(parts) >= 1:
                        symbol = parts[0]  # 000001.SZ

                        # 分离代码和市场
                        if "." in symbol:
                            code, market = symbol.split(".", 1)

                            # 根据市场后缀确定交易所
                            if market == "SZ":
                                exchange = "深交所"
                            elif market == "SH":
                                exchange = "上交所"
                            else:
                                exchange = "未知"

                            # 根据代码前缀确定板块
                            if code.startswith("00"):
                                if code.startswith("002"):
                                    board = "中小板"
                                else:
                                    board = "主板"
                            elif code.startswith("30"):
                                board = "创业板"
                            elif code.startswith("60"):
                                board = "主板"
                            elif code.startswith("68"):
                                board = "科创板"
                            else:
                                board = "其他"

                            stock_info.append(
                                {
                                    "symbol": symbol,
                                    "code": code,
                                    "name": f"股票{code}",  # 简化名称，实际可从其他数据源获取
                                    "exchange": exchange,
                                    "market": market,
                                    "board": board,
                                    "list_status": "L",  # 假设都是上市状态
                                    "is_hs": "N",  # 默认非沪深通
                                },
                            )

                except Exception as e:
                    logger.warning(f"Failed to parse filename {csv_file.name}: {e}")
                    continue

            if not stock_info:
                logger.warning("No valid stock information extracted from filenames")
                return pd.DataFrame()

            # 创建DataFrame
            df = pd.DataFrame(stock_info)

            # 统一列名格式，保持与其他数据源一致
            # 保持symbol字段为完整代码（如000001.SZ），这与TushareLoader的ts_code对应
            # 但为了兼容StockPoolManager，我们需要保持symbol字段名
            df = df.rename(
                columns={
                    "symbol": "symbol",  # 保持symbol字段（完整代码如000001.SZ）
                    "code": "code",  # 保持code字段（纯数字代码如000001）
                    "name": "name",
                    "exchange": "exchange",
                    "market": "market",
                    "board": "area",
                    "list_status": "list_status",
                    "is_hs": "is_hs",
                },
            )

            logger.info(f"Successfully loaded {len(df)} stocks from local files")
            return df

        except Exception as e:
            logger.error(f"Failed to load stock basic info from local files: {e}")
            return pd.DataFrame()

    def get_stock_basic(self) -> pd.DataFrame:
        """获取股票基本信息的别名方法

        Returns:
            包含股票基本信息的DataFrame

        """
        return self.load_stock_basic()

    def load_stock_daily(
        self,
        symbol: str,
        start_date: str = None,
        end_date: str = None,
    ) -> pd.DataFrame:
        """加载单只股票的日线数据

        Args:
            symbol: 股票代码，如 '000001.SZ'
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            股票日线数据DataFrame

        """
        try:
            # 查找对应的CSV文件 - 支持平铺存储格式
            # 优先查找新格式: {symbol}_daily.csv
            csv_file_new = self.stock_daily_dir / f"{symbol}_daily.csv"
            if csv_file_new.exists():
                csv_files = [csv_file_new]
            else:
                # 兼容旧格式: {symbol}_*_daily.csv
                csv_files = list(self.stock_daily_dir.glob(f"{symbol}_*_daily.csv"))

            if not csv_files:
                logger.warning(f"No data file found for symbol {symbol}")
                return pd.DataFrame()

            # 取第一个匹配的文件
            csv_file = csv_files[0]

            # 读取CSV文件
            df = pd.read_csv(csv_file)

            # 日期过滤
            if "trade_date" in df.columns:
                df["trade_date"] = pd.to_datetime(df["trade_date"])

                if start_date:
                    start_date = pd.to_datetime(start_date)
                    df = df[df["trade_date"] >= start_date]

                if end_date:
                    end_date = pd.to_datetime(end_date)
                    df = df[df["trade_date"] <= end_date]

            logger.info(f"Loaded {len(df)} records for {symbol}")
            return df

        except Exception as e:
            logger.error(f"Failed to load daily data for {symbol}: {e}")
            return pd.DataFrame()

    def get_available_symbols(self) -> list[str]:
        """获取所有可用的股票代码

        Returns:
            股票代码列表

        """
        try:
            csv_files = list(self.stock_daily_dir.glob("*.csv"))
            symbols = []

            for csv_file in csv_files:
                try:
                    filename = csv_file.stem
                    parts = filename.split("_")
                    if len(parts) >= 1:
                        symbol = parts[0]  # 000001.SZ
                        symbols.append(symbol)
                except Exception as e:
                    logger.warning(f"解析文件名失败 {csv_file}: {e}")
                    continue

            return sorted(list(set(symbols)))

        except Exception as e:
            logger.error(f"Failed to get available symbols: {e}")
            return []

    def load_stock_data(
        self,
        symbol: str,
        start_date: str = None,
        end_date: str = None,
        with_indicators: bool = False,
        **kwargs,
    ) -> pd.DataFrame:
        """加载股票数据的兼容性方法，用于保持与其他数据源接口一致

        Args:
            symbol: 股票代码，如 '000001.SZ'
            start_date: 开始日期
            end_date: 结束日期
            with_indicators: 是否包含技术指标（本地数据源暂不支持）
            **kwargs: 其他参数

        Returns:
            股票数据DataFrame

        """
        # 调用现有的load_stock_daily方法
        return self.load_stock_daily(symbol, start_date, end_date)

    def get_data_info(self) -> dict:
        """获取数据信息统计

        Returns:
            数据信息字典

        """
        try:
            symbols = self.get_available_symbols()

            return {
                "total_symbols": len(symbols),
                "data_source": "local_csv",
                "data_root": str(self.data_root),
                "last_updated": datetime.now().isoformat(),
            }

        except Exception as e:
            logger.error(f"Failed to get data info: {e}")
            return {}
