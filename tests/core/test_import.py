#!/usr/bin/env python3
"""Temporary test file to verify configuration module imports"""

try:
    import importlib
    spec = importlib.util.find_spec('config.config_utils')
    if spec is not None:
        print("config.config_utils module found")
    else:
        print("config.config_utils module not found")
except ImportError as e:
    print(f"config.config_utils import failed: {e}")

try:
    import importlib
    spec = importlib.util.find_spec('config.unified_config_v2')
    if spec is not None:
        print("config.unified_config_v2 module found")
    else:
        print("config.unified_config_v2 module not found")
except ImportError as e:
    print(f"config.unified_config_v2 import failed: {e}")

try:
    import importlib
    spec = importlib.util.find_spec('trad_data.loader.data_loader')
    if spec is not None:
        print("trad_data.loader.data_loader module found")
    else:
        print("trad_data.loader.data_loader module not found")
except ImportError as e:
    print(f"trad_data.loader.data_loader import failed: {e}")

try:
    import importlib
    spec = importlib.util.find_spec('zinfra.persistence.unified_data_manager')
    if spec is not None:
        print("zinfra.persistence.unified_data_manager module found")
    else:
        print("zinfra.persistence.unified_data_manager module not found")
except ImportError as e:
    print(f"zinfra.persistence.unified_data_manager import failed: {e}")

print("\nTesting configuration module existence:")
try:
    import importlib
    spec = importlib.util.find_spec('config.unified_config_v2')
    if spec is not None:
        print(f"Configuration module found: {spec.name}")
    else:
        print("Configuration module not found")
except Exception as e:
    print(f"Configuration module check failed: {e}")

print("\nTesting data loader module existence:")
try:
    import importlib
    spec = importlib.util.find_spec('trad_data.loader.data_loader')
    if spec is not None:
        print(f"DataLoader module found: {spec.name}")
    else:
        print("DataLoader module not found")
except Exception as e:
    print(f"DataLoader module check failed: {e}")

print("\nAll import tests completed")
