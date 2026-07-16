"""
文件路径：zinfra/logging/log_config.py
文件名：log_config.py
文件职责：项目正式统一日志入口，负责 root logger、应用日志、审计日志与日志清理策略。
"""

from __future__ import annotations

import json
import logging
import logging.config
import os
import sys
import time
import traceback
from collections.abc import Mapping
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path

import yaml

from share.exceptions.core_exceptions import ConfigurationError
from share.interfaces.i_logger import ILogger

LOGGER = logging.getLogger(__name__)

APP_LOG_DIR = Path("logs") / "app"
AUDIT_LOG_DIR = Path("logs") / "audit"
LEGACY_LOG_DIR = Path("logs")

APP_LOG_PATH = APP_LOG_DIR / "app.log"
AUDIT_LOG_PATH = AUDIT_LOG_DIR / "governance_audit.log"
_PYTEST_LOG_ROOT_ENV = "TRAD_PYTEST_LOG_ROOT"
_PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_APP_LOG_MAX_BYTES = 50 * 1024 * 1024
DEFAULT_APP_LOG_BACKUP_COUNT = 5
DEFAULT_AUDIT_LOG_MAX_BYTES = 10 * 1024 * 1024
DEFAULT_AUDIT_LOG_BACKUP_COUNT = 5

_MANAGED_HANDLER_TAG = "_trad_managed_handler"
_MANAGED_HANDLER_NAME = "_trad_handler_name"
JsonDict = dict[str, object]


def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def _resolve_runtime_log_paths() -> tuple[Path, Path]:
    """Keep Docker pytest's high-frequency logs off the /app bind mount."""
    test_root = str(os.getenv(_PYTEST_LOG_ROOT_ENV) or "").strip()
    if test_root and Path.cwd().resolve() == _PROJECT_ROOT:
        root = Path(test_root)
        return (root / "app" / "app.log", root / "audit" / "governance_audit.log")
    return (APP_LOG_PATH, AUDIT_LOG_PATH)


def _coerce_level_name(level: str | None) -> str:
    raw = str(level or os.getenv("LOG_LEVEL") or DEFAULT_LOG_LEVEL).upper().strip()
    if raw not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        return DEFAULT_LOG_LEVEL
    return raw


def _config_int(config: Mapping[str, object], key: str, default: int) -> int:
    value = config.get(key, default)
    if not isinstance(value, (int, float, str)):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _mark_managed_handler(handler: logging.Handler, name: str) -> logging.Handler:
    setattr(handler, _MANAGED_HANDLER_TAG, True)
    setattr(handler, _MANAGED_HANDLER_NAME, name)
    return handler


def _iter_managed_handlers(logger: logging.Logger, name: str) -> list[logging.Handler]:
    return [
        handler
        for handler in logger.handlers
        if bool(getattr(handler, _MANAGED_HANDLER_TAG, False))
        and str(getattr(handler, _MANAGED_HANDLER_NAME, "")) == name
    ]


def _close_and_remove_handlers(logger: logging.Logger, handlers: list[logging.Handler]) -> None:
    for handler in handlers:
        try:
            logger.removeHandler(handler)
        except (AttributeError, ValueError):
            pass
        try:
            handler.close()
        except (OSError, ValueError):
            pass


class JsonFormatter(logging.Formatter):
    """结构化 JSON 日志格式化器。"""

    def format(self, record: logging.LogRecord) -> str:
        payload: JsonDict = {
            "timestamp": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger_name": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "line": record.lineno,
        }
        extra = getattr(record, "extra_data", None)
        if isinstance(extra, dict) and extra:
            payload["extra_data"] = extra
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


@dataclass(frozen=True)
class CleanupSpec:
    root: Path
    pattern: str
    retention_days: int
    recursive: bool = False


