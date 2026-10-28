"""
文件路径：tests/unit/test_docker_compose_storage_contract.py
文件名：test_docker_compose_storage_contract.py
文件职责：保护 Docker Compose 数据卷与容器实际持久化路径一致。
"""

from __future__ import annotations

from pathlib import Path

import yaml


def test_mongo_named_volume_mounts_default_mongod_db_path() -> None:
    project_root = Path(__file__).resolve().parents[2]
    compose = yaml.safe_load((project_root / "docker-compose.yml").read_text(encoding="utf-8"))

    assert isinstance(compose, dict)
    services = compose.get("services")
    assert isinstance(services, dict)
    mongo = services.get("mongo")
    assert isinstance(mongo, dict)
    volumes = mongo.get("volumes")

    assert mongo.get("image") == "mongo:6-jammy"
    assert mongo.get("command") is None
    assert isinstance(volumes, list)
    assert "mongo_data:/data/db" in volumes
