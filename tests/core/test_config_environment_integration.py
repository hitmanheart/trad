#!/usr/bin/env python3
"""
配置管理和环境设置集成测试

测试配置管理系统的各种功能：
- 配置加载和解析
- 环境变量处理
- 配置验证和校验
- 动态配置更新
- 配置缓存和性能
- 多环境配置管理
- 配置安全和加密
- 配置版本控制
"""

import base64
import hashlib
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import pytest


class ConfigFormat(Enum):
    """配置文件格式"""

    JSON = "json"
    YAML = "yaml"
    INI = "ini"
    TOML = "toml"
    ENV = "env"


class EnvironmentType(Enum):
    """环境类型"""

    DEVELOPMENT = "development"
    TESTING = "testing"
    STAGING = "staging"
    PRODUCTION = "production"


class ConfigSource(Enum):
    """配置源类型"""

    FILE = "file"
    ENVIRONMENT = "environment"
    DATABASE = "database"
    REMOTE = "remote"
    MEMORY = "memory"


class ValidationLevel(Enum):
    """验证级别"""

    NONE = "none"
    BASIC = "basic"
    STRICT = "strict"
    CUSTOM = "custom"


@dataclass
class ConfigValue:
    """配置值"""

    key: str
    value: Any
    source: ConfigSource
    environment: EnvironmentType
    is_encrypted: bool = False
    is_required: bool = False
    default_value: Any = None
    validation_rules: list[str] = field(default_factory=list)
    last_updated: float = field(default_factory=time.time)
    version: str = "1.0.0"


@dataclass
class ConfigSchema:
    """配置模式"""

    name: str
    version: str
    fields: dict[str, dict[str, Any]]
    validation_level: ValidationLevel = ValidationLevel.BASIC
    required_fields: list[str] = field(default_factory=list)
    optional_fields: list[str] = field(default_factory=list)


@dataclass
class EnvironmentConfig:
    """环境配置"""

    environment: EnvironmentType
    config_files: list[str] = field(default_factory=list)
    environment_variables: dict[str, str] = field(default_factory=dict)
    override_rules: dict[str, Any] = field(default_factory=dict)
    is_active: bool = False


class MockConfigLoader:
    """模拟配置加载器"""

    def __init__(self):
        self.loaded_configs = {}
        self.load_history = []
        self.cache = {}
        self.watchers = {}
        self.encryption_key = "test_key_12345678901234567890123456789012"

    def load_config(self, source: str, format_type: ConfigFormat) -> dict[str, Any]:
        """加载配置"""
        load_time = time.time()

        # 模拟不同格式的配置加载
        if format_type == ConfigFormat.JSON:
            config_data = {
                "database": {"host": "localhost", "port": 5432, "name": "testdb"},
                "api": {"host": "0.0.0.0", "port": 8000, "debug": True},
            }
        elif format_type == ConfigFormat.YAML:
            config_data = {
                "logging": {
                    "level": "INFO",
                    "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
                    "handlers": ["console", "file"],
                },
                "cache": {"type": "redis", "host": "localhost", "port": 6379},
            }
        else:
            config_data = {"app": {"name": "test_app", "version": "1.0.0"}}

        # 记录加载历史
        self.load_history.append(
            {
                "source": source,
                "format": format_type,
                "timestamp": load_time,
                "size": len(str(config_data)),
            }
        )

        self.loaded_configs[source] = config_data
        return config_data

    def save_config(
        self, source: str, config_data: dict[str, Any], format_type: ConfigFormat
    ) -> bool:
        """保存配置"""
        try:
            self.loaded_configs[source] = config_data
            return True
        except Exception:
            return False

    def encrypt_value(self, value: str) -> str:
        """加密配置值"""
        # 简单的base64编码模拟加密
        return base64.b64encode(value.encode()).decode()

    def decrypt_value(self, encrypted_value: str) -> str:
        """解密配置值"""
        try:
            return base64.b64decode(encrypted_value.encode()).decode()
        except Exception:
            return encrypted_value

    def watch_config(self, source: str, callback) -> str:
        """监听配置变化"""
        watch_id = f"watch_{len(self.watchers)}"
        self.watchers[watch_id] = {
            "source": source,
            "callback": callback,
            "created_at": time.time(),
        }
        return watch_id

    def trigger_config_change(self, source: str, new_config: dict[str, Any]):
        """触发配置变化"""
        self.loaded_configs[source] = new_config

        # 通知所有监听器
        for _watch_id, watcher in self.watchers.items():
            if watcher["source"] == source:
                try:
                    watcher["callback"](source, new_config)
                except Exception:
                    pass


