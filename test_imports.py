import sys
import traceback

# 添加项目路径
sys.path.insert(0, "/app")


def test_import(module_name, import_statement):
    try:
        exec(import_statement)  # noqa: S102
        print(f"✓ {module_name} imported successfully")
        return True
    except Exception as e:
        print(f"✗ Error importing {module_name}: {e}")
        traceback.print_exc()
        return False


print("Testing imports...")

# 测试基础库
test_import("numpy", "import numpy as np; print(f'Numpy version: {np.__version__}')")
test_import("pandas", "import pandas as pd; print(f'Pandas version: {pd.__version__}')")
test_import("talib", "import talib; print('TA-Lib imported successfully')")

# 测试数据模块
print("\nTesting data modules...")
test_import("data_interface", "from trad_data.data_interface import StandardDataFormat")
test_import("data_cleaner", "from trad_data.data_cleaner import DataCleaner")
test_import("data_validator", "from trad_data.data_validator_module import DataValidator")
test_import("feature_calculator", "from trad_data.feature_calculator import FeatureCalculator")
test_import("data_processor", "from trad_data.data_processor import DataProcessor")

print("\nImport tests completed.")
