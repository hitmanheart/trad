import json
import os
import threading
import time

from datetime import datetime, timedelta

import streamlit as st

# 项目根目录
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# 添加项目根目录到Python路径
if PROJECT_ROOT not in os.sys.path:
    os.sys.path.append(PROJECT_ROOT)

# 导入日志工具
from utils.logger import Logger

logger = Logger("initialization")

# 导入配置验证器
from config.config_validator import ConfigValidator


# 加载配置
def load_config():
    config_path = os.path.join(PROJECT_ROOT, "config/config.json")
    try:
        with open(config_path, encoding="utf-8") as f:
            config = json.load(f)
    except Exception as e:
        logger.error(f"加载配置文件失败: {e}")
        # 返回默认配置
        config = {
            "mongodb_uri": "mongodb://localhost:27017/trade_db",
            "redis_host": "localhost",
            "redis_port": 6379,
            "data_sources": {"preferred": "tushare", "tushare": {"api_key": ""}, "akshare": {}, "baostock": {}},
            "initialization": {
                "default_years": 3,
                "default_months": 0,
                "password_protected": True,
                "scheduled_update_time": "16:15",
            },
            "log_level": "INFO",
            "model_save_path": os.path.join(PROJECT_ROOT, "models"),
            "stock_pool_config_path": os.path.join(PROJECT_ROOT, "config/stock_pool_config.json"),
            "training_epochs": 100,
            "batch_size": 32,
            "learning_rate": 0.001,
            "strategies": {"default": "opportunistic_trader"},
            "backtest": {"default_duration": "3y", "max_workers": 4},
        }

    # 验证并修复配置
    validator = ConfigValidator()
    is_valid, errors, fixed_config = validator.validate_and_fix_config(config)

    if not is_valid:
        logger.warning(f"配置验证失败，已尝试修复: {', '.join(errors)}")
    else:
        logger.info("配置验证通过")

    # 保存修复后的配置
    save_config(fixed_config)

    return fixed_config


# 保存配置
def save_config(config):
    config_path = os.path.join(PROJECT_ROOT, "config/config.json")
    try:
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=4)
        return True
    except Exception as e:
        logger.error(f"保存配置文件失败: {e}")
        return False


