#!/usr/bin/env python3
"""
会话管理模块测试

测试TradingSession和SessionManager的核心功能，包括：
- 会话创建和生命周期管理
- 会话状态跟踪和日志记录
- 会话管理器的单例模式和会话存储
- 会话序列化和反序列化
"""

from datetime import datetime
from unittest.mock import patch

from core.session import TradingSession
from core.session_manager import SessionManager


class TestTradingSession:
    """测试TradingSession类"""

    def test_session_creation_with_default_id(self):
        """测试使用默认ID创建会话"""
        session = TradingSession()

        # 验证会话ID格式
        assert session.session_id.startswith("session_")
        assert len(session.session_id.split("_")) == 2

        # 验证初始状态
        assert session.status == "running"
        assert session.end_time is None
        assert isinstance(session.start_time, datetime)
        assert session.parameters == {}
        assert session.results == {}
        assert session.get_logs() == []

    def test_session_creation_with_custom_id(self):
        """测试使用自定义ID创建会话"""
        custom_id = "custom_session_123"
        session = TradingSession(session_id=custom_id)

        assert session.session_id == custom_id
        assert session.status == "running"

    def test_session_creation_with_parameters(self):
        """测试使用参数创建会话"""
        params = {
            "strategy": "test_strategy",
            "symbol": "AAPL",
            "start_date": "2023-01-01",
            "end_date": "2023-12-31",
        }
        session = TradingSession(**params)

        assert session.parameters == params
        assert session.parameters["strategy"] == "test_strategy"
        assert session.parameters["symbol"] == "AAPL"

    def test_session_complete_success(self):
        """测试成功完成会话"""
        session = TradingSession()

        # 完成会话
        session.complete(success=True)

        assert session.status == "completed"
        assert session.end_time is not None
        assert isinstance(session.end_time, datetime)
        assert session.end_time > session.start_time

    def test_session_complete_failure(self):
        """测试失败完成会话"""
        session = TradingSession()

        # 失败完成会话
        session.complete(success=False)

        assert session.status == "failed"
        assert session.end_time is not None
        assert isinstance(session.end_time, datetime)

    def test_session_add_log(self):
        """测试添加日志条目"""
        session = TradingSession()

        # 添加日志
        test_message = "Test log message"
        session.add_log(test_message)

        logs = session.get_logs()
        assert len(logs) == 1
        assert test_message in logs[0]
        assert datetime.now().isoformat()[:10] in logs[0]  # 检查日期部分

    def test_session_multiple_logs(self):
        """测试添加多个日志条目"""
        session = TradingSession()

        messages = ["Log 1", "Log 2", "Log 3"]
        for msg in messages:
            session.add_log(msg)

        logs = session.get_logs()
        assert len(logs) == 3

        for i, msg in enumerate(messages):
            assert msg in logs[i]

    def test_session_repr(self):
        """测试会话字符串表示"""
        session = TradingSession(session_id="test_session")

        repr_str = repr(session)
        assert "TradingSession" in repr_str
        assert "test_session" in repr_str
        assert "running" in repr_str
        assert session.start_time.isoformat() in repr_str

    def test_session_to_dict(self):
        """测试会话序列化为字典"""
        params = {"strategy": "test", "symbol": "AAPL"}
        session = TradingSession(session_id="test_session", **params)

        # 添加一些数据
        session.add_log("Test log")
        session.results["profit"] = 1000.0
        session.complete(success=True)

        session_dict = session.to_dict()

        # 验证字典结构
        assert session_dict["session_id"] == "test_session"
        assert session_dict["status"] == "completed"
        assert session_dict["parameters"] == params
        assert session_dict["results"]["profit"] == 1000.0
        assert len(session_dict["logs"]) == 1
        assert "Test log" in session_dict["logs"][0]

        # 验证时间字段
        assert isinstance(session_dict["start_time"], str)
        assert isinstance(session_dict["end_time"], str)

        # 验证时间格式（ISO格式）
        datetime.fromisoformat(session_dict["start_time"])
        datetime.fromisoformat(session_dict["end_time"])

    def test_session_to_dict_running_session(self):
        """测试运行中会话的序列化"""
        session = TradingSession()
        session_dict = session.to_dict()

        assert session_dict["status"] == "running"
        assert session_dict["end_time"] is None

    @patch("uuid.uuid4")
    def test_session_id_generation(self, mock_uuid):
        """测试会话ID生成机制"""
        mock_uuid.return_value = "12345678-1234-5678-9012-123456789012"

        session = TradingSession()

        assert session.session_id == "session_12345678-1234-5678-9012-123456789012"
        mock_uuid.assert_called_once()


