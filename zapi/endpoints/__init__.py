"""zapi endpoints package。"""
from . import evolution

# 注意：不再 re-export get_db_adapter，避免形成额外 patch 点/导入入口；
# 统一以 `zapi.endpoints.evolution.get_db_adapter` 为唯一入口（SSOT）。
__all__ = ["evolution"]