# 系统初始化类
class SystemInitializer:
    def __init__(self, config):
        self.config = config
        self.data_loader = None
        self.task_queue = None
        self.system_status = None
        self.initialized = False

    def initialize_system(self, years, months, password):
        # 验证密码
        if self.config["initialization"].get("password_protected", True):
            # 在实际应用中，这里应该使用安全的密码验证机制
            # 这里为了演示，我们使用一个简单的密码检查
            if password != "admin123":  # 注意：实际应用中不应硬编码密码
                logger.warning("系统初始化密码验证失败")
                return False, "密码验证失败"

        logger.info(f"开始系统初始化，拉取{years}年{months}个月的数据")

        # 计算日期范围
        today = datetime.now().date()
        delta_days = years * 365 + months * 30
        start_date = today - timedelta(days=delta_days)

        try:
            # 导入数据加载模块
            from data.data_cache import DataCache
            from data.data_loader import DataLoader

            # 初始化数据加载器
            self.data_loader = DataLoader(self.config["data_sources"])
            from config.config_manager import get_config
            unified_config = get_config()
            data_cache = DataCache(config=unified_config)

            # 加载上证指数数据作为示例
            symbol = "000001.SH"
            logger.info(f"开始加载 {symbol} 数据，从 {start_date} 到 {today}")

            # 由于API限制，我们可能需要分批次加载数据
            # 这里简化处理
            data = self.data_loader.load_stock_data(symbol, start_date.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d"))

            # 缓存数据
            data_cache.save_data_to_cache(
                data_type="stock",
                stock_code=symbol,
                start_date=start_date.strftime("%Y-%m-%d"),
                end_date=today.strftime("%Y-%m-%d"),
                adjust="",
                data=data,
                source="akshare"
            )

            logger.info(f"成功加载 {symbol} 数据，共 {len(data)} 条记录")

            # 标记系统为已初始化
            self.initialized = True

            # 设置定时更新任务
            self.setup_scheduled_update()

            return True, f"系统初始化成功，已加载 {symbol} 从 {start_date} 到 {today} 的数据"
        except Exception as e:
            logger.error(f"系统初始化失败: {e}")
            return False, f"系统初始化失败: {e!s}"

    def setup_scheduled_update(self):
        # 设置定时更新任务
        scheduled_time = self.config["initialization"].get("scheduled_update_time", "16:15")
        logger.info(f"设置每日 {scheduled_time} 自动更新数据")

        # 启动一个线程来处理定时任务
        def scheduled_update_task():
            while True:
                # 获取当前时间
                now = datetime.now()

                # 解析计划更新时间
                hour, minute = map(int, scheduled_time.split(":"))

                # 计算今天的计划更新时间
                update_time = now.replace(hour=hour, minute=minute, second=0, microsecond=0)

                # 如果今天的更新时间已过，则设置为明天
                if now > update_time:
                    update_time += timedelta(days=1)

                # 计算等待时间
                wait_time = (update_time - now).total_seconds()
                logger.info(f"下次数据更新时间: {update_time}, 等待 {wait_time} 秒")

                # 等待到计划时间
                time.sleep(wait_time)

                # 执行更新
                try:
                    logger.info("开始每日数据更新")
                    # 这里实现数据更新逻辑
                    today = datetime.now().date()
                    yesterday = today - timedelta(days=1)

                    # 加载上证指数数据作为示例
                    symbol = "000001.SH"
                    data_loader = DataLoader(self.config["data_sources"])
                    data = data_loader.load_stock_data(
                        symbol, yesterday.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")
                    )

                    # 缓存数据
                    from config.config_manager import get_config
                    unified_config = get_config()
                    data_cache = DataCache(config=unified_config)
                    data_cache.save_data_to_cache(
                        data_type="stock",
                        stock_code=symbol,
                        start_date=yesterday.strftime("%Y-%m-%d"),
                        end_date=today.strftime("%Y-%m-%d"),
                        adjust="",
                        data=data,
                        source="akshare"
                    )

                    logger.info(f"成功更新 {symbol} 数据")
                except Exception as e:
                    logger.error(f"每日数据更新失败: {e}")

        # 启动线程
        thread = threading.Thread(target=scheduled_update_task, daemon=True)
        thread.start()
        logger.info("定时更新线程已启动")


def main():
    # 页面配置
    st.set_page_config(page_title="系统初始化 - AI智能炒股系统", page_icon="🔧", layout="wide")

    # 标题
    st.title("系统初始化")

    # 加载配置
    config = load_config()

    # 显示配置验证状态
    st.subheader("配置状态")
    validator = ConfigValidator()
    is_valid, errors = validator.validate_config(config)
    if is_valid:
        st.success("配置验证通过!")
    else:
        st.warning(f"配置存在问题: {', '.join(errors)}")
        st.info("系统已尝试自动修复配置，如问题持续存在，请检查配置文件")

    # 创建系统初始化器
    initializer = SystemInitializer(config)

    # 初始化设置表单
    with st.form("initialization_form"):
        st.subheader("初始数据拉取设置")

        # 时间范围设置
        col1, col2 = st.columns(2)
        with col1:
            years = st.number_input(
                "拉取年数", min_value=1, max_value=10, value=config["initialization"].get("default_years", 3)
            )
        with col2:
            months = st.number_input(
                "拉取月数", min_value=0, max_value=11, value=config["initialization"].get("default_months", 0)
            )

        # 密码输入
        if config["initialization"].get("password_protected", True):
            password = st.text_input("管理员密码", type="password")
        else:
            password = ""

        # 提交按钮
        submit_button = st.form_submit_button("初始化系统")

    # 处理表单提交
    if submit_button:
        if config["initialization"].get("password_protected", True) and not password:
            st.error("请输入管理员密码")
        else:
            with st.spinner("系统初始化中..."):
                success, message = initializer.initialize_system(years, months, password)
                if success:
                    st.success(message)
                    # 更新配置中的初始化状态
                    config["initialization"]["initialized"] = True
                    save_config(config)
                    # 提供返回主页面的链接
                    st.markdown("[返回主页面](dashboard.py)")
                else:
                    st.error(message)

    # 显示当前状态
    st.subheader("系统状态")
    if config.get("initialization", {}).get("initialized", False):
        st.success("系统已初始化")
        st.write(f"上次初始化时间: {config.get('initialization', {}).get('last_initialized', '未知')}")
    else:
        st.warning("系统未初始化")

    # 显示定时更新设置
    st.subheader("定时更新设置")
    scheduled_time = config["initialization"].get("scheduled_update_time", "16:15")
    st.write(f"每日更新时间: {scheduled_time}")

    # 允许修改定时更新时间
    new_scheduled_time = st.text_input("修改更新时间 (格式: HH:MM)", scheduled_time)
    if st.button("保存更新时间"):
        try:
            # 验证时间格式
            hour, minute = map(int, new_scheduled_time.split(":"))
            if 0 <= hour < 24 and 0 <= minute < 60:
                config["initialization"]["scheduled_update_time"] = new_scheduled_time
                if save_config(config):
                    st.success(f"已更新定时更新时间为: {new_scheduled_time}")
                else:
                    st.error("保存失败，请重试")
            else:
                st.error("无效的时间格式，请使用 HH:MM 格式")
        except Exception as e:
            st.error(f"无效的时间格式: {e!s}")


if __name__ == "__main__":
    main()
