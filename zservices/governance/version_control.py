import datetime
import subprocess


def get_git_commit_hash() -> str:
    """获取当前 Git Commit Hash.

    Returns:
        str: 最新的 commit hash, 如果获取失败则返回 'N/A'.

    """
    try:
        # 优先通过 git 命令获取短哈希
        commit_hash = (
            subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"],
                stderr=subprocess.DEVNULL,
            )
            .decode("utf-8")
            .strip()
        )
        return commit_hash or "N/A"
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return "N/A"


def get_current_timestamp() -> str:
    """获取当前的时间戳.

    Returns:
        str: 格式化的时间戳字符串.

    """
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
