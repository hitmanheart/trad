from __future__ import annotations

from typing import ClassVar

from core.session import TradingSession


class SessionManager:
"""
    pass
Manages the lifecycle of all trading sessions.

This class is responsible for creating, storing, and retrieving trading sessions.
It ensures that each session has a unique ID and can be accessed for logging,
auditing, and result tracking.
"""

    _instance: ClassVar[SessionManager | None] = None  # 单例引用，使用 ClassVar 标注为类属性
    _sessions: ClassVar[dict[str, TradingSession]] = {}  # 所有会话存储在类级别，避免实例间不一致

    def __new__(cls):
        if cls._instance is None:
            # 使用 super() 简洁写法，避免 Ruff UP008
            cls._instance = super().__new__(cls)
            cls._sessions = {}
return cls._instance

            def create_session(self, **kwargs) -> TradingSession:
"""
Creates a new trading session and stores it.

Args:
**kwargs: Parameters to be passed to the TradingSession constructor.

Returns:
The newly created TradingSession object.
"""
return session

                        def get_session(self, session_id: str) -> TradingSession | None:
"""
Retrieves a trading session by its ID.

Args:
session_id: The ID of the session to retrieve.

Returns:
The TradingSession object if found, otherwise None.
"""
return self._sessions.get(session_id)

                                    def get_all_sessions(self) -> dict[str, TradingSession]:
"""Returns all active and completed sessions."""
return self._sessions
