#!/usr/bin/env python3
"""
数据验证接口（当前正式最小口径）

说明：
- 本文件历史上承载过多种"数据编排/下载/缺口/覆盖"协议；
- 目前正式主链只保留 `IDataValidationService` 给 `zservices.validation.data_validation_service_impl`
  使用；
- 其余零正式消费者协议已退役删除，避免形成第二套数据服务接口标准。
"""

from typing import Protocol

from share.types import DataType

JsonDict = dict[str, object]


class IDataService(Protocol):
    """数据服务协议

    定义所有数据服务必须实现的基本接口.
    """

    def get_service_type(self) -> str:
        """获取服务类型标识"""
        ...

    def is_healthy(self) -> bool:
        """检查服务健康状态"""
        ...


class IDataValidationService(IDataService, Protocol):
    """数据验证服务协议"""

    def validate_data(self, data_type: DataType, data_path: str, **kwargs: object) -> JsonDict:
        """验证数据"""
        ...
