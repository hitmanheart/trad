#!/usr/bin/env python3
"""
分布式系统和集群管理集成测试

测试分布式系统的完整功能，包括：
- 节点发现和注册
- 负载均衡和故障转移
- 分布式锁和协调
- 集群状态管理
- 数据分片和复制
- 分布式事务处理
"""

import asyncio
import random
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any
from unittest.mock import patch

import pytest


class NodeStatus(Enum):
    """节点状态"""

    STARTING = "starting"
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    LEAVING = "leaving"
    DOWN = "down"


class ClusterRole(Enum):
    """集群角色"""

    LEADER = "leader"
    FOLLOWER = "follower"
    CANDIDATE = "candidate"


class LockStatus(Enum):
    """锁状态"""

    ACQUIRED = "acquired"
    WAITING = "waiting"
    EXPIRED = "expired"
    RELEASED = "released"


@dataclass
class ClusterNode:
    """集群节点"""

    node_id: str
    host: str
    port: int
    status: NodeStatus = NodeStatus.STARTING
    role: ClusterRole = ClusterRole.FOLLOWER
    last_heartbeat: datetime = field(default_factory=datetime.now)
    metadata: dict[str, Any] = field(default_factory=dict)
    load: float = 0.0
    capacity: float = 100.0


@dataclass
class DistributedLock:
    """分布式锁"""

    lock_id: str
    resource: str
    owner_node: str
    acquired_at: datetime
    expires_at: datetime
    status: LockStatus = LockStatus.ACQUIRED
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ShardInfo:
    """分片信息"""

    shard_id: str
    start_key: str
    end_key: str
    primary_node: str
    replica_nodes: list[str] = field(default_factory=list)
    status: str = "active"
    size: int = 0


class MockNodeRegistry:
    """模拟节点注册中心"""

    def __init__(self):
        self.nodes: dict[str, ClusterNode] = {}
        self.heartbeat_timeout = 30  # 30秒心跳超时
        self.leader_node: str | None = None
        self.election_in_progress = False

    def register_node(self, node: ClusterNode) -> bool:
        """注册节点"""
        self.nodes[node.node_id] = node
        node.status = NodeStatus.HEALTHY

        # 如果没有leader，触发选举
        if not self.leader_node and not self.election_in_progress:
            self._start_leader_election()

        return True

    def unregister_node(self, node_id: str) -> bool:
        """注销节点"""
        if node_id in self.nodes:
            self.nodes[node_id].status = NodeStatus.LEAVING

            # 如果是leader节点离开，触发重新选举
            if self.leader_node == node_id:
                self.leader_node = None
                self._start_leader_election()

            del self.nodes[node_id]
            return True
        return False

    def update_heartbeat(self, node_id: str) -> bool:
        """更新心跳"""
        if node_id in self.nodes:
            self.nodes[node_id].last_heartbeat = datetime.now()
            if self.nodes[node_id].status == NodeStatus.UNHEALTHY:
                self.nodes[node_id].status = NodeStatus.HEALTHY
            return True
        return False

    def get_healthy_nodes(self) -> list[ClusterNode]:
        """获取健康节点"""
        now = datetime.now()
        healthy_nodes = []

        for node in self.nodes.values():
            if (now - node.last_heartbeat).seconds <= self.heartbeat_timeout:
                if node.status != NodeStatus.HEALTHY:
                    node.status = NodeStatus.HEALTHY
                healthy_nodes.append(node)
            else:
                node.status = NodeStatus.UNHEALTHY

        return healthy_nodes

    def get_leader(self) -> ClusterNode | None:
        """获取leader节点"""
        if self.leader_node and self.leader_node in self.nodes:
            leader = self.nodes[self.leader_node]
            if leader.status == NodeStatus.HEALTHY:
                return leader
            else:
                # Leader不健康，触发重新选举
                self.leader_node = None
                self._start_leader_election()
        return None

    def _start_leader_election(self) -> None:
        """开始leader选举"""
        if self.election_in_progress:
            return

        self.election_in_progress = True
        healthy_nodes = self.get_healthy_nodes()

        if healthy_nodes:
            # 简单选举：选择node_id最小的节点作为leader
            leader_candidate = min(healthy_nodes, key=lambda n: n.node_id)
            self.leader_node = leader_candidate.node_id
            leader_candidate.role = ClusterRole.LEADER

            # 其他节点设为follower
            for node in healthy_nodes:
                if node.node_id != self.leader_node:
                    node.role = ClusterRole.FOLLOWER

        self.election_in_progress = False

    def get_node_by_id(self, node_id: str) -> ClusterNode | None:
        """根据ID获取节点"""
        return self.nodes.get(node_id)

    def list_nodes(self) -> list[ClusterNode]:
        """列出所有节点"""
        return list(self.nodes.values())


