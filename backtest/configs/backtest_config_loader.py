import json
import os
from collections.abc import Mapping
from datetime import datetime
from typing import SupportsFloat, SupportsIndex, cast

from config.config_validator import ConfigValidator
from zinfra.logging import get_logger

JsonDict = dict[str, object]


class BacktestConfigLoader:
    """Backtest configuration loader, responsible for loading and
    validating backtest configurations.
    """

    def __init__(self, config_dir: str | None = None) -> None:
        self.logger = get_logger("backtest_config_loader")
        self.config_dir = config_dir or os.path.dirname(__file__)
        self.config_validator = ConfigValidator()
        self.default_config_path = os.path.join(self.config_dir, "backtest_config_template.json")

    def load_config(self, config_path: str | None = None) -> JsonDict | None:
        """Load backtest configuration.

        Args:
            config_path: Path to the configuration file

        Returns:
            Validated configuration dictionary

        """
        if config_path is None:
            self.logger.info("Using default configuration")
        else:
            self.logger.info("Loading configuration: %s", config_path)

        if config_path is not None and not os.path.exists(config_path):
            self.logger.error("Configuration file does not exist: %s", config_path)
            return None

        try:
            if config_path is not None:
                with open(config_path) as f:
                    raw_config: object = json.load(f)
            else:
                # Handle the case when config_path is None
                return None
        except (OSError, json.JSONDecodeError) as e:
            self.logger.error("Failed to load configuration file: %s", e)
            return None

        # Validate configuration
        if not self._validate_config(raw_config):
            self.logger.error("Configuration validation failed")
            return None
        config = cast(JsonDict, raw_config)

        # Ensure output directory exists
        reporting = config.get("reporting")
        if isinstance(reporting, dict) and "output_dir" in reporting:
            output_dir = reporting["output_dir"]
            os.makedirs(output_dir, exist_ok=True)

        return config

    def _validate_config(self, config: object) -> bool:
        """Validate configuration.

        Args:
            config: Configuration dictionary

        Returns:
            Whether the configuration is valid

        """
        # Basic validation
        if not isinstance(config, dict):
            self.logger.error("Configuration must be a dictionary")
            return False

        # Validate backtest configuration
        if "backtest" not in config:
            self.logger.error("Missing backtest configuration")
            return False

        backtest_config = config["backtest"]
        if not isinstance(backtest_config, Mapping):
            self.logger.error("Backtest configuration must be a dictionary")
            return False
        required_fields = ["start_date", "end_date", "initial_capital"]
        for field in required_fields:
            if field not in backtest_config:
                self.logger.error("Backtest configuration missing required field: %s", field)
                return False

        # Validate date format
        try:
            datetime.strptime(backtest_config["start_date"], "%Y-%m-%d")
            datetime.strptime(backtest_config["end_date"], "%Y-%m-%d")
        except ValueError:
            self.logger.error("Invalid date format, should be YYYY-MM-DD")
            return False

        # Validate risk configuration
        if "risk_management" in config:
            risk_config = config["risk_management"]
            if not isinstance(risk_config, Mapping):
                self.logger.error("Risk configuration must be a dictionary")
                return False
            risk_level = self._float_or_none(risk_config.get("risk_level"))
            if risk_level is not None and not (1 <= risk_level <= 5):
                self.logger.error("Risk level must be between 1-5")
                return False

            # Validate position limits
            max_position_per_stock = self._float_or_none(risk_config.get("max_position_per_stock"))
            if max_position_per_stock is not None and not (0 < max_position_per_stock <= 1):
                self.logger.error(
                    "Maximum position per stock must be between 0-1"
                )
                return False

        # Use config validator for more detailed validation
        return self.config_validator.validate_backtest_config(config)

    @staticmethod
    def _float_or_none(value: object) -> float | None:
        try:
            if value is None or value == "":
                return None
            if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
                return None
            return float(value)
        except (TypeError, ValueError, OverflowError):
            return None

    def save_config(self, config: Mapping[str, object], output_path: str) -> bool:
        """Save configuration.

        Args:
            config: Configuration dictionary
            output_path: Output path

        Returns:
            Whether save was successful

        """
        try:
            with open(output_path, "w") as f:
                json.dump(config, f, ensure_ascii=False, indent=4)
            self.logger.info("Configuration saved to: %s", output_path)
            return True
        except (OSError, TypeError, ValueError) as e:
            self.logger.error("Failed to save configuration: %s", e)
            return False

    def create_custom_config(
        self,
        base_config_path: str | None = None,
        **kwargs: object,
    ) -> JsonDict | None:
        """Create custom configuration.

        Args:
            base_config_path: Base configuration path
            **kwargs: Custom parameters
        Returns:
            Custom configuration dictionary

        """
        # Load base configuration
        base_config = self.load_config(base_config_path)
        if base_config is None:
            self.logger.error("Failed to load base configuration")
            return None

        # Update configuration
        self._update_config(base_config, kwargs)

        return base_config

    def _update_config(self, config: JsonDict, updates: Mapping[str, object]) -> None:
        """Update configuration.

        Args:
            config: Configuration dictionary
            updates: Update dictionary

        """
        for key, value in updates.items():
            current = config.get(key)
            if isinstance(value, dict) and isinstance(current, dict):
                self._update_config(cast(JsonDict, current), value)
            else:
                config[key] = value


if __name__ == "__main__":
    # Test configuration loader
    import logging

    logging.basicConfig(level=logging.INFO)
    loader = BacktestConfigLoader()
    config = loader.load_config()
    if config:
        loader.logger.info("Configuration loaded successfully")
        loader.logger.info(json.dumps(config, ensure_ascii=False, indent=2))
    else:
        loader.logger.error("Failed to load configuration")
