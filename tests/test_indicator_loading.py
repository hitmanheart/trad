import os
import sys

import pytest

# Add the project root to the Python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from indicators.manager import IndicatorManager


def test_direct_indicator_manager_instantiation():
    """
    Tests if IndicatorManager can be instantiated directly and loads indicators.
    This helps isolate issues from DataProcessor.
    """
    print("Running test: test_direct_indicator_manager_instantiation")
    try:
        manager = IndicatorManager(indicators_dir="indicators")

        print(f"IndicatorManager created. Loaded indicators: {list(manager.indicators.keys())}")

        assert manager.indicators is not None, "Indicators dictionary should not be None"
        assert len(manager.indicators) > 5, "Should load multiple indicators"
        assert "atr" in manager.indicators, "ATR indicator should be loaded"
        assert "kdj" in manager.indicators, "KDJ indicator should be loaded"
        assert "roc" in manager.indicators, "ROC indicator should be loaded"
        assert "cci" in manager.indicators, "CCI indicator should be loaded"

    except Exception as e:
        pytest.fail(f"IndicatorManager instantiation failed with an exception: {e}")
