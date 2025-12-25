import json
import logging
import os
import time

import requests  # type: ignore[import-untyped]

logger = logging.getLogger(__name__)
#  导入 Redis
try:
    import redis
except ImportError:
    redis = None
    logger.warning("Redis library not found. Redis health checks will be skipped.")
    #  模拟类以避免导入错误
    class RedisMock:
        def from_url(self, *args, **kwargs):
            raise ConnectionError("Redis not available")
    redis.Redis = RedisMock
#  导入 pymongo
try:
    import pymongo
    from pymongo.errors import ConnectionFailure
except ImportError:
    pymongo = None
    logger.warning("PyMongo library not found. MongoDB health checks will be skipped.")
    #  模拟类以避免导入错误
    class PyMongoMock:
        def MongoClient(self, *args, **kwargs):  # noqa: N802
            raise ConnectionError("PyMongo not available")
    pymongo.MongoClient = PyMongoMock
def check_service_health(url, timeout=5):
    """
    HTTP 服务健康检查
    :param url: 服务URL
    :param timeout: 超时时间(秒)
    :return: 是否健康
    """
    try:
        response = requests.get(url, timeout=timeout)
        return response.status_code == 200
    except Exception as e:
        logger.error(f"HTTP service check failed for {url}: {e!s}")
        return False
def check_redis_health(host, port, timeout=5):
    """
    Redis 服务健康检查
    :param host: Redis主机
    :param port: Redis端口
    :param timeout: 超时时间(秒)
    :return: 是否健康
    """
    if not redis:
        logger.warning("Redis not available, skipping Redis health check")
        return False
    try:
        r = redis.Redis(host=host, port=port, socket_connect_timeout=timeout)
        return r.ping()
    except Exception as e:
        logger.error(f"Redis 连接错误: {e!s}")
        return False
def check_mongodb_health(uri, timeout=5):
    """
    MongoDB 服务健康检查
    :param uri: MongoDB连接URI
    :param timeout: 超时时间(秒)
    :return: 是否健康
    """
    if not pymongo:
        logger.warning("PyMongo not available, skipping MongoDB health check")
        return False
    try:
        client = pymongo.MongoClient(uri, serverSelectionTimeoutMS=timeout * 1000)
        client.admin.command("ping")
        return True
    except ConnectionFailure as e:
        logger.error(f"MongoDB 连接错误: {e!s}")
        return False
def wait_for_services(mongodb_uri, redis_host, redis_port, max_retries=10, strict_mode=False):
    """
    等待依赖服务启动

    :param mongodb_uri: MongoDB连接URI
    :param redis_host: Redis主机
    :param redis_port: Redis端口
    :param max_retries: 最大重试次数
    :param strict_mode: 严格模式，服务失败时抛出异常
    """
    logger.info("等待依赖服务启动...")
    mongodb_connected = False
    redis_connected = False
    # MongoDB 服务
    for i in range(max_retries):
        if check_mongodb_health(mongodb_uri):
            logger.info("MongoDB 服务已启动")
            mongodb_connected = True
            break
        else:
            logger.info(f"等待MongoDB服务... (尝试 {i + 1}/{max_retries})")
            time.sleep(3)
    else:
        error_msg = "MongoDB service is not available."
        logger.error(error_msg)
        logger.error(" 请参考 README.DOCKER.md 文件中的正确启动方法")
        if strict_mode:
            logger.error("严格模式下服务启动失败")
            raise RuntimeError(f"MongoDB connection failed: {error_msg}")

    # Redis 服务
    for i in range(max_retries):
        if check_redis_health(redis_host, redis_port):
            logger.info("Redis 服务已启动")
            redis_connected = True
            break
        else:
            logger.info(f"等待Redis服务... (尝试 {i + 1}/{max_retries})")
            time.sleep(3)
    else:
        error_msg = "Redis service is not available."
        logger.error(error_msg)
        logger.error(" 请参考 README.DOCKER.md 文件中的正确启动方法")
        if strict_mode:
            logger.error("严格模式下服务启动失败")
            raise RuntimeError(f"Redis connection failed: {error_msg}")
        else:
            try:
                import streamlit as st
                st.error(" 无法连接Redis服务。应用将以受限的功能模式运行。")
                st.info("建议使用Docker Compose 启动应用，以获得完整功能。")
            except ImportError:
                pass  # 如果不在Streamlit 环境下则不显示UI提示
    return mongodb_connected, redis_connected
def start_health_check(port=8001):
    """
     启动健康检查服务
     :param port: 服务端口
    """
    logger.info(f"启动健康检查服务，端口: {port}...")
    # This function seems to be a placeholder. A real implementation
    # would start a small web server (e.g., with Flask or http.server)
    # to respond to health check requests.
    pass
def load_training_status(model_save_path):
    """
    加载训练状态
    :param model_save_path: 模型保存路径
    :return: 训练状态字典
    """
    training_status_file = os.path.join(model_save_path, "training_status.json")
    default_status = {
        "stage_one": {"completed": False, "progress": 0, "current_trader": None, "round": 0},
        "stage_two": {"completed": False, "progress": 0, "current_trader": None, "round": 0},
        "last_update": None,
    }
    try:
        if os.path.exists(training_status_file):
            with open(training_status_file) as f:
                return json.load(f)
        else:
            return default_status
    except Exception as e:
        logger.error(f" 加载训练状态失败: {e}")
        return default_status
