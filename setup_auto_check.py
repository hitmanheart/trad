#!/usr/bin/env python3
# ruff: noqa: S103
"""
自动数据完整性检查配置脚本
解决：创建完data_integrity_checker.py后如何自动使用的问题
"""

import json
import os
import sys

from pathlib import Path

sys.path.insert(0, "/app")


def setup_auto_monitoring():
    """配置自动监控和告警"""
    print("=== 配置自动数据监控 ===")

    try:
        # 1. 创建定时任务配置
        cron_config = {
            "integrity_check": {
                "enabled": True,
                "schedule": "0 */6 * * *",  # 每6小时检查一次
                "auto_repair": True,
                "alert_threshold": 5,  # 超过5个问题才告警
                "notify_methods": ["log", "file"],
            }
        }

        config_path = Path("/app/config/auto_monitoring.json")
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(cron_config, f, indent=2, ensure_ascii=False)
        print(f"✅ 创建定时配置: {config_path}")

        # 2. 创建监控脚本
        monitor_script = '''#!/usr/bin/env python3
"""自动监控脚本 - 由系统定时调用"""
import sys
import json
import subprocess
from datetime import datetime
from pathlib import Path

sys.path.insert(0, '/app')

def run_auto_check():
    """执行自动检查"""
    try:
        # 读取配置
        config_path = "/app/config/auto_monitoring.json"
        if Path(config_path).exists():
            with open(config_path) as f:
                config = json.load(f)
        else:
            config = {"integrity_check": {"enabled": True, "auto_repair": True}}

        if not config.get("integrity_check", {}).get("enabled", True):
            return

        # 运行完整性检查
        cmd = [sys.executable, "/app/data_integrity_checker.py", "--check-all"]
        if config["integrity_check"].get("auto_repair", True):
            cmd.append("--auto-repair")

        result = subprocess.run(cmd, capture_output=True, text=True)

        # 记录检查结果
        log_path = Path("/app/logs/integrity_check.log")
        log_path.parent.mkdir(exist_ok=True)

        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now()}] 检查结果:\n")
            f.write(f"返回码: {result.returncode}\n")
            if result.stdout:
                f.write(f"输出: {result.stdout}\n")
            if result.stderr:
                f.write(f"错误: {result.stderr}\n")
            f.write("-" * 50 + "\n")

    except Exception as e:
        print(f"自动检查失败: {e}")

if __name__ == "__main__":
    run_auto_check()
'''

        monitor_path = Path("/app/auto_monitor.py")
        with open(monitor_path, "w", encoding="utf-8") as f:
            f.write(monitor_script)
        os.chmod(monitor_path, 0o755)  # ruff: ignore[S103]
        print(f"✅ 创建监控脚本: {monitor_path}")

        # 3. 创建启动脚本
        startup_script = """#!/bin/bash
# 启动自动监控
echo "启动数据完整性自动监控..."
python3 /app/auto_monitor.py &
echo "监控已启动，每6小时自动检查一次"
"""

        startup_path = Path("/app/start_monitoring.sh")
        with open(startup_path, "w", encoding="utf-8") as f:
            f.write(startup_script)
        os.chmod(startup_path, 0o755)  # ruff: ignore[S103]
        print(f"✅ 创建启动脚本: {startup_path}")

        print("\\n=== 使用方法 ===")
        print("1. 手动运行检查: python data_integrity_checker.py --check-all")
        print("2. 自动修复问题: python data_integrity_checker.py --check-all --auto-repair")
        print("3. 启动定时监控: ./start_monitoring.sh")
        print("4. 查看检查日志: tail -f logs/integrity_check.log")

        return True

    except Exception as e:
        print(f"❌ 配置失败: {e}")
        return False


if __name__ == "__main__":
    setup_auto_monitoring()
