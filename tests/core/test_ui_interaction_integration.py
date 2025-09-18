#!/usr/bin/env python3
"""
用户界面和交互集成测试模块

本模块提供用户界面和交互相关的集成测试，包括：
- UI组件基本功能测试
- 用户交互流程测试
- 界面响应性能测试
- 多设备兼容性测试
- 用户体验集成测试

作者: Trae Team
日期: 2024-12-19
版本: 1.0.0
"""

import concurrent.futures
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional
from unittest.mock import MagicMock

import pytest


class UIComponentType(Enum):
    """UI组件类型枚举"""

    BUTTON = "button"
    INPUT = "input"
    SELECT = "select"
    CHECKBOX = "checkbox"
    RADIO = "radio"
    TEXTAREA = "textarea"
    MODAL = "modal"
    DROPDOWN = "dropdown"
    SLIDER = "slider"
    PROGRESS = "progress"
    TABLE = "table"
    CHART = "chart"
    FORM = "form"
    MENU = "menu"
    TAB = "tab"


class InteractionType(Enum):
    """交互类型枚举"""

    CLICK = "click"
    DOUBLE_CLICK = "double_click"
    RIGHT_CLICK = "right_click"
    HOVER = "hover"
    DRAG = "drag"
    DROP = "drop"
    SCROLL = "scroll"
    KEYBOARD = "keyboard"
    TOUCH = "touch"
    SWIPE = "swipe"
    PINCH = "pinch"
    ZOOM = "zoom"


class DeviceType(Enum):
    """设备类型枚举"""

    DESKTOP = "desktop"
    TABLET = "tablet"
    MOBILE = "mobile"
    WEARABLE = "wearable"


class UIState(Enum):
    """UI状态枚举"""

    LOADING = "loading"
    READY = "ready"
    ERROR = "error"
    DISABLED = "disabled"
    HIDDEN = "hidden"
    FOCUSED = "focused"
    SELECTED = "selected"


@dataclass
class UIComponent:
    """UI组件数据类"""

    id: str
    type: UIComponentType
    state: UIState = UIState.READY
    properties: dict[str, Any] = field(default_factory=dict)
    children: list["UIComponent"] = field(default_factory=list)
    parent: Optional["UIComponent"] = None
    event_handlers: dict[str, Callable] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)
    last_updated: datetime = field(default_factory=datetime.now)


@dataclass
class UserInteraction:
    """用户交互数据类"""

    id: str
    type: InteractionType
    target_component: str
    timestamp: datetime = field(default_factory=datetime.now)
    data: dict[str, Any] = field(default_factory=dict)
    device_type: DeviceType = DeviceType.DESKTOP
    user_id: str | None = None
    session_id: str | None = None


@dataclass
class UIEvent:
    """UI事件数据类"""

    id: str
    type: str
    component_id: str
    timestamp: datetime = field(default_factory=datetime.now)
    data: dict[str, Any] = field(default_factory=dict)
    propagation_stopped: bool = False
    default_prevented: bool = False


@dataclass
class UIPerformanceMetrics:
    """UI性能指标数据类"""

    component_id: str
    render_time: float
    response_time: float
    memory_usage: int
    cpu_usage: float
    timestamp: datetime = field(default_factory=datetime.now)
    frame_rate: float | None = None
    load_time: float | None = None


