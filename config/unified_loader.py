# 文件路径：config/unified_loader.py
# 文件名：unified_loader.py
# 文件职责：承接统一配置的 JSON/YAML 读取与 overlay 合并，不应用环境变量、不校验、不写回配置。

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path

from share.utils.json_mapping import as_json_dict

JsonDict = dict[str, object]
DefaultConfigFactory = Callable[[], JsonDict]
JsonLoader = Callable[[Path], JsonDict]


def load_json_config(config_path: Path, *, default_config: DefaultConfigFactory, logger: logging.Logger) -> JsonDict:
    """Load one JSON config file with the legacy default fallback semantics."""
    if not config_path.exists():
        logger.warning("配置文件不存在，使用默认配置: %s", config_path)
        return default_config()
    try:
        with open(config_path, encoding="utf-8") as file:
            payload = json.load(file)
        if isinstance(payload, dict):
            return dict(payload)
        logger.warning("配置文件根节点不是对象，使用默认配置: %s", config_path)
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("读取配置文件失败，使用默认配置: %s (%s)", config_path, exc)
    return default_config()


def merge_additional_configs(
    config_data: JsonDict,
    *,
    config_dir: Path,
    load_json: JsonLoader,
    logger: logging.Logger,
) -> None:
    """Merge the existing overlay set into the effective config in place."""
    _merge_strategies_yaml(config_data, config_dir, logger)
    _merge_visualization_yaml(config_data, config_dir, logger)
    _merge_evolution_enhancement_yaml(config_data, config_dir, logger)
    _merge_strategy_directory(config_data, config_dir, load_json)


def _merge_strategies_yaml(config_data: JsonDict, config_dir: Path, logger: logging.Logger) -> None:
    path = config_dir / "strategies.yml"
    if not path.exists():
        return
    try:
        import yaml

        with open(path, encoding="utf-8") as file:
            payload = yaml.safe_load(file)
        if payload:
            strategies = as_json_dict(config_data.get("strategies"))
            strategies["definitions"] = payload
            config_data["strategies"] = strategies
    except ImportError as exc:
        logger.warning("读取策略配置文件失败: %s", exc)
    except (OSError, yaml.YAMLError) as exc:
        logger.warning("读取策略配置文件失败: %s", exc)


def _merge_visualization_yaml(config_data: JsonDict, config_dir: Path, logger: logging.Logger) -> None:
    path = config_dir / "system" / "visualization_config.yaml"
    if not path.exists():
        return
    try:
        import yaml

        with open(path, encoding="utf-8") as file:
            payload = yaml.safe_load(file)
        if payload:
            config_data["visualization"] = payload
    except ImportError as exc:
        logger.warning("读取可视化配置文件失败: %s", exc)
    except (OSError, yaml.YAMLError) as exc:
        logger.warning("读取可视化配置文件失败: %s", exc)


def _merge_evolution_enhancement_yaml(config_data: JsonDict, config_dir: Path, logger: logging.Logger) -> None:
    path = config_dir / "system" / "evolution_enhancement_config.yaml"
    if not path.exists():
        return
    try:
        import yaml

        with open(path, encoding="utf-8") as file:
            payload = yaml.safe_load(file)
        if payload:
            config_data["evolution_enhancement"] = as_json_dict(payload).get("evolution_enhancement", {})
    except ImportError as exc:
        logger.warning("读取进化增强配置文件失败: %s", exc)
    except (OSError, yaml.YAMLError) as exc:
        logger.warning("读取进化增强配置文件失败: %s", exc)


def _merge_strategy_directory(config_data: JsonDict, config_dir: Path, load_json: JsonLoader) -> None:
    directory = config_dir / "strategies"
    if not directory.exists():
        return
    strategy_configs: JsonDict = {}
    for config_file in directory.glob("*.json"):
        payload = load_json(config_file)
        if payload:
            strategy_configs[config_file.stem] = payload
    if strategy_configs:
        strategies = as_json_dict(config_data.get("strategies"))
        strategies["configs"] = strategy_configs
        config_data["strategies"] = strategies


__all__ = ["load_json_config", "merge_additional_configs"]