class LogConfig:
    """项目正式日志配置。"""

    def __init__(self) -> None:
        self._configured_level_name = ""
        self._default_config = {
            "level": DEFAULT_LOG_LEVEL,
            "app_log_path": str(APP_LOG_PATH).replace("\\", "/"),
            "audit_log_path": str(AUDIT_LOG_PATH).replace("\\", "/"),
            "app_log_max_bytes": DEFAULT_APP_LOG_MAX_BYTES,
            "app_log_backup_count": DEFAULT_APP_LOG_BACKUP_COUNT,
            "audit_log_max_bytes": DEFAULT_AUDIT_LOG_MAX_BYTES,
            "audit_log_backup_count": DEFAULT_AUDIT_LOG_BACKUP_COUNT,
        }

    def configure(
        self,
        config_file: str | Path | None = None,
        config_dict: Mapping[str, object] | None = None,
        log_level: str | None = None,
        *,
        force: bool = False,
    ) -> bool:
        """配置正式 root logger。"""
        try:
            level_name = _coerce_level_name(log_level)
            config_values: JsonDict = dict(config_dict) if config_dict is not None else {}
            if config_file:
                file_config = self._load_config_file(config_file)
                config_values = {**file_config, **config_values}

            app_log_path, audit_log_path = _resolve_runtime_log_paths()
            _ensure_dir(app_log_path.parent)
            _ensure_dir(audit_log_path.parent)

            root_logger = logging.getLogger()
            root_logger.setLevel(getattr(logging, level_name))

            if force:
                _close_and_remove_handlers(root_logger, list(root_logger.handlers))
            else:
                _close_and_remove_handlers(root_logger, _iter_managed_handlers(root_logger, "console"))
                _close_and_remove_handlers(root_logger, _iter_managed_handlers(root_logger, "app_file"))

            console_handler = _mark_managed_handler(
                logging.StreamHandler(sys.stdout),
                "console",
            )
            console_handler.setLevel(getattr(logging, level_name))
            console_handler.setFormatter(
                logging.Formatter(
                    "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
                    datefmt="%Y-%m-%d %H:%M:%S",
                )
            )
            root_logger.addHandler(console_handler)

            file_handler = _mark_managed_handler(
                RotatingFileHandler(
                    app_log_path,
                    maxBytes=_config_int(
                        config_values,
                        "app_log_max_bytes",
                        DEFAULT_APP_LOG_MAX_BYTES,
                    ),
                    backupCount=_config_int(
                        config_values,
                        "app_log_backup_count",
                        DEFAULT_APP_LOG_BACKUP_COUNT,
                    ),
                    encoding="utf-8",
                ),
                "app_file",
            )
            file_handler.setLevel(getattr(logging, level_name))
            file_handler.setFormatter(JsonFormatter())
            root_logger.addHandler(file_handler)

            self._configured_level_name = level_name
            self._default_config = {
                **self._default_config,
                "level": level_name,
            }
            return True
        except (
            ConfigurationError,
            OSError,
            json.JSONDecodeError,
            yaml.YAMLError,
            TypeError,
            ValueError,
            AttributeError,
        ) as exc:
            LOGGER.error("日志配置失败: %s", exc)
            return False

    def ensure_configured(self, level: str | None = None) -> bool:
        level_name = _coerce_level_name(level)
        root_logger = logging.getLogger()
        has_console = bool(_iter_managed_handlers(root_logger, "console"))
        has_app_file = bool(_iter_managed_handlers(root_logger, "app_file"))
        if has_console and has_app_file and self._configured_level_name == level_name:
            return True
        return self.configure(log_level=level_name, force=False)

    def get_logger(self, name: str, level: str | None = None) -> logging.Logger:
        self.ensure_configured(level)
        logger = logging.getLogger(name)
        if level:
            logger.setLevel(getattr(logging, _coerce_level_name(level)))
        return logger

    def set_log_level(self, logger_name: str, level: str) -> bool:
        try:
            self.ensure_configured(level)
            logger = logging.getLogger(logger_name)
            logger.setLevel(getattr(logging, _coerce_level_name(level)))
            return True
        except (OSError, TypeError, ValueError, AttributeError) as exc:
            LOGGER.error("设置日志级别失败: %s -> %s: %s", logger_name, level, exc)
            return False

    def add_file_handler(
        self,
        logger_name: str,
        file_path: str | Path,
        level: str = "DEBUG",
        formatter: str = "json",
    ) -> bool:
        try:
            self.ensure_configured(level)
            logger = logging.getLogger(logger_name)
            handler = logging.FileHandler(filename=str(file_path), mode="a", encoding="utf-8")
            handler.setLevel(getattr(logging, _coerce_level_name(level)))
            if formatter == "json":
                handler.setFormatter(JsonFormatter())
            elif formatter == "detailed":
                handler.setFormatter(
                    logging.Formatter(
                        "%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s"
                    )
                )
            else:
                handler.setFormatter(
                    logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
                )
            logger.addHandler(handler)
            return True
        except (OSError, TypeError, ValueError, AttributeError) as exc:
            LOGGER.error("添加文件处理器失败: %s -> %s: %s", logger_name, file_path, exc)
            return False

    def add_console_handler(
        self,
        logger_name: str,
        level: str = "INFO",
        formatter: str = "standard",
    ) -> bool:
        try:
            self.ensure_configured(level)
            logger = logging.getLogger(logger_name)
            handler = logging.StreamHandler(sys.stdout)
            handler.setLevel(getattr(logging, _coerce_level_name(level)))
            if formatter == "detailed":
                handler.setFormatter(
                    logging.Formatter(
                        "%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s"
                    )
                )
            else:
                handler.setFormatter(
                    logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
                )
            logger.addHandler(handler)
            return True
        except (OSError, TypeError, ValueError, AttributeError) as exc:
            LOGGER.error("添加控制台处理器失败: %s: %s", logger_name, exc)
            return False

    def get_config(self) -> JsonDict:
        return dict(self._default_config)

    def _load_config_file(self, config_file: str | Path) -> JsonDict:
        path = Path(config_file)
        if not path.exists():
            raise ConfigurationError(f"配置文件不存在: {path}")
        suffix = path.suffix.lower()
        if suffix == ".json":
            with open(path, encoding="utf-8") as fh:
                payload = json.load(fh)
                return dict(payload) if isinstance(payload, Mapping) else {}
        if suffix in {".yaml", ".yml"}:
            with open(path, encoding="utf-8") as fh:
                payload = yaml.safe_load(fh)
                return dict(payload) if isinstance(payload, Mapping) else {}
        raise ConfigurationError(f"不支持的配置文件格式: {suffix}")


