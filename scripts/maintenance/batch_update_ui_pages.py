#!/usr/bin/env python
"""批量更新UI页面继承LifecycleHooksMixin

自动化处理：
1. 添加import LifecycleHooksMixin
2. 修改class继承列表
3. 删除5个空的生命周期钩子方法
"""

import re
from pathlib import Path

# UI页面文件列表
UI_PAGE_FILES = [
    "zui/pages/alert_center_page.py",
    "zui/pages/background_service_page.py",
    "zui/pages/data_management_page.py",
    "zui/pages/evolution_monitoring_page.py",
    "zui/pages/news_policy_training_page.py",
    "zui/pages/stock_pool_stats_page.py",
    "zui/pages/system_overview_page.py",
    "zui/pages/system_introspection_page.py",
    "zui/pages/opponent_analyzer_dashboard.py",
    "zui/pages/backtest_training/btp_main.py",
]


def update_ui_page(filepath: Path) -> tuple[bool, str]:
    """更新单个UI页面文件

    Returns:
        (success, message)
    """
    try:
        with open(filepath, encoding="utf-8") as f:
            content = f.read()

        original_content = content

        # Step 1: 添加LifecycleHooksMixin导入
        if "from zinfra.base.lifecycle_hooks_mixin import LifecycleHooksMixin" not in content:
            # 找到from zui.base 或 from zinfra 导入位置
            import_pattern = r"(from zinfra\..*?import.*?\n|from zui\.base.*?import.*?\n)"
            matches = list(re.finditer(import_pattern, content))

            if matches:
                # 在最后一个zinfra/zui.base导入后添加
                last_match = matches[-1]
                insert_pos = last_match.end()
                content = (
                    content[:insert_pos]
                    + "from zinfra.base.lifecycle_hooks_mixin import LifecycleHooksMixin\n"
                    + content[insert_pos:]
                )

        # Step 2: 修改class声明，添加LifecycleHooksMixin
        # 匹配 class XXXPage(BasePage): 或 class XXXPage(OtherBase, BasePage):
        class_pattern = r"class\s+(\w+Page)\s*\((.*?BasePage.*?)\):"

        def replace_class_declaration(match):
            class_name = match.group(1)
            bases = match.group(2).strip()

            # 如果已经包含LifecycleHooksMixin，不修改
            if "LifecycleHooksMixin" in bases:
                return match.group(0)

            # 在BasePage前添加LifecycleHooksMixin
            new_bases = f"LifecycleHooksMixin, {bases}"
            return f"class {class_name}({new_bases}):"

        content = re.sub(class_pattern, replace_class_declaration, content)

        # Step 3: 删除5个空的生命周期钩子方法
        lifecycle_methods = [
            "_pre_initialize",
            "_post_initialize",
            "_pre_start",
            "_post_start",
            "_pre_stop",
        ]

        for method in lifecycle_methods:
            # 匹配空方法定义 (包括文档字符串但只有pass)
            # 匹配模式：def _pre_initialize(self) -> None:\n    """xxx"""\n    pass
            pattern = rf'    def {method}\(self\) -> None:\n        """.*?"""\n        pass\n\n'
            content = re.sub(pattern, "", content, flags=re.DOTALL)

            # 也匹配没有文档字符串的版本
            pattern = rf"    def {method}\(self\) -> None:\n        pass\n\n"
            content = re.sub(pattern, "", content)

        # Step 4: 写回文件
        if content != original_content:
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(content)
            return True, "Updated successfully"
        else:
            return False, "No changes needed"

    except Exception as e:
        return False, f"Error: {e}"


def main():
    """主函数"""
    project_root = Path("G:/gp/trad")

    print("=== 开始更新UI页面继承LifecycleHooksMixin ===\n")

    success_count = 0
    skip_count = 0
    error_count = 0

    for filepath_str in UI_PAGE_FILES:
        filepath = project_root / filepath_str

        if not filepath.exists():
            print(f"❌ 文件不存在: {filepath_str}")
            error_count += 1
            continue

        success, message = update_ui_page(filepath)

        if success:
            print(f"✅ {filepath_str}: {message}")
            success_count += 1
        elif "No changes" in message:
            print(f"⏭️  {filepath_str}: {message}")
            skip_count += 1
        else:
            print(f"❌ {filepath_str}: {message}")
            error_count += 1

    print("\n=== 更新完成 ===")
    print(f"成功: {success_count}")
    print(f"跳过: {skip_count}")
    print(f"失败: {error_count}")
    print(f"总计: {len(UI_PAGE_FILES)}")


if __name__ == "__main__":
    main()
