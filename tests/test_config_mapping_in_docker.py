import importlib


def test_docker_host_mapping(monkeypatch):
    """在容器环境下（通过环境变量模拟），localhost 应映射为 docker compose 服务名。
    - 仅影响测试进程的环境变量，不影响生产环境
    - 覆盖默认 MONGODB/REDIS 主机为 localhost，以验证映射逻辑
    """
    # 模拟容器环境与默认本地配置
    monkeypatch.setenv("IN_DOCKER", "1")
    monkeypatch.setenv("MONGODB_HOST", "localhost")
    monkeypatch.setenv("MONGODB_PORT", "27017")
    monkeypatch.setenv("MONGODB_DATABASE", "trading_system")
    monkeypatch.setenv("REDIS_HOST", "localhost")
    monkeypatch.setenv("REDIS_PORT", "6379")

    # 重新加载 env_loader 与 config_manager 以应用新的环境变量
    import config.env_loader as env_loader

    importlib.reload(env_loader)
    import config.config_manager as config_manager

    config_manager = importlib.reload(config_manager)

    # 重新加载统一配置
    config_manager.config_manager.reload_config()

    db_cfg = config_manager.config_manager.get_database_config()

    # 解析 mongodb_uri 的主机名
    mongo_uri = db_cfg.get("mongodb_uri", "mongodb://localhost:27017/")
    host_port = mongo_uri.split("mongodb://", 1)[1].split("/", 1)[0]
    mongo_host = host_port.split(":", 1)[0]

    assert mongo_host == "mongo", f"期望在容器内将 localhost 映射为 mongo，实际: {mongo_host}"
    assert (
        db_cfg.get("redis_host") == "redis"
    ), f"期望在容器内将 localhost 映射为 redis，实际: {db_cfg.get('redis_host')}"
