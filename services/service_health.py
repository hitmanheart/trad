import logging
import time

import requests

# 可选导入redis
try:
    import redis

    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False

    # 创建模拟类以避免错误
    class RedisMock:
        @staticmethod
        def redis(*args, **kwargs):
            raise ConnectionError("Redis not available")


# 可选导入pymongo
try:
    import pymongo

    PYMONGO_AVAILABLE = True
except ImportError:
    PYMONGO_AVAILABLE = False

    # 创建模拟类以避免错误
    class PyMongoMock:
        @staticmethod
        def mongo_client(*args, **kwargs):
            raise ConnectionError("PyMongo not available")


# 配置日志
logger = logging.getLogger("service_health")


def check_service_health(url, timeout=5):
    """
    检查HTTP服务健康状态
    :param url: 服务URL
    :param timeout: 超时时间(秒)
    :return: 是否健康
    """
    try:
        response = requests.get(url, timeout=timeout)
        return response.status_code == 200
    except Exception as e:
        logger.warning(f"Health check for {url} failed: {e}")
        return False


def check_redis_health(host, port, timeout=5):
    """
    检查Redis服务健康状态
    :param host: Redis主机
    :param port: Redis端口
    :param timeout: 超时时间(秒)
    :return: 是否健康
    """
    if not REDIS_AVAILABLE:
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
    检查MongoDB服务健康状态
    :param uri: MongoDB连接URI
    :param timeout: 超时时间(秒)
    :return: 是否健康
    """
    if not PYMONGO_AVAILABLE:
        logger.warning("PyMongo not available, skipping MongoDB health check")
        return False

    try:
        client = pymongo.MongoClient(uri, serverSelectionTimeoutMS=timeout * 1000)
        client.server_info()  # 这将抛出异常如果无法连接
        return True
    except Exception as e:
        logger.error(f"MongoDB 连接错误: {e!s}")
        return False


def wait_for_services(mongodb_uri, redis_host, redis_port, max_retries=10, strict_mode=False):
    """
    等待依赖服务启动
    :param mongodb_uri: MongoDB连接URI
    :param redis_host: Redis主机
    :param redis_port: Redis端口
    :param max_retries: 最大重试次数
    :param strict_mode: 严格模式，若服务不可用则抛出异常退出
    """
    logger.info("等待依赖服务启动...")

    # 检查MongoDB服务
    retry_count = 0
    mongodb_connected = False
    while retry_count < max_retries:
        if check_mongodb_health(mongodb_uri):
            logger.info("MongoDB 服务已启动")
            mongodb_connected = True
            break
        else:
            retry_count += 1
            logger.info(f"等待 MongoDB 服务... (尝试 {retry_count}/{max_retries}) ")
            time.sleep(3)

    if not mongodb_connected:
        error_msg = "MongoDB 服务启动超时。请确保MongoDB服务正在运行，或使用Docker Compose启动应用。"
        logger.error(error_msg)
        logger.error("参考README.DOCKER.md文件了解正确的启动方式。")
        if strict_mode:
            logger.error("严格模式下服务检查失败，应用退出。")
            raise ConnectionError(f"MongoDB connection failed: {error_msg}")
        # 不抛出异常，允许应用在没有MongoDB的情况下继续运行

    # 检查Redis服务
    retry_count = 0
    redis_connected = False
    while retry_count < max_retries:
        if check_redis_health(redis_host, redis_port):
            logger.info("Redis 服务已启动")
            redis_connected = True
            break
        else:
            retry_count += 1
            logger.info(f"等待 Redis 服务... (尝试 {retry_count}/{max_retries}) ")
            time.sleep(3)

    if not redis_connected:
        error_msg = "Redis 服务启动超时。请确保Redis服务正在运行，或使用Docker Compose启动应用。"
        logger.error(error_msg)
        logger.error("参考README.DOCKER.md文件了解正确的启动方式。")
        if strict_mode:
            logger.error("严格模式下服务检查失败，应用退出。")
            raise ConnectionError(f"Redis connection failed: {error_msg}")
        # 不抛出异常，允许应用在没有Redis的情况下继续运行，但会有功能限制
        try:
            import streamlit as st

            st.error("无法连接到Redis服务。应用将以有限功能模式运行。")
            st.info("建议使用Docker Compose启动应用，以获得完整功能体验。")
        except ImportError:
            # 如果不在Streamlit环境中，则跳过UI提示
            pass

    return mongodb_connected, redis_connected


def start_health_check(port=8001):
    """
    启动健康检查服务
    :param port: 服务端口
    """
    import os
    import subprocess

    project_root = os.path.dirname(os.path.abspath(__file__))
    logger.info(f"启动健康检查服务，端口: {port}...")
    subprocess.Popen(["python", os.path.join(project_root, "..", "health_check.py"), f"--port={port}"])


# 加载训练状态
def load_training_status(model_save_path):
    """
    加载训练状态
    :param model_save_path: 模型保存路径
    :return: 训练状态字典
    """
    try:
        import json
        import os

        training_status_file = os.path.join(model_save_path, "training_status.json")
        if os.path.exists(training_status_file):
            with open(training_status_file) as f:
                return json.load(f)
        else:
            return {
                "stage_one": {"completed": False, "progress": 0, "current_trader": None, "round": 0},
                "stage_two": {"completed": False, "progress": 0, "current_trader": None, "round": 0},
                "last_update": None,
            }
    except Exception as e:
        logger.error(f"加载训练状态失败: {e}")
        return {
            "stage_one": {"completed": False, "progress": 0, "current_trader": None, "round": 0},
            "stage_two": {"completed": False, "progress": 0, "current_trader": None, "round": 0},
            "last_update": None,
        }
