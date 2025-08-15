import os
import subprocess
import sys

from utils.logger import Logger


class CodeFormatter:
    """代码格式化工具类"""

    def __init__(self):
        self.logger = Logger("CodeFormatter")
        self.black_installed = self._check_black_installation()

    def _check_black_installation(self):
        """检查black是否已安装"""
        try:
            subprocess.run(["black", "--version"], capture_output=True, check=True)
            return True
        except (subprocess.SubprocessError, FileNotFoundError):
            self.logger.warning("black工具未安装，将尝试安装...")
            try:
                subprocess.run([sys.executable, "-m", "pip", "install", "black"], check=True)
                return True
            except subprocess.SubprocessError:
                self.logger.error("安装black工具失败")
                return False

    def format_code(self, path=None):
        """格式化代码
        :param path: 要格式化的文件或目录路径，默认为项目根目录
        :return: 是否格式化成功
        """
        if not self.black_installed:
            self.logger.error("无法格式化代码，black工具未安装")
            return False

        if path is None:
            path = os.path.dirname(os.path.abspath(__file__))

        try:
            self.logger.info(f"开始格式化代码: {path}")
            result = subprocess.run(["black", path], capture_output=True, text=True, check=True)
            self.logger.info(f"代码格式化成功: {result.stdout}")
            return True
        except subprocess.CalledProcessError as e:
            self.logger.error(f"代码格式化失败: {e.stderr}")
            return False


# 测试代码
if __name__ == "__main__":
    formatter = CodeFormatter()
    # 格式化整个项目
    success = formatter.format_code()
    if success:
        print("代码格式化成功!")
    else:
        print("代码格式化失败!")
