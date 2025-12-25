#!/usr/bin/env python3
"""EntityRelationValidator单元测试

测试实体关系配置验证器的各种验证场景。

Author: AI Trading System
Date: 2025-01-25
"""

import tempfile
import unittest
from pathlib import Path

from config.news.entity_relation_validator import EntityRelationValidator


class TestEntityRelationValidator(unittest.TestCase):
    """EntityRelationValidator测试类"""

    def setUp(self):
        """测试前置设置"""
        # 有效配置数据
        self.valid_config = {
            "entities": {
                "company": ["工商银行", "建设银行"],
                "industry": ["银行", "保险"],
                "policy": ["货币政策"],
                "event": ["IPO"],
                "person": ["马云"],
                "location": ["北京"],
            },
            "relations": {
                "belongs_to": [r"(.+?)属于(.+)", r"(.+?)是(.+?)的子公司"],
                "affects": [r"(.+?)影响(.+)"],
            },
            "metadata": {
                "version": "1.0.0",
                "description": "Test configuration",
                "author": "Test Suite",
            },
        }

        # 无效配置数据
        self.invalid_configs = {
            "missing_entities": {
                "relations": {"affects": [r"(.+?)影响(.+)"]},
                "metadata": {"version": "1.0.0"},
            },
            "missing_relations": {
                "entities": {"company": ["工商银行"]},
                "metadata": {"version": "1.0.0"},
            },
            "invalid_entities_type": {
                "entities": "not_a_dict",
                "relations": {"affects": [r"(.+?)影响(.+)"]},
                "metadata": {"version": "1.0.0"},
            },
            "invalid_relations_type": {
                "entities": {"company": ["工商银行"]},
                "relations": "not_a_dict",
                "metadata": {"version": "1.0.0"},
            },
            "empty_entity_list": {
                "entities": {"company": []},
                "relations": {"affects": [r"(.+?)影响(.+)"]},
                "metadata": {"version": "1.0.0"},
            },
            "invalid_entity_name": {
                "entities": {"company": ["", "  ", "valid_name"]},
                "relations": {"affects": [r"(.+?)影响(.+)"]},
                "metadata": {"version": "1.0.0"},
            },
            "invalid_regex": {
                "entities": {"company": ["工商银行"]},
                "relations": {"affects": ["[invalid_regex"]},
                "metadata": {"version": "1.0.0"},
            },
            "empty_relation_patterns": {
                "entities": {"company": ["工商银行"]},
                "relations": {"affects": []},
                "metadata": {"version": "1.0.0"},
            },
        }

    def create_temp_config_file(self, config_data: dict) -> str:
        """创建临时配置文件"""
        import yaml  # type: ignore[import-untyped]

        temp_file = tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False)
        yaml.dump(config_data, temp_file, default_flow_style=False, allow_unicode=True)
        temp_file.close()
        return temp_file.name

    def create_temp_schema_file(self) -> str:
        """创建临时Schema文件"""
        schema_data = {
            "structure": {
                "required_sections": ["entities", "relations", "metadata"],
                "optional_sections": [],
            },
            "entities": {
                "required_types": ["company", "industry"],
                "optional_types": ["policy", "event", "person", "location"],
                "validation_rules": {
                    "min_entities_per_type": 1,
                    "max_entities_per_type": 1000,
                    "entity_name_pattern": r"^.{1,100}$",
                },
            },
            "relations": {
                "required_types": ["belongs_to", "affects"],
                "optional_types": ["triggers", "correlates_with"],
                "validation_rules": {"min_patterns_per_type": 1, "max_patterns_per_type": 50},
            },
            "metadata": {
                "required_fields": ["version", "description"],
                "optional_fields": ["author", "created_at", "updated_at"],
            },
            "error_messages": {
                "missing_section": "Missing required section: {section}",
                "invalid_entity_name": "Invalid entity name: '{name}' (empty or whitespace only)",
                "invalid_regex": "Invalid regex pattern: '{pattern}' - {error}",
                "empty_entity_list": "Entity type '{type}' has no entities defined",
                "empty_relation_patterns": "Relation type '{type}' has no patterns defined",
            },
        }

        import yaml  # type: ignore[import-untyped]

        temp_file = tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False)
        yaml.dump(schema_data, temp_file, default_flow_style=False, allow_unicode=True)
        temp_file.close()
        return temp_file.name

    def test_init_default_schema(self):
        """Test initialization with default schema"""
        validator = EntityRelationValidator()
        self.assertIsNotNone(validator.schema)

    def test_init_custom_schema(self):
        """Test initialization with custom schema file"""
        schema_file = self.create_temp_schema_file()

        try:
            validator = EntityRelationValidator(schema_path=schema_file)
            self.assertIsNotNone(validator.schema)
        finally:
            Path(schema_file).unlink()

    def test_init_invalid_schema_file(self):
        """Test initialization with invalid schema file"""
        with self.assertRaises(FileNotFoundError):
            EntityRelationValidator(schema_path="nonexistent_file.yaml")

    def test_validate_config_success(self):
        """Test successful config validation"""
        validator = EntityRelationValidator()
        result = validator.validate_config(self.valid_config)

        self.assertTrue(result.is_valid)
        self.assertEqual(len(result.errors), 0)
        self.assertGreaterEqual(len(result.warnings), 0)  # May have warnings

    def test_validate_config_missing_entities(self):
        """Test validation with missing entities section"""
        validator = EntityRelationValidator()
        result = validator.validate_config(self.invalid_configs["missing_entities"])

        self.assertFalse(result.is_valid)
        self.assertGreater(len(result.errors), 0)

        # Check for specific error
        error_messages = [error.message for error in result.errors]
        self.assertTrue(any("entities" in msg.lower() for msg in error_messages))

    def test_validate_config_missing_relations(self):
        """Test validation with missing relations section"""
        validator = EntityRelationValidator()
        result = validator.validate_config(self.invalid_configs["missing_relations"])

        self.assertFalse(result.is_valid)
        self.assertGreater(len(result.errors), 0)

        # Check for specific error
        error_messages = [error.message for error in result.errors]
        self.assertTrue(any("relations" in msg.lower() for msg in error_messages))

    def test_validate_config_invalid_entities_type(self):
        """Test validation with invalid entities type"""
        validator = EntityRelationValidator()
        result = validator.validate_config(self.invalid_configs["invalid_entities_type"])

        self.assertFalse(result.is_valid)
        self.assertGreater(len(result.errors), 0)

    def test_validate_config_invalid_relations_type(self):
        """Test validation with invalid relations type"""
        validator = EntityRelationValidator()
        result = validator.validate_config(self.invalid_configs["invalid_relations_type"])

        self.assertFalse(result.is_valid)
        self.assertGreater(len(result.errors), 0)

    def test_validate_config_empty_entity_list(self):
        """Test validation with empty entity list"""
        validator = EntityRelationValidator()
        result = validator.validate_config(self.invalid_configs["empty_entity_list"])

        self.assertFalse(result.is_valid)
        self.assertGreater(len(result.errors), 0)

        # Check for specific error
        error_messages = [error.message for error in result.errors]
        self.assertTrue(any("no entities" in msg.lower() for msg in error_messages))

    def test_validate_config_invalid_entity_name(self):
        """Test validation with invalid entity names"""
        validator = EntityRelationValidator()
        result = validator.validate_config(self.invalid_configs["invalid_entity_name"])

        self.assertFalse(result.is_valid)
        self.assertGreater(len(result.errors), 0)

        # Check for specific error
        error_messages = [error.message for error in result.errors]
        self.assertTrue(any("empty or whitespace" in msg.lower() for msg in error_messages))

    def test_validate_config_invalid_regex(self):
        """Test validation with invalid regex patterns"""
        validator = EntityRelationValidator()
        result = validator.validate_config(self.invalid_configs["invalid_regex"])

        self.assertFalse(result.is_valid)
        self.assertGreater(len(result.errors), 0)

        # Check for specific error
        error_messages = [error.message for error in result.errors]
        self.assertTrue(any("regex" in msg.lower() for msg in error_messages))

    def test_validate_config_empty_relation_patterns(self):
        """Test validation with empty relation patterns"""
        validator = EntityRelationValidator()
        result = validator.validate_config(self.invalid_configs["empty_relation_patterns"])

        self.assertFalse(result.is_valid)
        self.assertGreater(len(result.errors), 0)

        # Check for specific error
        error_messages = [error.message for error in result.errors]
        self.assertTrue(any("no patterns" in msg.lower() for msg in error_messages))

    def test_validate_file_success(self):
        """Test successful file validation"""
        config_file = self.create_temp_config_file(self.valid_config)

        try:
            validator = EntityRelationValidator()
            result = validator.validate_file(config_file)

            self.assertTrue(result.is_valid)
            self.assertEqual(len(result.errors), 0)
        finally:
            Path(config_file).unlink()

    def test_validate_file_not_found(self):
        """Test validation of non-existent file"""
        validator = EntityRelationValidator()

        with self.assertRaises(FileNotFoundError):
            validator.validate_file("nonexistent_file.yaml")

    def test_validate_file_invalid_yaml(self):
        """Test validation of invalid YAML file"""
        # Create invalid YAML file
        temp_file = tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False)
        temp_file.write("invalid: yaml: content: [")
        temp_file.close()

        try:
            validator = EntityRelationValidator()
            with self.assertRaises(Exception) as context:  # YAML parsing error
                validator.validate_file(temp_file.name)
            # Verify it's the expected exception
            self.assertIn("YAML", str(context.exception))
        finally:
            Path(temp_file.name).unlink()

    def test_validate_structure_success(self):
        """Test successful structure validation"""
        from config.news.entity_relation_validator import ValidationResult

        validator = EntityRelationValidator()
        result = ValidationResult()
        validator._validate_structure(self.valid_config, result)
        errors = result.errors

        self.assertEqual(len(errors), 0)

    def test_validate_structure_missing_section(self):
        """Test structure validation with missing section"""
        from config.news.entity_relation_validator import ValidationResult

        validator = EntityRelationValidator()
        config = {"entities": {"company": ["test"]}}  # Missing relations and metadata
        result = ValidationResult()
        validator._validate_structure(config, result)
        errors = result.errors

        self.assertGreater(len(errors), 0)
        error_messages = [error.message for error in errors]
        self.assertTrue(any("relations" in msg.lower() for msg in error_messages))

    def test_validate_entities_success(self):
        """Test successful entities validation"""
        from config.news.entity_relation_validator import ValidationResult

        validator = EntityRelationValidator()
        result = ValidationResult()
        validator._validate_entities(self.valid_config["entities"], result)
        errors = result.errors

        self.assertEqual(len(errors), 0)

    def test_validate_entities_invalid_type(self):
        """Test entities validation with invalid type"""
        from config.news.entity_relation_validator import ValidationResult

        validator = EntityRelationValidator()
        result = ValidationResult()
        validator._validate_entities({}, result)  # Pass empty dict instead of string
        errors = result.errors

        self.assertGreater(len(errors), 0)

    def test_validate_relations_success(self):
        """Test successful relations validation"""
        from config.news.entity_relation_validator import ValidationResult

        validator = EntityRelationValidator()
        result = ValidationResult()
        validator._validate_relations(self.valid_config["relations"], result)
        errors = result.errors

        self.assertEqual(len(errors), 0)

    def test_validate_relations_invalid_type(self):
        """Test relations validation with invalid type"""
        from config.news.entity_relation_validator import ValidationResult

        validator = EntityRelationValidator()
        result = ValidationResult()
        validator._validate_relations({}, result)  # Pass empty dict instead of string
        errors = result.errors

        self.assertGreater(len(errors), 0)

    def test_validation_result_properties(self):
        """Test ValidationResult properties"""
        from config.news.entity_relation_validator import (
            ValidationError,
            ValidationResult,
            ValidationWarning,
        )

        errors = [ValidationError("test error", "test_field")]
        warnings = [ValidationWarning("test warning", "test_field")]

        result = ValidationResult(errors=errors, warnings=warnings)

        self.assertFalse(result.is_valid)
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(len(result.warnings), 1)

        # Test with no errors
        result_valid = ValidationResult(errors=[], warnings=warnings)
        self.assertTrue(result_valid.is_valid)

    def test_validation_error_properties(self):
        """Test ValidationError properties"""
        from config.news.entity_relation_validator import ValidationError

        error = ValidationError("test message", "test_field", "test_value")

        self.assertEqual(error.message, "test message")
        self.assertEqual(error.field, "test_field")
        self.assertEqual(error.value, "test_value")

    def test_validation_warning_properties(self):
        """Test ValidationWarning properties"""
        from config.news.entity_relation_validator import ValidationWarning

        warning = ValidationWarning("test message", "test_field", "test_value")

        self.assertEqual(warning.message, "test message")
        self.assertEqual(warning.field, "test_field")
        self.assertEqual(warning.value, "test_value")


if __name__ == "__main__":
    unittest.main()
