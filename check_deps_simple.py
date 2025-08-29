#!/usr/bin/env python3
"""
简化版依赖检查脚本
"""

import os
import subprocess
import sys


def check_and_install_pip():
    """检查并安装pip"""
    print("🔍 检查pip...")

    try:
        import pip

        print("✅ pip已安装")
        return True
    except ImportError:
        print("❌ pip未安装，尝试安装...")

        # 尝试使用ensurepip安装pip
        try:
            subprocess.run([sys.executable, "-m", "ensurepip", "--upgrade"], check=True)
            print("✅ pip安装成功")
            return True
        except:
            print("❌ pip安装失败")
            return False


def get_python_info():
    """获取Python信息"""
    print(f"🔧 Python路径: {sys.executable}")
    print(f"🔧 Python版本: {sys.version}")
    print(f"🔧 工作目录: {os.getcwd()}")


def main():
    """主函数"""
    print("🚀 开始依赖检查...")
    get_python_info()

    if not check_and_install_pip():
        print("💥 无法安装pip，请手动安装")
        return 1

    print("\n🎉 依赖检查完成！")
    print("\n💡 下一步建议:")
    print("1. 手动安装依赖:")
    print("   python -m pip install numpy pandas matplotlib scipy scikit-learn torch")
    print("2. 或者使用requirements.txt:")
    print("   python -m pip install -r requirements.txt")
    print("3. 然后重新构建Docker镜像:")
    print("   docker-compose build --no-cache")

    return 0


if __name__ == "__main__":
    sys.exit(main())