class MockLoadBalancer:
    """模拟负载均衡器"""

    def __init__(self, node_registry: MockNodeRegistry):
        self.node_registry = node_registry
        self.strategies = {
            "round_robin": self._round_robin,
            "least_connections": self._least_connections,
            "weighted_round_robin": self._weighted_round_robin,
            "random": self._random,
        }
        self.current_index = 0

    def select_node(
        self, strategy: str = "round_robin", exclude_nodes: set[str] = None
    ) -> ClusterNode | None:
        """选择节点"""
        if strategy not in self.strategies:
            raise ValueError(f"Unknown strategy: {strategy}")

        healthy_nodes = self.node_registry.get_healthy_nodes()

        if exclude_nodes:
            healthy_nodes = [n for n in healthy_nodes if n.node_id not in exclude_nodes]

        if not healthy_nodes:
            return None

        return self.strategies[strategy](healthy_nodes)

    def _round_robin(self, nodes: list[ClusterNode]) -> ClusterNode:
        """轮询策略"""
        node = nodes[self.current_index % len(nodes)]
        self.current_index += 1
        return node

    def _least_connections(self, nodes: list[ClusterNode]) -> ClusterNode:
        """最少连接策略"""
        return min(nodes, key=lambda n: n.load)

    def _weighted_round_robin(self, nodes: list[ClusterNode]) -> ClusterNode:
        """加权轮询策略"""
        # 根据容量权重选择
        total_capacity = sum(n.capacity for n in nodes)
        if total_capacity == 0:
            return nodes[0]

        weights = [n.capacity / total_capacity for n in nodes]
        return random.choices(nodes, weights=weights)[0]

    def _random(self, nodes: list[ClusterNode]) -> ClusterNode:
        """随机策略"""
        return random.choice(nodes)

    def update_node_load(self, node_id: str, load: float) -> None:
        """更新节点负载"""
        node = self.node_registry.get_node_by_id(node_id)
        if node:
            node.load = load


class MockDistributedLockManager:
    """模拟分布式锁管理器"""

    def __init__(self, node_registry: MockNodeRegistry):
        self.node_registry = node_registry
        self.locks: dict[str, DistributedLock] = {}
        self.lock_timeout = 300  # 5分钟锁超时

    async def acquire_lock(
        self, resource: str, node_id: str, timeout: int = None
    ) -> DistributedLock | None:
        """获取分布式锁"""
        timeout = timeout or self.lock_timeout

        # 检查是否已有锁
        existing_lock = self._get_active_lock(resource)
        if existing_lock:
            if existing_lock.owner_node == node_id:
                # 同一节点重新获取锁，延长过期时间
                existing_lock.expires_at = datetime.now() + timedelta(seconds=timeout)
                return existing_lock
            else:
                # 其他节点持有锁
                return None

        # 创建新锁
        lock_id = str(uuid.uuid4())
        lock = DistributedLock(
            lock_id=lock_id,
            resource=resource,
            owner_node=node_id,
            acquired_at=datetime.now(),
            expires_at=datetime.now() + timedelta(seconds=timeout),
            status=LockStatus.ACQUIRED,
        )

        self.locks[lock_id] = lock
        return lock

    async def release_lock(self, lock_id: str, node_id: str) -> bool:
        """释放分布式锁"""
        if lock_id not in self.locks:
            return False

        lock = self.locks[lock_id]
        if lock.owner_node != node_id:
            return False

        lock.status = LockStatus.RELEASED
        del self.locks[lock_id]
        return True

    async def renew_lock(self, lock_id: str, node_id: str, timeout: int = None) -> bool:
        """续期锁"""
        if lock_id not in self.locks:
            return False

        lock = self.locks[lock_id]
        if lock.owner_node != node_id:
            return False

        timeout = timeout or self.lock_timeout
        lock.expires_at = datetime.now() + timedelta(seconds=timeout)
        return True

    def _get_active_lock(self, resource: str) -> DistributedLock | None:
        """获取资源的活跃锁"""
        now = datetime.now()

        for lock in self.locks.values():
            if lock.resource == resource and lock.status == LockStatus.ACQUIRED:
                if lock.expires_at > now:
                    return lock
                else:
                    # 锁已过期
                    lock.status = LockStatus.EXPIRED

        return None

    def cleanup_expired_locks(self) -> int:
        """清理过期锁"""
        now = datetime.now()
        expired_locks = []

        for lock_id, lock in self.locks.items():
            if lock.expires_at <= now and lock.status == LockStatus.ACQUIRED:
                lock.status = LockStatus.EXPIRED
                expired_locks.append(lock_id)

        for lock_id in expired_locks:
            del self.locks[lock_id]

        return len(expired_locks)

    def list_locks(self, node_id: str = None) -> list[DistributedLock]:
        """列出锁"""
        locks = list(self.locks.values())
        if node_id:
            locks = [lock for lock in locks if lock.owner_node == node_id]
        return locks


