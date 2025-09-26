#!/usr/bin/env python3
"""
项目全量备份工具

根据备份规范创建项目全量备份，自动排除不需要备份的临时文件、缓存文件、下载数据等。
"""

import datetime
import fnmatch
import os
import zipfile
from pathlib import Path


class ProjectBackup:
    """项目备份类"""

    def __init__(self):
        """初始化备份配置"""
        # 项目根目录
        self.project_root = Path(__file__).parent.absolute()

        # 备份目录
        self.backup_dir = self.project_root / "backups"
        self.backup_dir.mkdir(exist_ok=True)

        # 需要排除的目录和文件模式
        self.exclude_patterns = {
            # 排除的目录
            "dirs": {
                "__pycache__",  # Python缓存目录
                ".git",  # Git版本控制目录
                ".pytest_cache",  # pytest缓存
                ".benchmarks",  # 基准测试缓存
                ".mypy_cache",  # mypy类型检查缓存
                ".ruff_cache",  # Ruff代码检查缓存
                "docker_data",  # Docker数据目录
                "data",  # 下载的股票数据
                "logs",  # 日志文件
                "tmp",  # 临时目录
                "temp",  # 临时目录
                ".venv",  # Python虚拟环境
                "venv",  # Python虚拟环境
                "env",  # Python虚拟环境
                "node_modules",  # Node.js依赖
                ".trae",  # IDE配置
                ".qoder",  # Qoder IDE配置
                ".github",  # GitHub配置
                ".vscode",  # VS Code配置
                "backups",  # 备份目录自身
                ".idea",  # IntelliJ IDEA配置
                ".DS_Store",  # macOS系统文件
                "Thumbs.db",  # Windows系统文件
                "hpo_results",  # 超参数优化结果
                "reports",  # 报告目录（大部分）
                "_audit_out",  # 审计输出目录
                # 超参数优化结果
                "coverage_html",  # 覆盖率报告
                "htmlcov",  # 覆盖率报告
                ".coverage_cache",  # 覆盖率缓存
                ".grimp_cache",  # Grimp架构分析缓存
                ".cursor",  # Cursor编辑器缓存
                "111",  # 旧项目文件备份目录（仅供参考，不属于项目文件）
            },
            # 默认排除的文件类型（包括JSON文件）
            "files": {
                "*.pyc",  # Python字节码
                "*.pyo",  # Python优化字节码
                "*.tmp",  # 临时文件
                "*.log",  # 日志文件
                "*.csv",  # CSV数据文件（大部分）
                "*.json",  # JSON数据文件（默认排除）
                "*.sqlite",  # SQLite数据库
                "*.db",  # 数据库文件
                ".env*",  # 环境配置文件
                "*.bak",  # 备份文件
                "*.swp",  # Vim临时文件
                "*~",  # Emacs临时文件
                ".coverage",  # 测试覆盖率文件
                "*.egg-info",  # Python包信息
                "*.so",  # 编译的共享库
                "*.dll",  # Windows动态链接库
                "*.exe",  # Windows可执行文件
                "*.class",  # Java字节码
                # ".gitignore",  # Git忽略文件 - 重要配置文件，应该备份
                # ".gitattributes",  # Git属性文件 - 重要配置文件，应该备份
                "*.lock",  # 锁文件
                "*.cache",  # 缓存文件
                "*.dat",  # 数据文件
                "*.bin",  # 二进制文件
                "*.pkl",  # Pickle文件
                "*.npy",  # NumPy文件
                "*.npz",  # NumPy压缩文件
                "*.feather",  # Feather数据文件
                "*.parquet",  # Parquet数据文件
                "*.h5",  # HDF5数据文件
                "*.hdf5",  # HDF5数据文件
                "*.mat",  # MATLAB数据文件
                "*.xlsx",  # Excel文件
                "*.xls",  # Excel文件
                "*.docx",  # Word文件
                "*.doc",  # Word文件
                "*.pptx",  # PowerPoint文件
                "*.ppt",  # PowerPoint文件
                "*.pdf",  # PDF文件
                "*.zip",  # 压缩文件
                "*.rar",  # 压缩文件
                "*.7z",  # 压缩文件
                "*.tar",  # 压缩文件
                "*.tar.gz",  # 压缩文件
                "*.tar.bz2",  # 压缩文件
            },
        }

        # 需要特别备份的重要文件（即使在排除目录中）
        self.include_patterns = {
            # 特别需要备份的文件类型
            "files": {
                "*.md",  # Markdown文档
                "requirements.txt",  # Python依赖文件
                "Dockerfile",  # Docker配置文件
                "*.py",  # Python源文件（即使在某些目录中）
                "*.yaml",  # YAML配置文件
                "*.yml",  # YAML配置文件
                "*.toml",  # TOML配置文件
                "*.ini",  # INI配置文件
                "*.cfg",  # 配置文件
                "*.conf",  # 配置文件
                "*.sh",  # Shell脚本
                "*.bat",  # 批处理脚本
                "*.sql",  # SQL文件
                "*.html",  # HTML文件
                "*.css",  # CSS文件
                "*.js",  # JavaScript文件
                # 特别重要的TXT文件
                "README.txt",  # 重要说明文件
                "LICENSE.txt",  # 许可证文件
                "CHANGELOG.txt",  # 变更日志文件
                "CONTRIBUTING.txt",  # 贡献指南文件
            }
        }

        # 特别需要备份的目录（即使匹配排除规则）
        self.include_dirs = {
            "config",  # 配置目录
            "docs",  # 文档目录
            "scripts",  # 脚本目录
            "examples",  # 示例目录
            "templates",  # 模板目录
            "trad_data/unified",  # 统一数据格式定义
            "trad_data/metadata",  # 元数据定义
            "news/config",  # 新闻配置
        }

        # 需要排除的子目录（即使在包含目录中）
        self.exclude_subdirs = {
            "trad_data/unified/raw",  # 原始数据
            "trad_data/unified/processed",  # 处理后的数据
            "trad_data/unified/archive",  # 归档数据
        }

        # 特别需要备份的文件（完整路径匹配）
        self.include_files = {
            "README.md",  # 项目说明
            "requirements.txt",  # 依赖文件
            "Dockerfile",  # Docker配置
            ".env.example",  # 环境配置示例
            "pyproject.toml",  # 项目配置
            "setup.py",  # 安装脚本
            "LICENSE",  # 许可证文件
            "README.txt",  # 重要说明文件
            "LICENSE.txt",  # 许可证文件
            "CHANGELOG.txt",  # 变更日志文件
            "CONTRIBUTING.txt",  # 贡献指南文件
            ".gitignore",  # Git忽略文件 - 重要的项目配置
            ".gitattributes",  # Git属性文件 - 重要的项目配置
            ".pre-commit-config.yaml",  # Pre-commit配置
            "mypy.ini",  # MyPy配置
            "setup.cfg",  # 项目配置
            "pytest.ini",  # Pytest配置
            "pytest.safe.ini",  # Pytest安全配置
        }

        # 特别需要备份的JSON文件（白名单）
        self.include_json_patterns = {
            "*config*.json",  # 配置文件
            "*mapping*.json",  # 映射文件
            "*definition*.json",  # 定义文件
            "*schema*.json",  # 模式文件
            "*template*.json",  # 模板文件
            "field_mapping.json",  # 字段映射文件
            "project_config.json",  # 项目配置文件
            "backup_project_config.json",  # 备份项目配置文件
            "adjustment_rules.json",  # 调整规则配置
            "autogen_config.json",  # 自动化生成配置
            "ai_assistant_config.json",  # AI助手配置
            "cache_strategies.json",  # 缓存策略配置
            "feature_flags.json",  # 功能开关配置
            "gating_rules.json",  # 门控规则配置
            "hpo_config.json",  # 超参数优化配置
            "monitor_config.json",  # 监控配置
            "news_source_weights.json",  # 新闻源权重配置
            "time_window_config.json",  # 时间窗口配置
            "ui_migration_config.json",  # UI迁移配置
            "news_entity_mapping.json",  # 新闻实体映射
            "news_topics.json",  # 新闻主题配置
            "signal_caps.json",  # 信号上限配置
            "config_version_history.json",  # 配置版本历史
            "integration_test_config.json",  # 集成测试配置
            "minute_data_config.json",  # 分钟数据配置
            "test_config.json",  # 测试配置
            "*trader_config.json",  # 各种交易员配置
            "*hpo*.json",  # 超参数优化相关配置
        }

    def should_exclude_dir(self, dir_path: Path) -> bool:
        """
        判断是否应该排除目录

        Args:
            dir_path: 目录路径

        Returns:
            bool: True表示应该排除，False表示不应该排除
        """
        relative_dir = str(dir_path.relative_to(self.project_root)).replace("\\", "/")

        # 检查是否在需要排除的子目录中
        for exclude_subdir in self.exclude_subdirs:
            if relative_dir == exclude_subdir or relative_dir.startswith(exclude_subdir + "/"):
                return True

        # 检查目录路径是否匹配排除模式
        for pattern in self.exclude_patterns["dirs"]:
            if fnmatch.fnmatch(relative_dir, pattern):
                return True

        return False

    def should_exclude_file(self, file_path: Path) -> bool:
        """
        判断是否应该排除文件

        Args:
            file_path: 文件路径

        Returns:
            bool: True表示应该排除，False表示不应该排除
        """
        # 检查是否在特别包含的文件中
        if file_path.name in self.include_files:
            return False

        # 检查是否在需要排除的子目录中
        relative_path = file_path.relative_to(self.project_root).as_posix()
        for exclude_subdir in self.exclude_subdirs:
            if relative_path.startswith(exclude_subdir + "/"):
                return True

        # 检查父目录是否应该被排除
        parent_dir = file_path.parent
        while parent_dir != self.project_root:
            if self.should_exclude_dir(parent_dir):
                return True
            parent_dir = parent_dir.parent

        # 特殊处理JSON文件 - 默认排除所有JSON文件
        if file_path.suffix.lower() == ".json":
            # 检查是否在白名单中
            for pattern in self.include_json_patterns:
                if fnmatch.fnmatch(file_path.name, pattern):
                    return False
            # 默认排除所有JSON文件
            return True

        # 检查文件名是否匹配排除模式
        file_name = file_path.name
        for pattern in self.exclude_patterns["files"]:
            if fnmatch.fnmatch(file_name, pattern):
                return True

        return False

    def should_include_file(self, file_path: Path) -> bool:
        """
        判断是否应该包含文件（即使匹配排除规则）

        Args:
            file_path: 文件路径

        Returns:
            bool: True表示应该包含，False表示不需要特别包含
        """
        # 检查是否在特别包含的文件中
        if file_path.name in self.include_files:
            return True

        # 检查是否在需要排除的子目录中
        relative_path = file_path.relative_to(self.project_root).as_posix()
        for exclude_subdir in self.exclude_subdirs:
            if relative_path.startswith(exclude_subdir + "/"):
                return False

        # 检查父目录是否应该被排除
        parent_dir = file_path.parent
        while parent_dir != self.project_root:
            if self.should_exclude_dir(parent_dir):
                return False
            parent_dir = parent_dir.parent

        # 检查是否在特别包含的目录中
        for include_dir in self.include_dirs:
            if relative_path.startswith(include_dir + "/") or relative_path == include_dir:
                return True

        # 特殊处理JSON文件
        if file_path.suffix.lower() == ".json":
            # 检查是否在白名单中
            for pattern in self.include_json_patterns:
                if fnmatch.fnmatch(file_path.name, pattern):
                    return True
            # 默认不特别包含JSON文件
            return False

        # 特殊处理TXT文件
        if file_path.suffix.lower() == ".txt":
            # 检查是否在白名单中
            for pattern in self.include_patterns["files"]:
                if pattern.endswith(".txt") and fnmatch.fnmatch(file_path.name, pattern):
                    return True
            # 默认不特别包含TXT文件
            return False

        # 检查文件扩展名是否匹配包含模式
        file_name = file_path.name
        for pattern in self.include_patterns["files"]:
            if fnmatch.fnmatch(file_name, pattern):
                return True

        return False

    def get_files_to_backup(self) -> list[Path]:
        """
        获取需要备份的文件列表

        Returns:
            list[Path]: 需要备份的文件路径列表
        """
        files_to_backup = []

        # 遍历项目目录
        for root, dirs, files in os.walk(self.project_root):
            root_path = Path(root)

            # 移除需要排除的目录（就地修改dirs列表，os.walk会自动跳过）
            dirs[:] = [d for d in dirs if not self.should_exclude_dir(root_path / d)]

            # 检查当前目录是否应该被排除
            if self.should_exclude_dir(root_path):
                continue

            # 如果当前目录不应该被排除，正常处理其中的文件
            for file_name in files:
                file_path = root_path / file_name

                # 判断是否应该备份该文件
                # 如果文件应该被排除，则不备份
                # 否则，如果文件应该被包含或不在排除列表中，则备份
                if not self.should_exclude_file(file_path):
                    files_to_backup.append(file_path)

        return files_to_backup

    def create_backup(self) -> str:
        """
        创建项目备份

        Returns:
            str: 备份文件路径
        """
        # 生成备份文件名，格式为 trad_AAAABBCC_DDEE.zip
        # 其中A代表年份、B代表月（01-12）、C代表日（比如05、10、23）
        # D代表小时（24小时制）、E代表分钟（比如03、56）
        now = datetime.datetime.now()
        timestamp = f"{now.year}{now.month:02d}{now.day:02d}_{now.hour:02d}{now.minute:02d}"
        backup_filename = f"trad_{timestamp}.zip"
        backup_path = self.backup_dir / backup_filename

        print(f"开始创建项目备份: {backup_path}")

        # 获取需要备份的文件
        files_to_backup = self.get_files_to_backup()
        print(f"找到 {len(files_to_backup)} 个需要备份的文件")

        # 创建ZIP文件
        with zipfile.ZipFile(backup_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            for file_path in files_to_backup:
                # 计算文件在ZIP中的相对路径
                arcname = file_path.relative_to(self.project_root)
                print(f"  添加文件: {arcname}")
                zipf.write(file_path, arcname)

        # 输出备份信息
        backup_size = backup_path.stat().st_size
        print(f"备份创建完成: {backup_path}")
        print(f"备份文件大小: {backup_size / (1024 * 1024):.2f} MB")

        return str(backup_path)

    def list_backup_files(self) -> None:
        """列出备份目录中的所有备份文件"""
        print("备份目录中的文件:")
        if self.backup_dir.exists():
            for backup_file in self.backup_dir.iterdir():
                if backup_file.is_file() and backup_file.suffix == ".zip":
                    size = backup_file.stat().st_size
                    print(f"  {backup_file.name} ({size / (1024 * 1024):.2f} MB)")
        else:
            print("  备份目录不存在")

    def verify_backup(self, backup_path: str) -> bool:
        """
        验证备份文件的完整性

        Args:
            backup_path: 备份文件路径

        Returns:
            bool: True表示验证通过，False表示验证失败
        """
        try:
            with zipfile.ZipFile(backup_path, "r") as zipf:
                # 测试ZIP文件完整性
                bad_file = zipf.testzip()
                if bad_file:
                    print(f"备份文件损坏: {bad_file}")
                    return False
                else:
                    print("备份文件验证通过")
                    return True
        except Exception as e:
            print(f"验证备份文件时出错: {e}")
            return False


def main():
    """主函数"""
    print("项目备份工具")
    print("=" * 50)

    # 创建备份实例
    backup = ProjectBackup()

    # 列出现有的备份文件
    print("现有备份文件:")
    backup.list_backup_files()
    print()

    # 创建新备份
    try:
        backup_path = backup.create_backup()
        print()

        # 验证备份
        print("验证备份文件:")
        backup.verify_backup(backup_path)
        print()

        print("备份完成!")
        print(f"备份文件: {backup_path}")

    except Exception as e:
        print(f"创建备份时出错: {e}")
        return 1

    return 0


if __name__ == "__main__":
    exit(main())
