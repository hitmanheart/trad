"""龙虎榜数据元信息管理器

专门处理龙虎榜数据的元信息管理，包括：
- 扫描龙虎榜数据目录
- 从CSV文件中提取时间范围
- 支持增量更新检测
- 支持龙虎榜数据质量检查
"""

from pathlib import Path

from .data_meta_manager import DataMetaManager
from .metadata_config import DATA_TYPE_CONFIGS


class DragonTigerListMetaManager(DataMetaManager):
    """龙虎榜数据元信息管理器

    专门处理龙虎榜数据的元信息管理功能。
    """

    def _initialize(self, **kwargs) -> None:
        """初始化龙虎榜数据元信息管理器"""
        super()._initialize(data_type="dragon_tiger_list", **kwargs)

        # 获取龙虎榜数据配置
        config = DATA_TYPE_CONFIGS.get("dragon_tiger_list", {})

        # 龙虎榜数据特定配置
        self.data_root = Path(
            config.get("data_directory", "/app/trad_data/unified/raw/fund/dragon_tiger")
        )

        # 支持的文件模式
        self.file_patterns = config.get(
            "file_patterns",
            ["*dragon_tiger*.csv", "*龙虎榜*.csv", "*.csv"],
        )

        # 日期列名候选
        self.date_columns = config.get(
            "date_columns",
            [
                "date",
                "Date",
                "DATE",
                "trade_date",
                "trading_date",
                "日期",
                "交易日期",
            ],
        )

        # 关键数据列
        self.key_columns = config.get(
            "key_columns",
            [
                "symbol",
                "code",
                "buy_amount",
                "sell_amount",
                "institution_name",
            ],
        )

        self.logger.info(f"龙虎榜数据元信息管理器初始化完成，数据目录: {self.data_root}")

    def get_data_directory(self) -> Path:
        """获取数据目录路径

        Returns:
            数据目录的Path对象

        """
        return self.data_root

    def scan_data_files(self) -> list[Path]:
        """扫描数据文件

        Returns:
            数据文件路径列表

        """
        files = []
        if self.data_root.exists():
            for pattern in self.file_patterns:
                files.extend(self.data_root.rglob(pattern))
        return files

    # ========== UnifiedBaseManager 抽象方法实现 ==========
