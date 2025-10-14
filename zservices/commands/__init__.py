#!/usr/bin/env python3
"""
Command definitions

Provide command pattern encapsulation for business operations,
achieving decoupling between requests and processing.
"""

from .base_command import BaseCommand
from .command_registry import CommandRegistry

__all__ = ["BaseCommand", "CommandRegistry"]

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
