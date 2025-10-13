from config.unified_config import UnifiedConfigManager

try:
    cm = UnifiedConfigManager()
    print("Config manager created successfully")
    test_value = cm.get_config("test", "default_value")
    print(f"Test config: {test_value}")
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()
