#!/usr/bin/env python3
"""
原子文件写入工具
提供统一的原子写入防护机�? 临时文件→原子重命名
"""

import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path


class AtomicFileWriter:
    """原子文件写入�?
    使用临时文件写入, 然后原子性重命名到目标文�?
    确保写入过程中不会产生损坏的文件.
    """

    def __init__(
        self,
        target_path: str | Path,
        temp_dir: str | Path | None = None,
        backup: bool = False,
    ):
        """
        初始化原子文件写入器

        Args:
            target_path: 目标文件路径
            temp_dir: 临时文件目录, 默认使用目标文件同目�?            backup: 是否创建备份文件 (默认禁用以减少文件混�?
        """
        self.target_path = Path(target_path)
        self.temp_dir = Path(temp_dir) if temp_dir else self.target_path.parent
        
        # 检查环境变量，优先禁用备份
        import os
        disable_backup = os.getenv("DISABLE_AUTO_BACKUP", "false").lower() == "true"
        self.backup = backup and not disable_backup
        
        self.temp_file = None
        self.backup_file = None

    @contextmanager
    def open(self, mode="w", encoding="utf-8", **kwargs):
        """
        打开临时文件进行写入

        Args:
            mode: 文件打开模式
            encoding: 文件编码
            **kwargs: 其他传递给open的参�?
        Yields:
            文件对象
        """
        # 确保目标目录存在
        self.target_path.parent.mkdir(parents=True, exist_ok=True)

        # 创建临时文件
        temp_fd, temp_path = tempfile.mkstemp(
            dir=self.temp_dir, prefix=f".{self.target_path.name}.", suffix=".tmp"
        )

        self.temp_file = Path(temp_path)

        try:
            # 关闭文件描述�? 使用Python的open
            os.close(temp_fd)

            with open(self.temp_file, mode, encoding=encoding, **kwargs) as f:
                yield f

            # 写入成功, 执行原子重命�?            self._atomic_commit()

        except Exception:
            # 写入失败, 清理临时文件
            self._cleanup_temp()
            raise

    def _atomic_commit(self):
        """原子性提交文�?""
        try:
            # 创建备份（如果需要）
            if self.backup and self.target_path.exists():
                self.backup_file = self.target_path.with_suffix(self.target_path.suffix + ".bak")
                shutil.copy2(self.target_path, self.backup_file)

            # 原子性重命名
            if os.name == "nt":  # Windows
                # Windows上需要先删除目标文件
                if self.target_path.exists():
                    self.target_path.unlink()

            # 确保temp_file不为None再重命名
            if self.temp_file is not None:
                self.temp_file.rename(self.target_path)

        except Exception as e:
            # 提交失败, 恢复备份
            self._restore_backup()
            raise RuntimeError(f"原子提交失败: {e}") from e

    def _cleanup_temp(self):
        """清理临时文件"""
        if self.temp_file and self.temp_file.exists():
            try:
                self.temp_file.unlink()
            except Exception:
                pass  # 忽略清理错误

    def _restore_backup(self):
        """恢复备份文件"""
        if self.backup_file and self.backup_file.exists():
            try:
                shutil.copy2(self.backup_file, self.target_path)
            except Exception:
                pass  # 忽略恢复错误

    @staticmethod
    def write_text(file_path: str | Path, content: str, encoding="utf-8", backup: bool = False):
        """
        原子性写入文本文�?
        Args:
            file_path: 文件路径
            content: 文件内容
            encoding: 文件编码
            backup: 是否创建备份
        """
        writer = AtomicFileWriter(file_path, backup=backup)
        with writer.open("w", encoding=encoding) as f:
            f.write(content)

    @staticmethod
    def write_bytes(file_path: str | Path, content: bytes, backup: bool = False):
        """
        原子性写入二进制文件

        Args:
            file_path: 文件路径
            content: 文件内容
            backup: 是否创建备份
        """
        writer = AtomicFileWriter(file_path, backup=backup)
        with writer.open("wb") as f:
            f.write(content)

    @staticmethod
    def write_csv(df, file_path: str | Path, backup: bool = False, **kwargs):
        """
        原子性写入CSV文件

        Args:
            df: pandas DataFrame
            file_path: 文件路径
            backup: 是否创建备份
            **kwargs: 传递给to_csv的参�?        """
        writer = AtomicFileWriter(file_path, backup=backup)
        # 修复未使用的变量f, 使用下划线表示未使用
        with writer.open("w", encoding="utf-8") as _:
            # 设置默认参数
            csv_kwargs = {"index": False, "encoding": "utf-8"}
            csv_kwargs.update(kwargs)

            # 写入到临时文�?            df.to_csv(writer.temp_file, **csv_kwargs)