class MockEnvironmentManager:
    """模拟环境管理器"""

    def __init__(self):
        self.environments = {}
        self.current_environment = EnvironmentType.DEVELOPMENT
        self.environment_variables = {}
        self.override_history = []

    def set_environment(self, env_type: EnvironmentType):
        """设置当前环境"""
        self.current_environment = env_type

    def get_environment(self) -> EnvironmentType:
        """获取当前环境"""
        return self.current_environment

    def set_environment_variable(
        self, key: str, value: str, env_type: EnvironmentType | None = None
    ):
        """设置环境变量"""
        target_env = env_type or self.current_environment

        if target_env not in self.environment_variables:
            self.environment_variables[target_env] = {}

        self.environment_variables[target_env][key] = value

    def get_environment_variable(
        self, key: str, default: str = None, env_type: EnvironmentType | None = None
    ) -> str:
        """获取环境变量"""
        target_env = env_type or self.current_environment

        if target_env in self.environment_variables:
            return self.environment_variables[target_env].get(key, default)

        return default

    def load_environment_config(self, env_type: EnvironmentType) -> EnvironmentConfig:
        """加载环境配置"""
        if env_type not in self.environments:
            # 创建默认环境配置
            config_files = {
                EnvironmentType.DEVELOPMENT: ["config.dev.json", "secrets.dev.yaml"],
                EnvironmentType.TESTING: ["config.test.json"],
                EnvironmentType.STAGING: ["config.staging.json", "secrets.staging.yaml"],
                EnvironmentType.PRODUCTION: ["config.prod.json", "secrets.prod.yaml"],
            }

            env_config = EnvironmentConfig(
                environment=env_type,
                config_files=config_files.get(env_type, []),
                environment_variables=self.environment_variables.get(env_type, {}),
                is_active=(env_type == self.current_environment),
            )

            self.environments[env_type] = env_config

        return self.environments[env_type]

    def apply_environment_overrides(
        self, base_config: dict[str, Any], env_type: EnvironmentType
    ) -> dict[str, Any]:
        """应用环境覆盖"""
        env_config = self.load_environment_config(env_type)
        result_config = base_config.copy()

        # 应用环境变量覆盖
        for key, value in env_config.environment_variables.items():
            if "." in key:  # 支持嵌套键
                keys = key.split(".")
                current = result_config
                for k in keys[:-1]:
                    if k not in current:
                        current[k] = {}
                    current = current[k]
                current[keys[-1]] = value
            else:
                result_config[key] = value

        # 记录覆盖历史
        self.override_history.append(
            {
                "environment": env_type,
                "overrides_applied": len(env_config.environment_variables),
                "timestamp": time.time(),
            }
        )

        return result_config


class MockConfigValidator:
    """模拟配置验证器"""

    def __init__(self):
        self.schemas = {}
        self.validation_history = []
        self.custom_validators = {}

    def register_schema(self, schema: ConfigSchema):
        """注册配置模式"""
        self.schemas[schema.name] = schema

    def validate_config(self, config_data: dict[str, Any], schema_name: str) -> dict[str, Any]:
        """验证配置"""
        validation_start = time.time()

        if schema_name not in self.schemas:
            return {
                "valid": False,
                "errors": [f"Schema {schema_name} not found"],
                "warnings": [],
                "validation_time": time.time() - validation_start,
            }

        schema = self.schemas[schema_name]
        errors = []
        warnings = []

        # 检查必需字段
        for required_field in schema.required_fields:
            if required_field not in config_data:
                errors.append(f"Required field {required_field} is missing")

        # 验证字段类型和规则
        for field_name, field_config in schema.fields.items():
            if field_name in config_data:
                value = config_data[field_name]
                expected_type = field_config.get("type")

                # 类型检查
                if expected_type and not isinstance(value, expected_type):
                    errors.append(
                        f"Field {field_name} should be {expected_type.__name__}, "
                        f"got {type(value).__name__}"
                    )

                # 范围检查
                if (
                    "min" in field_config
                    and isinstance(value, int | float)
                    and value < field_config["min"]
                ):
                    errors.append(
                        f"Field {field_name} value {value} is below minimum {field_config['min']}"
                    )

                if (
                    "max" in field_config
                    and isinstance(value, int | float)
                    and value > field_config["max"]
                ):
                    errors.append(
                        f"Field {field_name} value {value} is above maximum {field_config['max']}"
                    )

                # 自定义验证
                if (
                    "validator" in field_config
                    and field_config["validator"] in self.custom_validators
                ):
                    validator_func = self.custom_validators[field_config["validator"]]
                    try:
                        if not validator_func(value):
                            errors.append(f"Field {field_name} failed custom validation")
                    except Exception as e:
                        warnings.append(
                            f"Custom validator for {field_name} raised exception: {str(e)}"
                        )

        validation_time = time.time() - validation_start

        result = {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "validation_time": validation_time,
        }

        # 记录验证历史
        self.validation_history.append(
            {"schema_name": schema_name, "result": result, "timestamp": time.time()}
        )

        return result

    def add_custom_validator(self, name: str, validator_func):
        """添加自定义验证器"""
        self.custom_validators[name] = validator_func


