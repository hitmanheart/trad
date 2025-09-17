"""通用数据元信息管理器

提供统一的数据元信息管理接口，支持：
- 日期范围统计
- 文件数量统计
- 数据质量评估
- 缓存管理
- 增量更新检测

支持的数据类型：股票、资金、新闻、政策
"""

import json
from abc import abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any

from config.path_manager import PathManager
from core.base.unified_base_manager import UnifiedBaseManager
from core.events import MetadataUpdateEvent, UnifiedQueueProcessor


class DataMetaManager(UnifiedBaseManager):
    """数据元信息管理器基类

    提供通用的元数据管理功能，各数据类型继承此类实现具体逻辑。
    """

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            # A阶段：不再在此处硬编码元数据根目录，改为在 _initialize 中统一解析
            "cache_ttl_hours": 24,  # 缓存有效期24小时
            "enable_cache": True,
            "auto_update": True,
            "quality_check_enabled": True,
            "max_file_age_days": 30,  # 文件最大年龄
        }

    def _initialize(self, data_type: str, **kwargs) -> None:
        """初始化元数据管理器

        Args:
            data_type: 数据类型（stock, fund, news, policy）
            **kwargs: 其他初始化参数
        """
        self.data_type = data_type

        # 设置元数据目录（优先级：metadata_dir -> metadata_root -> PathManager）
        base_metadata_dir = self.get_config_value("metadata_dir")
        if not base_metadata_dir:
            base_metadata_dir = self.get_config_value("metadata_root")
        if not base_metadata_dir:
            # 统一走 PathManager 真源（TRAD_DATA_ROOT）
            base_metadata_dir = str(PathManager().get_metadata_dir())

        self.metadata_dir = Path(base_metadata_dir) / data_type
        self.metadata_dir.mkdir(parents=True, exist_ok=True)

        # 元数据文件路径
        self.metadata_file = self.metadata_dir / "metadata.json"
        self.cache_file = self.metadata_dir / "cache.json"

        # 缓存配置
        self.cache_ttl_hours = self.get_config_value("cache_ttl_hours", 24)
        self.enable_cache = self.get_config_value("enable_cache", True)

        # 加载现有元数据
        self._metadata_cache: dict[str, Any] | None = None
        self._last_update_time: datetime | None = None

        self.logger.info(f"{data_type}数据元信息管理器初始化完成")

    @abstractmethod
    def get_data_directory(self) -> Path:
        """获取数据目录路径

        子类必须实现此方法，返回对应数据类型的数据目录

        Returns:
            数据目录路径
        """
        pass

    @abstractmethod
    def scan_data_files(self) -> list[Path]:
        """扫描数据文件

        子类必须实现此方法，返回需要处理的数据文件列表

        Returns:
            数据文件路径列表
        """
        pass

    @abstractmethod
    def extract_date_from_file(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从文件中提取日期范围

        子类必须实现此方法，从文件中提取开始和结束日期

        Args:
            file_path: 文件路径

        Returns:
            (开始日期, 结束日期) 或 None（如果无法提取）
        """
        pass

    def get_metadata(self, force_refresh: bool = False) -> dict[str, Any]:
        """获取元数据信息

        Args:
            force_refresh: 是否强制刷新缓存

        Returns:
            元数据字典
        """
        # 检查缓存是否有效
        if not force_refresh and self._is_cache_valid():
            return self._metadata_cache

        # 重新扫描和计算元数据
        metadata = self._calculate_metadata()

        # 更新缓存
        self._update_cache(metadata)

        return metadata

    def _is_cache_valid(self) -> bool:
        """检查缓存是否有效

        Returns:
            缓存是否有效
        """
        if not self.enable_cache or self._metadata_cache is None:
            return False

        if self._last_update_time is None:
            return False

        # 检查缓存是否过期
        cache_age = datetime.now() - self._last_update_time
        return cache_age.total_seconds() < self.cache_ttl_hours * 3600

    def _calculate_metadata(self) -> dict[str, Any]:
        """计算元数据信息

        Returns:
            元数据字典
        """
        self.logger.info(f"开始计算{self.data_type}数据元信息")

        # 扫描数据文件
        data_files = self.scan_data_files()

        # 初始化统计信息
        metadata = {
            "data_type": self.data_type,
            "last_updated": datetime.now().isoformat(),
            "file_count": len(data_files),
            "total_size_mb": 0,
            "date_range": {"start_date": None, "end_date": None},
            "files": [],
            "quality_issues": [],
            "summary": {},
        }

        if not data_files:
            self.logger.warning(f"未找到{self.data_type}数据文件")
            return metadata

        # 处理每个文件
        total_size = 0
        min_date = None
        max_date = None

        for file_path in data_files:
            try:
                # 获取文件大小
                file_size = file_path.stat().st_size
                total_size += file_size

                # 提取日期范围
                date_range = self.extract_date_from_file(file_path)
                if date_range:
                    start_date, end_date = date_range

                    # 更新全局日期范围
                    if min_date is None or start_date < min_date:
                        min_date = start_date
                    if max_date is None or end_date > max_date:
                        max_date = end_date

                # 记录文件信息
                file_info = {
                    "path": str(file_path.relative_to(self.get_data_directory())),
                    "size_mb": round(file_size / (1024 * 1024), 2),
                    "modified_time": datetime.fromtimestamp(file_path.stat().st_mtime).isoformat(),
                    "date_range": {
                        "start": start_date.isoformat() if date_range and start_date else None,
                        "end": end_date.isoformat() if date_range and end_date else None,
                    },
                }
                metadata["files"].append(file_info)

            except Exception as e:
                self.logger.warning(f"处理文件{file_path}时出错: {e}")
                metadata["quality_issues"].append(
                    {
                        "file": str(file_path),
                        "issue": f"处理失败: {e}",
                        "timestamp": datetime.now().isoformat(),
                    }
                )

        # 更新总体统计
        metadata["total_size_mb"] = round(total_size / (1024 * 1024), 2)
        if min_date and max_date:
            metadata["date_range"] = {
                "start_date": min_date.isoformat(),
                "end_date": max_date.isoformat(),
            }

        # 生成摘要
        metadata["summary"] = self._generate_summary(metadata)

        self.logger.info(
            # 拆分为两段，避免超过100列
            f"{self.data_type}数据元信息计算完成: {metadata['file_count']}个文件, "
            f"{metadata['total_size_mb']}MB"
        )

        return metadata

    def _generate_summary(self, metadata: dict[str, Any]) -> dict[str, Any]:
        """生成数据摘要

        Args:
            metadata: 元数据字典

        Returns:
            摘要信息
        """
        summary = {
            "status": "healthy" if not metadata["quality_issues"] else "warning",
            "file_count": metadata["file_count"],
            "total_size_mb": metadata["total_size_mb"],
            "quality_issues_count": len(metadata["quality_issues"]),
        }

        # 计算日期范围天数
        if metadata["date_range"]["start_date"] and metadata["date_range"]["end_date"]:
            start = datetime.fromisoformat(metadata["date_range"]["start_date"])
            end = datetime.fromisoformat(metadata["date_range"]["end_date"])
            summary["date_range_days"] = (end - start).days + 1
        else:
            summary["date_range_days"] = 0

        return summary

    def _update_cache(self, metadata: dict[str, Any]) -> None:
        """更新缓存

        Args:
            metadata: 元数据字典
        """
        self._metadata_cache = metadata
        self._last_update_time = datetime.now()

        # 保存到文件（使用原子写入防护）
        if self.enable_cache:
            try:
                from core.utils.atomic_file_writer import AtomicFileWriter

                cache_data = {
                    "metadata": metadata,
                    "last_update_time": self._last_update_time.isoformat(),
                }
                content = json.dumps(cache_data, indent=2, ensure_ascii=False)
                AtomicFileWriter.write_text(self.cache_file, content, encoding="utf-8", backup=True)

                # 触发元数据更新事件
                self._trigger_metadata_update_event()

            except Exception as e:
                self.logger.warning(f"保存缓存文件失败: {e}")

    def load_cache_from_file(self) -> bool:
        """从文件加载缓存

        Returns:
            是否成功加载缓存
        """
        if not self.cache_file.exists():
            return False

        try:
            with open(self.cache_file, encoding="utf-8") as f:
                cache_data = json.load(f)

            self._metadata_cache = cache_data["metadata"]
            self._last_update_time = datetime.fromisoformat(cache_data["last_update_time"])

            return True
        except Exception as e:
            self.logger.warning(f"加载缓存文件失败: {e}")
            return False

    def get_date_range(self) -> tuple[datetime, datetime] | None:
        """获取数据日期范围

        Returns:
            (开始日期, 结束日期) 或 None
        """
        metadata = self.get_metadata()
        date_range = metadata.get("date_range", {})

        start_str = date_range.get("start_date")
        end_str = date_range.get("end_date")

        if start_str and end_str:
            return (datetime.fromisoformat(start_str), datetime.fromisoformat(end_str))

        return None

    def get_file_count(self) -> int:
        """获取文件数量

        Returns:
            文件数量
        """
        metadata = self.get_metadata()
        return metadata.get("file_count", 0)

    def get_total_size_mb(self) -> float:
        """获取总文件大小（MB）

        Returns:
            总文件大小
        """
        metadata = self.get_metadata()
        return metadata.get("total_size_mb", 0.0)

    def get_latest_data_date(self) -> datetime | None:
        """获取最新数据日期

        Returns:
            最新数据日期或None
        """
        date_range = self.get_date_range()
        if date_range:
            return date_range[1]  # 返回结束日期
        return None

    def has_quality_issues(self) -> bool:
        """检查是否有数据质量问题

        Returns:
            是否有质量问题
        """
        metadata = self.get_metadata()
        return len(metadata.get("quality_issues", [])) > 0

    def get_quality_issues(self) -> list[dict[str, Any]]:
        """获取数据质量问题列表

        Returns:
            质量问题列表
        """
        metadata = self.get_metadata()
        return metadata.get("quality_issues", [])

    def is_implemented(self) -> bool:
        """检查管理器是否已实现

        基类默认返回True，子类可以重写此方法提供特定的实现检查逻辑。

        Returns:
            管理器是否已实现
        """
        return True

    def clear_cache(self) -> None:
        """清除缓存"""
        self._metadata_cache = None
        self._last_update_time = None

        # 删除缓存文件
        if self.cache_file.exists():
            try:
                self.cache_file.unlink()
                self.logger.info("缓存文件已删除")
            except Exception as e:
                self.logger.warning(f"删除缓存文件失败: {e}")

    def refresh_cache(self) -> None:
        """刷新缓存

        清除当前缓存并强制重新计算元数据
        """
        self.clear_cache()
        # 强制重新计算元数据
        self.get_metadata(force_refresh=True)

    def export_metadata(self, output_path: Path | None = None) -> Path:
        """导出元数据到文件

        Args:
            output_path: 输出文件路径，默认为元数据目录下的metadata.json

        Returns:
            导出文件路径
        """
        if output_path is None:
            output_path = self.metadata_file

        metadata = self.get_metadata()

        try:
            from core.utils.atomic_file_writer import AtomicFileWriter

            content = json.dumps(metadata, indent=2, ensure_ascii=False)
            AtomicFileWriter.write_text(output_path, content, encoding="utf-8", backup=True)

            self.logger.info(f"元数据已导出到: {output_path}")
            return output_path

        except Exception as e:
            self.logger.error(f"导出元数据失败: {e}")
            raise

    def get_summary_statistics(self) -> dict[str, Any]:
        """获取统一的摘要统计信息

        提供标准化的元数据摘要接口，所有管理器都应支持此方法。
        子类可以重写此方法提供更详细的统计信息。

        Returns:
            统一格式的摘要统计字典，包含：
            - data_type: 数据类型
            - file_count: 文件数量
            - total_size_mb: 总大小(MB)
            - date_range: 日期范围
            - status: 数据状态
            - quality_issues_count: 质量问题数量
            - last_update: 最后更新时间
        """
        metadata = self.get_metadata()
        summary = metadata.get("summary", {})

        # 构建标准化的统计摘要
        statistics = {
            "data_type": self.data_type,
            "file_count": metadata.get("file_count", 0),
            "total_size_mb": round(metadata.get("total_size_mb", 0.0), 2),
            "date_range": metadata.get("date_range", {}),
            "status": summary.get("status", "unknown"),
            "quality_issues_count": len(metadata.get("quality_issues", [])),
            "last_update": metadata.get("last_updated"),
            "date_range_days": summary.get("date_range_days", 0),
        }

        # 添加数据新鲜度信息
        latest_date = self.get_latest_data_date()
        if latest_date:
            statistics["latest_data_date"] = latest_date.strftime("%Y-%m-%d")
            # 计算数据年龄（天数）
            data_age_days = (datetime.now() - latest_date).days
            statistics["data_age_days"] = data_age_days
            statistics["is_up_to_date"] = data_age_days <= 7  # 7天内认为是最新的
        else:
            statistics["latest_data_date"] = None
            statistics["data_age_days"] = None
            statistics["is_up_to_date"] = False

        return statistics

    def _trigger_metadata_update_event(self) -> None:
        """触发元数据更新事件

        向统一队列处理器提交元数据更新事件，用于通知其他系统组件
        元数据已更新，可能需要刷新缓存或重新加载数据。
        """
        try:
            processor = UnifiedQueueProcessor.get_instance()
            if processor:
                event = MetadataUpdateEvent(
                    update_type="incremental",
                    target_paths=[str(self.cache_file)],
                    metadata={
                        "data_type": self.data_type,
                        "manager_class": self.__class__.__name__,
                        "update_timestamp": datetime.now().isoformat(),
                        "cache_file": str(self.cache_file),
                        "metadata_file": str(self.metadata_file),
                    },
                )
                processor.submit_event(event)
                self.logger.debug(f"元数据更新事件已提交: {self.data_type}")
        except Exception as event_error:
            self.logger.warning(f"提交元数据更新事件失败 {self.data_type}: {event_error}")
