"""文件工具模块

提供文件操作相关的工具函数，包括文件读写、路径处理、文件校验等功能。
"""

import json
import logging
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import TypedDict, cast

import yaml

from share.exceptions.core_exceptions import FileSystemError as FileOperationError, ValidationError

JsonDict = dict[str, object]


class FileInfo(TypedDict):
    """Stable file metadata returned by FileUtils."""

    path: str
    name: str
    size: int
    created_time: float
    modified_time: float
    accessed_time: float
    is_file: bool
    is_directory: bool
    extension: str
    parent: str


def _object_mapping_payload(payload: object, *, source: str) -> JsonDict:
    if not isinstance(payload, Mapping):
        raise FileOperationError(f"{source}根节点不是对象")
    return dict(cast(Mapping[str, object], payload))


class FileUtils:
    """文件工具类

    提供文件操作相关的工具函数，支持多种文件格式和编码。
    """

    def __init__(self) -> None:
        self.logger = logging.getLogger(__name__)

        # 支持的编码格式
        self._supported_encodings = ["utf-8", "utf-8-sig", "gbk", "gb2312", "latin-1", "ascii"]

        # 支持的文件格式
        self._supported_formats = {
            "json": [".json"],
            "yaml": [".yaml", ".yml"],
            "csv": [".csv"],
            "txt": [".txt"],
            "xml": [".xml"],
            "ini": [".ini", ".cfg", ".conf"],
        }

        self.logger.info("文件工具类初始化完成")

    def read_file(
        self, file_path: str | Path, encoding: str = "utf-8", as_lines: bool = False
    ) -> str | list[str]:
        """读取文件内容

        Args:
            file_path: 文件路径
            encoding: 文件编码，默认为utf-8
            as_lines: 是否按行读取，默认为False

        Returns:
            Union[str, List[str]]: 文件内容
        """
        try:
            file_path = Path(file_path)

            # 验证文件路径
            self._validate_file_path(file_path)

            # 验证编码格式
            self._validate_encoding(encoding)

            # 读取文件
            content: str | list[str]
            with open(file_path, encoding=encoding) as file:
                if as_lines:
                    content = file.readlines()
                else:
                    content = file.read()

            self.logger.debug("成功读取文件: %s", file_path)
            return content

        except (ValidationError, OSError, UnicodeError, TypeError, ValueError) as e:
            self.logger.error("读取文件失败: %s: %s", file_path, e)
            raise FileOperationError(f"读取文件失败: {file_path}") from e

    def write_file(
        self,
        file_path: str | Path,
        content: str | list[str],
        encoding: str = "utf-8",
        mode: str = "w",
    ) -> bool:
        """写入文件内容

        Args:
            file_path: 文件路径
            content: 文件内容
            encoding: 文件编码，默认为utf-8
            mode: 写入模式，默认为'w'

        Returns:
            bool: 是否写入成功
        """
        try:
            file_path = Path(file_path)

            # 创建目录（如果不存在）
            file_path.parent.mkdir(parents=True, exist_ok=True)

            # 验证编码格式
            self._validate_encoding(encoding)

            # 写入文件
            with open(file_path, mode, encoding=encoding) as file:
                if isinstance(content, list):
                    file.writelines(content)
                else:
                    file.write(content)

            self.logger.debug("成功写入文件: %s", file_path)
            return True

        except (ValidationError, OSError, UnicodeError, TypeError, ValueError) as e:
            self.logger.error("写入文件失败: %s: %s", file_path, e)
            raise FileOperationError(f"写入文件失败: {file_path}") from e

    def read_json(self, file_path: str | Path) -> JsonDict:
        """读取JSON文件

        Args:
            file_path: JSON文件路径

        Returns:
            dict[str, object]: JSON数据
        """
        try:
            content = self.read_file(file_path)
            if not isinstance(content, str):
                raise FileOperationError(f"JSON文件读取结果不是文本: {file_path}")
            payload: object = json.loads(content)
            return _object_mapping_payload(payload, source="JSON")

        except json.JSONDecodeError as e:
            self.logger.error("JSON解析失败: %s: %s", file_path, e)
            raise FileOperationError(f"JSON解析失败: {file_path}") from e
        except (FileOperationError, ValidationError, OSError, TypeError, ValueError) as e:
            self.logger.error("读取JSON文件失败: %s: %s", file_path, e)
            raise FileOperationError(f"读取JSON文件失败: {file_path}") from e

    def write_json(
        self,
        file_path: str | Path,
        data: Mapping[str, object],
        indent: int = 4,
        ensure_ascii: bool = False,
    ) -> bool:
        """写入JSON文件

        Args:
            file_path: JSON文件路径
            data: JSON数据
            indent: 缩进空格数，默认为4
            ensure_ascii: 是否确保ASCII编码，默认为False

        Returns:
            bool: 是否写入成功
        """
        try:
            content = json.dumps(data, indent=indent, ensure_ascii=ensure_ascii)
            return self.write_file(file_path, content)

        except (FileOperationError, TypeError, ValueError) as e:
            self.logger.error("写入JSON文件失败: %s: %s", file_path, e)
            raise FileOperationError(f"写入JSON文件失败: {file_path}") from e

    def read_yaml(self, file_path: str | Path) -> JsonDict:
        """读取YAML文件

        Args:
            file_path: YAML文件路径

        Returns:
            dict[str, object]: YAML数据
        """
        try:
            content = self.read_file(file_path)
            if not isinstance(content, str):
                raise FileOperationError(f"YAML文件读取结果不是文本: {file_path}")
            payload = cast(object, yaml.safe_load(content))
            return _object_mapping_payload(payload, source="YAML")

        except yaml.YAMLError as e:
            self.logger.error("YAML解析失败: %s: %s", file_path, e)
            raise FileOperationError(f"YAML解析失败: {file_path}") from e
        except (FileOperationError, ValidationError, OSError, TypeError, ValueError) as e:
            self.logger.error("读取YAML文件失败: %s: %s", file_path, e)
            raise FileOperationError(f"读取YAML文件失败: {file_path}") from e

    def write_yaml(
        self, file_path: str | Path, data: Mapping[str, object], default_flow_style: bool = False
    ) -> bool:
        """写入YAML文件

        Args:
            file_path: YAML文件路径
            data: YAML数据
            default_flow_style: 是否使用流式风格，默认为False

        Returns:
            bool: 是否写入成功
        """
        try:
            content = yaml.dump(data, default_flow_style=default_flow_style)
            return self.write_file(file_path, content)

        except (FileOperationError, TypeError, ValueError, yaml.YAMLError) as e:
            self.logger.error("写入YAML文件失败: %s: %s", file_path, e)
            raise FileOperationError(f"写入YAML文件失败: {file_path}") from e

    def copy_file(self, source_path: str | Path, target_path: str | Path) -> bool:
        """复制文件

        Args:
            source_path: 源文件路径
            target_path: 目标文件路径

        Returns:
            bool: 是否复制成功
        """
        try:
            source_path = Path(source_path)
            target_path = Path(target_path)

            # 验证源文件
            self._validate_file_path(source_path)

            # 创建目标目录（如果不存在）
            target_path.parent.mkdir(parents=True, exist_ok=True)

            # 复制文件
            shutil.copy2(source_path, target_path)

            self.logger.debug("成功复制文件: %s -> %s", source_path, target_path)
            return True

        except (ValidationError, OSError, TypeError, ValueError, shutil.Error) as e:
            self.logger.error("复制文件失败: %s -> %s: %s", source_path, target_path, e)
            raise FileOperationError(f"复制文件失败: {source_path} -> {target_path}") from e

    def move_file(self, source_path: str | Path, target_path: str | Path) -> bool:
        """移动文件

        Args:
            source_path: 源文件路径
            target_path: 目标文件路径

        Returns:
            bool: 是否移动成功
        """
        try:
            source_path = Path(source_path)
            target_path = Path(target_path)

            # 验证源文件
            self._validate_file_path(source_path)

            # 创建目标目录（如果不存在）
            target_path.parent.mkdir(parents=True, exist_ok=True)

            # 移动文件
            shutil.move(str(source_path), str(target_path))

            self.logger.debug("成功移动文件: %s -> %s", source_path, target_path)
            return True

        except (ValidationError, OSError, TypeError, ValueError, shutil.Error) as e:
            self.logger.error("移动文件失败: %s -> %s: %s", source_path, target_path, e)
            raise FileOperationError(f"移动文件失败: {source_path} -> {target_path}") from e

    def delete_file(self, file_path: str | Path) -> bool:
        """删除文件

        Args:
            file_path: 文件路径

        Returns:
            bool: 是否删除成功
        """
        try:
            file_path = Path(file_path)

            # 验证文件路径
            if not file_path.exists():
                self.logger.warning("文件不存在: %s", file_path)
                return False

            # 删除文件
            file_path.unlink()

            self.logger.debug("成功删除文件: %s", file_path)
            return True

        except (OSError, TypeError, ValueError) as e:
            self.logger.error("删除文件失败: %s: %s", file_path, e)
            raise FileOperationError(f"删除文件失败: {file_path}") from e

    def create_temp_file(
        self, suffix: str = ".tmp", prefix: str = "temp_", content: str | None = None
    ) -> Path:
        """创建临时文件

        Args:
            suffix: 文件后缀，默认为.tmp
            prefix: 文件前缀，默认为temp_
            content: 文件内容，默认为None

        Returns:
            Path: 临时文件路径
        """
        try:
            # 创建临时文件
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=suffix, prefix=prefix, delete=False, encoding="utf-8"
            ) as temp_file:
                temp_path = Path(temp_file.name)

                # 写入内容（如果提供）
                if content:
                    temp_file.write(content)

                self.logger.debug("成功创建临时文件: %s", temp_path)
                return temp_path

        except (OSError, UnicodeError, TypeError, ValueError) as e:
            self.logger.error("创建临时文件失败: %s", e)
            raise FileOperationError("创建临时文件失败") from e

    def get_file_info(self, file_path: str | Path) -> FileInfo:
        """获取文件信息

        Args:
            file_path: 文件路径

        Returns:
            FileInfo: 文件信息
        """
        try:
            file_path = Path(file_path)

            # 验证文件路径
            self._validate_file_path(file_path)

            # 获取文件状态
            stat_info = file_path.stat()

            # 构建文件信息
            file_info: FileInfo = {
                "path": str(file_path),
                "name": file_path.name,
                "size": stat_info.st_size,
                "created_time": stat_info.st_ctime,
                "modified_time": stat_info.st_mtime,
                "accessed_time": stat_info.st_atime,
                "is_file": file_path.is_file(),
                "is_directory": file_path.is_dir(),
                "extension": file_path.suffix,
                "parent": str(file_path.parent),
            }

            return file_info

        except (ValidationError, OSError, TypeError, ValueError) as e:
            self.logger.error("获取文件信息失败: %s: %s", file_path, e)
            raise FileOperationError(f"获取文件信息失败: {file_path}") from e

    def detect_encoding(self, file_path: str | Path) -> str | None:
        """检测文件编码

        Args:
            file_path: 文件路径

        Returns:
            Optional[str]: 检测到的编码格式
        """
        try:
            file_path = Path(file_path)

            # 验证文件路径
            self._validate_file_path(file_path)

            # 尝试不同的编码格式
            for encoding in self._supported_encodings:
                try:
                    with open(file_path, encoding=encoding) as file:
                        file.read()

                    self.logger.debug("检测到文件编码: %s -> %s", file_path, encoding)
                    return encoding

                except UnicodeDecodeError:
                    continue

            self.logger.warning("无法检测文件编码: %s", file_path)
            return None

        except (FileOperationError, ValidationError, OSError, UnicodeError, TypeError, ValueError) as e:
            self.logger.error("检测文件编码失败: %s: %s", file_path, e)
            return None

    def validate_file_format(self, file_path: str | Path) -> str | None:
        """验证文件格式

        Args:
            file_path: 文件路径

        Returns:
            Optional[str]: 文件格式（json/yaml/csv等），None表示格式不支持
        """
        try:
            file_path = Path(file_path)

            # 验证文件路径
            self._validate_file_path(file_path)

            # 根据文件扩展名判断格式
            file_extension = file_path.suffix.lower()

            for format_name, extensions in self._supported_formats.items():
                if file_extension in extensions:
                    return format_name

            self.logger.warning("不支持的文件格式: %s", file_path)
            return None

        except (ValidationError, OSError, TypeError, ValueError) as e:
            self.logger.error("验证文件格式失败: %s: %s", file_path, e)
            return None

    def _validate_file_path(self, file_path: Path) -> None:
        """验证文件路径

        Args:
            file_path: 文件路径

        Raises:
            ValidationError: 文件路径无效
        """
        if not file_path.exists():
            raise ValidationError(f"文件不存在: {file_path}")

        if not file_path.is_file():
            raise ValidationError(f"路径不是文件: {file_path}")

    def _validate_encoding(self, encoding: str) -> None:
        """验证编码格式

        Args:
            encoding: 编码格式

        Raises:
            ValidationError: 编码格式不支持
        """
        if encoding not in self._supported_encodings:
            raise ValidationError(f"不支持的编码格式: {encoding}")


