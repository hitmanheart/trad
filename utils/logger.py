import logging

from utils.log_config import get_logger, log_exception


class Logger:
    """日志工具类"""

    def __init__(self, name, log_level=logging.INFO):
        """初始化日志记录器"""
        self.logger = get_logger(name)
        # 设置日志级别
        if log_level != logging.INFO:
            self.logger.setLevel(log_level)

    def debug(self, message):
        """记录调试信息"""
        self.logger.debug(message)

    def info(self, message):
        """记录一般信息"""
        self.logger.info(message)

    def warning(self, message):
        """记录警告信息"""
        self.logger.warning(message)

    def error(self, message):
        """记录错误信息"""
        self.logger.error(message)

    def critical(self, message):
        """记录严重错误信息"""
        self.logger.critical(message)

    def set_level(self, level):
        """设置日志级别 - 兼容 backtest 模块"""
        self.logger.setLevel(level)

    def exception(self, e, level=logging.ERROR):
        """记录异常信息"""
        log_exception(e, self.logger, level)


# 测试代码
if __name__ == "__main__":
    test_logger = Logger("TestLogger")
    test_logger.debug("This is a debug message")
    test_logger.info("This is an info message")
    test_logger.warning("This is a warning message")
    test_logger.error("This is an error message")
    test_logger.critical("This is a critical message")

    # 测试异常记录
    try:
        1 / 0
    except Exception as e:
        test_logger.exception(e)