class TestSessionManager:
    """测试SessionManager类"""

    def setup_method(self):
        """每个测试方法前的设置"""
        # 重置SessionManager单例
        SessionManager._instance = None
        SessionManager._sessions = {}

    def test_singleton_pattern(self):
        """测试单例模式"""
        manager1 = SessionManager()
        manager2 = SessionManager()

        assert manager1 is manager2
        assert id(manager1) == id(manager2)

    def test_create_session(self):
        """测试创建会话"""
        manager = SessionManager()

        session = manager.create_session(strategy="test_strategy")

        assert isinstance(session, TradingSession)
        assert session.parameters["strategy"] == "test_strategy"
        assert session.session_id in manager._sessions
        assert manager._sessions[session.session_id] is session

    def test_get_session_existing(self):
        """测试获取存在的会话"""
        manager = SessionManager()

        # 创建会话
        session = manager.create_session(test_param="test_value")
        session_id = session.session_id

        # 获取会话
        retrieved_session = manager.get_session(session_id)

        assert retrieved_session is session
        assert retrieved_session.session_id == session_id
        assert retrieved_session.parameters["test_param"] == "test_value"

    def test_get_session_nonexistent(self):
        """测试获取不存在的会话"""
        manager = SessionManager()

        result = manager.get_session("nonexistent_session_id")

        assert result is None

    def test_get_all_sessions_empty(self):
        """测试获取所有会话（空）"""
        manager = SessionManager()

        all_sessions = manager.get_all_sessions()

        assert isinstance(all_sessions, dict)
        assert len(all_sessions) == 0

    def test_get_all_sessions_multiple(self):
        """测试获取所有会话（多个）"""
        manager = SessionManager()

        # 创建多个会话
        session1 = manager.create_session(strategy="strategy1")
        session2 = manager.create_session(strategy="strategy2")
        session3 = manager.create_session(strategy="strategy3")

        all_sessions = manager.get_all_sessions()

        assert len(all_sessions) == 3
        assert session1.session_id in all_sessions
        assert session2.session_id in all_sessions
        assert session3.session_id in all_sessions
        assert all_sessions[session1.session_id] is session1
        assert all_sessions[session2.session_id] is session2
        assert all_sessions[session3.session_id] is session3

    def test_session_lifecycle_management(self):
        """测试会话生命周期管理"""
        manager = SessionManager()

        # 创建会话
        session = manager.create_session(strategy="lifecycle_test", symbol="AAPL")
        session_id = session.session_id

        # 验证会话在管理器中
        assert session_id in manager._sessions
        assert session.status == "running"

        # 添加日志和结果
        session.add_log("Strategy initialized")
        session.results["trades"] = 5

        # 完成会话
        session.complete(success=True)

        # 验证会话状态更新
        retrieved_session = manager.get_session(session_id)
        assert retrieved_session.status == "completed"
        assert len(retrieved_session.get_logs()) == 1
        assert retrieved_session.results["trades"] == 5

    def test_multiple_managers_share_sessions(self):
        """测试多个管理器实例共享会话数据"""
        manager1 = SessionManager()
        manager2 = SessionManager()

        # 在第一个管理器中创建会话
        session = manager1.create_session(test="shared_data")
        session_id = session.session_id

        # 在第二个管理器中获取会话
        retrieved_session = manager2.get_session(session_id)

        assert retrieved_session is session
        assert retrieved_session.parameters["test"] == "shared_data"

        # 验证两个管理器看到相同的会话集合
        assert manager1.get_all_sessions() == manager2.get_all_sessions()

    def test_session_manager_with_custom_session_id(self):
        """测试使用自定义会话ID的管理"""
        manager = SessionManager()

        custom_id = "custom_test_session_123"
        session = manager.create_session(session_id=custom_id, custom_param="test_value")

        assert session.session_id == custom_id
        assert manager.get_session(custom_id) is session
        assert custom_id in manager.get_all_sessions()