_default_log_config = LogConfig()


class LoggerService(ILogger):
    """share.interfaces.ILogger 的正式默认运行时实现。"""

    def __init__(self, name: str = "default", level: str = "INFO") -> None:
        self._logger = get_logger(name, level)
        self._context: dict[str, object] = {}

    def debug(self, message: str, **kwargs: object) -> None:
        extra = {**self._context, **kwargs}
        self._logger.debug(message, extra=extra)

    def info(self, message: str, **kwargs: object) -> None:
        extra = {**self._context, **kwargs}
        self._logger.info(message, extra=extra)

    def warning(self, message: str, **kwargs: object) -> None:
        extra = {**self._context, **kwargs}
        self._logger.warning(message, extra=extra)

    def error(self, message: str, exception: Exception | None = None, **kwargs: object) -> None:
        extra = {**self._context, **kwargs}
        if exception:
            extra["exception"] = str(exception)
            extra["exception_type"] = type(exception).__name__
        self._logger.error(message, extra=extra, exc_info=exception)

    def critical(self, message: str, exception: Exception | None = None, **kwargs: object) -> None:
        extra = {**self._context, **kwargs}
        if exception:
            extra["exception"] = str(exception)
            extra["exception_type"] = type(exception).__name__
        self._logger.critical(message, extra=extra, exc_info=exception)

    def log(self, level: str, message: str, **kwargs: object) -> None:
        log_level = getattr(logging, level.upper(), logging.INFO)
        extra = {**self._context, **kwargs}
        self._logger.log(log_level, message, extra=extra)

    def set_context(self, **kwargs: object) -> None:
        self._context.update(kwargs)

    def clear_context(self) -> None:
        self._context.clear()

    def set_level(self, level: str) -> None:
        self._logger.setLevel(getattr(logging, _coerce_level_name(level)))

    def get_level(self) -> str:
        return logging.getLevelName(self._logger.level)


def configure_logging(
    config_file: str | Path | None = None,
    config_dict: Mapping[str, object] | None = None,
    log_level: str | None = None,
    *,
    force: bool = False,
) -> bool:
    return _default_log_config.configure(
        config_file=config_file,
        config_dict=config_dict,
        log_level=log_level,
        force=force,
    )


def ensure_logging_configured(level: str | None = None) -> bool:
    return _default_log_config.ensure_configured(level)


def get_logger(name: str, level: str | None = None) -> logging.Logger:
    return _default_log_config.get_logger(name, level)


def set_log_level(logger_name: str, level: str) -> bool:
    return _default_log_config.set_log_level(logger_name, level)


def add_file_handler(
    logger_name: str,
    file_path: str | Path,
    level: str = "DEBUG",
    formatter: str = "json",
) -> bool:
    return _default_log_config.add_file_handler(logger_name, file_path, level, formatter)


def add_console_handler(
    logger_name: str,
    level: str = "INFO",
    formatter: str = "standard",
) -> bool:
    return _default_log_config.add_console_handler(logger_name, level, formatter)


def get_logging_config() -> JsonDict:
    return _default_log_config.get_config()