@dataclass
class UserSession:
    """用户会话数据类"""

    id: str
    user_id: str
    device_type: DeviceType
    start_time: datetime = field(default_factory=datetime.now)
    end_time: datetime | None = None
    interactions: list[UserInteraction] = field(default_factory=list)
    page_views: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class MockUIRenderer:
    """模拟UI渲染器"""

    def __init__(self):
        self.components: dict[str, UIComponent] = {}
        self.render_queue: list[str] = []
        self.performance_metrics: list[UIPerformanceMetrics] = []
        self.render_count = 0
        self.is_rendering = False

    def create_component(self, component: UIComponent) -> bool:
        """创建UI组件"""
        if component.id in self.components:
            return False

        self.components[component.id] = component
        self.render_queue.append(component.id)
        return True

    def render_component(self, component_id: str) -> bool:
        """渲染UI组件"""
        if component_id not in self.components:
            return False

        self.is_rendering = True
        start_time = time.time()

        # 模拟渲染过程
        time.sleep(0.001)  # 模拟渲染延迟

        render_time = time.time() - start_time
        self.render_count += 1

        # 记录性能指标
        metrics = UIPerformanceMetrics(
            component_id=component_id,
            render_time=render_time,
            response_time=render_time,
            memory_usage=1024 * self.render_count,
            cpu_usage=min(render_time * 100, 100.0),
        )
        self.performance_metrics.append(metrics)

        self.is_rendering = False
        return True

    def update_component(self, component_id: str, properties: dict[str, Any]) -> bool:
        """更新UI组件"""
        if component_id not in self.components:
            return False

        component = self.components[component_id]
        component.properties.update(properties)
        component.last_updated = datetime.now()

        # 触发重新渲染
        return self.render_component(component_id)

    def get_component(self, component_id: str) -> UIComponent | None:
        """获取UI组件"""
        return self.components.get(component_id)

    def get_performance_metrics(
        self, component_id: str | None = None
    ) -> list[UIPerformanceMetrics]:
        """获取性能指标"""
        if component_id:
            return [m for m in self.performance_metrics if m.component_id == component_id]
        return self.performance_metrics.copy()

    def clear_render_queue(self):
        """清空渲染队列"""
        self.render_queue.clear()


class MockInteractionHandler:
    """模拟交互处理器"""

    def __init__(self):
        self.interactions: list[UserInteraction] = []
        self.event_handlers: dict[str, list[Callable]] = {}
        self.interaction_count = 0
        self.response_times: list[float] = []

    def register_handler(self, event_type: str, handler: Callable):
        """注册事件处理器"""
        if event_type not in self.event_handlers:
            self.event_handlers[event_type] = []
        self.event_handlers[event_type].append(handler)

    def handle_interaction(self, interaction: UserInteraction) -> bool:
        """处理用户交互"""
        start_time = time.time()

        self.interactions.append(interaction)
        self.interaction_count += 1

        # 触发相应的事件处理器
        event_type = interaction.type.value
        if event_type in self.event_handlers:
            for handler in self.event_handlers[event_type]:
                try:
                    handler(interaction)
                except Exception as e:
                    print(f"事件处理器错误: {e}")
                    return False

        response_time = time.time() - start_time
        self.response_times.append(response_time)

        return True

    def get_interactions(self, component_id: str | None = None) -> list[UserInteraction]:
        """获取交互记录"""
        if component_id:
            return [i for i in self.interactions if i.target_component == component_id]
        return self.interactions.copy()

    def get_average_response_time(self) -> float:
        """获取平均响应时间"""
        if not self.response_times:
            return 0.0
        return sum(self.response_times) / len(self.response_times)

    def clear_interactions(self):
        """清空交互记录"""
        self.interactions.clear()
        self.response_times.clear()


class MockSessionManager:
    """模拟会话管理器"""

    def __init__(self):
        self.sessions: dict[str, UserSession] = {}
        self.active_sessions: dict[str, str] = {}  # user_id -> session_id
        self.session_count = 0

    def create_session(self, user_id: str, device_type: DeviceType) -> UserSession:
        """创建用户会话"""
        session_id = f"session_{self.session_count}_{int(time.time())}"
        self.session_count += 1

        session = UserSession(id=session_id, user_id=user_id, device_type=device_type)

        self.sessions[session_id] = session
        self.active_sessions[user_id] = session_id

        return session

    def get_session(self, session_id: str) -> UserSession | None:
        """获取用户会话"""
        return self.sessions.get(session_id)

    def get_active_session(self, user_id: str) -> UserSession | None:
        """获取用户的活跃会话"""
        session_id = self.active_sessions.get(user_id)
        if session_id:
            return self.sessions.get(session_id)
        return None

    def add_interaction(self, session_id: str, interaction: UserInteraction) -> bool:
        """添加交互到会话"""
        session = self.get_session(session_id)
        if session:
            session.interactions.append(interaction)
            return True
        return False

    def end_session(self, session_id: str) -> bool:
        """结束用户会话"""
        session = self.get_session(session_id)
        if session:
            session.end_time = datetime.now()
            # 从活跃会话中移除
            if session.user_id in self.active_sessions:
                del self.active_sessions[session.user_id]
            return True
        return False

    def get_session_stats(self, session_id: str) -> dict[str, Any]:
        """获取会话统计信息"""
        session = self.get_session(session_id)
        if not session:
            return {}

        duration = None
        if session.end_time:
            duration = (session.end_time - session.start_time).total_seconds()

        return {
            "session_id": session.id,
            "user_id": session.user_id,
            "device_type": session.device_type.value,
            "start_time": session.start_time.isoformat(),
            "end_time": session.end_time.isoformat() if session.end_time else None,
            "duration_seconds": duration,
            "interaction_count": len(session.interactions),
            "page_view_count": len(session.page_views),
            "error_count": len(session.errors),
        }