class TestSessionIntegration:
    """测试会话管理的集成功能"""

    def setup_method(self):
        """每个测试方法前的设置"""
        # 重置SessionManager单例
        SessionManager._instance = None
        SessionManager._sessions = {}

    def test_complete_session_workflow(self):
        """测试完整的会话工作流程"""
        manager = SessionManager()

        # 1. 创建会话
        session = manager.create_session(
            session_type="backtest",
            strategy="mean_reversion",
            symbol="AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        # 2. 模拟会话执行过程
        session.add_log("开始回测")
        session.add_log("加载历史数据")
        session.add_log("执行策略逻辑")

        # 3. 记录中间结果
        session.results["total_trades"] = 25
        session.results["winning_trades"] = 15
        session.results["losing_trades"] = 10

        session.add_log("计算绩效指标")

        # 4. 记录最终结果
        session.results["total_return"] = 0.15
        session.results["sharpe_ratio"] = 1.2
        session.results["max_drawdown"] = -0.08

        session.add_log("回测完成")

        # 5. 完成会话
        session.complete(success=True)

        # 6. 验证完整的会话数据
        final_session = manager.get_session(session.session_id)

        assert final_session.status == "completed"
        assert final_session.parameters["strategy"] == "mean_reversion"
        assert final_session.results["total_return"] == 0.15
        assert len(final_session.get_logs()) == 5

        # 7. 验证序列化
        session_dict = final_session.to_dict()
        assert session_dict["status"] == "completed"
        assert session_dict["results"]["sharpe_ratio"] == 1.2
        assert len(session_dict["logs"]) == 5

    def test_concurrent_sessions(self):
        """测试并发会话管理"""
        manager = SessionManager()

        # 创建多个并发会话
        sessions = []
        for i in range(5):
            session = manager.create_session(
                session_type="live_trading", strategy=f"strategy_{i}", account=f"account_{i}"
            )
            sessions.append(session)

        # 验证所有会话都被正确管理
        all_sessions = manager.get_all_sessions()
        assert len(all_sessions) == 5

        # 模拟不同会话的不同状态
        sessions[0].complete(success=True)  # 成功完成
        sessions[1].complete(success=False)  # 失败完成
        sessions[2].add_log("仍在运行")  # 仍在运行
        sessions[3].add_log("处理中")  # 仍在运行
        sessions[4].complete(success=True)  # 成功完成

        # 验证不同状态
        assert manager.get_session(sessions[0].session_id).status == "completed"
        assert manager.get_session(sessions[1].session_id).status == "failed"
        assert manager.get_session(sessions[2].session_id).status == "running"
        assert manager.get_session(sessions[3].session_id).status == "running"
        assert manager.get_session(sessions[4].session_id).status == "completed"

    def test_session_data_persistence(self):
        """测试会话数据持久性"""
        manager = SessionManager()

        # 创建会话并添加大量数据
        session = manager.create_session(test="persistence")

        # 添加多种类型的数据
        session.parameters.update(
            {
                "string_param": "test_string",
                "int_param": 42,
                "float_param": 3.14159,
                "list_param": [1, 2, 3, 4, 5],
                "dict_param": {"nested": "value"},
            }
        )

        session.results.update(
            {
                "performance_metrics": {"return": 0.25, "volatility": 0.15, "sharpe": 1.67},
                "trade_history": [
                    {"symbol": "AAPL", "action": "buy", "quantity": 100},
                    {"symbol": "AAPL", "action": "sell", "quantity": 100},
                ],
            }
        )

        # 添加多个日志条目
        for i in range(10):
            session.add_log(f"日志条目 {i}")

        # 验证数据完整性
        retrieved_session = manager.get_session(session.session_id)

        assert retrieved_session.parameters["string_param"] == "test_string"
        assert retrieved_session.parameters["int_param"] == 42
        assert retrieved_session.parameters["float_param"] == 3.14159
        assert retrieved_session.parameters["list_param"] == [1, 2, 3, 4, 5]
        assert retrieved_session.parameters["dict_param"]["nested"] == "value"

        assert retrieved_session.results["performance_metrics"]["sharpe"] == 1.67
        assert len(retrieved_session.results["trade_history"]) == 2
        assert len(retrieved_session.get_logs()) == 10

        # 验证序列化后的数据完整性
        session_dict = retrieved_session.to_dict()
        assert session_dict["parameters"]["dict_param"]["nested"] == "value"
        assert len(session_dict["logs"]) == 10