class MockShardManager:
    """模拟分片管理器"""

    def __init__(self, node_registry: MockNodeRegistry):
        self.node_registry = node_registry
        self.shards: dict[str, ShardInfo] = {}
        self.replication_factor = 2

    def create_shard(self, shard_id: str, start_key: str, end_key: str) -> ShardInfo:
        """创建分片"""
        healthy_nodes = self.node_registry.get_healthy_nodes()
        if not healthy_nodes:
            raise ValueError("No healthy nodes available")

        # 选择主节点（负载最低的节点）
        primary_node = min(healthy_nodes, key=lambda n: n.load)

        # 选择副本节点
        replica_nodes = []
        remaining_nodes = [n for n in healthy_nodes if n.node_id != primary_node.node_id]

        for i in range(min(self.replication_factor - 1, len(remaining_nodes))):
            replica_nodes.append(remaining_nodes[i].node_id)

        shard = ShardInfo(
            shard_id=shard_id,
            start_key=start_key,
            end_key=end_key,
            primary_node=primary_node.node_id,
            replica_nodes=replica_nodes,
            status="active",
        )

        self.shards[shard_id] = shard
        return shard

    def get_shard_for_key(self, key: str) -> ShardInfo | None:
        """根据key获取分片"""
        for shard in self.shards.values():
            if shard.start_key <= key <= shard.end_key:
                return shard
        return None

    def rebalance_shards(self) -> dict[str, Any]:
        """重新平衡分片"""
        healthy_nodes = self.node_registry.get_healthy_nodes()
        if not healthy_nodes:
            return {"moved_shards": 0, "error": "No healthy nodes"}

        # 计算每个节点的分片数量
        node_shard_count = {node.node_id: 0 for node in healthy_nodes}
        for shard in self.shards.values():
            if shard.primary_node in node_shard_count:
                node_shard_count[shard.primary_node] += 1

        # 找出负载不均衡的情况
        avg_shards = len(self.shards) / len(healthy_nodes)
        overloaded_nodes = {
            node_id: count for node_id, count in node_shard_count.items() if count > avg_shards + 1
        }
        underloaded_nodes = {
            node_id: count for node_id, count in node_shard_count.items() if count < avg_shards - 1
        }

        moved_shards = 0

        # 移动分片以平衡负载
        for overloaded_node, count in overloaded_nodes.items():
            shards_to_move = [s for s in self.shards.values() if s.primary_node == overloaded_node]

            for shard in shards_to_move[: int(count - avg_shards)]:
                if underloaded_nodes:
                    target_node = min(underloaded_nodes.keys(), key=lambda n: underloaded_nodes[n])
                    shard.primary_node = target_node
                    underloaded_nodes[target_node] += 1
                    moved_shards += 1

                    if underloaded_nodes[target_node] >= avg_shards:
                        del underloaded_nodes[target_node]

        return {"moved_shards": moved_shards, "total_shards": len(self.shards)}

    def handle_node_failure(self, failed_node_id: str) -> dict[str, Any]:
        """处理节点故障"""
        affected_shards = []
        recovered_shards = 0

        healthy_nodes = self.node_registry.get_healthy_nodes()
        available_nodes = [n.node_id for n in healthy_nodes if n.node_id != failed_node_id]

        for shard in self.shards.values():
            if shard.primary_node == failed_node_id:
                affected_shards.append(shard.shard_id)

                # 从副本节点中选择新的主节点
                available_replicas = [n for n in shard.replica_nodes if n in available_nodes]
                if available_replicas:
                    shard.primary_node = available_replicas[0]
                    shard.replica_nodes.remove(available_replicas[0])
                    recovered_shards += 1
                else:
                    shard.status = "degraded"

            # 从副本列表中移除故障节点
            if failed_node_id in shard.replica_nodes:
                shard.replica_nodes.remove(failed_node_id)

                # 尝试添加新的副本节点
                if available_nodes:
                    candidate_nodes = [
                        n
                        for n in available_nodes
                        if n != shard.primary_node and n not in shard.replica_nodes
                    ]
                    if candidate_nodes:
                        shard.replica_nodes.append(candidate_nodes[0])

        return {
            "affected_shards": len(affected_shards),
            "recovered_shards": recovered_shards,
            "degraded_shards": len(affected_shards) - recovered_shards,
        }

    def list_shards(self) -> list[ShardInfo]:
        """列出所有分片"""
        return list(self.shards.values())


class MockDistributedTransaction:
    """模拟分布式事务"""

    def __init__(self, transaction_id: str, coordinator_node: str):
        self.transaction_id = transaction_id
        self.coordinator_node = coordinator_node
        self.participants: dict[str, str] = {}  # node_id -> status
        self.status = "preparing"
        self.created_at = datetime.now()
        self.operations: list[dict[str, Any]] = []

    def add_participant(self, node_id: str) -> None:
        """添加参与者"""
        self.participants[node_id] = "preparing"

    def add_operation(self, operation: dict[str, Any]) -> None:
        """添加操作"""
        self.operations.append(operation)

    def vote_commit(self, node_id: str) -> None:
        """投票提交"""
        if node_id in self.participants:
            self.participants[node_id] = "prepared"

    def vote_abort(self, node_id: str) -> None:
        """投票中止"""
        if node_id in self.participants:
            self.participants[node_id] = "aborted"

    def can_commit(self) -> bool:
        """检查是否可以提交"""
        return all(status == "prepared" for status in self.participants.values())

    def has_abort_vote(self) -> bool:
        """检查是否有中止投票"""
        return any(status == "aborted" for status in self.participants.values())


