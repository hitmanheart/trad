#!/usr/bin/env python3
"""
配置管理和热更新集成测试

测试配置管理系统：
1. 配置加载和验证机制
2. 配置热更新和通知
3. 环境特定配置管理
4. 配置版本控制和回滚
5. 配置安全和加密
"""

import tempfile
import time
from datetime import timedelta
from pathlib import Path

import pytest
import yaml

from config.config_manager import ConfigManager as ConfigurationManager
from core.audit import AuditLogger, generate_trace_id
from core.exceptions import ValidationException


class TestConfigurationManager:
    """配置管理器测试"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.config_dir = Path(self.temp_dir) / "config"
        self.config_dir.mkdir(exist_ok=True)

        self.audit_logger = AuditLogger(log_dir=self.temp_dir)
        self.trace_id = generate_trace_id()

        # 创建配置管理器
        self.config_manager = ConfigurationManager(
            config_dir=str(self.config_dir), audit_logger=self.audit_logger, trace_id=self.trace_id
        )

    def teardown_method(self):
        """测试后清理"""
        self.config_manager.stop()
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_basic_configuration_loading(self):
        """测试基本配置加载"""
        # 创建基本配置文件
        config_data = {
            "database": {"host": "localhost", "port": 27017, "name": "trading_db", "timeout": 30},
            "api": {
                "base_url": "https://api.example.com",
                "timeout": 10,
                "retry_count": 3,
                "rate_limit": 100,
            },
            "logging": {
                "level": "INFO",
                "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
                "file_rotation": True,
                "max_file_size": "10MB",
            },
        }

        config_file = self.config_dir / "app.yaml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(config_data, f, default_flow_style=False)

        # 加载配置
        self.config_manager.load_configuration("app")

        # 验证配置加载
        assert self.config_manager.get("database.host") == "localhost"
        assert self.config_manager.get("database.port") == 27017
        assert self.config_manager.get("api.timeout") == 10
        assert self.config_manager.get("logging.level") == "INFO"

        # 测试嵌套配置获取
        database_config = self.config_manager.get_section("database")
        assert database_config["host"] == "localhost"
        assert database_config["port"] == 27017
        assert database_config["name"] == "trading_db"

        # 测试默认值
        assert self.config_manager.get("nonexistent.key", "default_value") == "default_value"

    def test_configuration_validation(self):
        """测试配置验证"""
        # 定义配置模式
        config_schema = {
            "type": "object",
            "properties": {
                "database": {
                    "type": "object",
                    "properties": {
                        "host": {"type": "string", "minLength": 1},
                        "port": {"type": "integer", "minimum": 1, "maximum": 65535},
                        "name": {"type": "string", "pattern": "^[a-zA-Z0-9_]+$"},
                        "timeout": {"type": "integer", "minimum": 1},
                    },
                    "required": ["host", "port", "name"],
                },
                "api": {
                    "type": "object",
                    "properties": {
                        "base_url": {"type": "string", "format": "uri"},
                        "timeout": {"type": "integer", "minimum": 1},
                        "retry_count": {"type": "integer", "minimum": 0, "maximum": 10},
                    },
                    "required": ["base_url"],
                },
            },
            "required": ["database", "api"],
        }

        # 设置验证模式
        self.config_manager.set_validation_schema("app", config_schema)

        # 测试有效配置
        valid_config = {
            "database": {"host": "localhost", "port": 27017, "name": "trading_db", "timeout": 30},
            "api": {"base_url": "https://api.example.com", "timeout": 10, "retry_count": 3},
        }

        config_file = self.config_dir / "valid_app.yaml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(valid_config, f)

        # 应该成功加载
        self.config_manager.load_configuration("valid_app")

        # 测试无效配置
        invalid_config = {
            "database": {
                "host": "",  # 空字符串，违反minLength
                "port": 70000,  # 超出端口范围
                "name": "invalid-name!",  # 包含非法字符
            },
            "api": {
                "base_url": "not-a-url",  # 无效URL
                "timeout": -1,  # 负数
                "retry_count": 15,  # 超出最大值
            },
        }

        invalid_config_file = self.config_dir / "invalid_app.yaml"
        with open(invalid_config_file, "w", encoding="utf-8") as f:
            yaml.dump(invalid_config, f)

        # 应该抛出验证异常
        with pytest.raises(ValidationException):
            self.config_manager.load_configuration("invalid_app")

    def test_environment_specific_configuration(self):
        """测试环境特定配置"""
        # 创建基础配置
        base_config = {
            "database": {"host": "localhost", "port": 27017, "name": "trading_db"},
            "api": {"timeout": 10, "retry_count": 3},
            "logging": {"level": "INFO"},
        }

        # 创建开发环境配置
        dev_config = {
            "database": {"name": "trading_db_dev"},
            "logging": {"level": "DEBUG"},
            "debug": True,
        }

        # 创建生产环境配置
        prod_config = {
            "database": {
                "host": "prod-db.example.com",
                "port": 27017,
                "name": "trading_db_prod",
                "ssl": True,
            },
            "api": {"timeout": 30, "retry_count": 5},
            "logging": {"level": "WARNING"},
            "debug": False,
        }

        # 保存配置文件
        with open(self.config_dir / "app.yaml", "w", encoding="utf-8") as f:
            yaml.dump(base_config, f)

        with open(self.config_dir / "app.dev.yaml", "w", encoding="utf-8") as f:
            yaml.dump(dev_config, f)

        with open(self.config_dir / "app.prod.yaml", "w", encoding="utf-8") as f:
            yaml.dump(prod_config, f)

        # 测试开发环境配置
        self.config_manager.set_environment("dev")
        self.config_manager.load_configuration("app")

        # 验证配置合并
        assert self.config_manager.get("database.host") == "localhost"  # 来自基础配置
        assert self.config_manager.get("database.name") == "trading_db_dev"  # 来自dev配置
        assert self.config_manager.get("logging.level") == "DEBUG"  # 来自dev配置
        assert self.config_manager.get("debug") is True  # 来自dev配置

        # 测试生产环境配置
        self.config_manager.set_environment("prod")
        self.config_manager.reload_configuration("app")

        # 验证生产环境配置
        assert self.config_manager.get("database.host") == "prod-db.example.com"
        assert self.config_manager.get("database.name") == "trading_db_prod"
        assert self.config_manager.get("database.ssl") is True
        assert self.config_manager.get("api.timeout") == 30
        assert self.config_manager.get("logging.level") == "WARNING"
        assert self.config_manager.get("debug") is False

    def test_configuration_hot_reload(self):
        """测试配置热更新"""
        # 创建初始配置
        initial_config = {
            "api": {"timeout": 10, "retry_count": 3},
            "cache": {"ttl": 300, "max_size": 1000},
        }

        config_file = self.config_dir / "hotreload_test.yaml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(initial_config, f)

        # 启用热更新监控
        self.config_manager.enable_hot_reload()
        self.config_manager.load_configuration("hotreload_test")

        # 验证初始配置
        assert self.config_manager.get("api.timeout") == 10
        assert self.config_manager.get("cache.ttl") == 300

        # 设置配置变更回调
        config_changes = []

        def config_change_handler(config_name, changes):
            config_changes.append((config_name, changes))

        self.config_manager.add_change_listener(config_change_handler)

        # 修改配置文件
        updated_config = {
            "api": {
                "timeout": 20,  # 修改
                "retry_count": 3,
            },
            "cache": {
                "ttl": 600,  # 修改
                "max_size": 2000,  # 修改
            },
            "new_section": {  # 新增
                "enabled": True
            },
        }

        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(updated_config, f)

        # 等待文件监控检测到变更
        time.sleep(1.0)

        # 验证配置已更新
        assert self.config_manager.get("api.timeout") == 20
        assert self.config_manager.get("cache.ttl") == 600
        assert self.config_manager.get("cache.max_size") == 2000
        assert self.config_manager.get("new_section.enabled") is True

        # 验证变更通知
        assert len(config_changes) > 0

        change_event = config_changes[0]
        assert change_event[0] == "hotreload_test"

        changes = change_event[1]
        assert "api.timeout" in changes
        assert changes["api.timeout"]["old"] == 10
        assert changes["api.timeout"]["new"] == 20

        assert "cache.ttl" in changes
        assert changes["cache.ttl"]["old"] == 300
        assert changes["cache.ttl"]["new"] == 600

    def test_configuration_encryption(self):
        """测试配置加密"""
        # 创建包含敏感信息的配置
        sensitive_config = {
            "database": {
                "host": "localhost",
                "port": 27017,
                "username": "admin",
                "password": "secret_password_123",  # 敏感信息
                "connection_string": "mongodb://admin:secret_password_123@localhost:27017/trading_db",  # 敏感信息
            },
            "api": {
                "base_url": "https://api.example.com",
                "api_key": "sk-1234567890abcdef",  # 敏感信息
                "secret_key": "very_secret_key_xyz",  # 敏感信息
            },
            "redis": {
                "host": "localhost",
                "port": 6379,
                "password": "redis_password",  # 敏感信息
            },
        }

        # 定义敏感字段
        sensitive_fields = [
            "database.password",
            "database.connection_string",
            "api.api_key",
            "api.secret_key",
            "redis.password",
        ]

        # 启用配置加密
        encryption_key = self.config_manager.generate_encryption_key()
        self.config_manager.enable_encryption(encryption_key, sensitive_fields)

        # 保存加密配置
        config_file = self.config_dir / "encrypted_config.yaml"
        self.config_manager.save_encrypted_configuration("encrypted_config", sensitive_config)

        # 验证文件中的敏感信息已加密
        with open(config_file, encoding="utf-8") as f:
            file_content = f.read()

        # 敏感信息不应该以明文出现在文件中
        assert "secret_password_123" not in file_content
        assert "sk-1234567890abcdef" not in file_content
        assert "very_secret_key_xyz" not in file_content
        assert "redis_password" not in file_content

        # 但应该包含加密标记
        assert "encrypted:" in file_content or "ENC(" in file_content

        # 加载加密配置
        self.config_manager.load_configuration("encrypted_config")

        # 验证敏感信息已正确解密
        assert self.config_manager.get("database.password") == "secret_password_123"
        assert self.config_manager.get("api.api_key") == "sk-1234567890abcdef"
        assert self.config_manager.get("api.secret_key") == "very_secret_key_xyz"
        assert self.config_manager.get("redis.password") == "redis_password"

        # 非敏感信息应该保持明文
        assert self.config_manager.get("database.host") == "localhost"
        assert self.config_manager.get("api.base_url") == "https://api.example.com"

    def test_configuration_version_control(self):
        """测试配置版本控制"""
        # 启用版本控制
        self.config_manager.enable_version_control()

        # 创建初始配置版本
        v1_config = {"api": {"timeout": 10, "retry_count": 3}, "cache": {"ttl": 300}}

        config_file = self.config_dir / "versioned_config.yaml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(v1_config, f)

        self.config_manager.load_configuration("versioned_config")
        version_1 = self.config_manager.create_version_snapshot(
            "versioned_config", "Initial configuration", "user1"
        )

        # 修改配置创建版本2
        v2_config = {
            "api": {
                "timeout": 20,  # 修改
                "retry_count": 5,  # 修改
                "rate_limit": 100,  # 新增
            },
            "cache": {
                "ttl": 600,  # 修改
                "max_size": 1000,  # 新增
            },
        }

        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(v2_config, f)

        self.config_manager.reload_configuration("versioned_config")
        version_2 = self.config_manager.create_version_snapshot(
            "versioned_config", "Updated timeouts and added rate limiting", "user2"
        )

        # 再次修改创建版本3
        v3_config = {
            "api": {
                "timeout": 30,  # 修改
                "retry_count": 5,
                "rate_limit": 200,  # 修改
            },
            "cache": {
                "ttl": 900,  # 修改
                "max_size": 2000,  # 修改
            },
            "monitoring": {  # 新增整个section
                "enabled": True,
                "interval": 60,
            },
        }

        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(v3_config, f)

        self.config_manager.reload_configuration("versioned_config")
        version_3 = self.config_manager.create_version_snapshot(
            "versioned_config", "Added monitoring and increased limits", "user1"
        )

        # 验证版本历史
        version_history = self.config_manager.get_version_history("versioned_config")
        assert len(version_history) == 3

        # 验证版本信息
        assert version_history[0]["version"] == version_1
        assert version_history[0]["message"] == "Initial configuration"
        assert version_history[0]["author"] == "user1"

        assert version_history[1]["version"] == version_2
        assert version_history[1]["author"] == "user2"

        assert version_history[2]["version"] == version_3
        assert version_history[2]["message"] == "Added monitoring and increased limits"

        # 测试版本比较
        diff_v1_v2 = self.config_manager.compare_versions("versioned_config", version_1, version_2)

        assert "api.timeout" in diff_v1_v2["modified"]
        assert diff_v1_v2["modified"]["api.timeout"]["old"] == 10
        assert diff_v1_v2["modified"]["api.timeout"]["new"] == 20

        assert "api.rate_limit" in diff_v1_v2["added"]
        assert diff_v1_v2["added"]["api.rate_limit"] == 100

        # 测试版本回滚
        current_timeout = self.config_manager.get("api.timeout")
        assert current_timeout == 30  # 当前是版本3

        # 回滚到版本1
        self.config_manager.rollback_to_version("versioned_config", version_1)

        # 验证回滚结果
        assert self.config_manager.get("api.timeout") == 10
        assert self.config_manager.get("api.retry_count") == 3
        assert self.config_manager.get("cache.ttl") == 300

        # 版本3中新增的配置应该不存在
        assert self.config_manager.get("api.rate_limit") is None
        assert self.config_manager.get("monitoring.enabled") is None

    def test_configuration_templates_and_inheritance(self):
        """测试配置模板和继承"""
        # 创建基础模板
        base_template = {
            "database": {
                "host": "${DB_HOST:localhost}",
                "port": "${DB_PORT:27017}",
                "name": "${DB_NAME}",
                "timeout": 30,
            },
            "api": {
                "base_url": "${API_BASE_URL}",
                "timeout": "${API_TIMEOUT:10}",
                "retry_count": 3,
            },
            "logging": {
                "level": "${LOG_LEVEL:INFO}",
                "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
            },
        }

        # 创建继承模板
        service_template = {
            "_extends": "base",
            "service": {
                "name": "${SERVICE_NAME}",
                "port": "${SERVICE_PORT:8080}",
                "workers": "${WORKER_COUNT:4}",
            },
            "api": {"rate_limit": "${API_RATE_LIMIT:100}"},
        }

        # 保存模板文件
        with open(self.config_dir / "base.template.yaml", "w", encoding="utf-8") as f:
            yaml.dump(base_template, f)

        with open(self.config_dir / "service.template.yaml", "w", encoding="utf-8") as f:
            yaml.dump(service_template, f)

        # 设置环境变量
        env_vars = {
            "DB_NAME": "trading_prod",
            "API_BASE_URL": "https://api.prod.example.com",
            "SERVICE_NAME": "trading_service",
            "SERVICE_PORT": "9090",
            "API_RATE_LIMIT": "500",
            "LOG_LEVEL": "WARNING",
        }

        # 从模板生成配置
        generated_config = self.config_manager.generate_from_template("service", env_vars)

        # 验证模板继承和变量替换
        assert generated_config["database"]["host"] == "localhost"  # 默认值
        assert generated_config["database"]["port"] == 27017  # 默认值转换为int
        assert generated_config["database"]["name"] == "trading_prod"  # 环境变量
        assert generated_config["database"]["timeout"] == 30  # 继承自base

        assert generated_config["api"]["base_url"] == "https://api.prod.example.com"
        assert generated_config["api"]["timeout"] == 10  # 默认值
        assert generated_config["api"]["retry_count"] == 3  # 继承自base
        assert generated_config["api"]["rate_limit"] == 500  # service模板新增

        assert generated_config["service"]["name"] == "trading_service"
        assert generated_config["service"]["port"] == 9090
        assert generated_config["service"]["workers"] == 4  # 默认值

        assert generated_config["logging"]["level"] == "WARNING"

        # 保存生成的配置
        self.config_manager.save_generated_configuration("generated_service", generated_config)

        # 加载并验证生成的配置
        self.config_manager.load_configuration("generated_service")

        assert self.config_manager.get("database.name") == "trading_prod"
        assert self.config_manager.get("service.name") == "trading_service"
        assert self.config_manager.get("api.rate_limit") == 500

    def test_configuration_validation_with_custom_rules(self):
        """测试自定义验证规则的配置验证"""

        # 定义自定义验证规则
        def validate_database_connection(config):
            """验证数据库连接配置"""
            db_config = config.get("database", {})

            # 检查必需字段
            required_fields = ["host", "port", "name"]
            for field in required_fields:
                if field not in db_config:
                    return False, f"Missing required database field: {field}"

            # 检查端口范围
            port = db_config.get("port")
            if not isinstance(port, int) or port < 1 or port > 65535:
                return False, f"Invalid database port: {port}"

            # 检查数据库名称格式
            db_name = db_config.get("name")
            if not isinstance(db_name, str) or not db_name.replace("_", "").isalnum():
                return False, f"Invalid database name format: {db_name}"

            return True, "Database configuration is valid"

        def validate_api_configuration(config):
            """验证API配置"""
            api_config = config.get("api", {})

            # 检查URL格式
            base_url = api_config.get("base_url")
            if base_url and not base_url.startswith(("http://", "https://")):
                return False, f"Invalid API base URL: {base_url}"

            # 检查超时设置
            timeout = api_config.get("timeout")
            if timeout is not None and (not isinstance(timeout, int) or timeout < 1):
                return False, f"Invalid API timeout: {timeout}"

            # 检查重试次数
            retry_count = api_config.get("retry_count")
            if retry_count is not None and (not isinstance(retry_count, int) or retry_count < 0):
                return False, f"Invalid retry count: {retry_count}"

            return True, "API configuration is valid"

        # 注册自定义验证规则
        self.config_manager.add_validation_rule("database_connection", validate_database_connection)
        self.config_manager.add_validation_rule("api_configuration", validate_api_configuration)

        # 测试有效配置
        valid_config = {
            "database": {"host": "localhost", "port": 27017, "name": "trading_db"},
            "api": {"base_url": "https://api.example.com", "timeout": 10, "retry_count": 3},
        }

        config_file = self.config_dir / "custom_valid.yaml"
        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(valid_config, f)

        # 应该成功加载
        self.config_manager.load_configuration("custom_valid")

        # 测试无效数据库配置
        invalid_db_config = {
            "database": {
                "host": "localhost",
                "port": 70000,  # 无效端口
                "name": "invalid-db-name!",  # 无效名称
            },
            "api": {"base_url": "https://api.example.com"},
        }

        invalid_db_file = self.config_dir / "invalid_db.yaml"
        with open(invalid_db_file, "w", encoding="utf-8") as f:
            yaml.dump(invalid_db_config, f)

        # 应该抛出验证异常
        with pytest.raises(ValidationException) as exc_info:
            self.config_manager.load_configuration("invalid_db")

        assert "Invalid database port" in str(exc_info.value)

        # 测试无效API配置
        invalid_api_config = {
            "database": {"host": "localhost", "port": 27017, "name": "trading_db"},
            "api": {
                "base_url": "not-a-valid-url",  # 无效URL
                "timeout": -5,  # 无效超时
                "retry_count": -1,  # 无效重试次数
            },
        }

        invalid_api_file = self.config_dir / "invalid_api.yaml"
        with open(invalid_api_file, "w", encoding="utf-8") as f:
            yaml.dump(invalid_api_config, f)

        # 应该抛出验证异常
        with pytest.raises(ValidationException) as exc_info:
            self.config_manager.load_configuration("invalid_api")

        assert "Invalid API base URL" in str(exc_info.value)


class TestConfigurationIntegration:
    """配置管理集成测试"""

    def setup_method(self):
        """测试前设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.config_dir = Path(self.temp_dir) / "config"
        self.config_dir.mkdir(exist_ok=True)

        self.audit_logger = AuditLogger(log_dir=self.temp_dir)
        self.trace_id = generate_trace_id()

        # 创建完整的配置管理系统
        self.config_manager = ConfigurationManager(
            config_dir=str(self.config_dir),
            audit_logger=self.audit_logger,
            trace_id=self.trace_id,
            enable_hot_reload=True,
            enable_version_control=True,
            enable_encryption=True,
        )

    def teardown_method(self):
        """测试后清理"""
        self.config_manager.stop()
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_complete_configuration_lifecycle(self):
        """测试完整的配置生命周期"""
        # 1. 创建初始配置
        initial_config = {
            "application": {
                "name": "trading_system",
                "version": "1.0.0",
                "environment": "development",
            },
            "database": {
                "host": "localhost",
                "port": 27017,
                "name": "trading_dev",
                "username": "dev_user",
                "password": "dev_password_123",  # 将被加密
            },
            "api": {
                "base_url": "https://api.dev.example.com",
                "api_key": "dev_api_key_xyz",  # 将被加密
                "timeout": 10,
                "retry_count": 3,
            },
            "features": {
                "gap_analysis": True,
                "real_time_monitoring": False,
                "advanced_analytics": False,
            },
        }

        # 设置敏感字段加密
        sensitive_fields = ["database.password", "api.api_key"]
        encryption_key = self.config_manager.generate_encryption_key()
        self.config_manager.enable_encryption(encryption_key, sensitive_fields)

        # 保存初始配置
        self.config_manager.save_encrypted_configuration("trading_app", initial_config)

        # 创建版本快照
        version_1 = self.config_manager.create_version_snapshot(
            "trading_app", "Initial development configuration", "developer"
        )

        # 2. 加载并验证配置
        self.config_manager.load_configuration("trading_app")

        assert self.config_manager.get("application.name") == "trading_system"
        assert self.config_manager.get("database.password") == "dev_password_123"  # 自动解密
        assert self.config_manager.get("api.api_key") == "dev_api_key_xyz"  # 自动解密

        # 3. 设置配置变更监听
        config_changes = []

        def change_handler(config_name, changes):
            config_changes.append((config_name, changes))

        self.config_manager.add_change_listener(change_handler)

        # 4. 模拟配置热更新
        updated_config = initial_config.copy()
        updated_config["api"]["timeout"] = 20  # 修改超时
        updated_config["features"]["real_time_monitoring"] = True  # 启用功能
        updated_config["features"]["advanced_analytics"] = True  # 启用功能
        updated_config["cache"] = {  # 新增缓存配置
            "enabled": True,
            "ttl": 300,
            "max_size": 1000,
        }

        # 保存更新的配置
        config_file = self.config_dir / "trading_app.yaml"
        self.config_manager.save_encrypted_configuration("trading_app", updated_config)

        # 等待热更新检测
        time.sleep(1.0)

        # 验证配置已更新
        assert self.config_manager.get("api.timeout") == 20
        assert self.config_manager.get("features.real_time_monitoring") is True
        assert self.config_manager.get("cache.enabled") is True

        # 验证变更通知
        assert len(config_changes) > 0

        # 创建第二个版本快照
        version_2 = self.config_manager.create_version_snapshot(
            "trading_app", "Enabled monitoring and caching features", "developer"
        )

        # 5. 测试环境切换
        # 创建生产环境配置覆盖
        prod_override = {
            "application": {"environment": "production"},
            "database": {
                "host": "prod-db.example.com",
                "name": "trading_prod",
                "username": "prod_user",
                "password": "prod_password_xyz",
                "ssl": True,
                "replica_set": "rs0",
            },
            "api": {
                "base_url": "https://api.prod.example.com",
                "api_key": "prod_api_key_abc",
                "timeout": 30,
                "retry_count": 5,
            },
            "features": {
                "gap_analysis": True,
                "real_time_monitoring": True,
                "advanced_analytics": True,
            },
            "monitoring": {
                "enabled": True,
                "metrics_endpoint": "/metrics",
                "health_check_endpoint": "/health",
            },
        }

        # 保存生产环境配置
        with open(self.config_dir / "trading_app.prod.yaml", "w", encoding="utf-8") as f:
            yaml.dump(prod_override, f)

        # 切换到生产环境
        self.config_manager.set_environment("prod")
        self.config_manager.reload_configuration("trading_app")

        # 验证环境特定配置
        assert self.config_manager.get("application.environment") == "production"
        assert self.config_manager.get("database.host") == "prod-db.example.com"
        assert self.config_manager.get("database.ssl") is True
        assert self.config_manager.get("api.timeout") == 30
        assert self.config_manager.get("monitoring.enabled") is True

        # 6. 测试配置回滚
        # 回滚到版本1
        self.config_manager.rollback_to_version("trading_app", version_1)

        # 验证回滚结果
        assert self.config_manager.get("api.timeout") == 10  # 回到初始值
        assert self.config_manager.get("features.real_time_monitoring") is False
        assert self.config_manager.get("cache.enabled") is None  # 新增的配置应该不存在

        # 7. 测试配置导出和备份
        backup_data = self.config_manager.export_configuration(
            "trading_app",
            include_sensitive=False,  # 不包含敏感信息
            format="yaml",
        )

        # 验证备份数据
        backup_config = yaml.safe_load(backup_data)
        assert backup_config["application"]["name"] == "trading_system"
        assert "password" not in str(backup_data)  # 敏感信息应该被排除
        assert "api_key" not in str(backup_data)

        # 8. 测试配置审计日志
        audit_logs = self.config_manager.get_audit_logs(
            config_name="trading_app", time_range=timedelta(hours=1)
        )

        # 验证审计日志
        assert len(audit_logs) > 0

        # 应该有配置加载、更新、回滚等操作的日志
        operation_types = [log["operation"] for log in audit_logs]
        assert "load_configuration" in operation_types
        assert "update_configuration" in operation_types
        assert "rollback_configuration" in operation_types

        # 验证审计日志包含必要信息
        for log in audit_logs:
            assert "timestamp" in log
            assert "operation" in log
            assert "config_name" in log
            assert "trace_id" in log
            assert log["trace_id"] == self.trace_id


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
