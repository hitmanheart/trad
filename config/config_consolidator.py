#!/usr/bin/env python3
"""éç½®æ´åå·¥å·
å°åæ£çéç½®æä»¶æ´åå°ä¸»éç½®æä»¶ä¸­ï¼ä¿æååå¼å®¹æ§
"""

import json
import logging
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class ConfigConsolidator:
    """éç½®æ´åå¨ - å°åæ£éç½®æ´åå°ä¸»éç½®æä»¶"""

    def __init__(self, config_dir: str = "config"):
        self.config_dir = Path(config_dir)
        self.main_config_path = self.config_dir / "config.json"
        self.backup_dir = self.config_dir / "backup"

    def load_main_config(self) -> dict[str, Any]:
        """å è½½ä¸»éç½®æä»¶"""
        try:
            with open(self.main_config_path, encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"å è½½ä¸»éç½®æä»¶å¤±è´¥: {e}")
            return {}

    def backup_config(self, config: dict[str, Any]) -> None:
        """å¤ä»½å½åéç½®"""
        self.backup_dir.mkdir(exist_ok=True)
        backup_path = self.backup_dir / f"config_backup_{int(time.time())}.json"

        try:
            with open(backup_path, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=2, ensure_ascii=False)
            logger.info(f"éç½®å·²å¤ä»½å°: {backup_path}")
        except Exception as e:
            logger.error(f"å¤ä»½éç½®å¤±è´¥: {e}")

    def integrate_redis_config(self, main_config: dict[str, Any]) -> dict[str, Any]:
        """æ´åRediséç½®"""
        try:
            import importlib.util

            # å¨æå¯¼å¥redis_sizingæ¨¡å
            redis_sizing_path = self.config_dir / "redis_sizing.py"
            if redis_sizing_path.exists():
                spec = importlib.util.spec_from_file_location("redis_sizing", redis_sizing_path)
                redis_sizing = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(redis_sizing)

                # æ´åRediséç½®å°ä¸»éç½®
                if "redis_sizing" not in main_config:
                    main_config["redis_sizing"] = {
                        "configs": redis_sizing.REDIS_CONFIGS,
                        "cache_strategies": redis_sizing.CACHE_STRATEGIES,
                        "optimization": redis_sizing.OPTIMIZATION_SETTINGS,
                    }
                    logger.info("Rediséç½®å·²æ´åå°ä¸»éç½®")
            else:
                logger.warning("redis_sizing.pyæä»¶ä¸å­å¨")

        except Exception as e:
            logger.warning(f"æ æ³å¯¼å¥Rediséç½®: {e}")

        return main_config

    def integrate_minute_data_config(self, main_config: dict[str, Any]) -> dict[str, Any]:
        """æ´ååéæ°æ®éç½®"""
        minute_config_path = self.config_dir / "minute_data_config.json"

        if minute_config_path.exists():
            try:
                with open(minute_config_path, encoding="utf-8") as f:
                    minute_config = json.load(f)

                # æ´åå°ä¸»éç½®çminute_dataèç¹
                main_config["minute_data"] = minute_config
                logger.info("åéæ°æ®éç½®å·²æ´åå°ä¸»éç½®")

            except Exception as e:
                logger.error(f"æ´ååéæ°æ®éç½®å¤±è´¥: {e}")

        return main_config

    def integrate_hpo_configs(self, main_config: dict[str, Any]) -> dict[str, Any]:
        """æ´åHPOéç½®"""
        hpo_dir = self.config_dir / "hpo"

        if hpo_dir.exists():
            hpo_configs = {}

            for hpo_file in hpo_dir.glob("*.json"):
                try:
                    with open(hpo_file, encoding="utf-8") as f:
                        config_name = hpo_file.stem
                        hpo_configs[config_name] = json.load(f)

                except Exception as e:
                    logger.error(f"å è½½HPOéç½® {hpo_file} å¤±è´¥: {e}")

            if hpo_configs:
                main_config["hpo_configs"] = hpo_configs
                logger.info(f"å·²æ´å {len(hpo_configs)} ä¸ªHPOéç½®")

        return main_config

    def integrate_strategy_configs(self, main_config: dict[str, Any]) -> dict[str, Any]:
        """æ´åç­ç¥éç½®"""
        strategies_dir = self.config_dir / "strategies"

        if strategies_dir.exists():
            strategy_configs = {}

            for strategy_file in strategies_dir.glob("*.json"):
                try:
                    with open(strategy_file, encoding="utf-8") as f:
                        config_name = strategy_file.stem
                        strategy_configs[config_name] = json.load(f)

                except Exception as e:
                    logger.error(f"å è½½ç­ç¥éç½® {strategy_file} å¤±è´¥: {e}")

            if strategy_configs:
                if "strategy_configs" not in main_config:
                    main_config["strategy_configs"] = {}
                main_config["strategy_configs"].update(strategy_configs)
                logger.info(f"å·²æ´å {len(strategy_configs)} ä¸ªç­ç¥éç½®")

        return main_config

    def consolidate_all(self) -> dict[str, Any]:
        """æ´åææéç½®"""
        logger.info("å¼å§éç½®æ´å...")

        # å è½½ä¸»éç½®
        main_config = self.load_main_config()

        # å¤ä»½å½åéç½®
        self.backup_config(main_config)

        # éæ­¥æ´ååç±»éç½®
        main_config = self.integrate_redis_config(main_config)
        main_config = self.integrate_minute_data_config(main_config)
        main_config = self.integrate_hpo_configs(main_config)
        main_config = self.integrate_strategy_configs(main_config)

        # æ·»å æ´ååä¿¡æ¯
        main_config["_consolidation_info"] = {
            "consolidated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "version": "1.0.0",
            "description": "éç½®æ´ååçç»ä¸éç½®æä»¶",
        }

        logger.info("éç½®æ´åå®æ")
        return main_config

    def save_consolidated_config(self, config: dict[str, Any]) -> None:
        """ä¿å­æ´ååçéç½®"""
        try:
            with open(self.main_config_path, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=2, ensure_ascii=False)
            logger.info(f"æ´åéç½®å·²ä¿å­å°: {self.main_config_path}")
        except Exception as e:
            logger.error(f"ä¿å­æ´åéç½®å¤±è´¥: {e}")
            raise


def main():
    """ä¸»å½æ° - æ§è¡éç½®æ´å"""
    logging.basicConfig(level=logging.INFO)

    consolidator = ConfigConsolidator()

    try:
        # æ´åææéç½®
        consolidated_config = consolidator.consolidate_all()

        # ä¿å­æ´ååçéç½®
        consolidator.save_consolidated_config(consolidated_config)

        print("â éç½®æ´åå®æï¼")
        print(f"ð ä¸»éç½®æä»¶: {consolidator.main_config_path}")
        print(f"ð å¤ä»½ç®å½: {consolidator.backup_dir}")

    except Exception as e:
        print(f"â éç½®æ´åå¤±è´¥: {e}")
        return 1

    return 0


if __name__ == "__main__":
    exit(main())
