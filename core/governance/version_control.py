import datetime
import subprocess


def get_git_commit_hash() -> str:
    """获取当前的 Git Commit Hash。

    Returns:
        str: 最新的 commit hash，如果获取失败则返回 'N/A'。
    """
    try:
        commit_hash = subprocess.check_output(["git", "rev-parse", "HEAD"]).strip().decode("utf-8")
        return commit_hash
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "N/A"


def get_current_timestamp() -> str:
    """获取当前的时间戳。

    Returns:
        str: 格式化的时间戳字符串。
    """
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
