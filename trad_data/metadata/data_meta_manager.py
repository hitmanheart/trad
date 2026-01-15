"""通用数据元信息管理器

提供统一的数据元信息管理接口，支持：
- 日期范围统计
- 文件数量统计
- 数据质量评估
- 缓存管理
- 增量更新检测
- Fingerprint快速变更检测
- 批量并行扫描
- 缓存预热

支持的数据类型：股票、资金、新闻、政策
"""

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

from config.path_manager import get_path_manager
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zservices.events import MetadataUpdateEvent, UnifiedQueueProcessor
from zservices.events.fingerprint_manager import FingerprintManager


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
            "enable_fingerprint": True,  # 启用fingerprint快速变更检测
            "enable_parallel_scan": True,  # 启用并行扫描
            "max_workers": 4,  # 并行扫描最大线程数
            "enable_incremental_update": True,  # 启用增量更新
        }

    def _initialize_impl(self) -> None:
        """具体初始化实现（桥接BaseManager的初始化流程）

        子类应重写_initialize方法来提供具体的初始化逻辑。
        """
        # 调用子类的_initialize方法（子类在其中选择 data_type 并调用 _initialize_common）
        self._initialize()

    def get_config_value(self, key: str, default: Any = None) -> Any:
        """获取配置值

        Args:
            key: 配置键
            default: 默认值

        Returns:
            配置值或默认值

        """
        return self._config.get(key, default)

    @property
    def logger(self):
        """获取logger实例（兼容性属性）"""
        return self._logger

    def _initialize(self) -> None:
        """子类初始化入口（由 BaseManager.initialize() 调用）"""
        raise NotImplementedError(
            "子类必须实现 _initialize()，并在其中调用 _initialize_common(data_type)。"
        )

    def _initialize_common(self, data_type: str) -> None:
        """通用初始化逻辑（供子类复用）

        Args:
            data_type: 数据类型（stock, fund, news, policy...）

        """
        self.data_type = data_type

        # 设置元数据目录（优先级：metadata_dir -> metadata_root -> PathManager）
        base_metadata_dir = self.get_config_value("metadata_dir")
        if not base_metadata_dir:
            base_metadata_dir = self.get_config_value("metadata_root")
        if not base_metadata_dir:
            # 统一走 PathManager 真源（TRAD_DATA_ROOT）
            base_metadata_dir = str(get_path_manager().get_metadata_dir())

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

        # Fingerprint管理器（集成现有基础设施）
        self.enable_fingerprint = self.get_config_value("enable_fingerprint", True)
        self._fingerprint_manager: FingerprintManager | None = None
        if self.enable_fingerprint:
            fingerprint_cache_file = f"data_cache/metadata_fingerprints_{data_type}.json"
            self._fingerprint_manager = FingerprintManager(
                cache_file=fingerprint_cache_file,
                enable_hash=False,  # 仅使用mtime+size，避免哈希开销
                cache_ttl=self.cache_ttl_hours * 3600,
            )

        # 并行扫描配置
        self.enable_parallel_scan = self.get_config_value("enable_parallel_scan", True)
        self.max_workers = self.get_config_value("max_workers", 4)

        # 增量更新配置
        self.enable_incremental_update = self.get_config_value("enable_incremental_update", True)

        self._logger.info(f"{data_type}数据元信息管理器初始化完成")

    def _initialize_with_data_type(self, data_type: str, **kwargs: Any) -> None:
        """兼容入口：历史代码可能会直接调用 _initialize(data_type=...)。

        说明：BaseManager.initialize() 不会走这里；新代码请在子类 _initialize() 中调用
        _initialize_common(data_type)。
        """
        _ = kwargs
        self._initialize_common(data_type)

    def get_data_directory(self) -> Path:
        """获取数据目录路径

        子类必须实现此方法，返回对应数据类型的数据目录

        Returns:
            数据目录路径

        """
        raise NotImplementedError("Subclasses must implement get_data_directory()")

    def scan_data_files(self) -> list[Path]:
        """扫描数据文件

        子类必须实现此方法，返回需要处理的数据文件列表

        Returns:
            数据文件路径列表

        """
        raise NotImplementedError("Subclasses must implement scan_data_files()")

    def extract_date_from_file(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从文件中提取日期范围

        子类必须实现此方法，从文件中提取开始和结束日期

        Args:
            file_path: 文件路径

        Returns:
            (开始日期, 结束日期) 或 None（如果无法提取）

        """
        raise NotImplementedError("Subclasses must implement extract_date_from_file()")

    def get_metadata(self, force_refresh: bool = False) -> dict[str, Any]:
        """获取元数据信息

        Args:
            force_refresh: 是否强制刷新缓存

        Returns:
            元数据字典

        """
        # 检查缓存是否有效
        if not force_refresh and self._is_cache_valid():
            assert self._metadata_cache is not None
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
        """计算元数据信息（增强版：支持增量更新和并行处理）

        Returns:
            元数据字典

        """
        self.logger.info(f"开始计算{self.data_type}数据元信息")

        # 扫描数据文件
        data_files = self.scan_data_files()

        # 初始化统计信息
        metadata: dict[str, Any] = {
            "data_type": self.data_type,
            "last_updated": datetime.now().isoformat(),
            "file_count": len(data_files),
            "total_size_mb": 0,
            "date_range": {"start_date": None, "end_date": None},
            "files": [],
            "quality_issues": [],
            "summary": {},
            "symbol_index": {},  # 新增：symbol -> file_infos 的索引，用于O(1)查询
            "performance_stats": {
                "incremental_enabled": self.enable_incremental_update,
                "parallel_enabled": self.enable_parallel_scan,
                "files_scanned": 0,
                "files_skipped": 0,
                "scan_duration_seconds": 0,
            },
        }

        if not data_files:
            self.logger.warning(f"未找到{self.data_type}数据文件")
            return metadata

        start_time = datetime.now()

        # 增量更新：过滤未变化的文件
        files_to_process = (
            self._filter_changed_files(data_files)
            if (self.enable_incremental_update and self.enable_fingerprint)
            else data_files
        )

        metadata["performance_stats"]["files_scanned"] = len(files_to_process)
        metadata["performance_stats"]["files_skipped"] = len(data_files) - len(files_to_process)

        if files_to_process:
            self.logger.info(f"增量更新：需处理 {len(files_to_process)}/{len(data_files)} 个文件")

        # 并行批量处理文件
        if self.enable_parallel_scan and len(files_to_process) > 10:
            file_infos = self._process_files_parallel(files_to_process)
        else:
            file_infos = self._process_files_serial(files_to_process)

        # 合并结果并构建symbol索引
        total_size = 0
        min_date = None
        max_date = None

        for file_info in file_infos:
            if "error" in file_info:
                metadata["quality_issues"].append(file_info["error"])
                continue

            metadata["files"].append(file_info)
            total_size += file_info.get("size_bytes", 0)

            # 构建symbol索引：从文件路径提取symbol
            symbol = self._extract_symbol_from_file_info(file_info)
            if symbol:
                if symbol not in metadata["symbol_index"]:
                    metadata["symbol_index"][symbol] = []
                metadata["symbol_index"][symbol].append(file_info)

            # 更新日期范围
            if file_info.get("date_range", {}).get("start"):
                start_date = datetime.fromisoformat(file_info["date_range"]["start"])
                if min_date is None or start_date < min_date:
                    min_date = start_date

            if file_info.get("date_range", {}).get("end"):
                end_date = datetime.fromisoformat(file_info["date_range"]["end"])
                if max_date is None or end_date > max_date:
                    max_date = end_date

        # 更新总体统计
        metadata["total_size_mb"] = round(total_size / (1024 * 1024), 2)
        if min_date and max_date:
            metadata["date_range"] = {
                "start_date": min_date.isoformat(),
                "end_date": max_date.isoformat(),
            }

        # 生成摘要
        metadata["summary"] = self._generate_summary(metadata)

        # 记录性能统计
        scan_duration = (datetime.now() - start_time).total_seconds()
        metadata["performance_stats"]["scan_duration_seconds"] = round(scan_duration, 2)

        self.logger.info(
            f"{self.data_type}数据元信息计算完成: {metadata['file_count']}个文件, "
            f"{metadata['total_size_mb']}MB, 耗时{scan_duration:.2f}秒 "
            f"(处理{len(files_to_process)}个，跳过{len(data_files) - len(files_to_process)}个)"
        )

        return metadata

    def _filter_changed_files(self, all_files: list[Path]) -> list[Path]:
        """使用Fingerprint过滤未变化的文件（增量更新核心）

        Args:
            all_files: 所有数据文件列表

        Returns:
            需要处理的文件列表（新增或已变化的文件）

        """
        if not self._fingerprint_manager:
            return all_files

        changed_files = []
        for file_path in all_files:
            try:
                # 获取当前文件指纹
                current_fp = self._fingerprint_manager.get_fingerprint(str(file_path))
                if not current_fp:
                    # 无法获取指纹，保守处理
                    changed_files.append(file_path)
                    continue

                # 检查是否已处理过且未变化
                if self._fingerprint_manager.is_processed(current_fp):
                    # 文件未变化，跳过
                    continue

                # 文件有变化或新文件
                changed_files.append(file_path)
                # 标记为已处理
                self._fingerprint_manager.mark_processed(current_fp)

            except Exception as e:
                self.logger.warning(f"检查文件指纹失败{file_path}: {e}")
                # 出错时保守处理
                changed_files.append(file_path)

        return changed_files

    def _process_files_parallel(self, files: list[Path]) -> list[dict[str, Any]]:
        """并行批量处理文件

        Args:
            files: 要处理的文件列表

        Returns:
            文件信息列表

        """
        file_infos = []

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            # 提交所有任务
            future_to_file = {
                executor.submit(self._process_single_file, file_path): file_path
                for file_path in files
            }

            # 收集结果
            for future in as_completed(future_to_file):
                try:
                    file_info = future.result()
                    file_infos.append(file_info)
                except Exception as e:
                    file_path = future_to_file[future]
                    self.logger.warning(f"并行处理文件失败{file_path}: {e}")
                    file_infos.append(
                        {
                            "error": {
                                "file": str(file_path),
                                "issue": f"并行处理失败: {e}",
                                "timestamp": datetime.now().isoformat(),
                            },
                        }
                    )

        return file_infos

    def _process_files_serial(self, files: list[Path]) -> list[dict[str, Any]]:
        """串行处理文件（向后兼容）

        Args:
            files: 要处理的文件列表

        Returns:
            文件信息列表

        """
        file_infos = []

        for file_path in files:
            try:
                file_info = self._process_single_file(file_path)
                file_infos.append(file_info)
            except Exception as e:
                self.logger.warning(f"处理文件{file_path}时出错: {e}")
                file_infos.append(
                    {
                        "error": {
                            "file": str(file_path),
                            "issue": f"处理失败: {e}",
                            "timestamp": datetime.now().isoformat(),
                        },
                    }
                )

        return file_infos

    def _process_single_file(self, file_path: Path) -> dict[str, Any]:
        """处理单个文件（提取元数据）

        Args:
            file_path: 文件路径

        Returns:
            文件信息字典

        """
        # 获取文件大小
        file_size = file_path.stat().st_size

        # 提取日期范围
        date_range = self.extract_date_from_file(file_path)

        # 构建文件信息
        file_info = {
            "path": str(file_path.relative_to(self.get_data_directory())),
            "size_mb": round(file_size / (1024 * 1024), 2),
            "size_bytes": file_size,  # 保留原始字节数用于统计
            "modified_time": datetime.fromtimestamp(file_path.stat().st_mtime).isoformat(),
            "date_range": {
                "start": date_range[0].isoformat() if date_range else None,
                "end": date_range[1].isoformat() if date_range else None,
            },
        }

        return file_info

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
                from zinfra.utils.atomic_file_writer import AtomicFileWriter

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
            from zinfra.utils.atomic_file_writer import AtomicFileWriter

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

    def preheat_cache(self, async_mode: bool = False) -> bool:
        """缓存预热：系统启动时预加载元数据

        Args:
            async_mode: 是否异步执行（后台线程）

        Returns:
            是否成功启动预热

        """
        if async_mode:
            # 后台异步预热
            import threading

            def _preheat_background():
                try:
                    self.logger.info(f"开始后台预热{self.data_type}元数据缓存")
                    self.get_metadata(force_refresh=False)
                    self.logger.info(f"{self.data_type}元数据缓存预热完成")
                except Exception as e:
                    self.logger.warning(f"{self.data_type}元数据缓存预热失败: {e}")

            thread = threading.Thread(target=_preheat_background, daemon=True)
            thread.start()
            return True
        else:
            # 同步预热
            try:
                self.logger.info(f"开始预热{self.data_type}元数据缓存")
                self.get_metadata(force_refresh=False)
                self.logger.info(f"{self.data_type}元数据缓存预热完成")
                return True
            except Exception as e:
                self.logger.warning(f"{self.data_type}元数据缓存预热失败: {e}")
                return False

    def get_performance_stats(self) -> dict[str, Any]:
        """获取性能统计信息

        Returns:
            性能统计字典

        """
        metadata = self.get_metadata()
        perf_stats = metadata.get("performance_stats", {})

        # 添加fingerprint统计
        if self._fingerprint_manager:
            fp_stats = self._fingerprint_manager.get_stats()
            perf_stats["fingerprint_cache_size"] = fp_stats.get("cache_size", 0)
            perf_stats["fingerprint_processed_count"] = fp_stats.get("processed_count", 0)

        return perf_stats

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

    def _extract_symbol_from_file_info(self, file_info: dict[str, Any]) -> str | None:
        """从文件信息中提取标的代码

        根据不同数据类型的文件命名规则提取标的代码。
        支持多种文件组织结构：
        1. 按标的组织: stock/000001.SZ/20240101.csv
        2. 单文件多日期: fund_data/159915.SZ_20240101_20240131.csv
        3. 年度文件: index_daily/000001.SH/2024.csv

        Args:
            file_info: 文件信息字典，包含 'path' 字段

        Returns:
            标的代码字符串（如 "000001.SZ"），提取失败返回 None
        """
        try:
            import re
            from pathlib import Path

            # 从file_info中获取相对路径
            file_path = file_info.get("path", "")
            if not file_path:
                return None

            # 标准化路径
            path = Path(file_path)

            # 方法1: 从父目录提取 (适用于按标的组织的数据结构)
            # 例如: stock/000001.SZ/20240101.csv -> 父目录是 000001.SZ
            if len(path.parts) >= 2:
                parent_dir = path.parts[-2]
                # 检查是否为标的代码格式 (6位数字.SZ/SH/BJ)
                if re.match(r"^\d{6}\.(SZ|SH|BJ)$", parent_dir):
                    return parent_dir

            # 方法2: 从文件名提取 (适用于单文件包含多日期数据)
            # 例如: 159915.SZ_20240101_20240131.csv -> 159915.SZ
            filename = path.stem  # 不含扩展名的文件名

            # 标准格式匹配: 6位数字.交易所后缀
            symbol_match = re.match(r"^(\d{6}\.(SZ|SH|BJ))", filename)
            if symbol_match:
                return symbol_match.group(1)

            # 方法3: 根据数据类型特殊处理
            # 对于股票类数据，尝试各种可能的格式
            if self.data_type in ["stock", "stock_basic", "stock_fundamental"]:
                patterns = [
                    r"(\d{6}\.(SZ|SH|BJ))",  # 标准格式
                    r"stock_(\d{6})[_\.]",  # stock_000001_xxx 格式
                ]
                for pattern in patterns:
                    match = re.search(pattern, filename)
                    if match:
                        matched_str = match.group(1)
                        if "." in matched_str:
                            return matched_str
                        # 如果只匹配到数字，补充后缀（根据代码规则判断）
                        code = matched_str
                        # 简单规则：60开头是SH，其他是SZ
                        suffix = "SH" if code.startswith("60") else "SZ"
                        return f"{code}.{suffix}"

            # 对于基金数据
            elif self.data_type in ["fund_data", "fund_daily"]:
                patterns = [
                    r"(\d{6}\.(SZ|SH))",  # 基金代码格式
                    r"fund_(\d{6})[_\.]",  # fund_159915_xxx 格式
                ]
                for pattern in patterns:
                    match = re.search(pattern, filename)
                    if match:
                        matched_str = match.group(1)
                        if "." in matched_str:
                            return matched_str

            # 对于指数数据
            elif self.data_type in ["index", "index_daily"]:
                patterns = [
                    r"(\d{6}\.(SH|SZ|CSI))",  # 指数可能有CSI后缀
                    r"index_(\d{6})[_\.]",  # index_000001_xxx 格式
                ]
                for pattern in patterns:
                    match = re.search(pattern, filename)
                    if match:
                        matched_str = match.group(1)
                        if "." in matched_str:
                            return matched_str

            # 未能匹配到任何格式
            return None

        except Exception as e:
            self.logger.debug(f"从文件信息提取标的代码失败 {file_info.get('path', 'unknown')}: {e}")
            return None
