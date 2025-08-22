import os
import importlib


def test_quant_cli_load_service_config_in_docker(monkeypatch):
    """验证 quant_cli.load_service_config 在容器环境下返回映射后的主机名。
    - 延迟导入已实现，调用该函数不应触发 gymnasium 等重型依赖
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

    # 再加载 quant_cli
    import quant_cli
    quant_cli = importlib.reload(quant_cli)

    cfg = quant_cli.load_service_config()

    assert cfg["mongodb"]["host"] == "mongo", f"期望映射为 mongo，实际: {cfg['mongodb']['host']}"
    assert cfg["redis"]["host"] == "redis", f"期望映射为 redis，实际: {cfg['redis']['host']}"