class TestConfigEnvironmentBasic:
    """配置管理和环境设置基础测试"""

    @pytest.fixture
    def mock_config_loader(self):
        """模拟配置加载器"""
        return MockConfigLoader()

    @pytest.fixture
    def mock_environment_manager(self):
        """模拟环境管理器"""
        return MockEnvironmentManager()

    @pytest.fixture
    def mock_config_validator(self):
        """模拟配置验证器"""
        return MockConfigValidator()

    def test_config_loading_different_formats(self, mock_config_loader):
        """测试不同格式的配置加载"""
        # 测试不同格式的配置文件
        test_formats = [
            ("config.json", ConfigFormat.JSON),
            ("config.yaml", ConfigFormat.YAML),
            ("config.ini", ConfigFormat.INI),
        ]

        loaded_configs = {}

        for source, format_type in test_formats:
            config_data = mock_config_loader.load_config(source, format_type)
            loaded_configs[source] = config_data

            assert isinstance(config_data, dict)
            assert len(config_data) > 0

        # 验证加载历史
        assert len(mock_config_loader.load_history) == len(test_formats)

        for i, (source, format_type) in enumerate(test_formats):
            history_entry = mock_config_loader.load_history[i]
            assert history_entry["source"] == source
            assert history_entry["format"] == format_type
            assert history_entry["timestamp"] > 0

        print("Config loading different formats test completed:")
        print(f"  - Formats tested: {len(test_formats)}")
        print(f"  - Configs loaded: {len(loaded_configs)}")
        print(f"  - Load history entries: {len(mock_config_loader.load_history)}")

    def test_environment_variable_management(self, mock_environment_manager):
        """测试环境变量管理"""
        # 设置不同环境的变量
        test_environments = [
            EnvironmentType.DEVELOPMENT,
            EnvironmentType.TESTING,
            EnvironmentType.PRODUCTION,
        ]

        environment_vars = {
            EnvironmentType.DEVELOPMENT: {
                "DEBUG": "true",
                "LOG_LEVEL": "DEBUG",
                "DATABASE_URL": "sqlite:///dev.db",
            },
            EnvironmentType.TESTING: {
                "DEBUG": "false",
                "LOG_LEVEL": "WARNING",
                "DATABASE_URL": "sqlite:///test.db",
            },
            EnvironmentType.PRODUCTION: {
                "DEBUG": "false",
                "LOG_LEVEL": "ERROR",
                "DATABASE_URL": "postgresql://prod_server/db",
            },
        }

        # 设置环境变量
        for env_type, vars_dict in environment_vars.items():
            for key, value in vars_dict.items():
                mock_environment_manager.set_environment_variable(key, value, env_type)

        # 测试环境切换和变量获取
        for env_type in test_environments:
            mock_environment_manager.set_environment(env_type)

            # 验证当前环境
            assert mock_environment_manager.get_environment() == env_type

            # 验证环境变量
            expected_vars = environment_vars[env_type]
            for key, expected_value in expected_vars.items():
                actual_value = mock_environment_manager.get_environment_variable(key)
                assert actual_value == expected_value

        # 测试默认值
        mock_environment_manager.set_environment(EnvironmentType.DEVELOPMENT)
        non_existent_var = mock_environment_manager.get_environment_variable(
            "NON_EXISTENT", "default_value"
        )
        assert non_existent_var == "default_value"

        print("Environment variable management test completed:")
        print(f"  - Environments tested: {len(test_environments)}")
        print(
            f"  - Variables per environment: "
            f"{[len(vars_dict) for vars_dict in environment_vars.values()]}"
        )
        print(
            f"  - Total variables set: "
            f"{sum(len(vars_dict) for vars_dict in environment_vars.values())}"
        )

    def test_config_validation_and_schema(self, mock_config_validator):
        """测试配置验证和模式"""
        # 定义配置模式
        database_schema = ConfigSchema(
            name="database_config",
            version="1.0.0",
            fields={
                "host": {"type": str, "required": True},
                "port": {"type": int, "min": 1, "max": 65535, "required": True},
                "name": {"type": str, "required": True},
                "timeout": {"type": int, "min": 1, "max": 300, "required": False},
            },
            validation_level=ValidationLevel.STRICT,
            required_fields=["host", "port", "name"],
        )

        mock_config_validator.register_schema(database_schema)

        # 测试有效配置
        valid_config = {"host": "localhost", "port": 5432, "name": "mydb", "timeout": 30}

        validation_result = mock_config_validator.validate_config(valid_config, "database_config")
        assert validation_result["valid"] is True
        assert len(validation_result["errors"]) == 0

        # 测试无效配置
        invalid_configs = [
            # 缺少必需字段
            {
                "host": "localhost",
                "port": 5432,
                # 缺少 name
            },
            # 类型错误
            {
                "host": "localhost",
                "port": "5432",  # 应该是int
                "name": "mydb",
            },
            # 值超出范围
            {
                "host": "localhost",
                "port": 70000,  # 超出最大值
                "name": "mydb",
            },
        ]

        for _i, invalid_config in enumerate(invalid_configs):
            result = mock_config_validator.validate_config(invalid_config, "database_config")
            # 删除无效的验证逻辑，这些变量未定义
            # if isinstance(value, expected_type):
            #     error_message = (
            #         f"Field {field_name} should be {expected_type.__name__}, "
            #         f"got {type(value).__name__}"
            #     )
            #     validation_errors.append(error_message)

            assert result["valid"] is False
            assert len(result["errors"]) > 0

        # 测试自定义验证器
        def validate_host_format(value):
            """验证主机名格式"""
            return isinstance(value, str) and (value == "localhost" or "." in value)

        mock_config_validator.add_custom_validator("host_format", validate_host_format)

        # 更新模式以使用自定义验证器
        database_schema.fields["host"]["validator"] = "host_format"

        # 测试自定义验证
        custom_valid_config = {"host": "db.example.com", "port": 5432, "name": "mydb"}

        custom_invalid_config = {"host": "invalid_host", "port": 5432, "name": "mydb"}

        custom_valid_result = mock_config_validator.validate_config(
            custom_valid_config, "database_config"
        )
        custom_invalid_result = mock_config_validator.validate_config(
            custom_invalid_config, "database_config"
        )

        assert custom_valid_result["valid"] is True
        assert custom_invalid_result["valid"] is False

        print("Config validation and schema test completed:")
        print(f"  - Schema registered: {database_schema.name}")
        print(f"  - Valid config validation: {validation_result['valid']}")
        print(f"  - Invalid configs tested: {len(invalid_configs)}")
        print("  - Custom validator tests: 2")
        print(f"  - Total validation history: {len(mock_config_validator.validation_history)}")

    def test_dynamic_config_updates(self, mock_config_loader):
        """测试动态配置更新"""
        # 初始配置
        initial_config = {
            "app": {"name": "test_app", "version": "1.0.0", "debug": False},
            "database": {"pool_size": 10, "timeout": 30},
        }

        source = "dynamic_config.json"
        mock_config_loader.loaded_configs[source] = initial_config

        # 设置配置监听器
        config_changes = []

        def config_change_handler(source_name, new_config):
            config_changes.append(
                {"source": source_name, "config": new_config.copy(), "timestamp": time.time()}
            )

        watch_id = mock_config_loader.watch_config(source, config_change_handler)
        assert watch_id in mock_config_loader.watchers

        # 模拟配置更新
        updated_configs = [
            {
                "app": {
                    "name": "test_app",
                    "version": "1.1.0",  # 版本更新
                    "debug": True,  # 调试模式开启
                },
                "database": {
                    "pool_size": 20,  # 连接池扩大
                    "timeout": 45,
                },
            },
            {
                "app": {
                    "name": "test_app",
                    "version": "1.1.0",
                    "debug": False,
                    "maintenance_mode": True,  # 新增维护模式
                },
                "database": {
                    "pool_size": 15,
                    "timeout": 60,
                    "read_only": True,  # 新增只读模式
                },
            },
        ]

        # 触发配置变化
        for updated_config in updated_configs:
            mock_config_loader.trigger_config_change(source, updated_config)
            time.sleep(0.01)  # 小延迟确保时间戳不同

        # 验证配置变化被正确捕获
        assert len(config_changes) == len(updated_configs)

        for i, change in enumerate(config_changes):
            assert change["source"] == source
            assert change["config"] == updated_configs[i]
            assert change["timestamp"] > 0

        # 验证最终配置状态
        final_config = mock_config_loader.loaded_configs[source]
        assert final_config == updated_configs[-1]

        print("Dynamic config updates test completed:")
        print(f"  - Watch ID: {watch_id}")
        print(f"  - Config updates triggered: {len(updated_configs)}")
        print(f"  - Changes captured: {len(config_changes)}")
        print(f"  - Final config keys: {list(final_config.keys())}")

    def test_config_encryption_and_security(self, mock_config_loader):
        """测试配置加密和安全"""
        # 敏感配置数据
        sensitive_config = {
            "database": {
                "password": "super_secret_password",
                "api_key": "sk-1234567890abcdef",
                "private_key": (
                    "-----BEGIN PRIVATE KEY-----\n"
                    "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQC..."
                ),
            },
            "external_services": {
                "payment_gateway_secret": "pg_secret_key_xyz",
                "oauth_client_secret": "oauth_secret_abc",
            },
        }

        # 加密敏感值
        encrypted_config = {}
        sensitive_keys = [
            "database.password",
            "database.api_key",
            "database.private_key",
            "external_services.payment_gateway_secret",
            "external_services.oauth_client_secret",
        ]

        def set_nested_value(config_dict, key_path, value):
            """设置嵌套字典值"""
            keys = key_path.split(".")
            current = config_dict
            for key in keys[:-1]:
                if key not in current:
                    current[key] = {}
                current = current[key]
            current[keys[-1]] = value

        def get_nested_value(config_dict, key_path):
            """获取嵌套字典值"""
            keys = key_path.split(".")
            current = config_dict
            for key in keys:
                current = current[key]
            return current

        # 复制原始配置并加密敏感值
        import copy

        encrypted_config = copy.deepcopy(sensitive_config)

        encryption_mapping = {}
        for key_path in sensitive_keys:
            original_value = get_nested_value(sensitive_config, key_path)
            encrypted_value = mock_config_loader.encrypt_value(original_value)
            set_nested_value(encrypted_config, key_path, encrypted_value)
            encryption_mapping[key_path] = {
                "original": original_value,
                "encrypted": encrypted_value,
            }

        # 验证加密
        for key_path, mapping in encryption_mapping.items():
            encrypted_value = get_nested_value(encrypted_config, key_path)
            assert encrypted_value == mapping["encrypted"]
            assert encrypted_value != mapping["original"]

        # 测试解密
        decrypted_config = copy.deepcopy(encrypted_config)
        for key_path in sensitive_keys:
            encrypted_value = get_nested_value(encrypted_config, key_path)
            decrypted_value = mock_config_loader.decrypt_value(encrypted_value)
            set_nested_value(decrypted_config, key_path, decrypted_value)

        # 验证解密后的配置与原始配置一致
        for key_path in sensitive_keys:
            original_value = get_nested_value(sensitive_config, key_path)
            decrypted_value = get_nested_value(decrypted_config, key_path)
            assert decrypted_value == original_value

        # 测试配置值对象
        config_values = []
        for key_path in sensitive_keys:
            original_value = get_nested_value(sensitive_config, key_path)
            config_value = ConfigValue(
                key=key_path,
                value=original_value,
                source=ConfigSource.FILE,
                environment=EnvironmentType.PRODUCTION,
                is_encrypted=True,
                is_required=True,
            )
            config_values.append(config_value)

        # 验证配置值对象
        assert len(config_values) == len(sensitive_keys)
        for config_value in config_values:
            assert config_value.is_encrypted is True
            assert config_value.is_required is True
            assert config_value.environment == EnvironmentType.PRODUCTION
            assert config_value.source == ConfigSource.FILE

        print("Config encryption and security test completed:")
        print(f"  - Sensitive keys encrypted: {len(sensitive_keys)}")
        print(f"  - Encryption mappings: {len(encryption_mapping)}")
        print(f"  - Config value objects: {len(config_values)}")
        decryption_successful = all(
            get_nested_value(decrypted_config, key) == get_nested_value(sensitive_config, key)
            for key in sensitive_keys
        )
        print(f"  - All decryption successful: {decryption_successful}")


