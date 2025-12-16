#!/usr/bin/env python
"""验证所有修改文件的语法"""

import py_compile
from pathlib import Path

# 所有修改的文件
ALL_FILES = [
    # 基础设施
    "zinfra/base/lifecycle_hooks_mixin.py",
    "zinfra/base/__init__.py",

    # UI页面
    "zui/pages/alert_center_page.py",
    "zui/pages/background_service_page.py",
    "zui/pages/data_management_page.py",
    "zui/pages/evolution_monitoring_page.py",
    "zui/pages/news_policy_training_page.py",
    "zui/pages/stock_pool_stats_page.py",
    "zui/pages/system_overview_page.py",
    "zui/pages/backtest_training/btp_main.py",

    # 服务组件
    "zservices/data/data_operation_service.py",
    "zservices/data/gap_analysis_service.py",
    "zinfra/base/unified_base_manager.py",
    "zinfra/persistence/unified_data_manager.py",
    "zcore/training/reward_mechanism.py",
    "ADD_TO_STOCK_POOL_MANAGER.py",

    # 元数据管理器
    "trad_data/metadata/dragon_tiger_list_meta_manager.py",
    "trad_data/metadata/fund_data_meta_manager.py",
    "trad_data/metadata/institutional_flow_meta_manager.py",
    "trad_data/metadata/news_data_meta_manager.py",
    "trad_data/metadata/policy_data_meta_manager.py",
    "trad_data/metadata/share_capital_data_meta_manager.py",
    "trad_data/metadata/stock_daily_data_meta_manager.py",
    "trad_data/metadata/stock_data_meta_manager.py",
    "trad_data/metadata/stock_fundamental_data_meta_manager.py",
    "trad_data/metadata/stock_minute_data_meta_manager.py",
    "trad_data/metadata/stock_technical_data_meta_manager.py",
]


def validate_syntax(filepath: Path) -> tuple[bool, str]:
    """验证文件语法

    Returns:
        (success, message)
    """
    try:
        py_compile.compile(str(filepath), doraise=True)
        return True, "✅ PASS"
    except py_compile.PyCompileError as e:
        return False, f"❌ FAIL: {e}"
    except Exception as e:
        return False, f"❌ ERROR: {e}"


def main():
    """主函数"""
    project_root = Path("G:/gp/trad")

    print("=== 开始语法验证 ===\n")

    pass_count = 0
    fail_count = 0
    error_count = 0

    for filepath_str in ALL_FILES:
        filepath = project_root / filepath_str

        if not filepath.exists():
            print(f"❌ 文件不存在: {filepath_str}")
            error_count += 1
            continue

        success, message = validate_syntax(filepath)

        if success:
            print(f"{message} {filepath_str}")
            pass_count += 1
        else:
            print(f"{message}")
            print(f"   File: {filepath_str}")
            fail_count += 1

    print("\n=== 验证结果 ===")
    print(f"通过: {pass_count}")
    print(f"失败: {fail_count}")
    print(f"错误: {error_count}")
    print(f"总计: {len(ALL_FILES)}")

    if fail_count == 0 and error_count == 0:
        print("\n✅ 所有文件语法验证通过！")
        return 0
    else:
        print("\n❌ 存在语法错误或验证失败！")
        return 1


if __name__ == "__main__":
    exit(main())
