#!/usr/bin/env python3
"""
文件路径: config/config_consolidator.py
文件名: config_consolidator.py
主要功能/职责:
- 将 config/ 下分散的配置片段整合写回到主配置文件 `config/config.json`
- 写回前对原主配置做备份（`config/backup/config_backup_<timestamp>.json`）

注意:
- 本工具仅用于离线维护配置文件；运行时配置 SSOT 以 `config.unified_config_v2` 为准。
- 该脚本不应吞错；失败应显式退出并返回非 0 状态码（fail-fast）。
"""

from __future__ import annotations

import importlib.util
import json
import logging
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class ConfigConsolidator:
    """配置整合器：将散落的配置片段合并进主配置。"""

    def __init__(self, config_dir: str = "config"):
        self.config_dir = Path(config_dir)
        self.main_config_path = self.config_dir / "config.json"
        self.backup_dir = self.config_dir / "backup"

    def load_main_config(self) -> dict[str, Any]:
        """加载主配置文件（不存在则返回空 dict）。"""
        if not self.main_config_path.exists():
            logger.warning("主配置文件不存在: %s", self.main_config_path)
            return {}
        with open(self.main_config_path, encoding="utf-8") as f:
            return json.load(f)

    def backup_config(self, config: dict[str, Any]) -> Path:
        """备份当前主配置，返回备份文件路径。"""
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        backup_path = self.backup_dir / f"config_backup_{int(time.time())}.json"
        with open(backup_path, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        logger.info("主配置已备份到: %s", backup_path)
        return backup_path

    def integrate_redis_config(self, main_config: dict[str, Any]) -> dict[str, Any]:
        """整合 redis_sizing.py 中的 Redis sizing 配置到主配置。"""
        redis_sizing_path = self.config_dir / "redis_sizing.py"
        if not redis_sizing_path.exists():
            logger.info("未找到 redis_sizing.py，跳过 redis_sizing 整合")
            return main_config

        spec = importlib.util.spec_from_file_location("redis_sizing", redis_sizing_path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"无法加载 redis_sizing 模块: {redis_sizing_path}")

        redis_sizing = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(redis_sizing)

        main_config.setdefault(
            "redis_sizing",
            {
                "configs": getattr(redis_sizing, "REDIS_CONFIGS", {}),
                "cache_strategies": getattr(redis_sizing, "CACHE_STRATEGIES", {}),
                "optimization": getattr(redis_sizing, "OPTIMIZATION_SETTINGS", {}),
            },
        )
        logger.info("redis_sizing 已整合写入主配置")
        return main_config

    def integrate_minute_data_config(self, main_config: dict[str, Any]) -> dict[str, Any]:
        """整合分钟级数据配置 minute_data_config.json 到主配置。"""
        minute_config_path = self.config_dir / "minute_data_config.json"
        if not minute_config_path.exists():
            logger.info("未找到 minute_data_config.json，跳过 minute_data 整合")
            return main_config

        with open(minute_config_path, encoding="utf-8") as f:
            minute_config = json.load(f)
        main_config["minute_data"] = minute_config
        logger.info("minute_data 已整合写入主配置")
        return main_config

    def integrate_hpo_configs(self, main_config: dict[str, Any]) -> dict[str, Any]:
        """整合 config/hpo/*.json 到主配置。"""
        hpo_dir = self.config_dir / "hpo"
        if not hpo_dir.exists():
            return main_config

        hpo_configs: dict[str, Any] = {}
        for hpo_file in hpo_dir.glob("*.json"):
            with open(hpo_file, encoding="utf-8") as f:
                hpo_configs[hpo_file.stem] = json.load(f)

        if hpo_configs:
            main_config["hpo_configs"] = hpo_configs
            logger.info("已整合 %s 个 HPO 配置", len(hpo_configs))

        return main_config

    def integrate_strategy_configs(self, main_config: dict[str, Any]) -> dict[str, Any]:
        """整合 config/strategies/*.json 到主配置。"""
        strategies_dir = self.config_dir / "strategies"
        if not strategies_dir.exists():
            return main_config

        strategy_configs: dict[str, Any] = {}
        for strategy_file in strategies_dir.glob("*.json"):
            with open(strategy_file, encoding="utf-8") as f:
                strategy_configs[strategy_file.stem] = json.load(f)

        if strategy_configs:
            main_config.setdefault("strategy_configs", {})
            main_config["strategy_configs"].update(strategy_configs)
            logger.info("已整合 %s 个策略配置", len(strategy_configs))

        return main_config

    def consolidate_all(self) -> dict[str, Any]:
        """执行配置整合流程并返回整合后的主配置 dict。"""
        logger.info("开始整合配置: %s", self.config_dir)

        main_config = self.load_main_config()
        _ = self.backup_config(main_config)

        main_config = self.integrate_redis_config(main_config)
        main_config = self.integrate_minute_data_config(main_config)
        main_config = self.integrate_hpo_configs(main_config)
        main_config = self.integrate_strategy_configs(main_config)

        main_config["_consolidation_info"] = {
            "consolidated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "version": "1.0.0",
            "description": "配置整合：将分散配置写回主配置文件",
        }

        logger.info("配置整合完成")
        return main_config

    def save_consolidated_config(self, config: dict[str, Any]) -> None:
        """将整合后的主配置写回 config/config.json。"""
        self.config_dir.mkdir(parents=True, exist_ok=True)
        with open(self.main_config_path, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        logger.info("主配置已写回: %s", self.main_config_path)


def main() -> int:
    """CLI 入口。"""
    logging.basicConfig(level=logging.INFO)

    consolidator = ConfigConsolidator()
    consolidated_config = consolidator.consolidate_all()
    consolidator.save_consolidated_config(consolidated_config)

    logger.info("主配置文件: %s", consolidator.main_config_path)
    logger.info("备份目录: %s", consolidator.backup_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
