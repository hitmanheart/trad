#!/usr/bin/env python3
"""
Quant Trading System Command-Line Interface (CLI)

This script provides a CLI for interacting with the quant trading system.
It supports various modes of operation:
- Backtesting: Evaluate a strategy over historical data.
- Training: Train a model (if applicable).
- Live Trading: Run a strategy in a live environment.
- Data Management: Handle data-related tasks.
- HPO: Hyperparameter optimization.
"""

import argparse
import logging
import sys

from datetime import datetime

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - [%(levelname)s] - %(message)s",
    stream=sys.stdout,
)

logger = logging.getLogger(__name__)


class QuantSystem:
    """A mock QuantSystem class to represent the main trading application."""

    def __init__(self, execution_context):
        self.context = execution_context
        logger.info(f"QuantSystem initialized with context: {self.context}")

    def check_services(self):
        logger.info("Checking required services (MongoDB, Redis)... OK")
        return True

    def run_backtest(self, config, start_date, end_date):
        logger.info(f"Running backtest with config '{config}' from {start_date} to {end_date}")

    def run_training(self, config):
        logger.info(f"Running training with config '{config}'")

    def run_live_trading(self):
        logger.info("Starting live trading...")

    def run_auto_trading(self):
        logger.info("Starting auto trading...")

    def run_hpo(self, strategy_config, hpo_config):
        logger.info(f"Running HPO with strategy '{strategy_config}' and optimizer '{hpo_config}'")


def create_argument_parser():
    """Creates and configures the argument parser for the CLI."""
    parser = argparse.ArgumentParser(description="Quant Trading System CLI")

    parser.add_argument(
        "--mode",
        type=str,
        required=True,
        choices=["backtest", "train", "live", "auto", "hpo"],
        help="The operational mode to run.",
    )
    parser.add_argument("--config", type=str, help="Configuration name for the strategy.")
    parser.add_argument("--start-date", type=str, help="Start date (YYYY-MM-DD) for backtesting.")
    parser.add_argument("--end-date", type=str, help="End date (YYYY-MM-DD) for backtesting.")
    parser.add_argument(
        "--require-services",
        action="store_true",
        help="Strict mode: exit if core services like MongoDB/Redis are not healthy.",
    )
    parser.add_argument(
        "--strategy-config",
        type=str,
        help="Base strategy config for HPO mode.",
    )
    parser.add_argument("--hpo-config", type=str, help="Optimizer config for HPO mode.")
    parser.add_argument(
        "--account-tag",
        type=str,
        default="default",
        help="Tag to identify the trading account.",
    )

    return parser


def main():
    """Main function to parse arguments and run the quant system."""
    parser = create_argument_parser()
    args = parser.parse_args()

    execution_context = {
        "start_time": datetime.now(),
        "account_tag": args.account_tag,
        "cli_args": vars(args),
    }

    quant_system = QuantSystem(execution_context)

    if args.require_services and not quant_system.check_services():
        logger.error("Core services are not available. Exiting due to --require-services flag.")
        sys.exit(1)

    # Execute the chosen mode
    if args.mode == "backtest":
        if not args.config or not args.start_date or not args.end_date:
            logger.error("For backtest mode, --config, --start-date, and --end-date are required.")
            sys.exit(1)
        quant_system.run_backtest(args.config, args.start_date, args.end_date)
    elif args.mode == "train":
        if not args.config:
            logger.error("For train mode, --config is required.")
            sys.exit(1)
        quant_system.run_training(args.config)
    elif args.mode == "live":
        quant_system.run_live_trading()
    elif args.mode == "auto":
        quant_system.run_auto_trading()
    elif args.mode == "hpo":
        if not args.strategy_config or not args.hpo_config:
            logger.error("For HPO mode, --strategy-config and --hpo-config are required.")
            sys.exit(1)
        quant_system.run_hpo(args.strategy_config, args.hpo_config)
    else:
        # This case should not be reached due to `choices` in argparse
        logger.error(f"Unknown mode: {args.mode}")
        sys.exit(1)

    logger.info(f"Execution in mode '{args.mode}' completed.")


if __name__ == "__main__":
    main()
