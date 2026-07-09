#!/usr/bin/env python3
"""实体关系提取器模块

提供新闻文本的实体识别和关系抽取功能，支持配置文件外化管理。

主要功能:
1. 实体识别：识别文本中的公司、行业、政策、事件、人物、地点等实体
2. 关系抽取：提取实体间的关系，如归属、影响、触发、相关等
3. 配置外化：支持通过YAML配置文件管理实体词典和关系模式
4. 动态更新：支持配置文件的动态加载和更新

Author: AI Trading System
Date: 2025-01-25
"""

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import NotRequired, TypedDict

from zinfra.external.implementations.config.yaml_config_manager import YamlConfigManager

logger = logging.getLogger(__name__)

ENTITY_RELATION_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    Exception,
)

def _as_string_list_map(value: object) -> dict[str, list[str]]:
    if not isinstance(value, dict):
        raise ValueError("配置必须是字典格式")

    out: dict[str, list[str]] = {}
    for key, raw_items in value.items():
        if not isinstance(key, str):
            raise ValueError("配置键必须是字符串格式")
        if not isinstance(raw_items, list):
            raise ValueError(f"配置项 '{key}' 的值必须是列表格式")
        if not all(isinstance(item, str) for item in raw_items):
            raise ValueError(f"配置项 '{key}' 的列表值必须全部是字符串格式")
        out[key] = raw_items
    return out


@dataclass
class Entity:
    """实体数据类"""

    text: str
    type: str
    start: int
    end: int


@dataclass
class Relation:
    """关系数据类"""

    subject: Entity
    predicate: str
    object: Entity
    confidence: float = 0.0


class ConfigurationInfo(TypedDict):
    config_path: str
    entity_types: list[str]
    entity_stats: dict[str, int]
    relation_types: list[str]
    relation_stats: dict[str, int]
    total_entities: int
    total_patterns: int


class ProcessTextStatistics(TypedDict):
    total_entities: int
    total_relations: int
    entity_types: dict[str, int]
    relation_types: dict[str, int]


class ProcessTextResult(TypedDict):
    entities: list[Entity]
    relations: list[Relation]
    statistics: ProcessTextStatistics
    error: NotRequired[str]


