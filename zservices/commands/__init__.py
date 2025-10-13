"""命令定义�?
本包定义了系统中使用的各种命令类:
- 数据下载命令 (UnifiedDownloadCommand, FundGapDownloadCommand)

通过命令模式封装业务操作, 实现请求与处理的解�?
"""

from .data_download_commands import (
    COMMAND_FUND_GAP_DOWNLOAD,
    COMMAND_UNIFIED_DOWNLOAD,
    FundGapDownloadCommand,
    UnifiedDownloadCommand,
    create_fund_gap_download_command,
    create_unified_download_command,
)

__all__ = [
    "UnifiedDownloadCommand",
    "FundGapDownloadCommand",
    "COMMAND_UNIFIED_DOWNLOAD",
    "COMMAND_FUND_GAP_DOWNLOAD",
    "create_unified_download_command",
    "create_fund_gap_download_command",
]
