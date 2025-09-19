#!/usr/bin/env python3
"""
修复Git跟踪问题的脚本
从Git中移除不应该跟踪的文件
"""

import subprocess
from pathlib import Path


def run_command(cmd, cwd="."):
    """运行命令并返回结果"""
    try:
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=cwd)
        return result.returncode == 0, result.stdout, result.stderr
    except Exception as e:
        return False, "", str(e)


def get_untracked_files():
    """获取未跟踪的文件列表"""
    success, stdout, stderr = run_command("git status --short")
    if not success:
        print(f"❌ 获取Git状态失败: {stderr}")
        return []

    untracked = []
    for line in stdout.split("\n"):
        if line.startswith("?? "):
            file_path = line[3:].strip()
            if file_path:
                untracked.append(file_path)

    return untracked


def should_remove_from_git(file_path):
    """判断文件是否应该从Git中移除"""
    path = Path(file_path)

    # 不应该被Git跟踪的目录和文件
    excluded_patterns = [
        "data/",
        "backups/",
        "docker_data/",
        "trad_data/",
        "logs/",
        "cache/",
        "__pycache__/",
        ".pytest_cache/",
        ".mypy_cache/",
        ".ruff_cache/",
        "*.log",
        "*.pyc",
        "*.pyo",
        "*.tmp",
        "*.bak",
        "*.db",
        "*.sqlite",
        "*.csv",
        "*.json",
        "*.zip",
        "*.tar.gz",
    ]

    # 检查是否匹配排除模式
    for pattern in excluded_patterns:
        if pattern.endswith("/") and str(path).startswith(pattern):
            return True
        elif fnmatch.fnmatch(str(path), pattern):
            return True

    return False


def remove_files_from_git(files):
    """从Git缓存中移除文件"""
    if not files:
        print("✅ 没有需要从Git移除的文件")
        return True

    print(f"🗑️  准备从Git中移除 {len(files)} 个文件:")
    for file in files[:10]:  # 只显示前10个
        print(f"  - {file}")
    if len(files) > 10:
        print(f"  - ... 还有 {len(files) - 10} 个文件")

    # 确认操作
    response = input("\n❓ 确认从Git中移除这些文件？(y/N): ").strip().lower()
    if response != "y":
        print("❌ 操作已取消")
        return False

    # 逐个移除文件
    success_count = 0
    for file in files:
        success, stdout, stderr = run_command(f"git rm --cached {file}")
        if success:
            success_count += 1
            print(f"✅ 已移除: {file}")
        else:
            print(f"❌ 移除失败 {file}: {stderr}")

    print(f"\n📊 移除完成: {success_count}/{len(files)} 个文件")
    return success_count > 0


def fix_gitignore():
    """修复.gitignore文件"""
    gitignore_path = Path(".gitignore")

    # 需要添加的排除规则
    excludes = [
        "# 数据目录",
        "/data/",
        "/backups/",
        "/docker_data/",
        "# 临时文件",
        "/tmp/",
        "/temp/",
        "# 开发环境",
        "/.venv/",
        "/venv/",
        "/env/",
    ]

    # 读取现有内容
    if gitignore_path.exists():
        existing_content = gitignore_path.read_text(encoding="utf-8")
    else:
        existing_content = ""

    # 添加缺失的排除规则
    missing_excludes = []
    for exclude in excludes:
        if exclude not in existing_content:
            missing_excludes.append(exclude)

    if missing_excludes:
        with open(gitignore_path, "a", encoding="utf-8") as f:
            f.write("\n" + "\n".join(missing_excludes) + "\n")
        print("✅ .gitignore文件已更新")
        return True
    else:
        print("✅ .gitignore文件无需更新")
        return False


def main():
    """主函数"""
    print("🔧 Git跟踪问题修复工具")
    print("=" * 50)

    # 1. 修复.gitignore
    print("1. 检查.gitignore文件...")
    fix_gitignore()

    # 2. 获取未跟踪的文件
    print("\n2. 分析未跟踪的文件...")
    untracked_files = get_untracked_files()

    if not untracked_files:
        print("✅ 没有未跟踪的文件")
        return

    print(f"📊 发现 {len(untracked_files)} 个未跟踪的文件")

    # 3. 筛选需要从Git移除的文件
    files_to_remove = [f for f in untracked_files if should_remove_from_git(f)]

    if not files_to_remove:
        print("✅ 没有需要从Git移除的文件")
        return

    # 4. 从Git中移除文件
    print(f"\n3. 准备从Git中移除 {len(files_to_remove)} 个文件")
    remove_success = remove_files_from_git(files_to_remove)

    if remove_success:
        print("\n🎉 修复完成！")
        print("接下来请执行:")
        print("  git add .gitignore")
        print("  git commit -m 'fix: 更新Git排除规则和清理不需要的文件'")
        print("\n✅ 完成后，Trae IDE的提交按钮将只显示应该上传的文件")
    else:
        print("❌ 修复失败")


if __name__ == "__main__":
    # 添加fnmatch支持
    import fnmatch

    main()