class TestConfigEnvironmentIntegration:
    """配置管理和环境设置集成测试"""

    @pytest.fixture
    def integrated_config_system(self):
        """集成配置系统"""
        return {
            "loader": MockConfigLoader(),
            "environment_manager": MockEnvironmentManager(),
            "validator": MockConfigValidator(),
        }

    def test_multi_environment_config_management(self, integrated_config_system):
        """测试多环境配置管理"""
        integrated_config_system["loader"]
        env_manager = integrated_config_system["environment_manager"]
        integrated_config_system["validator"]

        # 定义基础配置
        base_config = {
            "app": {"name": "trading_system", "version": "2.0.0"},
            "database": {"host": "localhost", "port": 5432, "name": "trading_db", "pool_size": 10},
            "api": {"host": "0.0.0.0", "port": 8000, "workers": 4},
        }

        # 定义环境特定的覆盖配置
        environment_overrides = {
            EnvironmentType.DEVELOPMENT: {
                "database.host": "localhost",
                "database.name": "trading_db_dev",
                "api.debug": "true",
                "logging.level": "DEBUG",
            },
            EnvironmentType.TESTING: {
                "database.host": "test-db-server",
                "database.name": "trading_db_test",
                "api.debug": "false",
                "api.workers": "2",
                "logging.level": "WARNING",
            },
            EnvironmentType.PRODUCTION: {
                "database.host": "prod-db-cluster",
                "database.name": "trading_db_prod",
                "database.pool_size": "50",
                "api.debug": "false",
                "api.workers": "16",
                "logging.level": "ERROR",
            },
        }

        # 为每个环境设置覆盖配置
        for env_type, overrides in environment_overrides.items():
            for key, value in overrides.items():
                env_manager.set_environment_variable(key, value, env_type)

        # 测试每个环境的配置
        environment_configs = {}

        for env_type in [
            EnvironmentType.DEVELOPMENT,
            EnvironmentType.TESTING,
            EnvironmentType.PRODUCTION,
        ]:
            # 切换环境
            env_manager.set_environment(env_type)

            # 应用环境覆盖
            env_config = env_manager.apply_environment_overrides(base_config, env_type)
            environment_configs[env_type] = env_config

            # 验证环境特定的配置
            expected_overrides = environment_overrides[env_type]
            for key, expected_value in expected_overrides.items():
                if "." in key:
                    keys = key.split(".")
                    current = env_config
                    for k in keys[:-1]:
                        current = current[k]
                    actual_value = current[keys[-1]]
                else:
                    actual_value = env_config[key]

                assert str(actual_value) == expected_value

        # 验证不同环境的配置确实不同
        dev_config = environment_configs[EnvironmentType.DEVELOPMENT]
        prod_config = environment_configs[EnvironmentType.PRODUCTION]

        # 数据库配置应该不同
        assert dev_config["database"]["name"] != prod_config["database"]["name"]
        assert dev_config["database"]["host"] != prod_config["database"]["host"]

        # API配置应该不同
        assert dev_config["api"]["workers"] != prod_config["api"]["workers"]

        # 验证覆盖历史
        assert len(env_manager.override_history) == 3  # 三个环境

        print("Multi-environment config management test completed:")
        print(f"  - Environments tested: {len(environment_configs)}")
        print(f"  - Override history entries: {len(env_manager.override_history)}")
        print(f"  - Dev DB name: {dev_config['database']['name']}")
        print(f"  - Prod DB name: {prod_config['database']['name']}")
        print(f"  - Dev API workers: {dev_config['api']['workers']}")
        print(f"  - Prod API workers: {prod_config['api']['workers']}")

    def test_config_caching_and_performance(self, integrated_config_system):
        """测试配置缓存和性能"""
        loader = integrated_config_system["loader"]

        # 模拟大型配置文件
        large_config = {}
        for i in range(1000):
            large_config[f"section_{i}"] = {f"key_{j}": f"value_{i}_{j}" for j in range(10)}

        source = "large_config.json"

        # 测试首次加载性能
        start_time = time.time()
        loader.loaded_configs[source] = large_config
        first_load_time = time.time() - start_time

        # 模拟缓存机制
        cache_key = f"cache_{source}"
        loader.cache[cache_key] = {"data": large_config, "timestamp": time.time(), "hit_count": 0}

        # 测试缓存命中性能
        cache_access_times = []
        for _ in range(100):
            start_time = time.time()

            # 模拟从缓存获取配置
            if cache_key in loader.cache:
                loader.cache[cache_key]["data"]
                loader.cache[cache_key]["hit_count"] += 1

            access_time = time.time() - start_time
            cache_access_times.append(access_time)

        # 计算性能统计
        avg_cache_access_time = sum(cache_access_times) / len(cache_access_times)
        max(cache_access_times)
        min(cache_access_times)

        # 验证缓存效果
        assert loader.cache[cache_key]["hit_count"] == 100
        assert avg_cache_access_time < first_load_time  # 缓存访问应该更快

        # 测试缓存失效和刷新
        cache_refresh_times = []
        for i in range(10):
            start_time = time.time()

            # 模拟配置更新导致缓存失效
            updated_config = large_config.copy()
            updated_config[f"dynamic_section_{i}"] = {"updated": True}

            # 更新缓存
            loader.cache[cache_key] = {
                "data": updated_config,
                "timestamp": time.time(),
                "hit_count": 0,
            }

            refresh_time = time.time() - start_time
            cache_refresh_times.append(refresh_time)

        avg_refresh_time = sum(cache_refresh_times) / len(cache_refresh_times)

        # 测试并发缓存访问
        concurrent_results = []

        def concurrent_cache_access():
            """并发缓存访问"""
            start_time = time.time()

            for _ in range(50):
                if cache_key in loader.cache:
                    loader.cache[cache_key]["data"]
                    loader.cache[cache_key]["hit_count"] += 1

            access_time = time.time() - start_time
            concurrent_results.append(access_time)

        # 创建多个并发线程
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=concurrent_cache_access)
            threads.append(thread)

        # 启动所有线程
        start_time = time.time()
        for thread in threads:
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        total_concurrent_time = time.time() - start_time

        # 验证并发访问结果
        assert len(concurrent_results) == 5
        assert loader.cache[cache_key]["hit_count"] >= 250  # 5个线程 * 50次访问

        print("Config caching and performance test completed:")
        print(f"  - Large config sections: {len(large_config)}")
        print(f"  - First load time: {first_load_time:.6f}s")
        print(f"  - Average cache access time: {avg_cache_access_time:.6f}s")
        print(f"  - Cache hit count: {loader.cache[cache_key]['hit_count']}")
        print(f"  - Average refresh time: {avg_refresh_time:.6f}s")
        print(f"  - Concurrent access threads: {len(threads)}")
        print(f"  - Total concurrent time: {total_concurrent_time:.6f}s")

    def test_config_versioning_and_rollback(self, integrated_config_system):
        """测试配置版本控制和回滚"""
        loader = integrated_config_system["loader"]

        # 初始配置版本
        config_versions = {
            "v1.0.0": {
                "app": {
                    "name": "trading_system",
                    "version": "1.0.0",
                    "features": ["basic_trading", "portfolio_management"],
                },
                "database": {"host": "localhost", "port": 5432},
            },
            "v1.1.0": {
                "app": {
                    "name": "trading_system",
                    "version": "1.1.0",
                    "features": ["basic_trading", "portfolio_management", "risk_management"],
                },
                "database": {"host": "localhost", "port": 5432, "pool_size": 20},
            },
            "v2.0.0": {
                "app": {
                    "name": "trading_system",
                    "version": "2.0.0",
                    "features": [
                        "advanced_trading",
                        "portfolio_management",
                        "risk_management",
                        "ai_insights",
                    ],
                },
                "database": {
                    "host": "db-cluster",
                    "port": 5432,
                    "pool_size": 50,
                    "read_replicas": 3,
                },
                "cache": {"type": "redis", "host": "cache-cluster"},
            },
        }

        # 模拟配置版本历史
        version_history = []
        current_version = None

        for version, config in config_versions.items():
            # 保存配置版本
            source = f"config_{version}.json"
            loader.loaded_configs[source] = config

            # 记录版本历史
            version_entry = {
                "version": version,
                "source": source,
                "config": config,
                "timestamp": time.time(),
                "checksum": hashlib.sha256(str(config).encode()).hexdigest(),
            }
            version_history.append(version_entry)
            current_version = version

            time.sleep(0.01)  # 确保时间戳不同

        # 验证版本历史
        assert len(version_history) == len(config_versions)
        assert current_version == "v2.0.0"

        # 测试版本比较
        v1_config = config_versions["v1.0.0"]
        v2_config = config_versions["v2.0.0"]

        # 比较功能差异
        v1_features = set(v1_config["app"]["features"])
        v2_features = set(v2_config["app"]["features"])

        added_features = v2_features - v1_features
        removed_features = v1_features - v2_features

        assert "ai_insights" in added_features
        assert "advanced_trading" in added_features
        assert len(removed_features) == 1  # basic_trading -> advanced_trading

        # 测试配置回滚
        rollback_scenarios = [
            {
                "from_version": "v2.0.0",
                "to_version": "v1.1.0",
                "reason": "AI insights causing performance issues",
            },
            {
                "from_version": "v1.1.0",
                "to_version": "v1.0.0",
                "reason": "Risk management module has bugs",
            },
        ]

        rollback_history = []

        for scenario in rollback_scenarios:
            from_version = scenario["from_version"]
            to_version = scenario["to_version"]

            # 执行回滚
            rollback_config = config_versions[to_version]
            rollback_source = f"config_{to_version}_rollback.json"

            loader.loaded_configs[rollback_source] = rollback_config

            # 记录回滚历史
            rollback_entry = {
                "from_version": from_version,
                "to_version": to_version,
                "reason": scenario["reason"],
                "rollback_source": rollback_source,
                "timestamp": time.time(),
            }
            rollback_history.append(rollback_entry)

            # 验证回滚配置
            assert loader.loaded_configs[rollback_source] == rollback_config

        # 测试配置差异检测
        def calculate_config_diff(config1, config2):
            """计算配置差异"""
            diff = {"added": {}, "removed": {}, "modified": {}}

            def compare_nested(dict1, dict2, path=""):
                all_keys = set(dict1.keys()) | set(dict2.keys())

                for key in all_keys:
                    current_path = f"{path}.{key}" if path else key

                    if key not in dict1:
                        diff["added"][current_path] = dict2[key]
                    elif key not in dict2:
                        diff["removed"][current_path] = dict1[key]
                    elif isinstance(dict1[key], dict) and isinstance(dict2[key], dict):
                        compare_nested(dict1[key], dict2[key], current_path)
                    elif dict1[key] != dict2[key]:
                        diff["modified"][current_path] = {"old": dict1[key], "new": dict2[key]}

            compare_nested(config1, config2)
            return diff

        # 计算版本间差异
        v1_to_v2_diff = calculate_config_diff(v1_config, v2_config)

        # 验证差异检测
        assert "cache" in v1_to_v2_diff["added"]
        assert "database.pool_size" in v1_to_v2_diff["added"]
        assert "database.read_replicas" in v1_to_v2_diff["added"]
        assert "app.version" in v1_to_v2_diff["modified"]
        assert "database.host" in v1_to_v2_diff["modified"]

        print("Config versioning and rollback test completed:")
        print(f"  - Config versions: {len(config_versions)}")
        print(f"  - Version history entries: {len(version_history)}")
        print(f"  - Rollback scenarios: {len(rollback_scenarios)}")
        print(f"  - Features added v1->v2: {len(added_features)}")
        total_differences = (
            len(v1_to_v2_diff["added"])
            + len(v1_to_v2_diff["modified"])
            + len(v1_to_v2_diff["removed"])
        )
        print(f"  - Config differences detected: {total_differences}")
        print(f"  - Current version: {current_version}")

    def test_config_hot_reload_and_monitoring(self, integrated_config_system):
        """测试配置热重载和监控"""
        loader = integrated_config_system["loader"]
        integrated_config_system["environment_manager"]

        # 初始配置
        initial_config = {
            "server": {"port": 8000, "workers": 4, "timeout": 30},
            "features": {"feature_a": True, "feature_b": False, "feature_c": "enabled"},
        }

        source = "hot_reload_config.json"
        loader.loaded_configs[source] = initial_config

        # 设置配置监控
        config_events = []
        reload_history = []

        def config_monitor(source_name, new_config):
            """配置监控回调"""
            event = {
                "source": source_name,
                "timestamp": time.time(),
                "config_size": len(str(new_config)),
                "changes_detected": True,
            }
            config_events.append(event)

            # 模拟热重载过程
            reload_start = time.time()

            # 验证新配置
            validation_passed = True
            try:
                # 简单验证：检查必需字段
                required_fields = ["server", "features"]
                for field in required_fields:
                    if field not in new_config:
                        validation_passed = False
                        break
            except Exception:
                validation_passed = False

            reload_time = time.time() - reload_start

            reload_entry = {
                "source": source_name,
                "reload_time": reload_time,
                "validation_passed": validation_passed,
                "timestamp": time.time(),
            }
            reload_history.append(reload_entry)

        # 注册监控器
        loader.watch_config(source, config_monitor)

        # 模拟配置热更新场景
        hot_reload_scenarios = [
            # 场景1：调整服务器配置
            {
                "server": {
                    "port": 8080,  # 端口变更
                    "workers": 8,  # 增加工作进程
                    "timeout": 45,
                },
                "features": {"feature_a": True, "feature_b": False, "feature_c": "enabled"},
            },
            # 场景2：功能开关切换
            {
                "server": {"port": 8080, "workers": 8, "timeout": 45},
                "features": {
                    "feature_a": False,  # 关闭功能A
                    "feature_b": True,  # 开启功能B
                    "feature_c": "disabled",  # 禁用功能C
                    "feature_d": "beta",  # 新增功能D
                },
            },
            # 场景3：性能调优
            {
                "server": {
                    "port": 8080,
                    "workers": 16,  # 大幅增加工作进程
                    "timeout": 60,  # 增加超时时间
                    "max_connections": 1000,  # 新增最大连接数
                },
                "features": {
                    "feature_a": False,
                    "feature_b": True,
                    "feature_c": "enabled",  # 重新启用
                    "feature_d": "stable",  # 功能D转为稳定版
                },
                "cache": {  # 新增缓存配置
                    "enabled": True,
                    "ttl": 300,
                },
            },
        ]

        # 执行热重载测试
        for i, scenario_config in enumerate(hot_reload_scenarios):
            print(f"\n  Executing hot reload scenario {i + 1}...")

            # 触发配置变更
            loader.trigger_config_change(source, scenario_config)

            # 短暂延迟模拟处理时间
            time.sleep(0.05)

        # 验证监控结果
        assert len(config_events) == len(hot_reload_scenarios)
        assert len(reload_history) == len(hot_reload_scenarios)

        # 验证所有重载都成功
        successful_reloads = [entry for entry in reload_history if entry["validation_passed"]]
        assert len(successful_reloads) == len(hot_reload_scenarios)

        # 计算重载性能统计
        reload_times = [entry["reload_time"] for entry in reload_history]
        avg_reload_time = sum(reload_times) / len(reload_times)
        max_reload_time = max(reload_times)
        min_reload_time = min(reload_times)

        # 验证最终配置状态
        final_config = loader.loaded_configs[source]
        assert final_config == hot_reload_scenarios[-1]

        # 测试配置回滚机制
        rollback_config = initial_config
        loader.trigger_config_change(source, rollback_config)

        # 验证回滚成功
        rolled_back_config = loader.loaded_configs[source]
        assert rolled_back_config == initial_config

        print("Config hot reload and monitoring test completed:")
        print(f"  - Hot reload scenarios: {len(hot_reload_scenarios)}")
        print(f"  - Config events captured: {len(config_events)}")
        print(f"  - Successful reloads: {len(successful_reloads)}")
        print(f"  - Average reload time: {avg_reload_time:.6f}s")
        print(f"  - Max reload time: {max_reload_time:.6f}s")
        print(f"  - Min reload time: {min_reload_time:.6f}s")
        print(f"  - Rollback successful: {rolled_back_config == initial_config}")

    def test_config_performance_under_load(self, integrated_config_system):
        """测试高负载下的配置性能"""
        loader = integrated_config_system["loader"]
        integrated_config_system["environment_manager"]
        validator = integrated_config_system["validator"]

        # 创建大规模配置数据
        large_scale_config = {}

        # 生成多个服务的配置
        for service_id in range(50):
            service_config = {
                "service_name": f"service_{service_id}",
                "endpoints": {},
                "database": {
                    "host": f"db-{service_id}.cluster.local",
                    "port": 5432 + service_id,
                    "pool_size": 10 + (service_id % 20),
                },
                "cache": {
                    "host": f"cache-{service_id}.cluster.local",
                    "port": 6379,
                    "ttl": 300 + (service_id * 10),
                },
            }

            # 为每个服务生成多个端点
            for endpoint_id in range(20):
                endpoint_config = {
                    "path": f"/api/v1/service_{service_id}/endpoint_{endpoint_id}",
                    "method": ["GET", "POST"][endpoint_id % 2],
                    "timeout": 30 + (endpoint_id % 10),
                    "rate_limit": 100 + (endpoint_id * 5),
                }
                service_config["endpoints"][f"endpoint_{endpoint_id}"] = endpoint_config

            large_scale_config[f"service_{service_id}"] = service_config

        source = "large_scale_config.json"

        # 测试大规模配置加载性能
        load_start = time.time()
        loader.loaded_configs[source] = large_scale_config
        load_time = time.time() - load_start

        # 测试并发配置访问
        concurrent_access_results = []
        access_errors = []

        def concurrent_config_access(thread_id):
            """并发配置访问"""
            thread_results = {"thread_id": thread_id, "access_times": [], "errors": 0}

            try:
                for access_id in range(100):
                    access_start = time.time()

                    # 随机访问不同服务的配置
                    service_id = access_id % 50
                    service_key = f"service_{service_id}"

                    if source in loader.loaded_configs:
                        config_data = loader.loaded_configs[source]
                        if service_key in config_data:
                            service_config = config_data[service_key]
                            # 模拟配置处理
                            _ = service_config.get("database", {})
                            _ = service_config.get("cache", {})
                            _ = len(service_config.get("endpoints", {}))

                    access_time = time.time() - access_start
                    thread_results["access_times"].append(access_time)

            except Exception as e:
                thread_results["errors"] += 1
                access_errors.append(f"Thread {thread_id}: {str(e)}")

            concurrent_access_results.append(thread_results)

        # 创建并启动并发线程
        threads = []
        thread_count = 10

        concurrent_start = time.time()

        for thread_id in range(thread_count):
            thread = threading.Thread(target=concurrent_config_access, args=(thread_id,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        concurrent_total_time = time.time() - concurrent_start

        # 计算性能统计
        all_access_times = []
        total_accesses = 0
        total_errors = 0

        for result in concurrent_access_results:
            all_access_times.extend(result["access_times"])
            total_accesses += len(result["access_times"])
            total_errors += result["errors"]

        if all_access_times:
            avg_access_time = sum(all_access_times) / len(all_access_times)
            max(all_access_times)
            min(all_access_times)

            # 计算百分位数
            sorted_times = sorted(all_access_times)
            p95_time = sorted_times[int(len(sorted_times) * 0.95)]
            p99_time = sorted_times[int(len(sorted_times) * 0.99)]
        else:
            avg_access_time = p95_time = p99_time = 0

        # 计算吞吐量
        throughput = total_accesses / concurrent_total_time if concurrent_total_time > 0 else 0

        # 测试配置验证性能
        validation_schema = ConfigSchema(
            name="service_config",
            version="1.0.0",
            fields={
                "service_name": {"type": str, "required": True},
                "database": {"type": dict, "required": True},
                "cache": {"type": dict, "required": True},
                "endpoints": {"type": dict, "required": True},
            },
            required_fields=["service_name", "database", "cache", "endpoints"],
        )

        validator.register_schema(validation_schema)

        # 验证多个服务配置的性能
        validation_times = []
        validation_results = []

        for service_id in range(10):  # 验证前10个服务
            service_key = f"service_{service_id}"
            service_config = large_scale_config[service_key]

            validation_start = time.time()
            result = validator.validate_config(service_config, "service_config")
            validation_time = time.time() - validation_start

            validation_times.append(validation_time)
            validation_results.append(result)

        avg_validation_time = sum(validation_times) / len(validation_times)
        successful_validations = sum(1 for result in validation_results if result["valid"])

        # 验证性能指标
        assert load_time < 1.0  # 大规模配置加载应在1秒内完成
        assert total_errors == 0  # 不应有访问错误
        assert throughput > 100  # 吞吐量应超过100次/秒
        assert avg_access_time < 0.01  # 平均访问时间应小于10ms
        assert successful_validations == len(validation_times)  # 所有验证应成功

        print("Config performance under load test completed:")
        print(f"  - Large scale config services: {len(large_scale_config)}")
        print(f"  - Config load time: {load_time:.6f}s")
        print(f"  - Concurrent threads: {thread_count}")
        print(f"  - Total accesses: {total_accesses}")
        print(f"  - Total errors: {total_errors}")
        print(f"  - Throughput: {throughput:.2f} accesses/sec")
        print(f"  - Average access time: {avg_access_time:.6f}s")
        print(f"  - P95 access time: {p95_time:.6f}s")
        print(f"  - P99 access time: {p99_time:.6f}s")
        print(f"  - Average validation time: {avg_validation_time:.6f}s")
        print(f"  - Successful validations: {successful_validations}/{len(validation_times)}")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
