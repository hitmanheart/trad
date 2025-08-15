import json
import os
import time

from datetime import datetime, timedelta

import pandas as pd
import tushare as ts

from apscheduler.schedulers.background import BackgroundScheduler

from data.data_cache import DataCache  # 假设存在数据缓存模块
from utils.log_config import get_logger

# 设置日志
logger = get_logger("tushare_api_discovery")


class TushareApiDiscovery:
    def __init__(self, token, check_interval_days=7, output_dir="data/api_discovery"):
        """
        初始化Tushare API探索器
        :param token: Tushare token
        :param check_interval_days: 检查间隔天数, 默认7天(每周)
        :param output_dir: 输出目录
        """
        self.token = token
        self.check_interval_days = check_interval_days
        self.output_dir = output_dir
        self.last_check_file = os.path.join(output_dir, "last_check.json")
        self.api_metadata_file = os.path.join(output_dir, "api_metadata.json")
        self.change_log_file = os.path.join(output_dir, "change_log.csv")
        # 初始化数据缓存（统一配置）
        from config.config_manager import get_config
        unified_config = get_config()
        self.cache = DataCache(config=unified_config)

        # 初始化Tushare
        ts.set_token(token)
        self.pro = ts.pro_api()

        # 确保输出目录存在
        os.makedirs(output_dir, exist_ok=True)

        # 初始化调度器
        self.scheduler = BackgroundScheduler()

    def start_scheduler(self):
        """启动定时调度器"""
        # 每周执行一次检查，可通过check_interval_days参数调整
        self.scheduler.add_job(
            self.check_api_changes,
            "interval",
            days=self.check_interval_days,
            next_run_time=datetime.now() + timedelta(seconds=10),  # 10秒后首次执行
        )
        self.scheduler.start()
        logger.info(f"API变更检查调度器已启动，每{self.check_interval_days}天执行一次")

    def stop_scheduler(self):
        """停止调度器"""
        self.scheduler.shutdown()
        logger.info("API变更检查调度器已停止")

    def check_api_changes(self):
        """检查API和字段变化"""
        logger.info("开始API和字段变化检查...")
        current_time = datetime.now()

        # 记录检查时间
        self._save_last_check_time(current_time)

        # 获取当前API元数据
        current_metadata = self._fetch_api_metadata()

        # 加载上次的API元数据
        last_metadata = self._load_last_api_metadata()

        # 比较API变化
        if last_metadata:
            changes = self._compare_api_metadata(last_metadata, current_metadata)
            if changes:
                logger.info(f"发现{len(changes)}处API变更")
                # 保存变更日志
                self._save_change_log(current_time, changes)
                # 发送变更通知（可扩展）
                self._notify_changes(changes)
            else:
                logger.info("未发现API变更")
        else:
            logger.info("首次运行，保存当前API元数据")

        # 保存当前API元数据
        self._save_current_api_metadata(current_metadata)

        logger.info("API和字段变化检查完成")
        return current_metadata

    def _fetch_api_metadata(self):
        """获取Tushare API元数据"""
        metadata = {}

        # 获取所有可访问的API列表
        try:
            # 这里使用Tushare提供的方法获取API列表
            # 注意：实际调用可能需要根据Tushare API的具体情况调整
            api_list = self.pro.api_list()
            metadata["api_list"] = api_list.to_dict("records")

            # 获取每个API的字段信息
            for api in api_list["api_name"]:
                try:
                    # 使用describe_api获取API详情
                    api_detail = self.pro.describe_api(api_name=api)
                    metadata[api] = api_detail.to_dict("records")
                    # 避免请求过快
                    time.sleep(0.5)
                except Exception as e:
                    logger.error(f"获取API {api} 详情失败: {e}")
        except Exception as e:
            logger.error(f"获取API列表失败: {e}")

        return metadata

    def _load_last_api_metadata(self):
        """加载上次的API元数据"""
        if os.path.exists(self.api_metadata_file):
            try:
                with open(self.api_metadata_file, encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"加载上次API元数据失败: {e}")
        return None

    def _save_current_api_metadata(self, metadata):
        """保存当前API元数据"""
        try:
            with open(self.api_metadata_file, "w", encoding="utf-8") as f:
                json.dump(metadata, f, ensure_ascii=False, indent=2)
            logger.info("API元数据保存成功")
        except Exception as e:
            logger.error(f"保存API元数据失败: {e}")

    def _save_last_check_time(self, check_time):
        """保存上次检查时间"""
        try:
            with open(self.last_check_file, "w", encoding="utf-8") as f:
                json.dump(
                    {"last_check_time": check_time.strftime("%Y-%m-%d %H:%M:%S"), "timestamp": check_time.timestamp()},
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
        except Exception as e:
            logger.error(f"保存上次检查时间失败: {e}")

    def _compare_api_metadata(self, old_metadata, new_metadata):
        """比较API元数据变化"""
        changes = []

        # 检查新增API
        old_api_names = set(api for api in old_metadata if api != "api_list")
        new_api_names = set(api for api in new_metadata if api != "api_list")

        # 新增API
        for api in new_api_names - old_api_names:
            changes.append({"type": "新增API", "api": api, "details": new_metadata[api]})

        # 删除API
        for api in old_api_names - new_api_names:
            changes.append({"type": "删除API", "api": api, "details": old_metadata[api]})

        # 检查API字段变化
        for api in old_api_names & new_api_names:
            old_fields = {field["name"]: field for field in old_metadata[api]}
            new_fields = {field["name"]: field for field in new_metadata[api]}

            # 新增字段
            for field in new_fields.keys() - old_fields.keys():
                changes.append({"type": "新增字段", "api": api, "field": field, "details": new_fields[field]})

            # 删除字段
            for field in old_fields.keys() - new_fields.keys():
                changes.append({"type": "删除字段", "api": api, "field": field, "details": old_fields[field]})

            # 修改字段
            for field in old_fields.keys() & new_fields.keys():
                if old_fields[field] != new_fields[field]:
                    changes.append(
                        {
                            "type": "修改字段",
                            "api": api,
                            "field": field,
                            "old_details": old_fields[field],
                            "new_details": new_fields[field],
                        }
                    )

        return changes

    def _save_change_log(self, timestamp, changes):
        """保存变更日志"""
        # 创建变更日志DataFrame
        change_records = []
        for change in changes:
            record = {
                "timestamp": timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                "type": change["type"],
                "api": change.get("api", ""),
                "field": change.get("field", ""),
                "details": json.dumps(change.get("details", {}), ensure_ascii=False),
            }
            if "old_details" in change and "new_details" in change:
                record["old_details"] = json.dumps(change["old_details"], ensure_ascii=False)
                record["new_details"] = json.dumps(change["new_details"], ensure_ascii=False)
            change_records.append(record)

        df = pd.DataFrame(change_records)

        # 追加到CSV文件
        if os.path.exists(self.change_log_file):
            df.to_csv(self.change_log_file, mode="a", header=False, index=False, encoding="utf-8")
        else:
            df.to_csv(self.change_log_file, index=False, encoding="utf-8")

        logger.info(f"变更日志已保存，共{len(change_records)}条记录")

    def _notify_changes(self, changes):
        """发送变更通知（可扩展）"""
        # 这里可以实现邮件通知、短信通知等功能
        # 目前仅记录日志
        logger.warning(f"API变更通知: 发现{len(changes)}处变更，请查看变更日志")


# 主函数，用于独立运行
if __name__ == "__main__":
    # 从环境变量获取Tushare token
    token = os.environ.get("TUSHARE_TOKEN")
    if not token:
        logger.error("未找到TUSHARE_TOKEN环境变量")
        exit(1)

    # 创建API探索实例，设置检查间隔为7天（每周）
    api_discovery = TushareApiDiscovery(token=token, check_interval_days=7, output_dir="data/api_discovery")

    # 启动调度器
    api_discovery.start_scheduler()

    # 执行一次检查
    api_discovery.check_api_changes()

    # 保持程序运行
    try:
        while True:
            time.sleep(86400)  # 睡眠一天
    except KeyboardInterrupt:
        logger.info("程序被用户中断")
    finally:
        api_discovery.stop_scheduler()