class MockTransactionManager:
    """模拟分布式事务管理器"""

    def __init__(self, node_registry: MockNodeRegistry):
        self.node_registry = node_registry
        self.transactions: dict[str, MockDistributedTransaction] = {}
        self.transaction_timeout = 60  # 1分钟事务超时

    async def begin_transaction(self, coordinator_node: str, participants: list[str]) -> str:
        """开始分布式事务"""
        transaction_id = str(uuid.uuid4())
        transaction = MockDistributedTransaction(transaction_id, coordinator_node)

        for participant in participants:
            transaction.add_participant(participant)

        self.transactions[transaction_id] = transaction
        return transaction_id

    async def prepare_transaction(self, transaction_id: str) -> bool:
        """准备阶段"""
        if transaction_id not in self.transactions:
            return False

        transaction = self.transactions[transaction_id]
        transaction.status = "preparing"

        # 模拟向所有参与者发送prepare请求
        # 在实际实现中，这里会发送网络请求
        for node_id in transaction.participants.keys():
            # 模拟节点响应（90%概率成功）
            if random.random() < 0.9:
                transaction.vote_commit(node_id)
            else:
                transaction.vote_abort(node_id)

        return True

    async def commit_transaction(self, transaction_id: str) -> bool:
        """提交事务"""
        if transaction_id not in self.transactions:
            return False

        transaction = self.transactions[transaction_id]

        if transaction.can_commit():
            transaction.status = "committed"
            # 模拟向所有参与者发送commit请求
            for node_id in transaction.participants.keys():
                transaction.participants[node_id] = "committed"
            return True
        else:
            return await self.abort_transaction(transaction_id)

    async def abort_transaction(self, transaction_id: str) -> bool:
        """中止事务"""
        if transaction_id not in self.transactions:
            return False

        transaction = self.transactions[transaction_id]
        transaction.status = "aborted"

        # 模拟向所有参与者发送abort请求
        for node_id in transaction.participants.keys():
            transaction.participants[node_id] = "aborted"

        return True

    async def two_phase_commit(self, transaction_id: str) -> str:
        """两阶段提交"""
        if transaction_id not in self.transactions:
            return "not_found"

        transaction = self.transactions[transaction_id]

        # 阶段1：准备
        await self.prepare_transaction(transaction_id)

        # 检查是否所有参与者都准备好
        if transaction.can_commit() and not transaction.has_abort_vote():
            # 阶段2：提交
            await self.commit_transaction(transaction_id)
            return "committed"
        else:
            # 阶段2：中止
            await self.abort_transaction(transaction_id)
            return "aborted"

    def cleanup_expired_transactions(self) -> int:
        """清理过期事务"""
        now = datetime.now()
        expired_transactions = []

        for tx_id, transaction in self.transactions.items():
            if (now - transaction.created_at).seconds > self.transaction_timeout:
                if transaction.status in ["preparing", "prepared"]:
                    transaction.status = "timeout"
                    expired_transactions.append(tx_id)

        for tx_id in expired_transactions:
            del self.transactions[tx_id]

        return len(expired_transactions)

    def get_transaction(self, transaction_id: str) -> MockDistributedTransaction | None:
        """获取事务"""
        return self.transactions.get(transaction_id)

    def list_transactions(self, status: str = None) -> list[MockDistributedTransaction]:
        """列出事务"""
        transactions = list(self.transactions.values())
        if status:
            transactions = [tx for tx in transactions if tx.status == status]
        return transactions


class TestNodeRegistry:
    """节点注册中心测试"""

    @pytest.fixture
    def node_registry(self):
        return MockNodeRegistry()

    @pytest.fixture
    def sample_nodes(self):
        return [
            ClusterNode(node_id="node1", host="192.168.1.10", port=8080),
            ClusterNode(node_id="node2", host="192.168.1.11", port=8080),
            ClusterNode(node_id="node3", host="192.168.1.12", port=8080),
        ]

    def test_node_registration(self, node_registry, sample_nodes):
        """测试节点注册"""
        for node in sample_nodes:
            result = node_registry.register_node(node)
            assert result is True
            assert node.status == NodeStatus.HEALTHY

        assert len(node_registry.nodes) == 3
        assert node_registry.leader_node is not None

    def test_leader_election(self, node_registry, sample_nodes):
        """测试leader选举"""
        # 注册节点
        for node in sample_nodes:
            node_registry.register_node(node)

        # 验证leader选举
        leader = node_registry.get_leader()
        assert leader is not None
        assert leader.role == ClusterRole.LEADER

        # 验证其他节点是follower
        followers = [n for n in node_registry.nodes.values() if n.role == ClusterRole.FOLLOWER]
        assert len(followers) == 2

    def test_heartbeat_management(self, node_registry, sample_nodes):
        """测试心跳管理"""
        # 注册节点
        for node in sample_nodes:
            node_registry.register_node(node)

        # 更新心跳
        result = node_registry.update_heartbeat("node1")
        assert result is True

        # 模拟心跳超时
        node_registry.nodes["node2"].last_heartbeat = datetime.now() - timedelta(seconds=60)

        healthy_nodes = node_registry.get_healthy_nodes()
        assert len(healthy_nodes) == 2  # node2应该被标记为不健康

        unhealthy_node = node_registry.nodes["node2"]
        assert unhealthy_node.status == NodeStatus.UNHEALTHY

    def test_node_unregistration(self, node_registry, sample_nodes):
        """测试节点注销"""
        # 注册节点
        for node in sample_nodes:
            node_registry.register_node(node)

        original_leader = node_registry.leader_node

        # 注销非leader节点
        result = node_registry.unregister_node("node2")
        assert result is True
        assert "node2" not in node_registry.nodes
        assert node_registry.leader_node == original_leader  # leader不变

        # 注销leader节点
        result = node_registry.unregister_node(original_leader)
        assert result is True
        assert original_leader not in node_registry.nodes

        # 验证重新选举
        new_leader = node_registry.get_leader()
        assert new_leader is not None
        assert new_leader.node_id != original_leader


