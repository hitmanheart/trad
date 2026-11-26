import datetime
import hashlib
import os
import subprocess
from pathlib import Path

PYTHON_RELEASE_TREE_FINGERPRINT_ALGORITHM = "python_release_tree_content_sha256_v7"

_PYTHON_RELEASE_TREE_EXCLUDED_ROOTS = {
    ".git",
    "runtime_data",
    "ai_trading/runtime",
    "ai_trading/test",
    "tmp",
    "temp",
    "backups",
    "reports",
    "tests",
}


def fingerprint_python_release_tree(*, source_root: Path) -> tuple[str, int]:
    """Fingerprint runtime Python source using the scheduler release-tree contract."""
    root = Path(source_root)
    digest = hashlib.sha256()
    file_count = 0
    source_paths: list[Path] = []
    for directory, subdirectories, filenames in os.walk(root):
        directory_path = Path(directory)
        subdirectories[:] = [
            name
            for name in subdirectories
            if name != "__pycache__"
            and (directory_path / name).relative_to(root).as_posix()
            not in _PYTHON_RELEASE_TREE_EXCLUDED_ROOTS
        ]
        source_paths.extend(
            directory_path / name for name in filenames if name.endswith(".py")
        )
    for path in sorted(source_paths):
        try:
            relative = path.relative_to(root).as_posix()
            digest.update(relative.encode("utf-8"))
            digest.update(b"\0")
            digest.update(path.read_bytes())
            digest.update(b"\0")
            file_count += 1
        except OSError:
            continue
    return digest.hexdigest(), file_count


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
