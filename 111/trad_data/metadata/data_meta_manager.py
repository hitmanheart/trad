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
from typing import Any, Dict, List, Optional, Tuple

from core.base.unified_base_manager import UnifiedBaseManager


class DataMetaManager(UnifiedBaseManager):
    """数据元信息管理器基类
    
    提供通用的元数据管理功能，各数据类型继承此类实现具体逻辑。
    """

    def _get_default_config(self) -> Dict[str, Any]:
        """获取默认配置"""
        return {
            "metadata_dir": "/app/trad_data/metadata",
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
        
        # 设置元数据目录
        metadata_dir = self.get_config_value("metadata_dir", "/app/trad_data/metadata")
        self.metadata_dir = Path(metadata_dir) / data_type
        self.metadata_dir.mkdir(parents=True, exist_ok=True)
        
        # 元数据文件路径
        self.metadata_file = self.metadata_dir / "metadata.json"
        self.cache_file = self.metadata_dir / "cache.json"
        
        # 缓存配置
        self.cache_ttl_hours = self.get_config_value("cache_ttl_hours", 24)
        self.enable_cache = self.get_config_value("enable_cache", True)
        
        # 加载现有元数据
        self._metadata_cache: Optional[Dict[str, Any]] = None
        self._last_update_time: Optional[datetime] = None
        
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
    def scan_data_files(self) -> List[Path]:
        """扫描数据文件
        
        子类必须实现此方法，返回需要处理的数据文件列表
        
        Returns:
            数据文件路径列表
        """
        pass

    @abstractmethod
    def extract_date_from_file(self, file_path: Path) -> Optional[Tuple[datetime, datetime]]:
        """从文件中提取日期范围
        
        子类必须实现此方法，从文件中提取开始和结束日期
        
        Args:
            file_path: 文件路径
            
        Returns:
            (开始日期, 结束日期) 或 None（如果无法提取）
        """
        pass

    def get_metadata(self, force_refresh: bool = False) -> Dict[str, Any]:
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

    def _calculate_metadata(self) -> Dict[str, Any]:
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
            "date_range": {
                "start_date": None,
                "end_date": None
            },
            "files": [],
            "quality_issues": [],
            "summary": {}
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
                        "end": end_date.isoformat() if date_range and end_date else None
                    }
                }
                metadata["files"].append(file_info)
                
            except Exception as e:
                self.logger.warning(f"处理文件{file_path}时出错: {e}")
                metadata["quality_issues"].append({
                    "file": str(file_path),
                    "issue": f"处理失败: {e}",
                    "timestamp": datetime.now().isoformat()
                })
        
        # 更新总体统计
        metadata["total_size_mb"] = round(total_size / (1024 * 1024), 2)
        if min_date and max_date:
            metadata["date_range"] = {
                "start_date": min_date.isoformat(),
                "end_date": max_date.isoformat()
            }
        
        # 生成摘要
        metadata["summary"] = self._generate_summary(metadata)
        
        self.logger.info(f"{self.data_type}数据元信息计算完成: {metadata['file_count']}个文件, {metadata['total_size_mb']}MB")
        
        return metadata

    def _generate_summary(self, metadata: Dict[str, Any]) -> Dict[str, Any]:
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

    def _update_cache(self, metadata: Dict[str, Any]) -> None:
        """更新缓存
        
        Args:
            metadata: 元数据字典
        """
        self._metadata_cache = metadata
        self._last_update_time = datetime.now()
        
        # 保存到文件
        if self.enable_cache:
            try:
                with open(self.cache_file, 'w', encoding='utf-8') as f:
                    json.dump({
                        "metadata": metadata,
                        "last_update_time": self._last_update_time.isoformat()
                    }, f, indent=2, ensure_ascii=False)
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
            with open(self.cache_file, encoding='utf-8') as f:
                cache_data = json.load(f)
            
            self._metadata_cache = cache_data["metadata"]
            self._last_update_time = datetime.fromisoformat(cache_data["last_update_time"])
            
            return True
        except Exception as e:
            self.logger.warning(f"加载缓存文件失败: {e}")
            return False

    def get_date_range(self) -> Optional[Tuple[datetime, datetime]]:
        """获取数据日期范围
        
        Returns:
            (开始日期, 结束日期) 或 None
        """
        metadata = self.get_metadata()
        date_range = metadata.get("date_range", {})
        
        start_str = date_range.get("start_date")
        end_str = date_range.get("end_date")
        
        if start_str and end_str:
            return (
                datetime.fromisoformat(start_str),
                datetime.fromisoformat(end_str)
            )
        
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

    def has_quality_issues(self) -> bool:
        """检查是否有数据质量问题
        
        Returns:
            是否有质量问题
        """
        metadata = self.get_metadata()
        return len(metadata.get("quality_issues", [])) > 0

    def get_quality_issues(self) -> List[Dict[str, Any]]:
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

    def export_metadata(self, output_path: Optional[Path] = None) -> Path:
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
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(metadata, f, indent=2, ensure_ascii=False)
            
            self.logger.info(f"元数据已导出到: {output_path}")
            return output_path
        except Exception as e:
            self.logger.error(f"导出元数据失败: {e}")
            raise
