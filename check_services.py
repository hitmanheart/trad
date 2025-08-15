#!/usr/bin/env python3
"""
Quick service health check script.
Tests connectivity to MongoDB and Redis services.
"""

import sys
import traceback

from typing import Any, Dict


def check_mongodb() -> Dict[str, Any]:
    """Check MongoDB connectivity."""
    try:
        import pymongo

        client = pymongo.MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=3000)
        # Test connection
        client.server_info()
        db_names = client.list_database_names()
        client.close()
        return {"status": "OK", "version": client.server_info().get("version", "unknown"), "databases": db_names}
    except ImportError:
        return {"status": "ERROR", "error": "pymongo not installed"}
    except Exception as e:
        return {"status": "ERROR", "error": str(e)}


def check_redis() -> Dict[str, Any]:
    """Check Redis connectivity."""
    try:
        import redis

        r = redis.Redis(host="localhost", port=6379, decode_responses=True, socket_connect_timeout=3)
        # Test connection
        r.ping()
        info = r.info()
        r.close()
        return {
            "status": "OK",
            "version": info.get("redis_version", "unknown"),
            "memory": info.get("used_memory_human", "unknown"),
        }
    except ImportError:
        return {"status": "ERROR", "error": "redis package not installed"}
    except Exception as e:
        return {"status": "ERROR", "error": str(e)}


def main():
    print("=" * 60)
    print("Service Health Check")
    print("=" * 60)

    # Check MongoDB
    print("\n🔍 Checking MongoDB...")
    mongo_result = check_mongodb()
    if mongo_result["status"] == "OK":
        print(f"✅ MongoDB: {mongo_result['status']}")
        print(f"   Version: {mongo_result['version']}")
        print(f"   Databases: {', '.join(mongo_result['databases'])}")
    else:
        print(f"❌ MongoDB: {mongo_result['error']}")

    # Check Redis
    print("\n🔍 Checking Redis...")
    redis_result = check_redis()
    if redis_result["status"] == "OK":
        print(f"✅ Redis: {redis_result['status']}")
        print(f"   Version: {redis_result['version']}")
        print(f"   Memory: {redis_result['memory']}")
    else:
        print(f"❌ Redis: {redis_result['error']}")

    # Summary
    print("\n" + "=" * 60)
    mongo_ok = mongo_result["status"] == "OK"
    redis_ok = redis_result["status"] == "OK"

    if mongo_ok and redis_ok:
        print("🎉 All services are healthy!")
        return 0
    elif mongo_ok or redis_ok:
        print("⚠️  Some services have issues. Check logs above.")
        return 1
    else:
        print("🚨 All services failed. Start services first:")
        print("   Windows: start_services.bat")
        print("   Linux/macOS: docker-compose up -d mongo redis")
        return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n🛑 Interrupted by user.")
        sys.exit(130)
    except Exception as e:
        print(f"\n💥 Unexpected error: {e}")
        traceback.print_exc()
        sys.exit(1)