class EntityRelationExtractor:
    """实体关系提取器

    支持从新闻文本中提取实体和关系，配置通过YAML文件外化管理。
    """

    def __init__(self, config_path: str | None = None) -> None:
        """初始化实体关系提取器

        Args:
            config_path: 配置文件路径，默认使用 config/news/entity_relation_config.yaml
        """
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

        # 设置默认配置路径
        if config_path is None:
            config_path = "config/news/entity_relation_config.yaml"

        self.config_path = config_path
        self.config_manager = YamlConfigManager()
        self.predefined_entities: dict[str, list[str]] = {}
        self.relation_patterns: dict[str, list[str]] = {}

        # 加载配置
        self._load_configuration()

        self.logger.info("实体关系提取器初始化完成，配置文件: %s", config_path)

    def _load_configuration(self) -> None:
        """加载配置文件"""
        try:
            config_file = Path(self.config_path)
            if not config_file.exists():
                raise FileNotFoundError(f"配置文件不存在: {self.config_path}")

            # 加载配置数据
            config_data = self.config_manager.load_config(str(config_file))

            # 提取实体词典
            try:
                self.predefined_entities = _as_string_list_map(config_data.get("entities", {}))
            except ValueError as e:
                raise ValueError(str(e).replace("配置", "entities配置", 1)) from e

            # 提取关系模式
            try:
                self.relation_patterns = _as_string_list_map(config_data.get("relations", {}))
            except ValueError as e:
                raise ValueError(str(e).replace("配置", "relations配置", 1)) from e

            # 验证配置完整性
            self._validate_configuration()

            self.logger.info(
                "配置加载成功 - 实体类型: %s, 关系类型: %s",
                len(self.predefined_entities),
                len(self.relation_patterns),
            )

        except ENTITY_RELATION_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("配置加载失败: %s", e)
            # 使用空配置作为降级方案
            self.predefined_entities = {}
            self.relation_patterns = {}
            raise

    def _validate_configuration(self) -> None:
        """验证配置文件格式和内容"""
        # 验证实体配置
        if not isinstance(self.predefined_entities, dict):
            raise ValueError("entities配置必须是字典格式")

        for entity_type, entities in self.predefined_entities.items():
            if not isinstance(entities, list):
                raise ValueError(f"实体类型 '{entity_type}' 的值必须是列表格式")

            if not entities:
                self.logger.warning("实体类型 '%s' 为空列表", entity_type)

        # 验证关系配置
        if not isinstance(self.relation_patterns, dict):
            raise ValueError("relations配置必须是字典格式")

        for relation_type, patterns in self.relation_patterns.items():
            if not isinstance(patterns, list):
                raise ValueError(f"关系类型 '{relation_type}' 的值必须是列表格式")

            # 验证正则表达式格式
            for pattern in patterns:
                try:
                    re.compile(pattern)
                except re.error as e:
                    raise ValueError(f"关系模式 '{pattern}' 正则表达式格式错误: {e}") from e

    def reload_configuration(self) -> bool:
        """重新加载配置文件

        Returns:
            bool: 重载是否成功
        """
        try:
            self._load_configuration()
            self.logger.info("配置文件重载成功")
            return True
        except ENTITY_RELATION_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("配置文件重载失败: %s", e)
            return False

    def get_configuration_info(self) -> ConfigurationInfo:
        """获取当前配置信息

        Returns:
            dict: 配置信息摘要
        """
        entity_stats: dict[str, int] = {
            entity_type: len(entities) for entity_type, entities in self.predefined_entities.items()
        }

        relation_stats: dict[str, int] = {
            relation_type: len(patterns)
            for relation_type, patterns in self.relation_patterns.items()
        }

        return {
            "config_path": self.config_path,
            "entity_types": list(self.predefined_entities.keys()),
            "entity_stats": entity_stats,
            "relation_types": list(self.relation_patterns.keys()),
            "relation_stats": relation_stats,
            "total_entities": sum(entity_stats.values()),
            "total_patterns": sum(relation_stats.values()),
        }

    def extract_entities(self, text: str) -> list[Entity]:
        """从文本中提取实体

        Args:
            text: 输入文本

        Returns:
            list[Entity]: 提取的实体列表
        """
        entities: list[Entity] = []

        for entity_type, entity_list in self.predefined_entities.items():
            for entity_text in entity_list:
                # 查找实体在文本中的位置
                start = 0
                while True:
                    pos = text.find(entity_text, start)
                    if pos == -1:
                        break

                    entities.append(
                        Entity(
                            text=entity_text,
                            type=entity_type,
                            start=pos,
                            end=pos + len(entity_text),
                        )
                    )
                    start = pos + 1

        # 按位置排序
        entities.sort(key=lambda x: x.start)
        return entities

    def extract_relations(self, text: str, entities: list[Entity] | None = None) -> list[Relation]:
        """从文本中提取关系

        Args:
            text: 输入文本
            entities: 已提取的实体列表，如果为None则自动提取

        Returns:
            list[Relation]: 提取的关系列表
        """
        if entities is None:
            entities = self.extract_entities(text)

        relations: list[Relation] = []

        for relation_type, patterns in self.relation_patterns.items():
            for pattern in patterns:
                try:
                    matches = re.finditer(pattern, text)
                    for match in matches:
                        if len(match.groups()) >= 2:
                            subject_text = match.group(1).strip()
                            object_text = match.group(2).strip()

                            # 查找对应的实体
                            subject_entity = self._find_entity_by_text(subject_text, entities)
                            object_entity = self._find_entity_by_text(object_text, entities)

                            if subject_entity and object_entity:
                                relations.append(
                                    Relation(
                                        subject=subject_entity,
                                        predicate=relation_type,
                                        object=object_entity,
                                        # Hard constraint: do not fabricate certainty.
                                        # Pattern matching is not calibrated; keep confidence as "unknown".
                                        confidence=0.0,
                                    )
                                )
                except re.error as e:
                    self.logger.warning("关系模式匹配错误 '%s': %s", pattern, e)

        return relations

    def extract_entities_and_relations(self, text: str) -> tuple[list[Entity], list[Relation]]:
        """一次性提取实体和关系，供新闻分析器消费。"""
        entities = self.extract_entities(text)
        relations = self.extract_relations(text, entities)
        return entities, relations

    def _find_entity_by_text(self, text: str, entities: list[Entity]) -> Entity | None:
        """根据文本查找实体

        Args:
            text: 实体文本
            entities: 实体列表

        Returns:
            Entity | None: 匹配的实体或None
        """
        for entity in entities:
            if entity.text == text:
                return entity
        return None

    def process_text(self, text: str) -> ProcessTextResult:
        """处理文本，提取实体和关系

        Args:
            text: 输入文本

        Returns:
            dict: 包含实体和关系的处理结果
        """
        try:
            # 提取实体
            entities = self.extract_entities(text)

            # 提取关系
            relations = self.extract_relations(text, entities)

            # 统计信息
            entity_stats: dict[str, int] = {}
            for entity in entities:
                entity_stats[entity.type] = entity_stats.get(entity.type, 0) + 1

            relation_stats: dict[str, int] = {}
            for relation in relations:
                relation_stats[relation.predicate] = relation_stats.get(relation.predicate, 0) + 1

            result: ProcessTextResult = {
                "entities": entities,
                "relations": relations,
                "statistics": {
                    "total_entities": len(entities),
                    "total_relations": len(relations),
                    "entity_types": entity_stats,
                    "relation_types": relation_stats,
                },
            }

            self.logger.debug(
                "文本处理完成 - 实体: %s, 关系: %s",
                len(entities),
                len(relations),
            )

            return result

        except ENTITY_RELATION_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("文本处理失败: %s", e)
            return {
                "entities": [],
                "relations": [],
                "statistics": {
                    "total_entities": 0,
                    "total_relations": 0,
                    "entity_types": {},
                    "relation_types": {},
                },
                "error": str(e),
            }
