"""zcore.utils 模块导出"""


# 从governance模块导入版本控制相关函数
# 延迟导入避免循环依赖
def get_current_timestamp():
    from zcore.rules.governance.version_control import (
        get_current_timestamp as _get_current_timestamp,
    )

    return _get_current_timestamp()


def get_git_commit_hash():
    from zcore.rules.governance.version_control import get_git_commit_hash as _get_git_commit_hash

    return _get_git_commit_hash()


__all__ = [
    "get_current_timestamp",
    "get_git_commit_hash",
]
