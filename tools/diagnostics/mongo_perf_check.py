#!/usr/bin/env python3
"""Test MongoDB connection performance"""

import time

from pymongo import MongoClient
from pymongo.errors import PyMongoError

from zinfra.config.mongo_settings import DEFAULT_MONGO_URI_SLASH, resolve_mongo_uri


def test_mongo_connection():
    """Test MongoDB connection performance"""
    start = time.time()
    try:
        client = MongoClient(
            resolve_mongo_uri(default=DEFAULT_MONGO_URI_SLASH), serverSelectionTimeoutMS=5000
        )
        client.admin.command("ping")
        duration = (time.time() - start) * 1000
        print(f"MongoDB连接成功，耗时: {duration:.2f}ms")
        return duration
    except (PyMongoError, TypeError, ValueError) as e:
        print(f"MongoDB连接失败: {e}")
        return None


if __name__ == "__main__":
    test_mongo_connection()
