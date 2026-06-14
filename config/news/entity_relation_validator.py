#!/usr/bin/env python3
"""实体关系配置验证器

提供实体关系配置文件的格式和内容验证功能。

主要功能:
1. 配置文件结构验证
2. 实体名称格式验证
3. 关系模式正则表达式验证
4. 配置完整性检查
5. 详细的错误和警告报告

Author: AI Trading System
Date: 2025-01-25
"""

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from zinfra.external.implementations.config.yaml_config_manager import YamlConfigManager

logger = logging.getLogger(__name__)


@dataclass
class ValidationError:
    """验证错误"""

    message: str
    field: str
    value: Any = None


@dataclass
class ValidationWarning:
    """验证警告"""

    message: str
    field: str
    value: Any = None


@dataclass
class ValidationResult:
    """验证结果"""

    errors: list[ValidationError] = field(default_factory=list)
    warnings: list[ValidationWarning] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        """是否验证通过（无错误）"""
        return len(self.errors) == 0


class EntityRelationValidator:
    """实体关系配置验证器"""

    def __init__(self, schema_path: str | None = None):
        """初始化配置验证器

        Args:
            schema_path: Schema文件路径，默认使用同目录下的schema文件
        """
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

        # 设置默认Schema路径
        self._schema_required = schema_path is not None
        if schema_path is None:
            schema_path = "config/news/entity_relation_config_schema.yaml"

        self.schema_path = schema_path
        self.config_manager = YamlConfigManager()

        # 加载验证Schema
        self._load_schema()

        # 验证规则
        self.max_entity_name_length = 100
        self.max_pattern_length = 500
        self.invalid_entity_chars = r"<>\[\]{}()|\\^$*+?."

        self.logger.info("实体关系配置验证器初始化完成")

    def _load_schema(self) -> None:
        """加载验证Schema"""
        try:
            schema_file = Path(self.schema_path)
            if not schema_file.exists():
                if self._schema_required:
                    raise FileNotFoundError(f"Schema文件不存在: {self.schema_path}")
                self.logger.warning(
                    "Schema文件不存在: %s，使用默认验证规则",
                    self.schema_path,
                )
                self.schema = {}
                return

            self.schema = self.config_manager.load_config(str(schema_file))
            self.logger.info("验证Schema加载成功: %s", self.schema_path)
        except FileNotFoundError:
            if self._schema_required:
                raise
            self.logger.error("Schema加载失败: %s 不存在", self.schema_path)
            self.schema = {}
        except (OSError, yaml.YAMLError) as e:
            self.logger.error("Schema加载失败: %s", e)
            self.schema = {}

    def validate_config(self, config_data: dict | str) -> ValidationResult:
        """验证配置数据或文件

        Args:
            config_data: 配置字典或配置文件路径

        Returns:
            ValidationResult: 验证结果
        """
        # 如果是字符串，当作文件路径处理
        if isinstance(config_data, str):
            return self.validate_file(config_data)

        # 创建验证结果对象
        result = ValidationResult()
        if not isinstance(config_data, dict):
            result.errors.append(ValidationError("配置数据必须是字典类型", "general"))
            return result

        # 执行各项验证
        self._validate_structure(config_data, result)
        self._validate_entities(config_data.get("entities", {}), result)
        self._validate_relations(config_data.get("relations", {}), result)
        self._validate_metadata(config_data.get("metadata", {}), result)

        # 检查配置完整性
        self._validate_completeness(config_data, result)

        self.logger.info(
            "配置验证完成 - 有效: %s, 错误: %s, 警告: %s",
            result.is_valid,
            len(result.errors),
            len(result.warnings),
        )

        return result

    def validate_file(self, config_path: str) -> ValidationResult:
        """验证配置文件

        Args:
            config_path: 配置文件路径

        Returns:
            ValidationResult: 验证结果
        """
        try:
            # 检查文件是否存在
            if not Path(config_path).exists():
                raise FileNotFoundError(f"配置文件不存在: {config_path}")

            # 加载配置文件
            config_data = self.config_manager.load_config(config_path)
        except FileNotFoundError:
            raise
        except (OSError, yaml.YAMLError) as e:
            self.logger.error("文件加载失败: %s", e)
            raise ValueError(f"YAML parsing error: {e}") from e

        # 验证配置数据
        return self.validate_config(config_data)

    def _validate_structure(self, config_data: dict, result: ValidationResult) -> None:
        """验证配置文件结构"""
        required_fields = ["entities", "relations"]

        for field_name in required_fields:
            if field_name not in config_data:
                result.errors.append(ValidationError(f"缺少必需字段: {field_name}", field_name))
            elif not isinstance(config_data[field_name], dict):
                result.errors.append(
                    ValidationError(f"字段 {field_name} 必须是字典类型", field_name)
                )

    def _validate_entities(self, entities_config: dict, result: ValidationResult) -> None:
        """验证实体配置"""
        if not isinstance(entities_config, dict):
            return

        if not entities_config:
            result.errors.append(
                ValidationError("实体配置为空或类型无效（no entities）", "entities")
            )
            return

        expected_entity_types = ["company", "industry", "policy", "event", "person", "location"]
        all_entities = set()

        for entity_type, entity_list in entities_config.items():
            # 检查实体类型是否为列表
            if not isinstance(entity_list, list):
                result.errors.append(
                    ValidationError(
                        f"实体类型 '{entity_type}' 的值必须是列表格式", f"entities.{entity_type}"
                    )
                )
                continue

            # 检查是否为空列表
            if not entity_list:
                result.errors.append(
                    ValidationError(
                        f"实体类型 '{entity_type}' 没有实体定义（no entities）",
                        f"entities.{entity_type}",
                    )
                )
                continue

            # 验证每个实体名称
            for entity in entity_list:
                if not isinstance(entity, str):
                    result.errors.append(
                        ValidationError(
                            f"实体名称必须是字符串: {entity}", f"entities.{entity_type}", entity
                        )
                    )
                    continue

                # 检查实体名称长度
                if len(entity) > self.max_entity_name_length:
                    result.errors.append(
                        ValidationError(
                            f"实体名称 '{entity}' 长度超过限制（{self.max_entity_name_length}字符）",
                            f"entities.{entity_type}",
                            entity,
                        )
                    )

                # 检查实体名称是否为空
                if not entity.strip():
                    result.errors.append(
                        ValidationError(
                            "实体名称为空或仅包含空白（empty or whitespace only）",
                            f"entities.{entity_type}",
                            entity,
                        )
                    )
                    continue

                # 检查实体名称是否包含无效字符
                if any(char in entity for char in self.invalid_entity_chars):
                    result.warnings.append(
                        ValidationWarning(
                            f"实体名称 '{entity}' 包含特殊字符，可能影响匹配效果",
                            f"entities.{entity_type}",
                            entity,
                        )
                    )

                # 检查实体名称是否重复
                if entity in all_entities:
                    result.warnings.append(
                        ValidationWarning(
                            f"实体 '{entity}' 在多个类型中重复", f"entities.{entity_type}", entity
                        )
                    )
                else:
                    all_entities.add(entity)

        # 检查是否包含推荐的实体类型
        missing_types = set(expected_entity_types) - set(entities_config.keys())
        if missing_types:
            result.warnings.append(
                ValidationWarning(f"建议添加实体类型: {', '.join(missing_types)}", "entities")
            )

    def _validate_relations(self, relations_config: dict, result: ValidationResult) -> None:
        """验证关系配置"""
        if not isinstance(relations_config, dict):
            return

        if not relations_config:
            result.errors.append(
                ValidationError("关系配置为空或类型无效（no relations）", "relations")
            )
            return

        expected_relation_types = ["belongs_to", "affects", "triggers", "correlates_with"]

        for relation_type, pattern_list in relations_config.items():
            # 检查关系类型是否为列表
            if not isinstance(pattern_list, list):
                result.errors.append(
                    ValidationError(
                        f"关系类型 '{relation_type}' 的值必须是列表格式",
                        f"relations.{relation_type}",
                    )
                )
                continue

            # 检查是否为空列表
            if not pattern_list:
                result.errors.append(
                    ValidationError(
                        f"关系类型 '{relation_type}' 缺少模式定义（no patterns）",
                        f"relations.{relation_type}",
                    )
                )
                continue

            # 验证每个关系模式
            for pattern in pattern_list:
                if not isinstance(pattern, str):
                    result.errors.append(
                        ValidationError(
                            f"关系模式必须是字符串: {pattern}",
                            f"relations.{relation_type}",
                            pattern,
                        )
                    )
                    continue

                # 检查模式长度
                if len(pattern) > self.max_pattern_length:
                    result.errors.append(
                        ValidationError(
                            f"关系模式 '{pattern}' 长度超过限制（{self.max_pattern_length}字符）",
                            f"relations.{relation_type}",
                            pattern,
                        )
                    )

                # 验证正则表达式语法
                try:
                    re.compile(pattern)
                except re.error as e:
                    result.errors.append(
                        ValidationError(
                            f"无效的正则表达式 '{pattern}': {e}",
                            f"relations.{relation_type}",
                            pattern,
                        )
                    )

        # 检查是否包含推荐的关系类型
        missing_types = set(expected_relation_types) - set(relations_config.keys())
        if missing_types:
            result.warnings.append(
                ValidationWarning(f"建议添加关系类型: {', '.join(missing_types)}", "relations")
            )

    def _validate_metadata(self, metadata_config: dict, result: ValidationResult) -> None:
        """验证元数据配置"""
        if not metadata_config:
            result.warnings.append(ValidationWarning("元数据配置为空", "metadata"))
            return

        required_fields = ["version", "description"]

        for field_name in required_fields:
            if field_name not in metadata_config:
                result.warnings.append(
                    ValidationWarning(f"建议添加元数据字段: {field_name}", f"metadata.{field_name}")
                )
            elif not isinstance(metadata_config[field_name], str):
                result.warnings.append(
                    ValidationWarning(
                        f"元数据字段 '{field_name}' 应该是字符串类型",
                        f"metadata.{field_name}",
                        metadata_config[field_name],
                    )
                )

    def _validate_completeness(self, config_data: dict, result: ValidationResult) -> None:
        """验证配置完整性"""
        entities_section = config_data.get("entities", {})
        if not isinstance(entities_section, dict):
            entities_section = {}

        relations_section = config_data.get("relations", {})
        if not isinstance(relations_section, dict):
            relations_section = {}

        entities_count = sum(
            len(entity_list)
            for entity_list in entities_section.values()
            if isinstance(entity_list, list)
        )

        relations_count = sum(
            len(pattern_list)
            for pattern_list in relations_section.values()
            if isinstance(pattern_list, list)
        )

        if entities_count == 0:
            result.errors.append(ValidationError("配置中没有定义任何实体", "entities"))

        if relations_count == 0:
            result.errors.append(ValidationError("配置中没有定义任何关系模式", "relations"))

        # 检查实体与关系的平衡性
        if entities_count > 0 and relations_count == 0:
            result.warnings.append(
                ValidationWarning("定义了实体但没有关系模式，可能无法提取关系", "completeness")
            )
        elif relations_count > 0 and entities_count == 0:
            result.warnings.append(
                ValidationWarning("定义了关系模式但没有实体，可能无法匹配关系", "completeness")
            )

    def validate_and_report(self, config_path: str) -> bool:
        """验证配置并打印报告

        Args:
            config_path: 配置文件路径

        Returns:
            bool: 验证是否通过
        """
        result = self.validate_config(config_path)

        self.logger.info("=== 实体关系配置验证报告 ===")
        self.logger.info("配置文件: %s", config_path)
        self.logger.info("验证结果: %s", "通过" if result.is_valid else "失败")

        if result.errors:
            self.logger.error("错误 (%s):", len(result.errors))
            for i, error in enumerate(result.errors, 1):
                self.logger.error("  %s. %s", i, error.message)

        if result.warnings:
            self.logger.warning("警告 (%s):", len(result.warnings))
            for i, warning in enumerate(result.warnings, 1):
                self.logger.warning("  %s. %s", i, warning.message)

        if result.is_valid and not result.warnings:
            self.logger.info("配置文件完全符合规范")
        elif result.is_valid:
            self.logger.info("配置文件基本符合规范，但有改进建议")
        else:
            self.logger.error("配置文件存在错误，需要修复")

        self.logger.info("%s", "=" * 40)

        return result.is_valid


# 使用示例
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    validator = EntityRelationValidator()

    # 验证配置文件
    config_path = "config/news/entity_relation_config.yaml"
    is_valid = validator.validate_and_report(config_path)

    if is_valid:
        logger.info("配置验证通过，可以安全使用")
    else:
        logger.error("配置验证失败，请修复错误后重试")