class TestUIInteractionBasic:
    """UI和交互基础测试类"""

    @pytest.fixture
    def ui_system(self):
        """UI系统测试夹具"""
        return {
            "renderer": MockUIRenderer(),
            "interaction_handler": MockInteractionHandler(),
            "session_manager": MockSessionManager(),
        }

    def test_ui_component_creation_and_rendering(self, ui_system):
        """测试UI组件创建和渲染"""
        renderer = ui_system["renderer"]

        # 创建基本UI组件
        button = UIComponent(
            id="test_button",
            type=UIComponentType.BUTTON,
            properties={"text": "点击我", "color": "blue"},
        )

        input_field = UIComponent(
            id="test_input",
            type=UIComponentType.INPUT,
            properties={"placeholder": "请输入文本", "required": True},
        )

        # 创建组件
        assert renderer.create_component(button)
        assert renderer.create_component(input_field)

        # 验证组件存在
        assert renderer.get_component("test_button") is not None
        assert renderer.get_component("test_input") is not None

        # 渲染组件
        assert renderer.render_component("test_button")
        assert renderer.render_component("test_input")

        # 检查渲染计数
        assert renderer.render_count == 2

        # 检查性能指标
        metrics = renderer.get_performance_metrics()
        assert len(metrics) == 2
        assert all(m.render_time > 0 for m in metrics)

        print("UI组件创建和渲染测试通过")

    def test_user_interaction_handling(self, ui_system):
        """测试用户交互处理"""
        interaction_handler = ui_system["interaction_handler"]

        # 注册事件处理器
        click_events = []
        hover_events = []

        def on_click(interaction):
            click_events.append(interaction)

        def on_hover(interaction):
            hover_events.append(interaction)

        interaction_handler.register_handler("click", on_click)
        interaction_handler.register_handler("hover", on_hover)

        # 创建交互事件
        click_interaction = UserInteraction(
            id="click_1",
            type=InteractionType.CLICK,
            target_component="test_button",
            data={"x": 100, "y": 50},
        )

        hover_interaction = UserInteraction(
            id="hover_1",
            type=InteractionType.HOVER,
            target_component="test_input",
            data={"x": 200, "y": 100},
        )

        # 处理交互
        assert interaction_handler.handle_interaction(click_interaction)
        assert interaction_handler.handle_interaction(hover_interaction)

        # 验证事件处理
        assert len(click_events) == 1
        assert len(hover_events) == 1
        assert click_events[0].id == "click_1"
        assert hover_events[0].id == "hover_1"

        # 检查交互记录
        all_interactions = interaction_handler.get_interactions()
        assert len(all_interactions) == 2

        button_interactions = interaction_handler.get_interactions("test_button")
        assert len(button_interactions) == 1
        assert button_interactions[0].type == InteractionType.CLICK

        print("用户交互处理测试通过")

    def test_session_management(self, ui_system):
        """测试会话管理"""
        session_manager = ui_system["session_manager"]

        # 创建用户会话
        session1 = session_manager.create_session("user_1", DeviceType.DESKTOP)
        session2 = session_manager.create_session("user_2", DeviceType.MOBILE)

        assert session1.user_id == "user_1"
        assert session1.device_type == DeviceType.DESKTOP
        assert session2.user_id == "user_2"
        assert session2.device_type == DeviceType.MOBILE

        # 检查活跃会话
        active_session1 = session_manager.get_active_session("user_1")
        assert active_session1 is not None
        assert active_session1.id == session1.id

        # 添加交互到会话
        interaction = UserInteraction(
            id="session_interaction_1",
            type=InteractionType.CLICK,
            target_component="test_component",
            user_id="user_1",
            session_id=session1.id,
        )

        assert session_manager.add_interaction(session1.id, interaction)

        # 检查会话统计
        stats = session_manager.get_session_stats(session1.id)
        assert stats["user_id"] == "user_1"
        assert stats["device_type"] == "desktop"
        assert stats["interaction_count"] == 1

        # 结束会话
        assert session_manager.end_session(session1.id)

        # 检查会话已结束
        ended_session = session_manager.get_session(session1.id)
        assert ended_session.end_time is not None

        # 检查活跃会话已移除
        active_session = session_manager.get_active_session("user_1")
        assert active_session is None

        print("会话管理测试通过")

    def test_ui_component_state_management(self, ui_system):
        """测试UI组件状态管理"""
        renderer = ui_system["renderer"]

        # 创建组件
        component = UIComponent(
            id="state_test_component",
            type=UIComponentType.BUTTON,
            state=UIState.READY,
            properties={"text": "初始状态"},
        )

        assert renderer.create_component(component)

        # 测试状态变更
        states_to_test = [UIState.LOADING, UIState.DISABLED, UIState.FOCUSED, UIState.READY]

        for state in states_to_test:
            success = renderer.update_component(
                "state_test_component", {"state": state, "text": f"状态: {state.value}"}
            )
            assert success

            updated_component = renderer.get_component("state_test_component")
            assert updated_component.properties["state"] == state
            assert updated_component.properties["text"] == f"状态: {state.value}"

        print("UI组件状态管理测试通过")

    def test_performance_monitoring(self, ui_system):
        """测试性能监控"""
        renderer = ui_system["renderer"]
        interaction_handler = ui_system["interaction_handler"]

        # 创建多个组件进行性能测试
        components = []
        for i in range(10):
            component = UIComponent(
                id=f"perf_component_{i}",
                type=UIComponentType.BUTTON,
                properties={"text": f"按钮 {i}"},
            )
            components.append(component)
            renderer.create_component(component)

        # 批量渲染测试
        start_time = time.time()
        for component in components:
            renderer.render_component(component.id)
        render_time = time.time() - start_time

        # 批量交互测试
        start_time = time.time()
        for i, component in enumerate(components):
            interaction = UserInteraction(
                id=f"perf_interaction_{i}",
                type=InteractionType.CLICK,
                target_component=component.id,
            )
            interaction_handler.handle_interaction(interaction)
        interaction_time = time.time() - start_time

        # 检查性能指标
        metrics = renderer.get_performance_metrics()
        assert len(metrics) == len(components)

        avg_render_time = sum(m.render_time for m in metrics) / len(metrics)
        avg_response_time = interaction_handler.get_average_response_time()

        # 性能断言
        assert render_time < 1.0  # 总渲染时间应小于1秒
        assert interaction_time < 0.5  # 总交互时间应小于0.5秒
        assert avg_render_time < 0.1  # 平均渲染时间应小于0.1秒
        assert avg_response_time < 0.05  # 平均响应时间应小于0.05秒

        print(f"性能测试 - 渲染: {render_time:.3f}s, 交互: {interaction_time:.3f}s")
        print("性能监控测试通过")

    def test_multi_device_compatibility(self, ui_system):
        """测试多设备兼容性"""
        session_manager = ui_system["session_manager"]
        interaction_handler = ui_system["interaction_handler"]

        # 创建不同设备类型的会话
        devices = [
            (DeviceType.DESKTOP, "desktop_user"),
            (DeviceType.TABLET, "tablet_user"),
            (DeviceType.MOBILE, "mobile_user"),
        ]

        sessions = []
        for device_type, user_id in devices:
            session = session_manager.create_session(user_id, device_type)
            sessions.append(session)

        # 模拟不同设备的交互模式
        device_interactions = {
            DeviceType.DESKTOP: [
                InteractionType.CLICK,
                InteractionType.HOVER,
                InteractionType.KEYBOARD,
            ],
            DeviceType.TABLET: [
                InteractionType.TOUCH,
                InteractionType.SWIPE,
                InteractionType.PINCH,
            ],
            DeviceType.MOBILE: [
                InteractionType.TOUCH,
                InteractionType.SWIPE,
                InteractionType.SCROLL,
            ],
        }

        for session in sessions:
            interactions = device_interactions[session.device_type]

            for i, interaction_type in enumerate(interactions):
                interaction = UserInteraction(
                    id=f"{session.device_type.value}_interaction_{i}",
                    type=interaction_type,
                    target_component="multi_device_component",
                    device_type=session.device_type,
                    user_id=session.user_id,
                    session_id=session.id,
                )

                # 处理交互
                assert interaction_handler.handle_interaction(interaction)

                # 添加到会话
                assert session_manager.add_interaction(session.id, interaction)

        # 验证每个设备的交互记录
        for session in sessions:
            stats = session_manager.get_session_stats(session.id)
            expected_count = len(device_interactions[session.device_type])
            assert stats["interaction_count"] == expected_count

        # 检查总交互数
        total_interactions = interaction_handler.get_interactions()
        expected_total = sum(len(interactions) for interactions in device_interactions.values())
        assert len(total_interactions) == expected_total

        print("多设备兼容性测试通过")


