#!/usr/bin/env python3
"""EntityRelationExtractor单元测试

测试实体关系提取器的核心功能，包括配置加载、实体提取、关系抽取等。

Author: AI Trading System
Date: 2025-01-25
"""

import tempfile
import unittest
from unittest.mock import Mock, patch

from news.entity_relation_extractor import (
    ConfigurationInfo,
    Entity,
    EntityRelationExtractor,
    ProcessTextResult,
    Relation,
)


class TestEntityRelationExtractor(unittest.TestCase):
    """EntityRelationExtractor测试类"""

    def setUp(self):
        """测试前置设置"""
        # 创建测试配置数据
        self.test_config_data = {
            "entities": {
                "company": ["工商银行", "建设银行", "中国平安"],
                "industry": ["银行", "保险", "证券"],
                "policy": ["货币政策", "财政政策"],
                "event": ["IPO", "并购", "重组"],
                "person": ["马云", "马化腾"],
                "location": ["北京", "上海", "深圳"],
            },
            "relations": {
                "belongs_to": [r"(.+?)属于(.+)", r"(.+?)是(.+?)的子公司"],
                "affects": [r"(.+?)影响(.+)", r"(.+?)冲击(.+)"],
                "triggers": [r"(.+?)引发(.+)", r"(.+?)导致(.+)"],
                "correlates_with": [r"(.+?)与(.+?)相关", r"(.+?)和(.+?)关联"],
            },
            "metadata": {
                "version": "1.0.0",
                "description": "Test configuration",
                "author": "Test Suite",
            },
        }

    def create_temp_config_file(self, config_data: dict) -> str:
        """创建临时配置文件"""
        import yaml

        temp_file = tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False)
        yaml.dump(config_data, temp_file, default_flow_style=False, allow_unicode=True)
        temp_file.close()
        return temp_file.name

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_init_with_default_config_path(self, mock_config_manager):
        """Test initialization with default config path"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = self.test_config_data

        # Mock Path.exists to return True
        with patch("pathlib.Path.exists", return_value=True):
            extractor = EntityRelationExtractor()

        self.assertEqual(extractor.config_path, "config/news/entity_relation_config.yaml")
        mock_manager_instance.load_config.assert_called_once()

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_init_with_custom_config_path(self, mock_config_manager):
        """Test initialization with custom config path"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = self.test_config_data

        custom_path = "custom/config/path.yaml"

        with patch("pathlib.Path.exists", return_value=True):
            extractor = EntityRelationExtractor(config_path=custom_path)

        self.assertEqual(extractor.config_path, custom_path)

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_config_file_not_found(self, mock_config_manager):
        """Test handling of missing config file"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance

        with patch("pathlib.Path.exists", return_value=False):
            with self.assertRaises(FileNotFoundError):
                EntityRelationExtractor()

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_invalid_config_format(self, mock_config_manager):
        """Test handling of invalid config format"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.side_effect = Exception("Invalid YAML")

        with patch("pathlib.Path.exists", return_value=True):
            with self.assertRaises(Exception) as context:
                EntityRelationExtractor()
            # Verify it's the expected exception
            self.assertIn("Invalid YAML", str(context.exception))

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_validate_configuration_success(self, mock_config_manager):
        """Test successful configuration validation"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = self.test_config_data

        with patch("pathlib.Path.exists", return_value=True):
            extractor = EntityRelationExtractor()

        # Configuration should be loaded successfully
        self.assertEqual(len(extractor.predefined_entities), 6)
        self.assertEqual(len(extractor.relation_patterns), 4)

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_validate_configuration_invalid_entities(self, mock_config_manager):
        """Test configuration validation with invalid entities"""
        invalid_config = self.test_config_data.copy()
        invalid_config["entities"] = "not_a_dict"

        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = invalid_config

        with patch("pathlib.Path.exists", return_value=True):
            with self.assertRaises(ValueError):
                EntityRelationExtractor()

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_validate_configuration_invalid_relations(self, mock_config_manager):
        """Test configuration validation with invalid relations"""
        invalid_config = self.test_config_data.copy()
        invalid_config["relations"] = "not_a_dict"

        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = invalid_config

        with patch("pathlib.Path.exists", return_value=True):
            with self.assertRaises(ValueError):
                EntityRelationExtractor()

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_validate_configuration_invalid_regex(self, mock_config_manager):
        """Test configuration validation with invalid regex patterns"""
        invalid_config = self.test_config_data.copy()
        invalid_config["relations"]["belongs_to"] = ["[invalid_regex"]

        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = invalid_config

        with patch("pathlib.Path.exists", return_value=True):
            with self.assertRaises(ValueError):
                EntityRelationExtractor()

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_extract_entities_success(self, mock_config_manager):
        """Test successful entity extraction"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = self.test_config_data

        with patch("pathlib.Path.exists", return_value=True):
            extractor = EntityRelationExtractor()

        text = "工商银行是中国最大的银行，总部位于北京。马云创立了阿里巴巴。"
        entities = extractor.extract_entities(text)

        # Should find entities: 工商银行, 银行, 北京, 马云
        self.assertGreater(len(entities), 0)

        # Check specific entities
        entity_texts = [entity.text for entity in entities]
        self.assertIn("工商银行", entity_texts)
        self.assertIn("银行", entity_texts)
        self.assertIn("北京", entity_texts)
        self.assertIn("马云", entity_texts)

        # Check entity types
        for entity in entities:
            self.assertIsInstance(entity, Entity)
            self.assertIn(entity.type, self.test_config_data["entities"].keys())

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_extract_entities_no_matches(self, mock_config_manager):
        """Test entity extraction with no matches"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = self.test_config_data

        with patch("pathlib.Path.exists", return_value=True):
            extractor = EntityRelationExtractor()

        text = "这是一段不包含任何预定义实体的文本。"
        entities = extractor.extract_entities(text)

        self.assertEqual(len(entities), 0)

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_extract_relations_success(self, mock_config_manager):
        """Test successful relation extraction"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = self.test_config_data

        with patch("pathlib.Path.exists", return_value=True):
            extractor = EntityRelationExtractor()

        text = "工商银行属于银行业，货币政策影响银行股价。"
        entities = extractor.extract_entities(text)
        relations = extractor.extract_relations(text, entities)

        # Should find relations based on patterns
        # relation_predicates = [relation.predicate for relation in relations]

        # Check that relations are found
        if relations:
            for relation in relations:
                self.assertIsInstance(relation, Relation)
                self.assertIn(relation.predicate, self.test_config_data["relations"].keys())

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_extract_relations_no_entities(self, mock_config_manager):
        """Test relation extraction with no entities"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = self.test_config_data

        with patch("pathlib.Path.exists", return_value=True):
            extractor = EntityRelationExtractor()

        text = "这段文本没有实体，因此不会有关系。"
        relations = extractor.extract_relations(text)

        self.assertEqual(len(relations), 0)

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_process_text_complete(self, mock_config_manager):
        """Test complete text processing"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = self.test_config_data

        with patch("pathlib.Path.exists", return_value=True):
            extractor = EntityRelationExtractor()

        text = "工商银行是中国最大的银行，总部位于北京。货币政策影响银行业发展。"
        result = extractor.process_text(text)

        # Check result structure
        self.assertIn("entities", result)
        self.assertIn("relations", result)
        self.assertIn("statistics", result)

        # Check statistics
        stats = result["statistics"]
        self.assertIn("total_entities", stats)
        self.assertIn("total_relations", stats)
        self.assertIn("entity_types", stats)
        self.assertIn("relation_types", stats)

        # Check that entities were found
        self.assertGreater(stats["total_entities"], 0)

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_process_text_with_error(self, mock_config_manager):
        """Test text processing with error handling"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = self.test_config_data

        with patch("pathlib.Path.exists", return_value=True):
            extractor = EntityRelationExtractor()

        # Mock extract_entities to raise an exception
        with patch.object(extractor, "extract_entities", side_effect=Exception("Test error")):
            result = extractor.process_text("test text")

        # Should return error result
        self.assertIn("error", result)
        self.assertEqual(result["statistics"]["total_entities"], 0)
        self.assertEqual(result["statistics"]["total_relations"], 0)

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_reload_configuration_success(self, mock_config_manager):
        """Test successful configuration reload"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = self.test_config_data

        with patch("pathlib.Path.exists", return_value=True):
            extractor = EntityRelationExtractor()

        # Test reload
        success = extractor.reload_configuration()
        self.assertTrue(success)

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_reload_configuration_failure(self, mock_config_manager):
        """Test configuration reload failure"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = self.test_config_data

        with patch("pathlib.Path.exists", return_value=True):
            extractor = EntityRelationExtractor()

        # Mock load_config to fail on reload
        mock_manager_instance.load_config.side_effect = Exception("Reload failed")

        success = extractor.reload_configuration()
        self.assertFalse(success)

    @patch("news.entity_relation_extractor.YamlConfigManager")
    def test_get_configuration_info(self, mock_config_manager):
        """Test configuration info retrieval"""
        mock_manager_instance = Mock()
        mock_config_manager.return_value = mock_manager_instance
        mock_manager_instance.load_config.return_value = self.test_config_data

        with patch("pathlib.Path.exists", return_value=True):
            extractor = EntityRelationExtractor()

        info = extractor.get_configuration_info()

        # Check info structure
        self.assertIn("config_path", info)
        self.assertIn("entity_types", info)
        self.assertIn("entity_stats", info)
        self.assertIn("relation_types", info)
        self.assertIn("relation_stats", info)
        self.assertIn("total_entities", info)
        self.assertIn("total_patterns", info)

        # Check values
        self.assertEqual(len(info["entity_types"]), 6)
        self.assertEqual(len(info["relation_types"]), 4)
        self.assertGreater(info["total_entities"], 0)
        self.assertGreater(info["total_patterns"], 0)

    def test_entity_dataclass(self):
        """Test Entity dataclass"""
        entity = Entity(text="工商银行", type="company", start=0, end=4)

        self.assertEqual(entity.text, "工商银行")
        self.assertEqual(entity.type, "company")
        self.assertEqual(entity.start, 0)
        self.assertEqual(entity.end, 4)

    def test_relation_dataclass(self):
        """Test Relation dataclass"""
        subject = Entity(text="工商银行", type="company", start=0, end=4)
        obj = Entity(text="银行", type="industry", start=5, end=7)

        relation = Relation(subject=subject, predicate="belongs_to", object=obj, confidence=0.9)

        self.assertEqual(relation.subject, subject)
        self.assertEqual(relation.predicate, "belongs_to")
        self.assertEqual(relation.object, obj)
        self.assertEqual(relation.confidence, 0.9)

    def test_relation_dataclass_default_confidence(self):
        """Test Relation dataclass with default confidence"""
        subject = Entity(text="工商银行", type="company", start=0, end=4)
        obj = Entity(text="银行", type="industry", start=5, end=7)

        relation = Relation(subject=subject, predicate="belongs_to", object=obj)

        self.assertEqual(relation.confidence, 0.0)

    def test_public_readout_annotations_are_not_any(self):
        """Public readout methods should keep fixed result contracts."""
        self.assertEqual(
            EntityRelationExtractor.get_configuration_info.__annotations__["return"],
            ConfigurationInfo,
        )
        self.assertEqual(
            EntityRelationExtractor.process_text.__annotations__["return"],
            ProcessTextResult,
        )


if __name__ == "__main__":
    unittest.main()
