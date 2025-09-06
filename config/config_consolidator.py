#!/usr/bin/env python3
"""
配置整合工具
将分散的配置文件整合到主配置文件中，保持向后兼容性
"""

import json
import logging
import time

from pathlib import Path
from typing import Any, Dict

logger = logging.getLogger(__name__)


class ConfigConsolidator:
    """配置整合器 - 将分散配置整合到主配置文件"""

    def __init__(self, config_dir: str = "config"):
        self.config_dir = Path(config_dir)
        self.main_config_path = self.config_dir / "config.json"
        self.backup_dir = self.config_dir / "backup"

    def load_main_config(self) -> Dict[str, Any]:
        """加载主配置文件"""
        try:
            with open(self.main_config_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"加载主配置文件失败: {e}")
            return {}

    def backup_config(self, config: Dict[str, Any]) -> None:
        """备份当前配置"""
        self.backup_dir.mkdir(exist_ok=True)
        backup_path = self.backup_dir / f"config_backup_{int(time.time())}.json"

        try:
            with open(backup_path, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=2, ensure_ascii=False)
            logger.info(f"配置已备份到: {backup_path}")
        except Exception as e:
            logger.error(f"备份配置失败: {e}")

    def integrate_redis_config(self, main_config: Dict[str, Any]) -> Dict[str, Any]:
        """整合Redis配置"""
        try:
            import importlib.util

            # 动态导入redis_sizing模块
            redis_sizing_path = self.config_dir / "redis_sizing.py"
            if redis_sizing_path.exists():
                spec = importlib.util.spec_from_file_location("redis_sizing", redis_sizing_path)
                redis_sizing = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(redis_sizing)

                # 整合Redis配置到主配置
                if "redis_sizing" not in main_config:
                    main_config["redis_sizing"] = {
                        "configs": redis_sizing.REDIS_CONFIGS,
                        "cache_strategies": redis_sizing.CACHE_STRATEGIES,
                        "optimization": redis_sizing.OPTIMIZATION_SETTINGS,
                    }
                    logger.info("Redis配置已整合到主配置")
            else:
                logger.warning("redis_sizing.py文件不存在")

        except Exception as e:
            logger.warning(f"无法导入Redis配置: {e}")

        return main_config

    def integrate_minute_data_config(self, main_config: Dict[str, Any]) -> Dict[str, Any]:
        """整合分钟数据配置"""
        minute_config_path = self.config_dir / "minute_data_config.json"

        if minute_config_path.exists():
            try:
                with open(minute_config_path, "r", encoding="utf-8") as f:
                    minute_config = json.load(f)

                # 整合到主配置的minute_data节点
                main_config["minute_data"] = minute_config
                logger.info("分钟数据配置已整合到主配置")

            except Exception as e:
                logger.error(f"整合分钟数据配置失败: {e}")

        return main_config

    def integrate_hpo_configs(self, main_config: Dict[str, Any]) -> Dict[str, Any]:
        """整合HPO配置"""
        hpo_dir = self.config_dir / "hpo"

        if hpo_dir.exists():
            hpo_configs = {}

            for hpo_file in hpo_dir.glob("*.json"):
                try:
                    with open(hpo_file, "r", encoding="utf-8") as f:
                        config_name = hpo_file.stem
                        hpo_configs[config_name] = json.load(f)

                except Exception as e:
                    logger.error(f"加载HPO配置 {hpo_file} 失败: {e}")

            if hpo_configs:
                main_config["hpo_configs"] = hpo_configs
                logger.info(f"已整合 {len(hpo_configs)} 个HPO配置")

        return main_config

    def integrate_strategy_configs(self, main_config: Dict[str, Any]) -> Dict[str, Any]:
        """整合策略配置"""
        strategies_dir = self.config_dir / "strategies"

        if strategies_dir.exists():
            strategy_configs = {}

            for strategy_file in strategies_dir.glob("*.json"):
                try:
                    with open(strategy_file, "r", encoding="utf-8") as f:
                        config_name = strategy_file.stem
                        strategy_configs[config_name] = json.load(f)

                except Exception as e:
                    logger.error(f"加载策略配置 {strategy_file} 失败: {e}")

            if strategy_configs:
                if "strategy_configs" not in main_config:
                    main_config["strategy_configs"] = {}
                main_config["strategy_configs"].update(strategy_configs)
                logger.info(f"已整合 {len(strategy_configs)} 个策略配置")

        return main_config

    def consolidate_all(self) -> Dict[str, Any]:
        """整合所有配置"""
        logger.info("开始配置整合...")

        # 加载主配置
        main_config = self.load_main_config()

        # 备份当前配置
        self.backup_config(main_config)

        # 逐步整合各类配置
        main_config = self.integrate_redis_config(main_config)
        main_config = self.integrate_minute_data_config(main_config)
        main_config = self.integrate_hpo_configs(main_config)
        main_config = self.integrate_strategy_configs(main_config)

        # 添加整合元信息
        main_config["_consolidation_info"] = {
            "consolidated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "version": "1.0.0",
            "description": "配置整合后的统一配置文件",
        }

        logger.info("配置整合完成")
        return main_config

    def save_consolidated_config(self, config: Dict[str, Any]) -> None:
        """保存整合后的配置"""
        try:
            with open(self.main_config_path, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=2, ensure_ascii=False)
            logger.info(f"整合配置已保存到: {self.main_config_path}")
        except Exception as e:
            logger.error(f"保存整合配置失败: {e}")
            raise


def main():
    """主函数 - 执行配置整合"""

    logging.basicConfig(level=logging.INFO)

    consolidator = ConfigConsolidator()

    try:
        # 整合所有配置
        consolidated_config = consolidator.consolidate_all()

        # 保存整合后的配置
        consolidator.save_consolidated_config(consolidated_config)

        print("✅ 配置整合完成！")
        print(f"📁 主配置文件: {consolidator.main_config_path}")
        print(f"📁 备份目录: {consolidator.backup_dir}")

    except Exception as e:
        print(f"❌ 配置整合失败: {e}")
        return 1

    return 0


if __name__ == "__main__":
    exit(main())