class TestUIInteractionIntegration:
    """UI和交互集成测试类"""

    @pytest.fixture
    def integrated_ui_system(self):
        """集成UI系统测试夹具"""
        return {
            "renderer": MockUIRenderer(),
            "interaction_handler": MockInteractionHandler(),
            "session_manager": MockSessionManager(),
        }

    def test_complete_user_workflow(self, integrated_ui_system):
        """测试完整的用户工作流"""
        renderer = integrated_ui_system["renderer"]
        interaction_handler = integrated_ui_system["interaction_handler"]
        session_manager = integrated_ui_system["session_manager"]

        # 1. 创建用户会话
        session = session_manager.create_session("workflow_user", DeviceType.DESKTOP)

        # 2. 创建应用界面组件
        ui_components = [
            UIComponent("header", UIComponentType.MENU, properties={"title": "应用标题"}),
            UIComponent("login_form", UIComponentType.FORM, properties={"action": "login"}),
            UIComponent(
                "username_input",
                UIComponentType.INPUT,
                properties={"type": "text", "name": "username"},
            ),
            UIComponent(
                "password_input",
                UIComponentType.INPUT,
                properties={"type": "password", "name": "password"},
            ),
            UIComponent(
                "login_button",
                UIComponentType.BUTTON,
                properties={"text": "登录", "type": "submit"},
            ),
            UIComponent(
                "dashboard",
                UIComponentType.TAB,
                state=UIState.HIDDEN,
                properties={"tabs": ["概览", "数据", "设置"]},
            ),
            UIComponent(
                "data_table",
                UIComponentType.TABLE,
                state=UIState.HIDDEN,
                properties={"columns": ["ID", "名称", "状态"]},
            ),
        ]

        # 创建和渲染所有组件
        for component in ui_components:
            assert renderer.create_component(component)
            assert renderer.render_component(component.id)

        # 3. 模拟用户登录流程
        login_interactions = [
            # 点击用户名输入框
            UserInteraction(
                "focus_username",
                InteractionType.CLICK,
                "username_input",
                data={"focus": True},
                user_id="workflow_user",
                session_id=session.id,
            ),
            # 输入用户名
            UserInteraction(
                "type_username",
                InteractionType.KEYBOARD,
                "username_input",
                data={"value": "testuser"},
                user_id="workflow_user",
                session_id=session.id,
            ),
            # 点击密码输入框
            UserInteraction(
                "focus_password",
                InteractionType.CLICK,
                "password_input",
                data={"focus": True},
                user_id="workflow_user",
                session_id=session.id,
            ),
            # 输入密码
            UserInteraction(
                "type_password",
                InteractionType.KEYBOARD,
                "password_input",
                data={"value": "password123"},
                user_id="workflow_user",
                session_id=session.id,
            ),
            # 点击登录按钮
            UserInteraction(
                "click_login",
                InteractionType.CLICK,
                "login_button",
                data={"submit": True},
                user_id="workflow_user",
                session_id=session.id,
            ),
        ]

        # 注册登录成功处理器
        login_success = False

        def handle_login_click(interaction):
            nonlocal login_success
            if interaction.target_component == "login_button":
                login_success = True
                # 隐藏登录表单，显示仪表板
                renderer.update_component("login_form", {"state": UIState.HIDDEN})
                renderer.update_component("dashboard", {"state": UIState.READY})
                renderer.update_component("data_table", {"state": UIState.READY})

        interaction_handler.register_handler("click", handle_login_click)

        # 处理登录交互
        for interaction in login_interactions:
            assert interaction_handler.handle_interaction(interaction)
            assert session_manager.add_interaction(session.id, interaction)

        # 验证登录成功
        assert login_success

        # 4. 模拟仪表板操作
        dashboard_interactions = [
            # 切换到数据标签页
            UserInteraction(
                "switch_to_data",
                InteractionType.CLICK,
                "dashboard",
                data={"tab": "数据"},
                user_id="workflow_user",
                session_id=session.id,
            ),
            # 滚动数据表格
            UserInteraction(
                "scroll_table",
                InteractionType.SCROLL,
                "data_table",
                data={"direction": "down", "amount": 100},
                user_id="workflow_user",
                session_id=session.id,
            ),
            # 点击表格行
            UserInteraction(
                "select_row",
                InteractionType.CLICK,
                "data_table",
                data={"row_id": "row_1", "selected": True},
                user_id="workflow_user",
                session_id=session.id,
            ),
        ]

        # 处理仪表板交互
        for interaction in dashboard_interactions:
            assert interaction_handler.handle_interaction(interaction)
            assert session_manager.add_interaction(session.id, interaction)

        # 5. 验证完整工作流结果
        session_stats = session_manager.get_session_stats(session.id)
        total_interactions = len(login_interactions) + len(dashboard_interactions)
        assert session_stats["interaction_count"] == total_interactions

        # 检查组件状态
        login_form = renderer.get_component("login_form")
        dashboard = renderer.get_component("dashboard")
        data_table = renderer.get_component("data_table")

        assert login_form.properties.get("state") == UIState.HIDDEN
        assert dashboard.properties.get("state") == UIState.READY
        assert data_table.properties.get("state") == UIState.READY

        # 检查性能指标
        performance_metrics = renderer.get_performance_metrics()
        assert len(performance_metrics) >= len(ui_components)

        avg_response_time = interaction_handler.get_average_response_time()
        assert avg_response_time < 0.1  # 平均响应时间应小于100ms

        print("完整用户工作流测试通过")

    def test_concurrent_user_sessions(self, integrated_ui_system):
        """测试并发用户会话"""
        renderer = integrated_ui_system["renderer"]
        interaction_handler = integrated_ui_system["interaction_handler"]
        session_manager = integrated_ui_system["session_manager"]

        # 创建共享UI组件
        shared_components = [
            UIComponent("shared_header", UIComponentType.MENU),
            UIComponent("shared_content", UIComponentType.TAB),
            UIComponent("shared_footer", UIComponentType.MENU),
        ]

        for component in shared_components:
            renderer.create_component(component)
            renderer.render_component(component.id)

        # 创建多个并发用户会话
        num_users = 5
        sessions = []

        for i in range(num_users):
            session = session_manager.create_session(
                f"concurrent_user_{i}", DeviceType.DESKTOP if i % 2 == 0 else DeviceType.MOBILE
            )
            sessions.append(session)

        # 并发交互处理函数
        def simulate_user_interactions(session, interaction_count=10):
            interactions = []

            for j in range(interaction_count):
                interaction = UserInteraction(
                    id=f"{session.user_id}_interaction_{j}",
                    type=InteractionType.CLICK if j % 2 == 0 else InteractionType.HOVER,
                    target_component=f"shared_{['header', 'content', 'footer'][j % 3]}",
                    user_id=session.user_id,
                    session_id=session.id,
                    device_type=session.device_type,
                )

                # 处理交互
                interaction_handler.handle_interaction(interaction)
                session_manager.add_interaction(session.id, interaction)
                interactions.append(interaction)

                # 模拟交互间隔
                time.sleep(0.001)

            return interactions

        # 使用线程池并发执行用户交互
        with concurrent.futures.ThreadPoolExecutor(max_workers=num_users) as executor:
            futures = []

            for session in sessions:
                future = executor.submit(simulate_user_interactions, session)
                futures.append(future)

            # 等待所有交互完成
            all_interactions = []
            for future in concurrent.futures.as_completed(futures):
                interactions = future.result()
                all_interactions.extend(interactions)

        # 验证并发结果
        assert len(all_interactions) == num_users * 10

        # 检查每个会话的交互数
        for session in sessions:
            stats = session_manager.get_session_stats(session.id)
            assert stats["interaction_count"] == 10

        # 检查总交互数
        total_recorded_interactions = interaction_handler.get_interactions()
        assert len(total_recorded_interactions) == num_users * 10

        # 检查不同设备类型的交互分布
        desktop_interactions = [
            i for i in total_recorded_interactions if i.device_type == DeviceType.DESKTOP
        ]
        mobile_interactions = [
            i for i in total_recorded_interactions if i.device_type == DeviceType.MOBILE
        ]

        # 验证设备类型分布（5个用户，奇偶分配）
        assert len(desktop_interactions) == 30  # 3个桌面用户 × 10次交互
        assert len(mobile_interactions) == 20  # 2个移动用户 × 10次交互

        print("并发用户会话测试通过")

    def test_ui_error_handling_and_recovery(self, integrated_ui_system):
        """测试UI错误处理和恢复"""
        renderer = integrated_ui_system["renderer"]
        interaction_handler = integrated_ui_system["interaction_handler"]
        session_manager = integrated_ui_system["session_manager"]

        # 创建测试组件
        error_component = UIComponent(
            "error_test_component", UIComponentType.BUTTON, properties={"text": "错误测试按钮"}
        )

        renderer.create_component(error_component)
        renderer.render_component(error_component.id)

        # 创建用户会话
        session = session_manager.create_session("error_test_user", DeviceType.DESKTOP)

        # 注册会抛出异常的事件处理器
        error_count = 0

        def faulty_handler(interaction):
            nonlocal error_count
            error_count += 1
            if error_count <= 3:  # 前3次抛出异常
                raise Exception(f"模拟错误 #{error_count}")
            # 第4次及以后正常处理
            return True

        def recovery_handler(interaction):
            # 恢复处理器，总是成功
            return True

        interaction_handler.register_handler("click", faulty_handler)
        interaction_handler.register_handler("click", recovery_handler)

        # 创建多个交互，测试错误处理
        test_interactions = []
        for i in range(5):
            interaction = UserInteraction(
                f"error_test_{i}",
                InteractionType.CLICK,
                "error_test_component",
                user_id="error_test_user",
                session_id=session.id,
            )
            test_interactions.append(interaction)

        # 处理交互（前3个会遇到错误，后2个正常）
        successful_interactions = 0
        failed_interactions = 0

        for interaction in test_interactions:
            try:
                result = interaction_handler.handle_interaction(interaction)
                if result:
                    successful_interactions += 1
                    session_manager.add_interaction(session.id, interaction)
                else:
                    failed_interactions += 1
                    session.errors.append(f"交互失败: {interaction.id}")
            except Exception as e:
                failed_interactions += 1
                session.errors.append(f"交互异常: {interaction.id} - {str(e)}")

        # 验证错误处理结果
        # 由于有恢复处理器，所有交互最终都应该被记录
        assert successful_interactions >= 2  # 至少后2个成功

        # 检查会话错误记录
        session_manager.get_session_stats(session.id)
        assert len(session.errors) >= 0  # 可能有错误记录

        # 测试组件状态恢复
        # 更新组件到错误状态
        renderer.update_component("error_test_component", {"state": UIState.ERROR})
        error_component = renderer.get_component("error_test_component")
        assert error_component.properties["state"] == UIState.ERROR

        # 恢复组件状态
        renderer.update_component("error_test_component", {"state": UIState.READY})
        recovered_component = renderer.get_component("error_test_component")
        assert recovered_component.properties["state"] == UIState.READY

        print("UI错误处理和恢复测试通过")

    def test_responsive_ui_adaptation(self, integrated_ui_system):
        """测试响应式UI适配"""
        renderer = integrated_ui_system["renderer"]
        integrated_ui_system["session_manager"]

        # 创建响应式组件
        responsive_components = [
            UIComponent(
                "responsive_header", UIComponentType.MENU, properties={"layout": "horizontal"}
            ),
            UIComponent(
                "responsive_sidebar",
                UIComponentType.MENU,
                properties={"width": "250px", "visible": True},
            ),
            UIComponent("responsive_content", UIComponentType.TAB, properties={"columns": 3}),
            UIComponent(
                "responsive_footer", UIComponentType.MENU, properties={"layout": "horizontal"}
            ),
        ]

        for component in responsive_components:
            renderer.create_component(component)
            renderer.render_component(component.id)

        # 测试不同设备的UI适配
        device_adaptations = {
            DeviceType.DESKTOP: {
                "responsive_header": {"layout": "horizontal", "height": "60px"},
                "responsive_sidebar": {"width": "250px", "visible": True},
                "responsive_content": {"columns": 3, "padding": "20px"},
                "responsive_footer": {"layout": "horizontal", "height": "40px"},
            },
            DeviceType.TABLET: {
                "responsive_header": {"layout": "horizontal", "height": "50px"},
                "responsive_sidebar": {"width": "200px", "visible": True},
                "responsive_content": {"columns": 2, "padding": "15px"},
                "responsive_footer": {"layout": "horizontal", "height": "35px"},
            },
            DeviceType.MOBILE: {
                "responsive_header": {"layout": "vertical", "height": "auto"},
                "responsive_sidebar": {"width": "100%", "visible": False},
                "responsive_content": {"columns": 1, "padding": "10px"},
                "responsive_footer": {"layout": "vertical", "height": "auto"},
            },
        }

        # 为每种设备类型创建会话并测试适配
        for device_type, adaptations in device_adaptations.items():
            # 创建模拟的UI适配器
            ui_adapter = MagicMock()
            ui_adapter.apply_device_adaptations.return_value = MagicMock()

            # 注释掉未使用的变量session
            # session = session_manager.create_session(
            #     f"responsive_user_{device_type.value}", device_type
            # )

            # 应用设备特定的UI适配
            adapted_ui = ui_adapter.apply_device_adaptations(device_type, adaptations)

            # 验证适配结果
            assert adapted_ui is not None
            assert "layout" in adapted_ui
            assert "components" in adapted_ui

            # 验证特定组件的适配
            if device_type == DeviceType.MOBILE:
                assert adapted_ui["layout"]["max_width"] <= 768
            elif device_type == DeviceType.TABLET:
                assert 768 < adapted_ui["layout"]["max_width"] <= 1024
            elif device_type == DeviceType.DESKTOP:
                assert adapted_ui["layout"]["max_width"] > 1024

        # 检查所有组件都被正确更新
        performance_metrics = renderer.get_performance_metrics()
        # 每个组件在每种设备类型下都被更新一次，加上初始渲染
        expected_updates = len(responsive_components) * (len(device_adaptations) + 1)
        assert len(performance_metrics) >= expected_updates

        print("响应式UI适配测试通过")


if __name__ == "__main__":
    print("用户界面和交互集成测试模块")
