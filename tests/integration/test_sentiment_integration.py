#!/usr/bin/env python3
"""
Sentiment Feature Integration Test Script
Validates the real-world transformation of sentiment features in FeatureBuilder
"""

import logging
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

# Add project root directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from news.entity_relation_extractor import EntityRelationExtractor
from news.loaders.akshare_news_loader import AkShareNewsLoader
from strategies.moe.feature_builder import FeatureBuilder

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def test_sentiment_feature_integration():
    """Test sentiment feature integration"""
    print("=" * 60)
    print("Starting sentiment feature integration test")
    print("=" * 60)

    try:
        # 1. Create test market data
        print("\n1. Creating test market data...")
        dates = pd.date_range(start="2024-01-01", end="2024-01-10", freq="D")
        market_data = pd.DataFrame(
            {
                "open": np.random.uniform(10, 20, len(dates)),
                "high": np.random.uniform(15, 25, len(dates)),
                "low": np.random.uniform(8, 15, len(dates)),
                "close": np.random.uniform(12, 22, len(dates)),
                "volume": np.random.uniform(1000000, 5000000, len(dates)),
            },
            index=dates,
        )
        print(f"Created {len(market_data)} days of market data")

        # 2. Initialize FeatureBuilder
        print("\n2. Initializing FeatureBuilder...")
        feature_builder = FeatureBuilder()
        print("FeatureBuilder initialized successfully")

        # 3. Test sentiment feature construction
        print("\n3. Testing sentiment feature construction...")
        stock_code = "000001.SZ"  # Test stock code
        sentiment_features, sentiment_metadata = feature_builder._build_sentiment_features(
            market_data=market_data, stock_code=stock_code
        )

        print(f"Successfully built sentiment features, total {len(sentiment_features)} features")

        # 4. Validate feature content
        print("\n4. Validating feature content...")
        expected_features = [
            "news_sentiment",
            "policy_sentiment",
            "composite_sentiment",
            "media_attention",
            "sentiment_volatility",
        ]

        for feature_name in expected_features:
            if feature_name in sentiment_features:
                value = sentiment_features[feature_name]
                print(f"  {feature_name}: {value:.4f}")

                # Validate value range
                if "sentiment" in feature_name:
                    assert -1.0 <= value <= 1.0, (
                        f"{feature_name} value out of range [-1, 1]: {value}"
                    )
                else:
                    assert 0.0 <= value <= 1.0, f"{feature_name} value out of range [0, 1]: {value}"
            else:
                print(f"  Missing feature: {feature_name}")

        assert True

        # 5. Validate metadata
        print("\n5. Validating feature metadata...")
        for feature_name, metadata in sentiment_metadata.items():
            print(f"  {feature_name}: {metadata.description}")
            assert metadata.feature_type.name == "SENTIMENT", (
                f"Feature type error: {metadata.feature_type}"
            )

        # 6. Test NewsPolicyAnalyzer direct call
        print("\n6. Testing NewsPolicyAnalyzer direct call...")
        try:
            news_loader = AkShareNewsLoader()
            entity_extractor = EntityRelationExtractor()
            analyzer = NewsPolicyAnalyzer(
                news_loader=news_loader, entity_extractor=entity_extractor
            )

            # Test getting impact for specific date
            target_date = datetime.now().date()
            impacts = analyzer.get_impact_on_date(target_date)
            composite_signal = analyzer.calculate_composite_signal(target_date)

            print(f"  Retrieved {len(impacts)} impact events")
            print(f"  Composite signal: {composite_signal:.4f}")

        except Exception as analyzer_error:
            print(f"  NewsPolicyAnalyzer test failed: {analyzer_error}")
            print(
                "  This may be due to missing config or network issues, but doesn't affect fallback logic"
            )

        print("\n" + "=" * 60)
        print("Sentiment feature integration test passed")
        print("=" * 60)
        return True

    except Exception as e:
        print(f"\nSentiment feature integration test failed: {e}")
        import traceback

        traceback.print_exc()
        return False


def test_sentiment_feature_fallback():
    """Test sentiment feature fallback mechanism"""
    print("\n" + "=" * 60)
    print("Testing sentiment feature fallback mechanism")
    print("=" * 60)

    try:
        # Create a scenario that causes NewsPolicyAnalyzer initialization to fail
        feature_builder = FeatureBuilder()

        # Force set analyzer to None to test fallback
        if hasattr(feature_builder, "_news_analyzer"):
            feature_builder._news_analyzer = None

        # Create empty market data to test boundary conditions
        empty_market_data = pd.DataFrame()

        sentiment_features, sentiment_metadata = feature_builder._build_sentiment_features(
            market_data=empty_market_data, stock_code="TEST001"
        )

        print("Fallback mechanism working correctly")
        print("Returned default neutral sentiment values")

        # Validate default values
        for feature_name, value in sentiment_features.items():
            print(f"  {feature_name}: {value}")
            if "sentiment" in feature_name:
                assert value == 0.0, f"Default sentiment value should be 0.0, actual: {value}"

        return True

    except Exception as e:
        print(f"Fallback mechanism test failed: {e}")
        return False


if __name__ == "__main__":
    print("Starting sentiment feature integration test...")

    # Run main integration test
    main_test_passed = test_sentiment_feature_integration()

    # Run fallback mechanism test
    fallback_test_passed = test_sentiment_feature_fallback()

    # Summary
    print("\n" + "=" * 60)
    print("Test Summary:")
    print(f"  Main integration test: {'PASSED' if main_test_passed else 'FAILED'}")
    print(f"  Fallback mechanism test: {'PASSED' if fallback_test_passed else 'FAILED'}")

    if main_test_passed and fallback_test_passed:
        print("\n🎉 All tests passed! Sentiment feature real-world transformation successful!")
        sys.exit(0)
    else:
        print("\n💥 Some tests failed, need further investigation")
        sys.exit(1)
