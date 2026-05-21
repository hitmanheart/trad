"""核心工具模块"""

# 直接从governance.version_control导入函数, 避免循环导入
from zcore.utils.date_utils import DateUtils

from ..governance.version_control import get_git_commit_hash

__all__ = ["DateUtils", "get_git_commit_hash"]