# 全局文件工具实例
_default_file_utils = FileUtils()


def read_file(
    file_path: str | Path, encoding: str = "utf-8", as_lines: bool = False
) -> str | list[str]:
    """全局读取文件内容

    Args:
        file_path: 文件路径
        encoding: 文件编码，默认为utf-8
        as_lines: 是否按行读取，默认为False

    Returns:
        Union[str, List[str]]: 文件内容
    """
    return _default_file_utils.read_file(file_path, encoding, as_lines)


def write_file(
    file_path: str | Path, content: str | list[str], encoding: str = "utf-8", mode: str = "w"
) -> bool:
    """全局写入文件内容

    Args:
        file_path: 文件路径
        content: 文件内容
        encoding: 文件编码，默认为utf-8
        mode: 写入模式，默认为'w'

    Returns:
        bool: 是否写入成功
    """
    return _default_file_utils.write_file(file_path, content, encoding, mode)


def read_json(file_path: str | Path) -> JsonDict:
    """全局读取JSON文件

    Args:
        file_path: JSON文件路径

    Returns:
        dict[str, object]: JSON数据
    """
    return _default_file_utils.read_json(file_path)


def write_json(
    file_path: str | Path, data: Mapping[str, object], indent: int = 4, ensure_ascii: bool = False
) -> bool:
    """全局写入JSON文件

    Args:
        file_path: JSON文件路径
        data: JSON数据
        indent: 缩进空格数，默认为4
        ensure_ascii: 是否确保ASCII编码，默认为False

    Returns:
        bool: 是否写入成功
    """
    return _default_file_utils.write_json(file_path, data, indent, ensure_ascii)


