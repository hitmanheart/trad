from typing import Dict, Optional

from core.session import TradingSession


class SessionManager:
    """
    Manages the lifecycle of all trading sessions.

    This class is responsible for creating, storing, and retrieving trading sessions.
    It ensures that each session has a unique ID and can be accessed for logging,
    auditing, and result tracking.
    """

    _instance = None
    _sessions: Dict[str, TradingSession] = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(SessionManager, cls).__new__(cls)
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

    def get_session(self, session_id: str) -> Optional[TradingSession]:
        """
        Retrieves a trading session by its ID.

        Args:
            session_id: The ID of the session to retrieve.

        Returns:
            The TradingSession object if found, otherwise None.
        """
        return self._sessions.get(session_id)

    def get_all_sessions(self) -> Dict[str, TradingSession]:
        """Returns all active and completed sessions."""
        return self._sessions


session_manager = SessionManager()
