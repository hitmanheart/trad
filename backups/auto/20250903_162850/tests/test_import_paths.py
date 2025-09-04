"""
测试导入路径
"""

import os
import sys

# 添加项目根目录到Python路径
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)


def test_imports():
"""测试基本导入"""
    pass
    try:
from core.audit import audit_logger
from indicators.volatility import calculate_atr
from trad_data.alerting_manager import alerting_manager
from ui.service_container import service_container

print("✅ 所有导入测试通过")
return True
    except ImportError as e:
print(f"❌ 导入测试失败: {e}")
return False


if __name__ == "__main__":
test_imports()