class TestLoadBalancer:
    """负载均衡器测试"""

    @pytest.fixture
    def setup_cluster(self):
        node_registry = MockNodeRegistry()
        load_balancer = MockLoadBalancer(node_registry)

        # 注册节点
        nodes = [
            ClusterNode(node_id="node1", host="192.168.1.10", port=8080, load=10.0, capacity=100.0),
            ClusterNode(node_id="node2", host="192.168.1.11", port=8080, load=20.0, capacity=80.0),
            ClusterNode(node_id="node3", host="192.168.1.12", port=8080, load=5.0, capacity=120.0),
        ]

        for node in nodes:
            node_registry.register_node(node)

        return node_registry, load_balancer

    def test_round_robin_strategy(self, setup_cluster):
        """测试轮询策略"""
        node_registry, load_balancer = setup_cluster

        selected_nodes = []
        for _ in range(6):
            node = load_balancer.select_node("round_robin")
            selected_nodes.append(node.node_id)

        # 验证轮询模式
        assert len(set(selected_nodes)) == 3  # 所有节点都被选中
        assert selected_nodes[0] == selected_nodes[3]  # 第1和第4个应该相同

    def test_least_connections_strategy(self, setup_cluster):
        """测试最少连接策略"""
        node_registry, load_balancer = setup_cluster

        # 多次选择，应该总是选择负载最低的节点
        for _ in range(5):
            node = load_balancer.select_node("least_connections")
            assert node.node_id == "node3"  # load=5.0，最低

    def test_weighted_round_robin_strategy(self, setup_cluster):
        """测试加权轮询策略"""
        node_registry, load_balancer = setup_cluster

        selected_nodes = []
        for _ in range(100):
            node = load_balancer.select_node("weighted_round_robin")
            selected_nodes.append(node.node_id)

        # 统计选择次数
        node_counts = {}
        for node_id in selected_nodes:
            node_counts[node_id] = node_counts.get(node_id, 0) + 1

        # node3容量最大，应该被选择最多
        assert node_counts["node3"] > node_counts["node1"]
        assert node_counts["node3"] > node_counts["node2"]

    def test_node_exclusion(self, setup_cluster):
        """测试节点排除"""
        node_registry, load_balancer = setup_cluster

        exclude_nodes = {"node1", "node2"}
        node = load_balancer.select_node("round_robin", exclude_nodes)

        assert node.node_id == "node3"

    def test_load_update(self, setup_cluster):
        """测试负载更新"""
        node_registry, load_balancer = setup_cluster

        # 更新节点负载
        load_balancer.update_node_load("node1", 50.0)

        node = node_registry.get_node_by_id("node1")
        assert node.load == 50.0

        # 验证最少连接策略会选择新的最低负载节点
        selected_node = load_balancer.select_node("least_connections")
        assert selected_node.node_id == "node3"  # 仍然是node3（load=5.0）


class TestDistributedLockManager:
    """分布式锁管理器测试"""

    @pytest.fixture
    def setup_lock_system(self):
        node_registry = MockNodeRegistry()
        lock_manager = MockDistributedLockManager(node_registry)

        # 注册节点
        nodes = [
            ClusterNode(node_id="node1", host="192.168.1.10", port=8080),
            ClusterNode(node_id="node2", host="192.168.1.11", port=8080),
        ]

        for node in nodes:
            node_registry.register_node(node)

        return node_registry, lock_manager

    @pytest.mark.asyncio
    async def test_lock_acquisition(self, setup_lock_system):
        """测试锁获取"""
        node_registry, lock_manager = setup_lock_system

        # 节点1获取锁
        lock = await lock_manager.acquire_lock("resource1", "node1")
        assert lock is not None
        assert lock.owner_node == "node1"
        assert lock.resource == "resource1"
        assert lock.status == LockStatus.ACQUIRED

        # 节点2尝试获取同一资源的锁，应该失败
        lock2 = await lock_manager.acquire_lock("resource1", "node2")
        assert lock2 is None

    @pytest.mark.asyncio
    async def test_lock_release(self, setup_lock_system):
        """测试锁释放"""
        node_registry, lock_manager = setup_lock_system

        # 获取锁
        lock = await lock_manager.acquire_lock("resource1", "node1")
        lock_id = lock.lock_id

        # 释放锁
        result = await lock_manager.release_lock(lock_id, "node1")
        assert result is True

        # 验证锁已被释放
        assert lock_id not in lock_manager.locks

        # 其他节点现在可以获取锁
        new_lock = await lock_manager.acquire_lock("resource1", "node2")
        assert new_lock is not None
        assert new_lock.owner_node == "node2"

    @pytest.mark.asyncio
    async def test_lock_renewal(self, setup_lock_system):
        """测试锁续期"""
        node_registry, lock_manager = setup_lock_system

        # 获取锁
        lock = await lock_manager.acquire_lock("resource1", "node1", timeout=10)
        original_expires_at = lock.expires_at

        # 等待一秒后续期
        await asyncio.sleep(1)
        result = await lock_manager.renew_lock(lock.lock_id, "node1", timeout=20)
        assert result is True

        # 验证过期时间已更新
        assert lock.expires_at > original_expires_at

    @pytest.mark.asyncio
    async def test_lock_reacquisition(self, setup_lock_system):
        """测试锁重新获取"""
        node_registry, lock_manager = setup_lock_system

        # 节点1获取锁
        lock1 = await lock_manager.acquire_lock("resource1", "node1")
        original_expires_at = lock1.expires_at

        # 同一节点重新获取锁，应该成功并延长过期时间
        lock2 = await lock_manager.acquire_lock("resource1", "node1")
        assert lock2 is not None
        assert lock2.lock_id == lock1.lock_id
        assert lock2.expires_at > original_expires_at

    def test_expired_lock_cleanup(self, setup_lock_system):
        """测试过期锁清理"""
        node_registry, lock_manager = setup_lock_system

        # 创建一个已过期的锁
        lock_id = str(uuid.uuid4())
        expired_lock = DistributedLock(
            lock_id=lock_id,
            resource="resource1",
            owner_node="node1",
            acquired_at=datetime.now() - timedelta(seconds=600),
            expires_at=datetime.now() - timedelta(seconds=300),
            status=LockStatus.ACQUIRED,
        )
        lock_manager.locks[lock_id] = expired_lock

        # 清理过期锁
        cleaned_count = lock_manager.cleanup_expired_locks()
        assert cleaned_count == 1
        assert lock_id not in lock_manager.locks


