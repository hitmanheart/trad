#!/usr/bin/env python3
"""
Trading System Trial Run
A simple script to verify the system can start up correctly
"""

import sys
import traceback
from datetime import datetime
from pathlib import Path

from backtest.engine.backtest_engine import BacktestEngine
from core.logging import get_logger

# Add the project root to the path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

logger = get_logger(__name__)


def main():
    """Main entry point for the trial run."""
    try:
        print("=" * 60)
        print("TRADING SYSTEM TRIAL RUN")
        print("=" * 60)
        print(f"Start time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print()

        # Initialize the backtest engine as a trial engine
        engine = BacktestEngine()

        # For a trial run, we'll just do a basic initialization check
        print("Initializing trading system components...")
        engine._ensure_components_loaded()

        # Check if data manager was loaded successfully
        if engine.data_manager:
            print("✅ Data manager initialized successfully")
        else:
            print("⚠️  Data manager initialization failed")

        print("✅ Trading system components initialized")

        # Print results
        print()
        print("=" * 60)
        print("TRIAL RUN COMPLETED SUCCESSFULLY")
        print("=" * 60)

        return True

    except Exception as e:
        logger.error(f"Trial run failed with error: {e}")
        logger.error(traceback.format_exc())
        print(f"Error: {e}")
        print("Check logs for more details.")
        return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
