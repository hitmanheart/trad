"""
This module acts as a proxy to make the autogen-created strategies
compatible with the StrategyManager's loading mechanism.
"""

# The StrategyManager will look for a class named 'GeneratedStrategy'
# in a module named 'strategies.generated_strategy'. This file provides that link.
