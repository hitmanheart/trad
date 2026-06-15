"""文件路径：tests/unit/zinfra/test_web_performance_manager_reset.py
文件名：test_web_performance_manager_reset.py
文件职责：覆盖 Web 性能管理器全局单例 reset 契约。
"""

from zinfra.web_performance.core_engine.web_performance_manager import (
    get_web_performance_manager,
    reset_web_performance_manager,
)


def test_reset_web_performance_manager_recreates_global_instance() -> None:
    reset_web_performance_manager()
    first = get_web_performance_manager()

    reset_web_performance_manager()
    second = get_web_performance_manager()

    try:
        assert second is not first
    finally:
        reset_web_performance_manager()