def read_yaml(file_path: str | Path) -> JsonDict:
    """全局读取YAML文件

    Args:
        file_path: YAML文件路径

    Returns:
        dict[str, object]: YAML数据
    """
    return _default_file_utils.read_yaml(file_path)


def write_yaml(
    file_path: str | Path, data: Mapping[str, object], default_flow_style: bool = False
) -> bool:
    """全局写入YAML文件

    Args:
        file_path: YAML文件路径
        data: YAML数据
        default_flow_style: 是否使用流式风格，默认为False

    Returns:
        bool: 是否写入成功
    """
    return _default_file_utils.write_yaml(file_path, data, default_flow_style)


def copy_file(source_path: str | Path, target_path: str | Path) -> bool:
    """全局复制文件

    Args:
        source_path: 源文件路径
        target_path: 目标文件路径

    Returns:
        bool: 是否复制成功
    """
    return _default_file_utils.copy_file(source_path, target_path)


def move_file(source_path: str | Path, target_path: str | Path) -> bool:
    """全局移动文件

    Args:
        source_path: 源文件路径
        target_path: 目标文件路径

    Returns:
        bool: 是否移动成功
    """
    return _default_file_utils.move_file(source_path, target_path)


def delete_file(file_path: str | Path) -> bool:
    """全局删除文件

    Args:
        file_path: 文件路径

    Returns:
        bool: 是否删除成功
    """
    return _default_file_utils.delete_file(file_path)


def create_temp_file(
    suffix: str = ".tmp", prefix: str = "temp_", content: str | None = None
) -> Path:
    """全局创建临时文件

    Args:
        suffix: 文件后缀，默认为.tmp
        prefix: 文件前缀，默认为temp_
        content: 文件内容，默认为None

    Returns:
        Path: 临时文件路径
    """
    return _default_file_utils.create_temp_file(suffix, prefix, content)


def get_file_info(file_path: str | Path) -> FileInfo:
    """全局获取文件信息

    Args:
        file_path: 文件路径

    Returns:
        FileInfo: 文件信息
    """
    return _default_file_utils.get_file_info(file_path)


def detect_encoding(file_path: str | Path) -> str | None:
    """全局检测文件编码

    Args:
        file_path: 文件路径

    Returns:
        Optional[str]: 检测到的编码格式
    """
    return _default_file_utils.detect_encoding(file_path)


def validate_file_format(file_path: str | Path) -> str | None:
    """全局验证文件格式

    Args:
        file_path: 文件路径

    Returns:
        Optional[str]: 文件格式，None表示格式不支持
    """
    return _default_file_utils.validate_file_format(file_path)