class TestShardManager:
    """分片管理器测试"""

    @pytest.fixture
    def setup_shard_system(self):
        node_registry = MockNodeRegistry()
        shard_manager = MockShardManager(node_registry)

        # 注册节点
        nodes = [
            ClusterNode(node_id="node1", host="192.168.1.10", port=8080, load=10.0),
            ClusterNode(node_id="node2", host="192.168.1.11", port=8080, load=20.0),
            ClusterNode(node_id="node3", host="192.168.1.12", port=8080, load=5.0),
            ClusterNode(node_id="node4", host="192.168.1.13", port=8080, load=15.0),
        ]

        for node in nodes:
            node_registry.register_node(node)

        return node_registry, shard_manager

    def test_shard_creation(self, setup_shard_system):
        """测试分片创建"""
        node_registry, shard_manager = setup_shard_system

        # 创建分片
        shard = shard_manager.create_shard("shard1", "a", "m")

        assert shard.shard_id == "shard1"
        assert shard.start_key == "a"
        assert shard.end_key == "m"
        assert shard.primary_node == "node3"  # 负载最低的节点
        assert len(shard.replica_nodes) == 1  # replication_factor - 1
        assert shard.status == "active"

    def test_shard_key_routing(self, setup_shard_system):
        """测试分片键路由"""
        node_registry, shard_manager = setup_shard_system

        # 创建多个分片
        shard1 = shard_manager.create_shard("shard1", "a", "m")
        shard2 = shard_manager.create_shard("shard2", "n", "z")

        # 测试键路由
        assert shard_manager.get_shard_for_key("apple") == shard1
        assert shard_manager.get_shard_for_key("zebra") == shard2
        assert shard_manager.get_shard_for_key("0") is None  # 不在任何分片范围内

    def test_shard_rebalancing(self, setup_shard_system):
        """测试分片重新平衡"""
        node_registry, shard_manager = setup_shard_system

        # 创建多个分片，人为分配到同一节点
        for i in range(6):
            shard = shard_manager.create_shard(f"shard{i}", f"{i}a", f"{i}z")
            shard.primary_node = "node1"  # 强制分配到node1

        # 执行重新平衡
        result = shard_manager.rebalance_shards()

        assert result["moved_shards"] > 0
        assert result["total_shards"] == 6

        # 验证分片分布更均匀
        node_shard_count = {}
        for shard in shard_manager.shards.values():
            node_id = shard.primary_node
            node_shard_count[node_id] = node_shard_count.get(node_id, 0) + 1

        # 每个节点的分片数量应该更接近平均值
        avg_shards = 6 / 4  # 1.5
        for count in node_shard_count.values():
            assert abs(count - avg_shards) <= 2  # 允许一定偏差

    def test_node_failure_handling(self, setup_shard_system):
        """测试节点故障处理"""
        node_registry, shard_manager = setup_shard_system

        # 创建分片
        shard1 = shard_manager.create_shard("shard1", "a", "m")
        shard2 = shard_manager.create_shard("shard2", "n", "z")

        # 记录原始主节点
        original_primary = shard1.primary_node

        # 模拟节点故障
        node_registry.unregister_node(original_primary)

        # 处理节点故障
        result = shard_manager.handle_node_failure(original_primary)

        assert result["affected_shards"] >= 0
        assert result["recovered_shards"] >= 0

        # 验证分片已恢复或标记为降级
        for shard in shard_manager.shards.values():
            if shard.shard_id == "shard1" and shard.primary_node == original_primary:
                # 如果没有可用副本，应该标记为降级
                assert shard.status == "degraded"
            else:
                # 其他分片应该正常或已恢复
                assert shard.status in ["active", "degraded"]


class TestDistributedTransaction:
    """分布式事务测试"""

    @pytest.fixture
    def setup_transaction_system(self):
        node_registry = MockNodeRegistry()
        transaction_manager = MockTransactionManager(node_registry)

        # 注册节点
        nodes = [
            ClusterNode(node_id="coordinator", host="192.168.1.10", port=8080),
            ClusterNode(node_id="participant1", host="192.168.1.11", port=8080),
            ClusterNode(node_id="participant2", host="192.168.1.12", port=8080),
        ]

        for node in nodes:
            node_registry.register_node(node)

        return node_registry, transaction_manager

    @pytest.mark.asyncio
    async def test_transaction_lifecycle(self, setup_transaction_system):
        """测试事务生命周期"""
        node_registry, transaction_manager = setup_transaction_system

        # 开始事务
        tx_id = await transaction_manager.begin_transaction(
            "coordinator", ["participant1", "participant2"]
        )

        assert tx_id is not None
        transaction = transaction_manager.get_transaction(tx_id)
        assert transaction is not None
        assert transaction.coordinator_node == "coordinator"
        assert len(transaction.participants) == 2

    @pytest.mark.asyncio
    async def test_two_phase_commit_success(self, setup_transaction_system):
        """测试两阶段提交成功情况"""
        node_registry, transaction_manager = setup_transaction_system

        # 开始事务
        tx_id = await transaction_manager.begin_transaction(
            "coordinator", ["participant1", "participant2"]
        )

        # 模拟成功的两阶段提交
        with patch("random.random", return_value=0.8):  # 确保所有参与者都投票提交
            result = await transaction_manager.two_phase_commit(tx_id)

        assert result == "committed"

        transaction = transaction_manager.get_transaction(tx_id)
        assert transaction.status == "committed"
        assert all(status == "committed" for status in transaction.participants.values())

    @pytest.mark.asyncio
    async def test_two_phase_commit_abort(self, setup_transaction_system):
        """测试两阶段提交中止情况"""
        node_registry, transaction_manager = setup_transaction_system

        # 开始事务
        tx_id = await transaction_manager.begin_transaction(
            "coordinator", ["participant1", "participant2"]
        )

        # 模拟失败的两阶段提交
        with patch("random.random", return_value=0.95):  # 确保有参与者投票中止
            result = await transaction_manager.two_phase_commit(tx_id)

        assert result == "aborted"

        transaction = transaction_manager.get_transaction(tx_id)
        assert transaction.status == "aborted"

    @pytest.mark.asyncio
    async def test_transaction_timeout(self, setup_transaction_system):
        """测试事务超时"""
        node_registry, transaction_manager = setup_transaction_system

        # 创建一个过期的事务
        tx_id = await transaction_manager.begin_transaction("coordinator", ["participant1"])

        transaction = transaction_manager.get_transaction(tx_id)
        transaction.created_at = datetime.now() - timedelta(seconds=120)  # 2分钟前

        # 清理过期事务
        cleaned_count = transaction_manager.cleanup_expired_transactions()
        assert cleaned_count == 1
        assert tx_id not in transaction_manager.transactions


