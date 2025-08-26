import unittest
import uuid
from datetime import datetime
from core.session import TradingSession

class TestTradingSession(unittest.TestCase):

    def test_session_creation_with_defaults(self):
        """Test session creation with a generated UUID."""
        session = TradingSession()
        self.assertIsNotNone(session.session_id)
        self.assertTrue(session.session_id.startswith("session_"))
        self.assertIsInstance(session.start_time, datetime)
        self.assertEqual(session.status, "running")
        self.assertIsNone(session.end_time)
        self.assertEqual(session.parameters, {})
        self.assertEqual(session.results, {})

    def test_session_creation_with_custom_id_and_params(self):
        """Test session creation with a custom ID and parameters."""
        custom_id = "my_test_session_123"
        params = {"strategy": "test_strategy", "capital": 100000}
        session = TradingSession(session_id=custom_id, **params)
        self.assertEqual(session.session_id, custom_id)
        self.assertEqual(session.parameters, params)

    def test_session_completion(self):
        """Test marking a session as completed."""
        session = TradingSession()
        self.assertIsNone(session.end_time)
        self.assertEqual(session.status, "running")

        session.complete(success=True)
        self.assertIsNotNone(session.end_time)
        self.assertEqual(session.status, "completed")

    def test_session_failure(self):
        """Test marking a session as failed."""
        session = TradingSession()
        session.complete(success=False)
        self.assertEqual(session.status, "failed")

    def test_logging(self):
        """Test adding and retrieving log entries."""
        session = TradingSession()
        self.assertEqual(session.get_logs(), [])
        session.add_log("First log entry.")
        session.add_log("Second log entry.")
        logs = session.get_logs()
        self.assertEqual(len(logs), 2)
        self.assertTrue("First log entry." in logs[0])
        self.assertTrue("Second log entry." in logs[1])

    def test_serialization(self):
        """Test serializing the session to a dictionary."""
        params = {"param1": "value1"}
        session = TradingSession(**params)
        session.results = {"pnl": 1000}
        session.complete()
        session_dict = session.to_dict()

        self.assertEqual(session_dict["session_id"], session.session_id)
        self.assertEqual(session_dict["status"], "completed")
        self.assertEqual(session_dict["parameters"], params)
        self.assertEqual(session_dict["results"], {"pnl": 1000})
        self.assertIsNotNone(session_dict["start_time"])
        self.assertIsNotNone(session_dict["end_time"])

if __name__ == '__main__':
    unittest.main()