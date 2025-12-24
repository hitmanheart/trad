"""统一UI类型系统

根据 qianyi-2.md 文档的架构统一设计要求，定义统一的UI类型系统。
包含组件状态、元数据和渲染上下文的标准定义。
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ComponentStatus(Enum):
    """组件状态枚举"""

    INACTIVE = "inactive"
    ACTIVE = "active"
    ERROR = "error"
    LOADING = "loading"


@dataclass
class ComponentMetadata:
    """组件元数据

    包含组件的基本信息和依赖声明
    """

    name: str
    display_name: str
    description: str
    dependencies: list[str] = field(default_factory=list)
    version: str = "1.0.0"
    author: str = "System"
    tags: list[str] = field(default_factory=list)
    status: ComponentStatus = ComponentStatus.INACTIVE

    def __post_init__(self):
        """验证元数据完整性"""
        if not self.name:
            raise ValueError("组件名称不能为空")
        if not self.display_name:
            raise ValueError("组件显示名称不能为空")
        if not self.description:
            raise ValueError("组件描述不能为空")
        if not isinstance(self.status, ComponentStatus):
            # 向后兼容：允许传入字符串，统一转换
            try:
                self.status = ComponentStatus(self.status)  # type: ignore[arg-type]
            except Exception as exc:  # pragma: no cover - 防御性分支
                raise ValueError("组件状态必须是 ComponentStatus 枚举值") from exc


@dataclass
class RenderContext:
    """渲染上下文

    包含渲染组件所需的上下文信息
    """

    page_name: str
    user_id: str | None = None
    tab_name: str | None = None
    user_permissions: list[str] = field(default_factory=list)
    session_data: dict[str, Any] = field(default_factory=dict)
    theme: str = "default"
    locale: str = "zh_CN"

    def __post_init__(self):
        """验证上下文完整性"""
        if not self.page_name:
            raise ValueError("页面名称不能为空")
        if self.session_data is None:
            self.session_data = {}

    def has_permission(self, permission: str) -> bool:
        """检查是否具有指定权限"""
        return permission in self.user_permissions

    def get_session_service(self, service_name: str) -> Any:
        """从会话数据中获取服务"""
        return self.session_data.get(service_name)

    def set_session_service(self, service_name: str, service_instance: Any) -> None:
        """向会话数据中设置服务"""
        self.session_data[service_name] = service_instance
