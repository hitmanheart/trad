"""
Fingerprint manager.
Provides efficient file fingerprint generation, caching, and deduplication.
Supports multi-level fingerprints based on (mtime, size, hash).
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from zinfra.logging import get_logger

logger = get_logger(__name__)


@dataclass
class FileFingerprint:
    """File fingerprint data structure."""

    path: str
    mtime: float
    size: int
    hash_md5: str | None = None
    created_at: float = 0.0

    def __post_init__(self) -> None:
        if self.created_at == 0.0:
            self.created_at = time.time()

    def to_key(self, include_hash: bool = True) -> str:
        """Generate a fingerprint key."""
        if include_hash and self.hash_md5:
            return f"{self.path}:{self.mtime}:{self.size}:{self.hash_md5}"
        return f"{self.path}:{self.mtime}:{self.size}"

    def is_same_file(self, other: FileFingerprint) -> bool:
        """Whether it's the same file (different versions)."""
        return self.path == other.path

    def is_newer_than(self, other: FileFingerprint) -> bool:
        """Whether this fingerprint is newer than another."""
        if self.path != other.path:
            return False
        return self.mtime > other.mtime or (self.mtime == other.mtime and self.size != other.size)


class FingerprintManager:
    """Fingerprint manager.
    Functions:
    1. Efficient fingerprint generation
    2. Smart caching strategy
    3. Deduplication checks
    4. Persistence of cache
    """

    def __init__(
        self,
        cache_file: str | None = None,
        enable_hash: bool = False,
        hash_size_limit: int = 10 * 1024 * 1024,  # 10MB
        cache_ttl: int = 3600,  # 1 hour
        max_cache_size: int = 10000,
    ) -> None:
        self.cache_file = cache_file or "data_cache/fingerprint_cache.json"
        self.enable_hash = enable_hash
        self.hash_size_limit = hash_size_limit
        self.cache_ttl = cache_ttl
        self.max_cache_size = max_cache_size

        # In-memory cache: path -> fingerprint
        self._cache: dict[str, FileFingerprint] = {}
        # Processed fingerprints: fingerprint_key -> processed_time
        self._processed: dict[str, float] = {}

        self._lock = threading.RLock()

        # Load persisted cache
        self._load_cache()

    def get_fingerprint(
        self, file_path: str, force_refresh: bool = False
    ) -> FileFingerprint | None:
        """Get a file fingerprint.

        Args:
            file_path: File path
            force_refresh: Whether to force refresh the cache

        Returns:
            FileFingerprint or None (if file doesn't exist)
        """
        with self._lock:
            # Check cache
            if not force_refresh and file_path in self._cache:
                cached = self._cache[file_path]
                # Validate cache still valid
                if self._is_cache_valid(cached):
                    return cached
                else:
                    # Cache invalid, remove
                    del self._cache[file_path]

            # Generate new fingerprint
            fingerprint = self._generate_fingerprint(file_path)
            if fingerprint:
                self._cache[file_path] = fingerprint
                # Cleanup expired cache
                self._cleanup_cache()

            return fingerprint

    def is_processed(self, fingerprint: FileFingerprint) -> bool:
        """Check whether the fingerprint has been processed."""
        with self._lock:
            key = fingerprint.to_key(include_hash=self.enable_hash)
            return key in self._processed

    def mark_processed(self, fingerprint: FileFingerprint) -> None:
        """Mark a fingerprint as processed."""
        with self._lock:
            key = fingerprint.to_key(include_hash=self.enable_hash)
            self._processed[key] = time.time()

            # Cleanup expired processed records
            self._cleanup_processed()

    def is_duplicate(self, fingerprint: FileFingerprint) -> tuple[bool, str | None]:
        """Check whether the file is a duplicate.

        Returns:
            (is_duplicate, reason)
        """
        with self._lock:
            key = fingerprint.to_key(include_hash=self.enable_hash)

            if key in self._processed:
                return True, "processed same fingerprint"

            # Check if a newer version of the same file was processed
            for processed_key in self._processed:
                if processed_key.startswith(f"{fingerprint.path}:"):
                    parts = processed_key.split(":")
                    if len(parts) >= 3:
                        try:
                            processed_mtime = float(parts[1])
                            processed_size = int(parts[2])

                            if processed_mtime > fingerprint.mtime:
                                return True, "processed newer version"
                            elif (
                                processed_mtime == fingerprint.mtime
                                and processed_size == fingerprint.size
                            ):
                                return True, "processed same version"
                        except ValueError:
                            continue

            return False, None

    def get_stats(self) -> dict[str, int]:
        """Get statistics."""
        with self._lock:
            return {
                "cache_size": len(self._cache),
                "processed_count": len(self._processed),
                "cache_hit_rate": self._calculate_hit_rate(),
            }

    def clear_cache(self) -> None:
        """Clear the cache."""
        with self._lock:
            self._cache.clear()
            self._processed.clear()
            # Remove persisted file
            if os.path.exists(self.cache_file):
                os.remove(self.cache_file)

    def save_cache(self) -> None:
        """Persist the cache to a file."""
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

            except (OSError, TypeError, ValueError) as e:
                logger.warning("Failed to save fingerprint cache: %s", e)

    def _generate_fingerprint(self, file_path: str) -> FileFingerprint | None:
        """Generate a file fingerprint."""
        try:
            path_obj = Path(file_path)
            if not path_obj.exists():
                return None

            stat = path_obj.stat()
            fingerprint = FileFingerprint(path=file_path, mtime=stat.st_mtime, size=stat.st_size)

            # Optionally calculate file hash
            if self.enable_hash and stat.st_size <= self.hash_size_limit and stat.st_size > 0:
                try:
                    fingerprint.hash_md5 = self._calculate_file_hash(file_path)
                except OSError:
                    pass  # Hash calculation failure does not affect main flow

            return fingerprint

        except OSError:
            return None

    def _calculate_file_hash(self, file_path: str) -> str:
        """Calculate file SHA256 hash."""
        hash_sha256 = hashlib.sha256()
        with open(file_path, "rb") as f:
            # Read in chunks to avoid large memory usage
            for chunk in iter(lambda: f.read(8192), b""):
                hash_sha256.update(chunk)
        return hash_sha256.hexdigest()

    def _is_cache_valid(self, fingerprint: FileFingerprint) -> bool:
        """Check whether the cache entry is still valid."""
        try:
            # File still exists
            path_obj = Path(fingerprint.path)
            if not path_obj.exists():
                return False

            # File not modified
            stat = path_obj.stat()
            if stat.st_mtime != fingerprint.mtime or stat.st_size != fingerprint.size:
                return False

            # Cache not expired
            if time.time() - fingerprint.created_at > self.cache_ttl:
                return False

            return True

        except (OSError, TypeError, AttributeError):
            return False

    def _cleanup_cache(self) -> None:
        """Cleanup expired cache entries when exceeding max size."""
        if len(self._cache) <= self.max_cache_size:
            return

        # Sort by creation time, remove oldest entries
        sorted_items = sorted(self._cache.items(), key=lambda x: x[1].created_at)

        # Keep the newest entries
        keep_count = int(self.max_cache_size * 0.8)  # keep 80%
        self._cache = dict(sorted_items[-keep_count:])

    def _cleanup_processed(self) -> None:
        """Cleanup expired processed records."""
        current_time = time.time()
        expired_keys = [
            key
            for key, processed_time in self._processed.items()
            if current_time - processed_time > self.cache_ttl
        ]

        for key in expired_keys:
            del self._processed[key]

    def _load_cache(self) -> None:
        """Load cache data from file."""
        try:
            if not os.path.exists(self.cache_file):
                return

            with open(self.cache_file, encoding="utf-8") as f:
                raw_cache_data = json.load(f)
            cache_data = dict(raw_cache_data) if isinstance(raw_cache_data, dict) else {}

            # Restore fingerprint cache
            raw_fingerprints = cache_data.get("fingerprints")
            fingerprints = dict(raw_fingerprints) if isinstance(raw_fingerprints, dict) else {}
            for path, fp_data in fingerprints.items():
                if not isinstance(fp_data, dict):
                    continue
                fingerprint = FileFingerprint(**fp_data)
                if self._is_cache_valid(fingerprint):
                    self._cache[str(path)] = fingerprint

            # Restore processed records
            raw_processed = cache_data.get("processed")
            processed = dict(raw_processed) if isinstance(raw_processed, dict) else {}
            self._processed = {
                str(key): float(value)
                for key, value in processed.items()
                if isinstance(value, (int, float))
            }

            # Cleanup expired records
            self._cleanup_processed()

        except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError) as e:
            logger.warning("Failed to load fingerprint cache: %s", e)

    def _calculate_hit_rate(self) -> int:
        """Calculate cache hit rate (simplified)."""
        # Implement a more complex statistic if needed
        return 0

    def __del__(self) -> None:
        """Destructor, save cache."""
        try:
            self.save_cache()
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
            pass