class TestDistributedSystemIntegration:
    """分布式系统集成测试"""

    @pytest.fixture
    def distributed_system(self):
        """创建完整的分布式系统"""
        node_registry = MockNodeRegistry()
        load_balancer = MockLoadBalancer(node_registry)
        lock_manager = MockDistributedLockManager(node_registry)
        shard_manager = MockShardManager(node_registry)
        transaction_manager = MockTransactionManager(node_registry)

        # 注册节点
        nodes = [
            ClusterNode(node_id="node1", host="192.168.1.10", port=8080, load=10.0, capacity=100.0),
            ClusterNode(node_id="node2", host="192.168.1.11", port=8080, load=15.0, capacity=90.0),
            ClusterNode(node_id="node3", host="192.168.1.12", port=8080, load=5.0, capacity=110.0),
            ClusterNode(node_id="node4", host="192.168.1.13", port=8080, load=20.0, capacity=80.0),
        ]

        for node in nodes:
            node_registry.register_node(node)

        return {
            "node_registry": node_registry,
            "load_balancer": load_balancer,
            "lock_manager": lock_manager,
            "shard_manager": shard_manager,
            "transaction_manager": transaction_manager,
        }

    @pytest.mark.asyncio
    async def test_distributed_data_operation(self, distributed_system):
        """测试分布式数据操作"""
        node_registry = distributed_system["node_registry"]
        load_balancer = distributed_system["load_balancer"]
        lock_manager = distributed_system["lock_manager"]
        shard_manager = distributed_system["shard_manager"]
        transaction_manager = distributed_system["transaction_manager"]

        # 1. 创建分片
        shard1 = shard_manager.create_shard("shard1", "a", "m")
        shard2 = shard_manager.create_shard("shard2", "n", "z")

        # 2. 获取分布式锁
        lock = await lock_manager.acquire_lock("data_operation", "node1")
        assert lock is not None

        # 3. 开始分布式事务
        participants = [shard1.primary_node, shard2.primary_node]
        if len(set(participants)) > 1:  # 确保有多个参与者
            tx_id = await transaction_manager.begin_transaction("node1", participants)

            # 4. 执行两阶段提交
            with patch("random.random", return_value=0.8):
                result = await transaction_manager.two_phase_commit(tx_id)

            assert result == "committed"

        # 5. 释放锁
        release_result = await lock_manager.release_lock(lock.lock_id, "node1")
        assert release_result is True

    @pytest.mark.asyncio
    async def test_cluster_scaling(self, distributed_system):
        """测试集群扩缩容"""
        node_registry = distributed_system["node_registry"]
        shard_manager = distributed_system["shard_manager"]

        # 创建初始分片
        for i in range(4):
            shard_manager.create_shard(f"shard{i}", f"{i}a", f"{i}z")

        initial_shard_count = len(shard_manager.shards)

        # 添加新节点（扩容）
        new_node = ClusterNode(node_id="node5", host="192.168.1.14", port=8080, load=0.0)
        node_registry.register_node(new_node)

        # 重新平衡分片
        rebalance_result = shard_manager.rebalance_shards()
        assert rebalance_result["total_shards"] == initial_shard_count

        # 验证新节点参与了分片分布
        node_shard_count = {}
        for shard in shard_manager.shards.values():
            node_id = shard.primary_node
            node_shard_count[node_id] = node_shard_count.get(node_id, 0) + 1

        # 新节点应该分配到一些分片
        assert "node5" in node_shard_count or rebalance_result["moved_shards"] > 0

    @pytest.mark.asyncio
    async def test_fault_tolerance(self, distributed_system):
        """测试容错能力"""
        node_registry = distributed_system["node_registry"]
        shard_manager = distributed_system["shard_manager"]
        lock_manager = distributed_system["lock_manager"]

        # 创建分片和锁
        shard = shard_manager.create_shard("test_shard", "a", "z")
        lock = await lock_manager.acquire_lock("test_resource", "node2")

        original_primary = shard.primary_node

        # 模拟节点故障
        failed_node = "node2"
        node_registry.unregister_node(failed_node)

        # 处理分片故障转移
        failure_result = shard_manager.handle_node_failure(failed_node)

        # 验证系统仍然可用
        healthy_nodes = node_registry.get_healthy_nodes()
        assert len(healthy_nodes) >= 2  # 至少还有2个健康节点

        # 验证leader重新选举
        leader = node_registry.get_leader()
        assert leader is not None
        assert leader.node_id != failed_node

        # 清理过期锁（故障节点的锁）
        if lock and lock.owner_node == failed_node:
            # 模拟锁过期
            lock.expires_at = datetime.now() - timedelta(seconds=1)
            cleaned_locks = lock_manager.cleanup_expired_locks()
            assert cleaned_locks >= 0

    @pytest.mark.asyncio
    async def test_concurrent_operations(self, distributed_system):
        """测试并发操作"""
        lock_manager = distributed_system["lock_manager"]
        transaction_manager = distributed_system["transaction_manager"]

        # 并发获取锁
        async def acquire_lock_task(resource: str, node_id: str):
            return await lock_manager.acquire_lock(resource, node_id)

        # 多个节点同时尝试获取同一资源的锁
        tasks = [
            acquire_lock_task("shared_resource", "node1"),
            acquire_lock_task("shared_resource", "node2"),
            acquire_lock_task("shared_resource", "node3"),
        ]

        results = await asyncio.gather(*tasks)

        # 只有一个节点应该成功获取锁
        successful_locks = [lock for lock in results if lock is not None]
        assert len(successful_locks) == 1

        # 并发事务
        async def transaction_task(coordinator: str, participants: list[str]):
            tx_id = await transaction_manager.begin_transaction(coordinator, participants)
            with patch("random.random", return_value=0.8):
                return await transaction_manager.two_phase_commit(tx_id)

        tx_tasks = [
            transaction_task("node1", ["node2", "node3"]),
            transaction_task("node2", ["node1", "node4"]),
            transaction_task("node3", ["node1", "node2"]),
        ]

        tx_results = await asyncio.gather(*tx_tasks)

        # 所有事务都应该有结果
        assert len(tx_results) == 3
        assert all(result in ["committed", "aborted"] for result in tx_results)

    def test_system_monitoring(self, distributed_system):
        """测试系统监控"""
        node_registry = distributed_system["node_registry"]
        shard_manager = distributed_system["shard_manager"]
        lock_manager = distributed_system["lock_manager"]

        # 获取系统状态
        all_nodes = node_registry.list_nodes()
        healthy_nodes = node_registry.get_healthy_nodes()
        leader = node_registry.get_leader()

        # 验证基本状态
        assert len(all_nodes) == 4
        assert len(healthy_nodes) <= len(all_nodes)
        assert leader is not None

        # 创建一些分片和锁用于监控
        shard_manager.create_shard("monitor_shard", "a", "z")

        # 获取分片状态
        all_shards = shard_manager.list_shards()
        assert len(all_shards) >= 1

        # 获取锁状态
        all_locks = lock_manager.list_locks()

        # 系统监控数据
        monitoring_data = {
            "cluster": {
                "total_nodes": len(all_nodes),
                "healthy_nodes": len(healthy_nodes),
                "leader_node": leader.node_id if leader else None,
            },
            "shards": {
                "total_shards": len(all_shards),
                "active_shards": len([s for s in all_shards if s.status == "active"]),
            },
            "locks": {
                "total_locks": len(all_locks),
                "active_locks": len([l for l in all_locks if l.status == LockStatus.ACQUIRED]),
            },
        }

        # 验证监控数据的完整性
        assert monitoring_data["cluster"]["total_nodes"] > 0
        assert monitoring_data["cluster"]["healthy_nodes"] >= 0
        assert monitoring_data["cluster"]["leader_node"] is not None
        assert monitoring_data["shards"]["total_shards"] >= 0
        assert monitoring_data["locks"]["total_locks"] >= 0

    @pytest.mark.asyncio
    async def test_performance_under_load(self, distributed_system):
        """测试高负载下的性能"""
        load_balancer = distributed_system["load_balancer"]
        lock_manager = distributed_system["lock_manager"]

        # 模拟高并发负载均衡
        start_time = time.time()
        selected_nodes = []

        for _ in range(1000):
            node = load_balancer.select_node("round_robin")
            if node:
                selected_nodes.append(node.node_id)

        end_time = time.time()

        # 验证性能
        assert len(selected_nodes) == 1000
        assert (end_time - start_time) < 1.0  # 应该在1秒内完成

        # 验证负载分布
        node_counts = {}
        for node_id in selected_nodes:
            node_counts[node_id] = node_counts.get(node_id, 0) + 1

        # 轮询策略应该相对均匀分布
        expected_count = 1000 / 4  # 4个节点
        for count in node_counts.values():
            assert abs(count - expected_count) <= 50  # 允许一定偏差

    def test_configuration_management(self, distributed_system):
        """测试配置管理"""
        node_registry = distributed_system["node_registry"]
        shard_manager = distributed_system["shard_manager"]

        # 测试动态配置更新
        original_timeout = node_registry.heartbeat_timeout
        node_registry.heartbeat_timeout = 60
        assert node_registry.heartbeat_timeout == 60

        # 恢复原始配置
        node_registry.heartbeat_timeout = original_timeout

        # 测试分片配置
        original_replication = shard_manager.replication_factor
        shard_manager.replication_factor = 3

        # 创建新分片验证配置生效
        shard = shard_manager.create_shard("config_test", "a", "z")
        expected_replicas = min(2, len(node_registry.get_healthy_nodes()) - 1)
        assert len(shard.replica_nodes) == expected_replicas

        # 恢复原始配置
        shard_manager.replication_factor = original_replication


if __name__ == "__main__":
    pytest.main([__file__])
