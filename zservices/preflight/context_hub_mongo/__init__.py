"""
文件路径：zservices/preflight/context_hub_mongo/__init__.py
文件名：__init__.py
文件职责：暴露 context_hub_mongo 子域的 canonical 入口，不承载新的业务逻辑。
"""

from zservices.preflight.context_hub_mongo.index_service import *  # noqa: F403
