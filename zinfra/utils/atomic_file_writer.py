#!/usr/bin/env python3
"""
原子文件写入工具
提供统一的原子写入防护机制: 临时文件->原子重命名
"""

import logging
import os
import shutil
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Protocol, TextIO, TypedDict, cast

import pandas as pd

from share.exceptions.core_exceptions import ValidationError

ATOMIC_FILE_WRITER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    AttributeError,
)


class FileInfoPayload(TypedDict, total=False):
    exists: bool
    size: int
    modified_time: float
    created_time: float


class OpenFileOpener(Protocol):
    def __call__(self, path: str, flags: int) -> int: ...


def _open_buffering(kwargs: Mapping[str, object]) -> int:
    value = kwargs.get("buffering", -1)
    return value if isinstance(value, int) else -1


def _open_errors(kwargs: Mapping[str, object]) -> str | None:
    value = kwargs.get("errors")
    return value if isinstance(value, str) else None


def _open_newline(kwargs: Mapping[str, object]) -> str | None:
    value = kwargs.get("newline")
    return value if isinstance(value, str) else None


def _open_closefd(kwargs: Mapping[str, object]) -> bool:
    value = kwargs.get("closefd", True)
    return value if isinstance(value, bool) else True


def _open_opener(kwargs: Mapping[str, object]) -> OpenFileOpener | None:
    value = kwargs.get("opener")
    return cast(OpenFileOpener, value) if callable(value) else None


