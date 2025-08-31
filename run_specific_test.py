import os
import sys

# 添加项目路径
sys.path.insert(0, "/app" if os.path.exists("/app") else ".")

import pytest

if __name__ == "__main__":
    # 运行特定的测试
    result = pytest.main(
        ["-v", "--tb=long", "tests/test_fund_event_integration.py::TestFundEventIntegration::test_validate_integration"]
    )
    print(f"Test result: {result}")
    sys.exit(result)
