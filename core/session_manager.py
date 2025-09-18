from __future__ import annotations

from typing import ClassVar

from core.session import TradingSession


class SessionManager:
    """
    Manages the lifecycle of all trading sessions.

    This class is responsible for creating, storing, and retrieving trading sessions.
    It ensures that each session has a unique ID and can be accessed for logging,
    auditing, and result tracking.
    """

    _instance: ClassVar[SessionManager | None] = None
    _sessions: dict[str, TradingSession] = {}

    def __new__(cls) -> SessionManager:
        if cls._instance is None:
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
        session = TradingSession(**kwargs)
        self._sessions[session.session_id] = session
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


# 创建全局单例实例
session_manager = SessionManager()


def get_session_manager() -> SessionManager:
    """
    获取全局SessionManager实例的辅助函数

    Returns:
        全局SessionManager单例实例
    """
    return session_manager
