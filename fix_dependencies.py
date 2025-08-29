#!/usr/bin/env python3
"""
依赖修复脚本 - 解决numpy等依赖安装问题
"""

import os
import subprocess
import sys


def run_command(cmd, shell=False):
    """运行命令并返回结果"""
    try:
        result = subprocess.run(cmd, shell=shell, capture_output=True, text=True, check=True)
        return result.stdout.strip()
    except subprocess.CalledProcessError as e:
        print(f"命令执行失败: {cmd}")
        print(f"错误输出: {e.stderr}")
        return None

def check_python_environment():
    """检查Python环境"""
    print("🔍 检查Python环境...")

    # 检查Python版本
    python_version = run_command([sys.executable, "--version"])
    if python_version:
        print(f"✅ Python版本: {python_version}")
    else:
        print("❌ 无法获取Python版本")
        return False

    # 检查pip
    pip_version = run_command([sys.executable, "-m", "pip", "--version"])
    if pip_version:
        print(f"✅ Pip可用: {pip_version.split()[1]}")
    else:
        print("❌ Pip不可用")
        return False

    return True

def install_dependencies():
    """安装依赖"""
    print("\n🔧 安装依赖...")

    # 升级pip
    print("🔄 升级pip...")
    run_command([sys.executable, "-m", "pip", "install", "--upgrade", "pip"])

    # 安装基础科学计算库
    print("📦 安装numpy, pandas等基础库...")
    packages = [
        "numpy>=1.21.0",
        "pandas>=1.3.0",
        "scipy>=1.7.0",
        "matplotlib>=3.4.0"
    ]

    for package in packages:
        print(f"  安装 {package}...")
        result = run_command([sys.executable, "-m", "pip", "install", package])
        if result is None:
            print(f"  ❌ {package} 安装失败")
        else:
            print(f"  ✅ {package} 安装成功")

    # 安装机器学习相关库
    print("🧠 安装机器学习库...")
    ml_packages = [
        "scikit-learn>=0.24.0",
        "torch>=1.9.0",
        "torchvision>=0.10.0"
    ]

    for package in ml_packages:
        print(f"  安装 {package}...")
        result = run_command([sys.executable, "-m", "pip", "install", package])
        if result is None:
            print(f"  ❌ {package} 安装失败")
        else:
            print(f"  ✅ {package} 安装成功")

    return True

def verify_installation():
    """验证安装"""
    print("\n✅ 验证安装...")

    required_packages = [
        ("numpy", "numpy"),
        ("pandas", "pandas"),
        ("matplotlib", "matplotlib"),
        ("sklearn", "sklearn"),
        ("torch", "torch")
    ]

    all_good = True
    for import_name, package_name in required_packages:
        try:
            __import__(import_name)
            print(f"  ✅ {package_name} 导入成功")
        except ImportError as e:
            print(f"  ❌ {package_name} 导入失败: {e}")
            all_good = False

    return all_good

def fix_docker_build():
    """修复Docker构建问题"""
    print("\n🐳 修复Docker构建问题...")

    # 检查Dockerfile
    dockerfile_path = "Dockerfile"
    if os.path.exists(dockerfile_path):
        print(f"  ✅ 找到 {dockerfile_path}")

        # 读取Dockerfile内容
        with open(dockerfile_path, encoding='utf-8') as f:
            content = f.read()

        # 检查是否有重复的依赖安装命令
        if "RUN pip install" in content:
            print("  📋 Dockerfile依赖安装命令检查完成")
        else:
            print("  ⚠️  Dockerfile中未找到依赖安装命令")
    else:
        print(f"  ❌ 未找到 {dockerfile_path}")

    # 检查requirements.txt
    req_files = ["requirements.txt", "requirements-dev.txt"]
    for req_file in req_files:
        if os.path.exists(req_file):
            print(f"  ✅ 找到 {req_file}")

            # 读取并检查重复项
            with open(req_file, encoding='utf-8') as f:
                lines = f.readlines()

            seen = set()
            duplicates = []
            for line in lines:
                line = line.strip()
                if line and not line.startswith('#'):
                    if line in seen:
                        duplicates.append(line)
                    seen.add(line)

            if duplicates:
                print(f"  ⚠️  {req_file}中发现重复项: {duplicates}")
            else:
                print(f"  ✅ {req_file}中无重复项")
        else:
            print(f"  ❌ 未找到 {req_file}")

def main():
    """主函数"""
    print("🚀 开始依赖修复...")

    # 检查环境
    if not check_python_environment():
        print("❌ Python环境检查失败")
        return 1

    # 修复Docker构建问题
    fix_docker_build()

    # 安装依赖
    if not install_dependencies():
        print("❌ 依赖安装失败")
        return 1

    # 验证安装
    if not verify_installation():
        print("❌ 依赖验证失败")
        return 1

    print("\n🎉 依赖修复完成！")
    print("\n💡 建议操作:")
    print("1. 重新构建Docker镜像: docker-compose build --no-cache")
    print("2. 运行测试: python -m pytest tests/ -v")
    print("3. 如果仍有问题，可以尝试:")
    print("   - 清理Docker缓存: docker system prune -af")
    print("   - 重新拉取基础镜像: docker pull python:3.11-slim")

    return 0

if __name__ == "__main__":
    sys.exit(main())