def get_app_log_path() -> Path:
    return _resolve_runtime_log_paths()[0]


def get_audit_log_path() -> Path:
    return _resolve_runtime_log_paths()[1]


def get_audit_logger(
    logger_name: str = "governance_audit",
    *,
    level: str | None = None,
) -> logging.Logger:
    ensure_logging_configured(level)
    audit_log_path = get_audit_log_path()
    _ensure_dir(audit_log_path.parent)
    logger = logging.getLogger(logger_name)
    logger.setLevel(getattr(logging, _coerce_level_name(level)))
    logger.propagate = False

    existing = _iter_managed_handlers(logger, "audit_file")
    if not existing:
        handler = _mark_managed_handler(
            RotatingFileHandler(
                audit_log_path,
                maxBytes=DEFAULT_AUDIT_LOG_MAX_BYTES,
                backupCount=DEFAULT_AUDIT_LOG_BACKUP_COUNT,
                encoding="utf-8",
            ),
            "audit_file",
        )
        handler.setLevel(getattr(logging, _coerce_level_name(level)))
        handler.setFormatter(logging.Formatter("%(asctime)s - %(message)s"))
        logger.addHandler(handler)
    return logger


def purge_log_artifacts(base_dir: str | Path | None = None) -> dict[str, int]:
    """清理日志类产物，避免长期吃盘。"""
    root = Path(base_dir or Path.cwd())
    now = os.path.getmtime(root) if root.exists() else 0.0
    _ = now

    def _retention(env_key: str, default: int) -> int:
        raw = os.getenv(env_key)
        try:
            value = int(str(raw).strip()) if raw is not None else default
        except (TypeError, ValueError):
            value = default
        return max(value, 1)

    specs = [
        CleanupSpec(root=root / "logs" / "app", pattern="app.log.*", retention_days=_retention("APP_LOG_RETENTION_DAYS", 14)),
        CleanupSpec(root=root / "logs", pattern="app.log.*", retention_days=_retention("APP_LOG_RETENTION_DAYS", 14)),
        CleanupSpec(root=root / "logs" / "audit", pattern="governance_audit.log.*", retention_days=_retention("AUDIT_LOG_RETENTION_DAYS", 30)),
        CleanupSpec(root=root / "logs", pattern="governance_audit.log.*", retention_days=_retention("AUDIT_LOG_RETENTION_DAYS", 30)),
        CleanupSpec(root=root / "runtime_data" / "tmp", pattern="**/*.log", retention_days=_retention("TMP_LOG_RETENTION_DAYS", 7), recursive=True),
        CleanupSpec(root=root / "temp", pattern="**/*.log", retention_days=_retention("TMP_LOG_RETENTION_DAYS", 7), recursive=True),
        CleanupSpec(root=root / "reports", pattern="*.log", retention_days=_retention("REPORT_LOG_RETENTION_DAYS", 14)),
        CleanupSpec(root=root / "tests" / ".logs", pattern="**/*.log", retention_days=_retention("TEST_LOG_RETENTION_DAYS", 7), recursive=True),
    ]

    removed = 0
    reclaimed_bytes = 0
    current_ts = float(time.time())
    for spec in specs:
        if not spec.root.exists():
            continue
        cutoff = current_ts - float(spec.retention_days) * 86400.0
        candidates = spec.root.glob(spec.pattern) if spec.recursive else spec.root.glob(spec.pattern)
        for path in candidates:
            try:
                if not path.is_file():
                    continue
                if path.stat().st_mtime >= cutoff:
                    continue
                reclaimed_bytes += int(path.stat().st_size)
                path.unlink()
                removed += 1
            except OSError:
                continue
    return {"removed_files": removed, "reclaimed_bytes": reclaimed_bytes}


def log_exception(exc: Exception, msg: str = "") -> None:
    logger = get_logger(__name__)
    trace = traceback.format_exc()
    detailed_msg = f"{msg}: {exc}\n{trace}" if msg else f"{exc}\n{trace}"
    logger.error(detailed_msg)


__all__ = [
    "APP_LOG_PATH",
    "AUDIT_LOG_PATH",
    "CleanupSpec",
    "LogConfig",
    "LoggerService",
    "add_console_handler",
    "add_file_handler",
    "configure_logging",
    "ensure_logging_configured",
    "get_app_log_path",
    "get_audit_log_path",
    "get_audit_logger",
    "get_logger",
    "get_logging_config",
    "log_exception",
    "purge_log_artifacts",
    "set_log_level",
]
