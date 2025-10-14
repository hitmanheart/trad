"""
定时数据获取器
功能：
1. 每日17:30自动获取全市场数据
2. 失败时每30分钟重试
3. 每天最多重试5次
4. 记录执行状态，避免重复执行

执行方式：
1. 手动执行：docker compose exec app sh -lc "python scripts/scheduled_data_fetcher.py"
2. 定时任务：添加到crontab或系统定时服务

配置文件：config/data_update_schedule.json
"""

import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from scripts.smart_data_scheduler import SmartDataScheduler
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class ScheduledDataFetcher:
    """定时数据获取器"""

    def __init__(self, config_path: str = "config/data_update_schedule.json"):
        """初始化

        Args:
            config_path: 配置文件路径
        """
        self.config_path = Path(config_path)
        self.config = self._load_config()
        self.state_file = Path("runtime_data/scheduler_state.json")
        self.state_file.parent.mkdir(parents=True, exist_ok=True)

        # 调度配置
        schedule_config = self.config.get("daily_schedule", {})
        self.start_time = schedule_config.get("start_time", "17:30")
        self.retry_interval_minutes = schedule_config.get("retry_interval_minutes", 30)
        self.max_daily_retries = schedule_config.get("max_daily_retries", 5)
        self.enabled = schedule_config.get("enabled", True)

        logger.info(
            f"ScheduledDataFetcher initialized: "
            f"start_time={self.start_time}, "
            f"retry_interval={self.retry_interval_minutes}min, "
            f"max_retries={self.max_daily_retries}"
        )

    def _load_config(self) -> dict:
        """加载配置文件"""
        if not self.config_path.exists():
            logger.warning(f"配置文件不存在: {self.config_path}，使用默认配置")
            return {}

        with open(self.config_path, encoding="utf-8") as f:
            return json.load(f)

    def _load_state(self) -> dict:
        """加载执行状态"""
        if not self.state_file.exists():
            return {}

        try:
            with open(self.state_file, encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"加载状态文件失败: {e}")
            return {}

    def _save_state(self, state: dict):
        """保存执行状态"""
        try:
            with open(self.state_file, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, ensure_ascii=False)
            logger.debug(f"状态已保存: {self.state_file}")
        except Exception as e:
            logger.error(f"保存状态文件失败: {e}")

    def _get_today_key(self) -> str:
        """获取今天的日期键"""
        return datetime.now().strftime("%Y-%m-%d")

    def _is_already_executed_today(self) -> bool:
        """检查今天是否已成功执行"""
        state = self._load_state()
        today_key = self._get_today_key()

        if today_key not in state:
            return False

        today_state = state[today_key]
        return today_state.get("success", False)

    def _get_retry_count_today(self) -> int:
        """获取今天的重试次数"""
        state = self._load_state()
        today_key = self._get_today_key()

        if today_key not in state:
            return 0

        return state[today_key].get("retry_count", 0)

    def _can_retry(self) -> bool:
        """检查是否可以重试"""
        retry_count = self._get_retry_count_today()
        can_retry = retry_count < self.max_daily_retries

        if not can_retry:
            logger.warning(f"今日重试次数已达上限: {retry_count}/{self.max_daily_retries}")

        return can_retry

    def _should_execute_now(self) -> tuple[bool, str]:
        """检查是否应该立即执行

        Returns:
            (是否执行, 原因说明)
        """
        # 1. 检查是否启用
        if not self.enabled:
            return False, "调度器未启用"

        # 2. 检查今天是否已成功执行
        if self._is_already_executed_today():
            return False, "今天已成功执行"

        # 3. 检查当前时间
        now = datetime.now()
        _ = now.strftime("%H:%M")  # 修复F841: 未使用的变量current_time
        target_hour, target_minute = map(int, self.start_time.split(":"))

        # 计算第一次执行时间（今天17:30）
        first_run_time = now.replace(
            hour=target_hour, minute=target_minute, second=0, microsecond=0
        )

        # 4. 如果当前时间早于首次执行时间，不执行
        if now < first_run_time:
            wait_minutes = (first_run_time - now).total_seconds() / 60
            return False, f"未到首次执行时间({self.start_time})，还需等待{wait_minutes:.0f}分钟"

        # 5. 检查是否在重试窗口内
        state = self._load_state()
        today_key = self._get_today_key()

        if today_key in state:
            last_attempt = state[today_key].get("last_attempt")
            if last_attempt:
                last_attempt_time = datetime.fromisoformat(last_attempt)
                time_since_last = (now - last_attempt_time).total_seconds() / 60

                # 如果距离上次尝试不足重试间隔，不执行
                if time_since_last < self.retry_interval_minutes:
                    wait_minutes = self.retry_interval_minutes - time_since_last
                    return (
                        False,
                        f"距离上次尝试仅{time_since_last:.0f}分钟，需等待{wait_minutes:.0f}分钟后重试",
                    )

        # 6. 检查重试次数
        if not self._can_retry():
            return False, "今日重试次数已用完"

        # 可以执行
        retry_count = self._get_retry_count_today()
        if retry_count == 0:
            return True, f"首次执行（计划时间: {self.start_time}）"
        else:
            return True, f"第{retry_count + 1}次尝试（重试）"

    def _update_execution_state(self, success: bool, error_msg: str = None):
        """更新执行状态

        Args:
            success: 是否成功
            error_msg: 错误信息（如果失败）
        """
        state = self._load_state()
        today_key = self._get_today_key()

        # 获取当前重试次数
        current_retry_count = self._get_retry_count_today()

        # 更新状态
        today_state = {
            "success": success,
            "last_attempt": datetime.now().isoformat(),
            "retry_count": current_retry_count + 1,
        }

        if error_msg:
            today_state["error"] = error_msg

        state[today_key] = today_state

        # 清理旧数据（只保留最近7天）
        cutoff_date = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        state = {k: v for k, v in state.items() if k >= cutoff_date}

        self._save_state(state)

    def execute_data_fetch(self) -> bool:
        """执行数据获取

        Returns:
            是否成功
        """
        logger.info("=" * 60)
        logger.info("开始执行定时数据获取任务")
        logger.info("=" * 60)

        try:
            # 创建调度器
            scheduler = SmartDataScheduler(rate_limit=480, progress_interval=100)

            # 获取今天的数据
            today = datetime.now().strftime("%Y%m%d")
            results = scheduler.fetch_all_market_data(target_date=today, include_fund_data=True)

            # 检查结果
            if "daily_data" in results:
                daily = results["daily_data"]
                success_rate = daily.get("success_rate", 0)

                # 定义成功标准：成功率 >= 90%
                if success_rate >= 90.0:
                    logger.info(f"✅ 数据获取成功！成功率: {success_rate}%")
                    self._update_execution_state(success=True)
                    return True
                else:
                    error_msg = f"成功率过低: {success_rate}%"
                    logger.warning(f"⚠️ {error_msg}")
                    self._update_execution_state(success=False, error_msg=error_msg)
                    return False
            else:
                error_msg = "未获取到日线数据"
                logger.error(f"❌ {error_msg}")
                self._update_execution_state(success=False, error_msg=error_msg)
                return False

        except Exception as e:
            error_msg = f"执行异常: {str(e)}"
            logger.error(f"❌ {error_msg}", exc_info=True)
            self._update_execution_state(success=False, error_msg=error_msg)
            return False

    def run_once(self) -> bool:
        """运行一次（检查是否需要执行）

        Returns:
            是否执行了数据获取
        """
        should_execute, reason = self._should_execute_now()

        if not should_execute:
            logger.info(f"⏸️  跳过执行: {reason}")
            return False

        logger.info(f"▶️  开始执行: {reason}")
        success = self.execute_data_fetch()

        if success:
            logger.info("✅ 任务执行成功")
        else:
            retry_count = self._get_retry_count_today()
            remaining = self.max_daily_retries - retry_count
            logger.warning(f"⚠️  任务执行失败，剩余重试次数: {remaining}/{self.max_daily_retries}")
            if remaining > 0:
                logger.info(f"将在{self.retry_interval_minutes}分钟后自动重试")

        return True

    def run_daemon(self, check_interval_minutes: int = 5):
        """以守护进程模式运行

        Args:
            check_interval_minutes: 检查间隔（分钟）
        """
        logger.info("=" * 60)
        logger.info("定时数据获取器启动（守护进程模式）")
        logger.info(f"首次执行时间: {self.start_time}")
        logger.info(f"重试间隔: {self.retry_interval_minutes}分钟")
        logger.info(f"最大重试次数: {self.max_daily_retries}次/天")
        logger.info(f"检查间隔: {check_interval_minutes}分钟")
        logger.info("=" * 60)

        while True:
            try:
                self.run_once()
            except Exception as e:
                logger.error(f"守护进程执行出错: {e}", exc_info=True)

            # 等待下次检查
            time.sleep(check_interval_minutes * 60)

    def get_status(self) -> dict:
        """获取当前状态

        Returns:
            状态信息字典
        """
        state = self._load_state()
        today_key = self._get_today_key()
        today_state = state.get(today_key, {})

        return {
            "today": today_key,
            "success": today_state.get("success", False),
            "last_attempt": today_state.get("last_attempt"),
            "retry_count": today_state.get("retry_count", 0),
            "max_retries": self.max_daily_retries,
            "next_retry_in_minutes": self._calculate_next_retry_time(),
            "error": today_state.get("error"),
        }

    def _calculate_next_retry_time(self) -> int:
        """计算下次重试时间（分钟）"""
        state = self._load_state()
        today_key = self._get_today_key()

        if today_key not in state:
            # 计算到首次执行时间
            now = datetime.now()
            target_hour, target_minute = map(int, self.start_time.split(":"))
            first_run_time = now.replace(
                hour=target_hour, minute=target_minute, second=0, microsecond=0
            )
            if now < first_run_time:
                return int((first_run_time - now).total_seconds() / 60)
            return 0

        last_attempt = state[today_key].get("last_attempt")
        if not last_attempt:
            return 0

        last_attempt_time = datetime.fromisoformat(last_attempt)
        next_retry_time = last_attempt_time + timedelta(minutes=self.retry_interval_minutes)
        now = datetime.now()

        if now < next_retry_time:
            return int((next_retry_time - now).total_seconds() / 60)

        return 0


