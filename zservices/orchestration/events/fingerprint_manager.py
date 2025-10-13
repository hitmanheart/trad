#!/usr/bin/env python3
"""
文件指纹管理

提供高效的文件指纹生成、缓存和去重功能
支持基于(mtime, size, hash)的指纹策�?"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from zinfra.cache_compatibility_adapter import CacheCompatibilityAdapter
from zinfra.persistence.cache_strategy_manager import get_cache_strategy_manager


@dataclass
class FileFingerprint:
    """文件指纹数据结构"""

    path: str
    mtime: float
    size: int
    hash_md5: str | None = None
    created_at: float = 0.0

    def __post_init__(self):
        if self.created_at == 0.0:
            self.created_at = time.time()

    def to_key(self, include_hash: bool = True) -> str:
        """生成指纹"""
        if include_hash and self.hash_md5:
            return f"{self.path}:{self.mtime}:{self.size}:{self.hash_md5}"
        return f"{self.path}:{self.mtime}:{self.size}"

    def is_same_file(self, other: FileFingerprint) -> bool:
        """判断是否为同一文件的不同版�?""
        return self.path == other.path

    def is_newer_than(self, other: FileFingerprint) -> bool:
        """判断是否比另一个指纹更�?""
        if self.path != other.path:
            return False
        return self.mtime > other.mtime or (self.mtime == other.mtime and self.size != other.size)


class FingerprintManager:
    """文件指纹管理"""
    """功能:
    1. 高效生成文件指纹
    2. 智能缓存策略
    3. 去重检�?    4. 持久化存�?    """

    def __init__(
        self,
        cache_file: str | None = None,
        enable_hash: bool = False,
        hash_size_limit: int = 10 * 1024 * 1024,  # 10MB
        cache_ttl: int = 3600,  # 1小时
        max_cache_size: int = 10000,
    ):
        self.cache_file = cache_file or "data_cache/fingerprint_cache.json"
        self.enable_hash = enable_hash
        self.hash_size_limit = hash_size_limit
        self.cache_ttl = cache_ttl
        self.max_cache_size = max_cache_size
        # 使用统一缓存管理�?        cache_manager = get_cache_strategy_manager().get_cache_manager("fingerprint")
        self._cache = CacheCompatibilityAdapter(cache_manager, {})
        # 已处理的指纹 指纹 -> 处理时间
        self._processed: dict[str, float] = {}
        self._lock = threading.RLock()
        # 加载持久化缓�?        self._load_cache()

    def get_fingerprint(
        self,
        file_path: str,
        force_refresh: bool = False,
    ) -> FileFingerprint | None:
        """
        获取文件指纹

        Args:
            file_path: 文件路径
            force_refresh: 是否强制刷新缓存

        Returns:
            FileFingerprint或None(文件不存�?
        """
        with self._lock:
            # 检查缓�?            if not force_refresh and file_path in self._cache:
                cached = self._cache[file_path]
                # 验证缓存是否仍然有效
                if self._is_cache_valid(cached):
                    return cached
                # 缓存失效, 删除
                del self._cache[file_path]
            # 生成新指�?            fingerprint = self._generate_fingerprint(file_path)
            if fingerprint:
                self._cache[file_path] = fingerprint
                # 清理过期缓存
                self._cleanup_cache()
            return fingerprint

    def is_processed(self, fingerprint: FileFingerprint) -> bool:
        """检查指纹是否已被处理过"""
        with self._lock:
            key = fingerprint.to_key(include_hash=self.enable_hash)
            return key in self._processed

    def mark_processed(self, fingerprint: FileFingerprint):
        """标记指纹为已处理"""
        with self._lock:
            key = fingerprint.to_key(include_hash=self.enable_hash)
            self._processed[key] = time.time()
            # 清理过期的已处理记录
            self._cleanup_processed()

    def is_duplicate(self, fingerprint: FileFingerprint) -> tuple[bool, str | None]:
        """
        检查是否为重复文件

        Returns:
            (是否重复, 重复原因)
        """
        with self._lock:
            key = fingerprint.to_key(include_hash=self.enable_hash)
            if key in self._processed:
                return True, "已处理过相同指纹"
            # 检查是否有同一文件的更新版本已被处�?            for processed_key in self._processed:
                if processed_key.startswith(f"{fingerprint.path}:"):
                    # 解析已处理的指纹信息
                    parts = processed_key.split(":")
                    if len(parts) >= 3:
                        try:
                            processed_mtime = float(parts[1])
                            processed_size = int(parts[2])
                            # 如果已处理的版本更新, 则当前为重复
                            if processed_mtime > fingerprint.mtime:
                                return True, "已处理过更新版本"
                            if (
                                processed_mtime == fingerprint.mtime
                                and processed_size == fingerprint.size
                            ):
                                return True, "已处理过相同版本"
                        except ValueError:
                            continue
            return False, None

    def get_stats(self) -> dict[str, int]:
        """获取统计信息"""
        with self._lock:
            return {
                "cache_size": len(self._cache),
                "processed_count": len(self._processed),
                "cache_hit_rate": self._calculate_hit_rate(),
            }

    def clear_cache(self):
        """清空缓存"""
        with self._lock:
            self._cache.clear()
            self._processed.clear()
            # 删除持久化文�?            if os.path.exists(self.cache_file):
                os.remove(self.cache_file)

    def save_cache(self):
        """保存缓存到文�?""
        with self._lock:
            try:
                os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)
                cache_data = {
                    "fingerprints": {path: asdict(fp) for path, fp in self._cache.items()},
                    "processed": self._processed,
                    "saved_at": time.time(),
                }
                with open(self.cache_file, "w", encoding="utf-8") as f:
                    json.dump(cache_data, f, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f"保存指纹缓存失败: {e}")

    def _generate_fingerprint(self, file_path: str) -> FileFingerprint | None:
        """生成文件指纹"""
        try:
            path_obj = Path(file_path)
            if not path_obj.exists():
                return None
            stat = path_obj.stat()
            fingerprint = FileFingerprint(path=file_path, mtime=stat.st_mtime, size=stat.st_size)
            # 可�?计算文件哈希
            if self.enable_hash and stat.st_size <= self.hash_size_limit and stat.st_size > 0:
                try:
                    fingerprint.hash_md5 = self._calculate_file_hash(file_path)
                except Exception:
                    pass  # 哈希计算失败不影响主流流�?            return fingerprint
        except Exception:
            return None

    def _calculate_file_hash(self, file_path: str) -> str:
        """计算文件SHA256哈希"""
        hash_sha256 = hashlib.sha256()
        with open(file_path, "rb") as f:
            # 分块读取, 避免大文件内存溢�?            for chunk in iter(lambda: f.read(8192), b""):
                hash_sha256.update(chunk)
        return hash_sha256.hexdigest()

    def _is_cache_valid(self, fingerprint: FileFingerprint) -> bool:
        """检查缓存是否仍然有�?""
        try:
            # 检查文件是否仍然存�?            path_obj = Path(fingerprint.path)
            if not path_obj.exists():
                return False
            # 检查文件是否被修改
            stat = path_obj.stat()
            if stat.st_mtime != fingerprint.mtime or stat.st_size != fingerprint.size:
                return False
            # 检查缓存是否过�?            if time.time() - fingerprint.created_at > self.cache_ttl:
                return False
            return True
        except Exception:
            return False

    def _cleanup_cache(self):
        """清理过期缓存"""
        if len(self._cache) <= self.max_cache_size:
            return
        # 按创建时 排序, 删除最旧的
        sorted_items = sorted(self._cache.items(), key=lambda x: x[1].created_at)
        # 保留最新的80%
        keep_count = int(self.max_cache_size * 0.8)
        self._cache = dict(sorted_items[-keep_count:])

    def _cleanup_processed(self):
        """清理过期的已处理记录"""
        current_time = time.time()
        expired_keys = [
            key
            for key, processed_time in self._processed.items()
            if current_time - processed_time > self.cache_ttl
        ]
        for key in expired_keys:
            del self._processed[key]

    def _load_cache(self):
        """从文件加载缓�?""
        try:
            if not os.path.exists(self.cache_file):
                return
            with open(self.cache_file, encoding="utf-8") as f:
                cache_data = json.load(f)
            # 恢复指纹缓存
            for path, fp_data in cache_data.get("fingerprints", {}).items():
                fingerprint = FileFingerprint(**fp_data)
                if self._is_cache_valid(fingerprint):
                    self._cache[path] = fingerprint
            # 恢复已处理记�?            self._processed = cache_data.get("processed", {})
            # 清理过期记录
            self._cleanup_processed()
        except Exception as e:
            print(f"加载指纹缓存失败: {e}")

    def _calculate_hit_rate(self) -> int:
        """计算缓存命中�?简化版)"""
        # 这里可以实现更复杂的命中率统�?        return 0

    def __del__(self):
        """析构函数, 保存缓存"""
        try:
            self.save_cache()
        except Exception:
            pass
