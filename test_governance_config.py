#!/usr/bin/env python3
"""Test script for data governance configuration integrity"""

import os
import sys

# Add project root to path
sys.path.insert(0, os.path.abspath("."))

from zinfra.governance.consumer_registry_initializer import ConsumerRegistryInitializer
from zinfra.governance.data_governance_registry import DataGovernanceManager
from zinfra.governance.tushare_data_initializer import TushareDataInitializer


def test_governance_config():
    """Test data governance configuration integrity"""
    try:
        # Initialize data governance manager
        governance_manager = DataGovernanceManager()
        print("✓ DataGovernanceManager initialized successfully")

        # Initialize Tushare data types
        tushare_initializer = TushareDataInitializer(governance_manager)
        tushare_initializer.initialize_all_data_types()

        # Get registered data types count
        registered_data_types = len(governance_manager.get_registered_data_types())
        print(f"✓ Registered data types: {registered_data_types}")

        # Initialize consumer registry
        consumer_initializer = ConsumerRegistryInitializer(governance_manager)
        consumer_initializer.initialize_all_consumers()

        # Get registered consumers count
        registered_consumers = len(governance_manager.get_all_consumer_mappings())
        print(f"✓ Registered consumers: {registered_consumers}")

        # Get AI roles and system components count
        ai_roles = [c for c in governance_manager.get_all_consumer_mappings()
                   if c.consumer.consumer_type.value == "ai_role"]
        system_components = [c for c in governance_manager.get_all_consumer_mappings()
                           if c.consumer.consumer_type.value == "system_component"]

        print(f"✓ AI roles: {len(ai_roles)}")
        print(f"✓ System components: {len(system_components)}")

        # Verify specific consumer definitions
        all_consumers = governance_manager.get_all_consumer_mappings()
        market_analyzer = next((c for c in all_consumers if c.consumer.consumer_id == "market_analyzer"), None)
        if market_analyzer:
            print(f"✓ Market analyzer consumer found: {market_analyzer.consumer.consumer_name}")
        else:
            print("⚠ Market analyzer consumer not found")

        print("\n✅ Configuration integrity test completed successfully!")
        return True

    except Exception as e:
        print(f"❌ Configuration test failed: {e!s}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = test_governance_config()
    sys.exit(0 if success else 1)
