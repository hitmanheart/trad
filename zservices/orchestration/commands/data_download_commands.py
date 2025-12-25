"""数据下载命令定义

定义数据下载相关的命令类，封装下载操作的参数和载荷。命令参数与
UnifiedDataDownloader 的方法名保持一致。"""

from dataclasses import dataclass

from zcore.interfaces.i_command_bus import Command

# 命令类型常量
COMMAND_UNIFIED_DOWNLOAD = "unified_download"
COMMAND_FUND_GAP_DOWNLOAD = "fund_gap_download"


@dataclass
class UnifiedDownloadCommand(Command):
    """统一数据下载命令"""

    """封装统一数据下载操作的参数，对应 UnifiedDataDownloader.trigger_unified_download 方法"""

    symbols: list[str] | None = None
    dry_run: bool = False
    use_full_market: bool = False
    data_type: str | None = None

    @property
    def command_type(self) -> str:
        """命令类型标识"""
        return COMMAND_UNIFIED_DOWNLOAD

    def __post_init__(self):
        """初始化后处理，确保参数有效"""
        if self.symbols is not None and not isinstance(self.symbols, list):
            raise ValueError("symbols 必须是列表类型或 None")
        if not isinstance(self.dry_run, bool):
            raise ValueError("dry_run 必须是布尔类型")
        if not isinstance(self.use_full_market, bool):
            raise ValueError("use_full_market 必须是布尔类型")
        if self.data_type is not None and not isinstance(self.data_type, str):
            raise ValueError("data_type 必须是字符串类型或 None")


@dataclass
class FundGapDownloadCommand(Command):
    """基金缺口数据下载命令"""

    """封装基金缺口数据下载操作的参数，对应
    UnifiedDataDownloader.trigger_fund_gap_based_download 方法"""

    gaps: dict

    @property
    def command_type(self) -> str:
        """命令类型标识"""
        return COMMAND_FUND_GAP_DOWNLOAD

    def __post_init__(self):
        """初始化后处理，确保参数有效"""
        if not isinstance(self.gaps, dict):
            raise ValueError("gaps 必须是字典类型")
        if not self.gaps:
            raise ValueError("gaps 不能为空字典")


# 命令工厂函数
def create_unified_download_command(
    symbols: list[str] | None = None,
    dry_run: bool = False,
    use_full_market: bool = False,
    data_type: str | None = None,
) -> UnifiedDownloadCommand:
    """
    创建统一下载命令

    Args:
        symbols: 股票代码列表
        dry_run: 是否为试运行模式
        use_full_market: 是否使用全市场数据
        data_type: 数据类型

    Returns:
        统一下载命令实例
    """
    return UnifiedDownloadCommand(
        symbols=symbols,
        dry_run=dry_run,
        use_full_market=use_full_market,
        data_type=data_type,
    )


def create_fund_gap_download_command(gaps: dict) -> FundGapDownloadCommand:
    """
    创建基金缺口下载命令

    Args:
        gaps: 缺口数据字典

    Returns:
        基金缺口下载命令实例
    """
    return FundGapDownloadCommand(gaps=gaps)
