"""命令定义模块

定义了系统中使用的各种命令类:
- 数据下载命令 (UnifiedDownloadCommand, FundGapDownloadCommand)

通过命令模式封装业务操作，实现调用方与实现方的解耦�?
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
    "COMMAND_FUND_GAP_DOWNLOAD",
    "COMMAND_UNIFIED_DOWNLOAD",
    "FundGapDownloadCommand",
    "UnifiedDownloadCommand",
    "create_fund_gap_download_command",
    "create_unified_download_command",
]
