#!/usr/bin/env python3
"""
Git上传验证脚本 - 基于备份脚本的排除规则
确保只上传应该上传的文件到Git
"""

from pathlib import Path

# 导入备份工具
from create_backup import ProjectBackup


def validate_git_upload():
    """验证Git上传文件是否符合备份脚本的排除规则"""
    print("🚀 Git上传文件验证工作")
    print("=" * 50)

    # 获取应该上传的文件列表，基于备份脚本
    backup_tool = ProjectBackup()
    expected_files = set(backup_tool.get_files_to_backup())

    # 获取Git跟踪的文件
    git_tracked_files = get_git_tracked_files()

    print(f"✅ 备份脚本包含文件数: {len(expected_files)}")
    print(f"🔄 Git跟踪文件数: {len(git_tracked_files)}")

    # 检查不应该被Git跟踪的文件
    problematic_files = git_tracked_files - expected_files

    if problematic_files:
        print(f"\n❌ 发现 {len(problematic_files)} 个不应该被Git跟踪的文件:")
        for file in sorted(problematic_files)[:10]:  # 只显示前10个
            print(f"  - {file}")
        if len(problematic_files) > 10:
            print(f"  - ... 还有 {len(problematic_files) - 10} 个文件")

        return False
    else:
        print("\n✅ 所有Git跟踪的文件都符合备份脚本的排除规则")
        return True


def get_git_tracked_files():
    """获取Git跟踪的所有文件"""
    import subprocess

    try:
        # 获取Git跟踪的所有文件
        result = subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=".")

        if result.returncode == 0:
            files = result.stdout.strip().split("\n")
            return set(Path(file) for file in files if file.strip())
        else:
            print(f"⚠️ 获取Git跟踪文件失败: {result.stderr}")
            return set()

    except Exception as e:
        print(f"⚠️ 执行Git命令失败: {e}")
        return set()


def create_git_upload_guide():
    """创建Git上传指南"""
    print("\n🚀 Git上传作业指南")
    print("=" * 50)
    print("1. 首先更新.gitignore文件:")
    print("   echo '/data/' >> .gitignore")
    print("   echo '/backups/' >> .gitignore")
    print("   echo '/docker_data/' >> .gitignore")
    print("\n2. 从Git中移除不应该跟踪的文件:")
    print("   git rm -r --cached data/")
    print("   git rm -r --cached backups/")
    print("   git rm -r --cached docker_data/")
    print("\n3. 提交更改:")
    print("   git add .gitignore")
    print("   git commit -m 'fix: 更新.gitignore排除规则'")
    print("\n4. 在Trae IDE中使用源代码管理器提交时:")
    print("   - 只会显示应该上传的文件")
    print("   - 避免了很多不上传文件的Ruff检查")


def validate_git_files():
    """验证Git文件配置"""
    return validate_git_upload()


def main():
    """主函数"""
    if not validate_git_files():
        print("\n❌ 发现问题，建议修复.gitignore文件")
        # 询问是否自动修复
        response = input("\n❓ 是否自动修复.gitignore文件？(y/N): ").strip().lower()
        if response == "y":
            fix_gitignore()
    else:
        print("\n✅ Git配置正常，可以直接使用Trae IDE的提交功能")


def fix_gitignore():
    """自动修复.gitignore文件"""
    gitignore_path = Path(".gitignore")

    # 需要排除的目录和文件
    excludes = [
        "# 数据文件",
        "/data/",
        "/backups/",
        "/docker_data/",
        "# 临时文件",
        "/tmp/",
        "/temp/",
        "# 虚拟环境",
        "/.venv/",
        "/venv/",
        "/env/",
    ]

    # 检查是否已经存在这些规则
    existing_content = gitignore_path.read_text(encoding="utf-8")

    with open(gitignore_path, "a", encoding="utf-8") as f:
        for exclude in excludes:
            if exclude not in existing_content:
                f.write(f"\n{exclude}")

    print("✅ .gitignore文件已更新")
    print("💡 请运行: git rm -r --cached data/ backups/ docker_data/")


if __name__ == "__main__":
    main()
