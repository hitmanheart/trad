#!/usr/bin/env python
"""
文件路径：scripts/testing/validate_syntax.py
文件名：validate_syntax.py
主要职责：对一组关键文件做 Python 语法检查（不生成 .pyc，不污染工作区）。

说明：本脚本原位于项目根目录，已迁移到 scripts/testing 以减少根目录噪音。
"""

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
    """验证文件语法（仅做语法编译，不落盘 .pyc）。

    Returns:
        (success, message)
    """
    try:
        source = filepath.read_text(encoding="utf-8")
        compile(source, str(filepath), "exec")
        return True, "✅ PASS"
    except SyntaxError as e:
        return False, f"❌ FAIL: {e}"
    except Exception as e:
        return False, f"❌ ERROR: {e}"


def main():
    """主函数"""
    project_root = Path(__file__).resolve().parents[2]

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
    raise SystemExit(main())
