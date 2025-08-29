import unittest

from core.session import TradingSession
from core.session_manager import SessionManager, session_manager


class TestSessionManager(unittest.TestCase):
    def setUp(self):
        """Reset the SessionManager singleton before each test."""
        SessionManager._instance = None
        SessionManager._sessions = {}

    def test_singleton_instance(self):
        """Test that SessionManager is a singleton."""
        sm1 = SessionManager()
        sm2 = SessionManager()
        self.assertIs(sm1, sm2)

    def test_create_session(self):
        """Test creating a new session."""
        self.assertEqual(len(session_manager.get_all_sessions()), 0)
        session = session_manager.create_session(strategy="test_strategy")
        self.assertIsInstance(session, TradingSession)
        self.assertEqual(len(session_manager.get_all_sessions()), 1)
        self.assertEqual(session.parameters["strategy"], "test_strategy")

    def test_get_session(self):
        """Test retrieving a session by its ID."""
        session = session_manager.create_session()
        retrieved_session = session_manager.get_session(session.session_id)
        self.assertIs(session, retrieved_session)

    def test_get_nonexistent_session(self):
        """Test retrieving a nonexistent session returns None."""
        retrieved_session = session_manager.get_session("nonexistent_id")
        self.assertIsNone(retrieved_session)

    def test_get_all_sessions(self):
        """Test retrieving all sessions."""
        session1 = session_manager.create_session(name="session1")
        session2 = session_manager.create_session(name="session2")
        all_sessions = session_manager.get_all_sessions()
        self.assertEqual(len(all_sessions), 2)
        self.assertIn(session1.session_id, all_sessions)
        self.assertIn(session2.session_id, all_sessions)


if __name__ == "__main__":
    unittest.main()