def main():
    """主函数"""
    import argparse

    parser = argparse.ArgumentParser(description="定时数据获取器")
    parser.add_argument(
        "--mode",
        choices=["once", "daemon", "status"],
        default="once",
        help="运行模式: once(执行一次), daemon(守护进程), status(查看状态)",
    )
    parser.add_argument(
        "--check-interval",
        type=int,
        default=5,
        help="守护进程模式下的检查间隔（分钟），默认5",
    )

    args = parser.parse_args()

    # 创建获取器
    fetcher = ScheduledDataFetcher()

    if args.mode == "status":
        # 查看状态
        status = fetcher.get_status()
        print("\n" + "=" * 60)
        print("定时数据获取器状态")
        print("=" * 60)
        print(f"日期: {status['today']}")
        print(f"今日执行状态: {'✅ 成功' if status['success'] else '❌ 未成功'}")
        print(f"重试次数: {status['retry_count']}/{status['max_retries']}")

        if status["last_attempt"]:
            print(f"上次尝试: {status['last_attempt']}")

        if status["next_retry_in_minutes"] > 0:
            print(f"下次重试: {status['next_retry_in_minutes']}分钟后")
        elif not status["success"]:
            print("下次重试: 可立即执行")

        if status["error"]:
            print(f"错误信息: {status['error']}")

        print("=" * 60)

    elif args.mode == "daemon":
        # 守护进程模式
        fetcher.run_daemon(check_interval_minutes=args.check_interval)

    else:
        # 执行一次
        executed = fetcher.run_once()
        sys.exit(0 if executed else 1)


if __name__ == "__main__":
    main()