class AtomicFileWriter:
    """原子文件写入器
    使用临时文件写入, 然后原子性重命名到目标文件
    确保写入过程中不会产生损坏的文件.
    """

    def __init__(
        self,
        target_path: str | Path | None = None,
        temp_dir: str | Path | None = None,
        backup: bool = False,
    ) -> None:
        """
        初始化原子文件写入器

        Args:
            target_path: 目标文件路径
            temp_dir: 临时文件目录, 默认使用目标文件同目录
            backup: 是否创建备份文件 (默认禁用以减少文件混乱)
        """
        self.logger = logging.getLogger(__name__)
        self.target_path = Path(target_path) if target_path else None
        # Set temp_dir based on target_path if not provided
        if temp_dir is not None:
            self.temp_dir: Path | None = Path(temp_dir)
        elif self.target_path is not None:
            self.temp_dir = self.target_path.parent
        else:
            self.temp_dir = None

        # 检查环境变量，优先禁用备份
        disable_backup = os.getenv("DISABLE_AUTO_BACKUP", "false").lower() == "true"
        self.backup = backup and not disable_backup

        self.temp_file: Path | None = None
        self.backup_file: Path | None = None

    @contextmanager
    def open(
        self,
        mode: str = "w",
        encoding: str | None = "utf-8",
        **kwargs: object,
    ) -> Iterator[TextIO | BinaryIO]:
        """
        打开临时文件进行写入

        Args:
            mode: 文件打开模式
            encoding: 文件编码
            **kwargs: 其他传递给open的参数
        Yields:
            文件对象
        """
        if not self.target_path:
            raise ValueError("target_path must be set for open() method")

        # 确保目标目录存在
        self.target_path.parent.mkdir(parents=True, exist_ok=True)

        # 创建临时文件
        temp_fd, temp_path = tempfile.mkstemp(
            dir=self.temp_dir, prefix=f".{self.target_path.name}.", suffix=".tmp"
        )

        self.temp_file = Path(temp_path)

        try:
            # 关闭文件描述符, 使用Python的open
            os.close(temp_fd)

            if "b" in mode:
                binary_file_obj = cast(
                    BinaryIO,
                    open(
                        self.temp_file,
                        mode,
                        buffering=_open_buffering(kwargs),
                        closefd=_open_closefd(kwargs),
                        opener=_open_opener(kwargs),
                    ),
                )
                file_obj: TextIO | BinaryIO = binary_file_obj
            else:
                text_file_obj = cast(
                    TextIO,
                    open(
                        self.temp_file,
                        mode,
                        buffering=_open_buffering(kwargs),
                        encoding=encoding,
                        errors=_open_errors(kwargs),
                        newline=_open_newline(kwargs),
                        closefd=_open_closefd(kwargs),
                        opener=_open_opener(kwargs),
                    ),
                )
                file_obj = text_file_obj

            with file_obj as f:
                yield f

            # 写入成功, 执行原子重命名
            self._atomic_commit()

        except ATOMIC_FILE_WRITER_RECOVERABLE_EXCEPTIONS:
            # 写入失败, 清理临时文件
            self._cleanup_temp()
            raise

    def _atomic_commit(self) -> None:
        """原子性提交文件"""
        if self.target_path is None:
            raise ValueError("target_path must be set before atomic commit")
        target_path = self.target_path
        try:
            # 创建备份（如果需要）
            if self.backup and target_path.exists():
                self.backup_file = target_path.with_suffix(target_path.suffix + ".bak")
                shutil.copy2(target_path, self.backup_file)

            # 原子性重命名
            if os.name == "nt":  # Windows
                # Windows上需要先删除目标文件
                if target_path.exists():
                    target_path.unlink()

            # 确保temp_file不为None再重命名
            if self.temp_file is not None:
                self.temp_file.rename(target_path)

        except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            # 提交失败, 恢复备份
            self._restore_backup()
            raise RuntimeError(f"原子提交失败: {e}") from e

    def _cleanup_temp(self) -> None:
        """清理临时文件"""
        if self.temp_file and self.temp_file.exists():
            try:
                self.temp_file.unlink()
            except OSError:
                pass  # 忽略清理错误

    def _restore_backup(self) -> None:
        """恢复备份文件"""
        if self.backup_file and self.backup_file.exists() and self.target_path is not None:
            try:
                shutil.copy2(self.backup_file, self.target_path)
            except OSError:
                pass  # 忽略恢复错误

    @staticmethod
    def write_text(
        file_path: str | Path,
        content: str,
        encoding: str = "utf-8",
        backup: bool = False,
    ) -> None:
        """
        原子性写入文本内容
        Args:
            file_path: 文件路径
            content: 文件内容
            encoding: 文件编码
            backup: 是否创建备份
        """
        writer = AtomicFileWriter(file_path, backup=backup)
        with writer.open("w", encoding=encoding) as f:
            cast(TextIO, f).write(content)

    @staticmethod
    def write_bytes(file_path: str | Path, content: bytes, backup: bool = False) -> None:
        """
        原子性写入二进制文件

        Args:
            file_path: 文件路径
            content: 文件内容
            backup: 是否创建备份
        """
        writer = AtomicFileWriter(file_path, backup=backup)
        with writer.open("wb") as f:
            cast(BinaryIO, f).write(content)

    @staticmethod
    def write_csv(
        df: pd.DataFrame,
        file_path: str | Path,
        backup: bool = False,
        index: bool = False,
    ) -> None:
        """原子性写入CSV文件

        Args:
            df: pandas DataFrame
            file_path: 文件路径
            backup: 是否创建备份
            index: 是否写入 DataFrame 索引
        """
        writer = AtomicFileWriter(file_path, backup=backup)
        # Important: write via the opened temp file handle. Writing by path would re-open the same
        # temp file while it is already open, which can be flaky on some platforms/filesystems.
        with writer.open("w", encoding="utf-8") as f:
            df.to_csv(cast(TextIO, f), index=index)

    def write_atomic(
        self, file_path: str, content: str, encoding: str = "utf-8", backup: bool = True
    ) -> bool:
        """原子性写入文件

        Args:
            file_path: 文件路径
            content: 文件内容
            encoding: 文件编码
            backup: 是否备份原文件

        Returns:
            bool: 写入是否成功

        Raises:
            ValidationError: 写入失败
        """
        # 验证输入参数
        self._validate_write_params(file_path, content, encoding)

        temp_file_path = ""
        try:
            # 创建临时文件
            temp_file_path = self._create_temp_file(file_path)

            # 写入临时文件
            self._write_to_file(temp_file_path, content, encoding)

            # 备份原文件（如果需要）
            if backup and os.path.exists(file_path):
                self._backup_original(file_path)

            # 原子性替换
            self._atomic_replace(temp_file_path, file_path)

            self.logger.debug("原子写入成功: %s", file_path)
            return True

        except (OSError, TypeError, ValueError, ValidationError) as e:
            # 清理临时文件
            self._cleanup_temp_file(temp_file_path)
            raise ValidationError(f"原子写入失败: {file_path}: {e}") from e

    def write_json_atomic(
        self,
        file_path: str,
        data: Mapping[str, object],
        indent: int = 2,
        backup: bool = True,
    ) -> bool:
        """原子性写入JSON文件

        Args:
            file_path: 文件路径
            data: JSON数据
            indent: 缩进空格数
            backup: 是否备份原文件

        Returns:
            bool: 写入是否成功
        """
        import json

        try:
            # 转换为JSON字符串
            json_content = json.dumps(data, indent=indent, ensure_ascii=False)

            # 原子性写入
            return self.write_atomic(file_path, json_content, "utf-8", backup)

        except (TypeError, ValueError, ValidationError) as e:
            raise ValidationError(f"JSON原子写入失败: {file_path}: {e}") from e

    def _validate_write_params(self, file_path: str, content: str, encoding: str) -> None:
        """验证写入参数

        Args:
            file_path: 文件路径
            content: 文件内容
            encoding: 文件编码

        Raises:
            ValidationError: 参数验证失败
        """
        if not file_path or not isinstance(file_path, str):
            raise ValidationError("文件路径无效")

        if content is None:
            raise ValidationError("文件内容不能为空")

        if not encoding or not isinstance(encoding, str):
            raise ValidationError("文件编码无效")

    def _create_temp_file(self, file_path: str) -> str:
        """创建临时文件

        Args:
            file_path: 原文件路径

        Returns:
            str: 临时文件路径
        """
        # 获取文件目录
        file_dir = os.path.dirname(file_path)

        # 确保目录存在
        if file_dir and not os.path.exists(file_dir):
            os.makedirs(file_dir, exist_ok=True)

        # 创建临时文件
        temp_fd, temp_path = tempfile.mkstemp(
            suffix=".tmp", prefix="atomic_", dir=file_dir if file_dir else None
        )
        os.close(temp_fd)

        return temp_path

    def _write_to_file(self, file_path: str, content: str, encoding: str) -> None:
        """写入文件

        Args:
            file_path: 文件路径
            content: 文件内容
            encoding: 文件编码
        """
        with open(file_path, "w", encoding=encoding) as f:
            f.write(content)

    def _backup_original(self, file_path: str) -> None:
        """备份原文件

        Args:
            file_path: 原文件路径
        """
        if os.path.exists(file_path):
            backup_path = f"{file_path}.backup"
            shutil.copy2(file_path, backup_path)
            self.logger.debug("已备份原文件: %s", backup_path)

    def _atomic_replace(self, temp_path: str, target_path: str) -> None:
        """原子性替换文件

        Args:
            temp_path: 临时文件路径
            target_path: 目标文件路径
        """
        # 在Windows上使用替换操作
        if os.name == "nt":  # Windows
            # 先删除目标文件（如果存在）
            if os.path.exists(target_path):
                os.remove(target_path)
            # 重命名临时文件
            os.rename(temp_path, target_path)
        else:  # Unix-like
            # 使用原子性替换
            os.replace(temp_path, target_path)

    def _cleanup_temp_file(self, temp_path: str) -> None:
        """清理临时文件

        Args:
            temp_path: 临时文件路径
        """
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
                self.logger.debug("已清理临时文件: %s", temp_path)
            except OSError as e:
                self.logger.warning("清理临时文件失败: %s: %s", temp_path, e)

    def get_file_info(self, file_path: str) -> FileInfoPayload:
        """获取文件信息

        Args:
            file_path: 文件路径

        Returns:
            FileInfoPayload: 文件信息
        """
        if not os.path.exists(file_path):
            return {"exists": False}

        stat_info = os.stat(file_path)
        return {
            "exists": True,
            "size": stat_info.st_size,
            "modified_time": stat_info.st_mtime,
            "created_time": stat_info.st_ctime,
        }

    def validate_file_integrity(
        self,
        file_path: str,
        expected_content: str | None = None,
    ) -> bool:
        """验证文件完整性

        Args:
            file_path: 文件路径
            expected_content: 期望内容（可选）

        Returns:
            bool: 文件是否完整
        """
        if not os.path.exists(file_path):
            return False

        # 检查文件大小
        file_size = os.path.getsize(file_path)
        if file_size == 0:
            return False

        # 检查内容（如果提供了期望内容）
        if expected_content is not None:
            try:
                with open(file_path, encoding="utf-8") as f:
                    actual_content = f.read()
                return actual_content == expected_content
            except (OSError, UnicodeDecodeError):
                return False

        return True
