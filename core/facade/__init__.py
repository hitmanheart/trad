"""门面模式接口定义包

本包定义了系统门面接口, 提供简化的业务操作入口:
- 数据访问门面 (IDataAccessFacade)

通过门面模式封装复杂子系统, 提供统一的业务接口.
"""

from .i_data_access_facade import DataAccessError, IDataAccessFacade

__all__ = ["IDataAccessFacade", "DataAccessError"]
