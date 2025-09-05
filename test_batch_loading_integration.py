#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
批量数据加载功能集成测试

测试新实现的DataOperationService和TaskManager的批量数据加载功能
"""

import logging
import time

from datetime import datetime, timedelta

from config.config_manager import ConfigManager
from core.system_status import SystemStatus, TaskManager
from services.data_operation_service import DataOperationService

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def test_data_operation_service():
    """测试DataOperationService的批量数据加载功能"""
    logger.info("=== 开始测试DataOperationService ===")

    try:
        # 初始化服务
        config_manager = ConfigManager()
        data_service = DataOperationService(config_manager)
        system_status = SystemStatus()

        # 获取少量股票进行测试
        test_symbols = data_service.get_stock_symbols()

        if not test_symbols:
            logger.warning("股票池为空，跳过测试")
            return False

        # 选择前5只股票进行测试
        test_symbols = test_symbols[:5]
        logger.info(f"测试股票: {test_symbols}")

        # 设置测试时间范围（最近30天）
        end_date = datetime.now()
        start_date = end_date - timedelta(days=30)

        # 触发全量加载
        success = data_service.trigger_full_load_async(
            symbols=test_symbols,
            start_date=start_date.strftime("%Y-%m-%d"),
            end_date=end_date.strftime("%Y-%m-%d"),
            batch_size=2,  # 小批次测试
            max_workers=2,
        )

        if not success:
            logger.error("触发全量加载失败")
            return False

        # 等待任务完成
        logger.info("等待任务完成...")
        max_wait_time = 60  # 最大等待60秒
        start_time = time.time()

        while time.time() - start_time < max_wait_time:
            status = system_status.get_data_loading_status()
            logger.info(f"任务状态: {status['status']}, 进度: {status.get('progress', 0)}%")

            if status["status"] in ["completed", "error", "idle"]:
                break

            time.sleep(2)

        # 检查最终状态
        final_status = system_status.get_data_loading_status()
        logger.info(f"最终状态: {final_status}")

        # 停止任务管理器
        data_service.stop_task_manager()

        if final_status["status"] == "completed":
            logger.info("✅ DataOperationService测试成功")
            return True
        else:
            logger.error(f"❌ DataOperationService测试失败: {final_status}")
            return False

    except Exception as e:
        logger.error(f"❌ DataOperationService测试异常: {e}")
        return False


def test_task_manager_direct():
    """直接测试TaskManager的批量数据加载功能"""
    logger.info("=== 开始测试TaskManager直接调用 ===")

    try:
        # 初始化组件
        system_status = SystemStatus()
        task_manager = TaskManager(system_status)
        task_manager.start()

        # 测试股票代码
        test_symbols = ["000001.SZ", "000002.SZ"]

        # 设置测试时间范围
        end_date = datetime.now()
        start_date = end_date - timedelta(days=7)  # 最近7天

        # 添加批量数据加载任务
        success = task_manager.add_task(
            "batch_data_loading",
            symbols=test_symbols,
            start_date=start_date.strftime("%Y-%m-%d"),
            end_date=end_date.strftime("%Y-%m-%d"),
            batch_size=1,
            max_workers=1,
        )

        if not success:
            logger.error("添加任务失败")
            return False

        # 等待任务完成
        logger.info("等待任务完成...")
        max_wait_time = 30
        start_time = time.time()

        while time.time() - start_time < max_wait_time:
            status = system_status.get_data_loading_status()
            logger.info(f"任务状态: {status['status']}, 消息: {status.get('message', '')}")

            if status["status"] in ["completed", "error", "idle"]:
                break

            time.sleep(1)

        # 检查最终状态
        final_status = system_status.get_data_loading_status()
        logger.info(f"最终状态: {final_status}")

        # 停止任务管理器
        task_manager.stop()

        if final_status["status"] == "completed":
            logger.info("✅ TaskManager直接测试成功")
            return True
        else:
            logger.error(f"❌ TaskManager直接测试失败: {final_status}")
            return False

    except Exception as e:
        logger.error(f"❌ TaskManager直接测试异常: {e}")
        return False


def main():
    """主测试函数"""
    logger.info("开始批量数据加载功能集成测试")

    # 测试1: DataOperationService
    test1_result = test_data_operation_service()

    # 等待一段时间再进行下一个测试
    time.sleep(3)

    # 测试2: TaskManager直接调用
    test2_result = test_task_manager_direct()

    # 汇总结果
    logger.info("=== 测试结果汇总 ===")
    logger.info(f"DataOperationService测试: {'✅ 通过' if test1_result else '❌ 失败'}")
    logger.info(f"TaskManager直接测试: {'✅ 通过' if test2_result else '❌ 失败'}")

    if test1_result and test2_result:
        logger.info("🎉 所有测试通过！批量数据加载功能正常工作")
        return True
    else:
        logger.error("💥 部分测试失败，需要检查实现")
        return False


if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)
