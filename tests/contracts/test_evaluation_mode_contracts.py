"""
EvaluationMode 契约测试

验证 EvaluationMode 枚举在整个系统中的一致性和兼容性，
确保所有评估器正确实现模式支持接口。

测试覆盖：
1. 枚举值一致性测试
2. 接口协议实现测试
3. I/O对齐矩阵验证测试
4. 字符串兼容性测试
5. 评估器模式支持测试
"""


import pytest

from contracts.evaluation_contracts import EvaluationMode
from contracts.evaluation_mode_interface_contract import (
    EVALUATION_MODE_CONTRACTS,
    EVALUATOR_MODE_COMPATIBILITY,
    STRING_TO_ENUM_MAPPING,
    convert_string_to_enum,
    get_mode_contract,
    validate_evaluator_mode_support,
)
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator


class TestEvaluationModeEnumConsistency:
    """测试 EvaluationMode 枚举的一致性"""
    
    def test_all_enum_values_have_contracts(self):
        """测试所有枚举值都有对应的契约定义"""
        for mode in EvaluationMode:
            assert mode in EVALUATION_MODE_CONTRACTS, (
                f"EvaluationMode.{mode.name} 缺少契约定义"
            )
    
    def test_contract_modes_match_enum(self):
        """测试契约中的模式与枚举值匹配"""
        for mode, contract in EVALUATION_MODE_CONTRACTS.items():
            assert contract.mode == mode, (
                f"契约模式 {contract.mode} 与键 {mode} 不匹配"
            )
    
    def test_string_mapping_covers_all_modes(self):
        """测试字符串映射覆盖所有枚举值"""
        mapped_modes = set(STRING_TO_ENUM_MAPPING.values())
        all_modes = set(EvaluationMode)
        
        assert mapped_modes == all_modes, (
            f"字符串映射缺少模式: {all_modes - mapped_modes}"
        )
    
    def test_no_duplicate_string_mappings(self):
        """测试字符串映射无重复值"""
        string_keys = list(STRING_TO_ENUM_MAPPING.keys())
        assert len(string_keys) == len(set(string_keys)), (
            "字符串映射存在重复键"
        )


class TestEvaluationModeSupport:
    """测试 EvaluationModeSupport 协议实现"""
    
    def test_unified_training_evaluator_implements_protocol(self):
        """测试 UnifiedTrainingEvaluator 实现了协议"""
        evaluator = UnifiedTrainingEvaluator()
        
        # 检查协议方法存在
        assert hasattr(evaluator, 'get_supported_modes')
        assert hasattr(evaluator, 'get_supported_mode_values')
        assert hasattr(evaluator, 'validate_config')  # 包含模式验证逻辑
        
        # 检查方法签名
        supported_modes = evaluator.get_supported_modes()
        assert isinstance(supported_modes, list)
        assert all(isinstance(mode, EvaluationMode) for mode in supported_modes)
        
        supported_values = evaluator.get_supported_mode_values()
        assert isinstance(supported_values, list)
        assert all(isinstance(value, str) for value in supported_values)
    
    def test_supported_modes_consistency(self):
        """测试支持的模式与字符串值的一致性"""
        evaluator = UnifiedTrainingEvaluator()
        
        supported_modes = evaluator.get_supported_modes()
        supported_values = evaluator.get_supported_mode_values()
        
        # 数量应该一致
        assert len(supported_modes) == len(supported_values)
        
        # 值应该对应
        expected_values = [mode.value for mode in supported_modes]
        assert set(supported_values) == set(expected_values)


class TestContractDefinitions:
    """测试契约定义的完整性和正确性"""
    
    @pytest.mark.parametrize("mode", list(EvaluationMode))
    def test_contract_has_required_fields(self, mode):
        """测试每个契约都有必需字段"""
        contract = EVALUATION_MODE_CONTRACTS[mode]
        
        # 检查必需属性
        assert hasattr(contract, 'mode')
        assert hasattr(contract, 'description')
        assert hasattr(contract, 'required_config_fields')
        assert hasattr(contract, 'optional_config_fields')
        assert hasattr(contract, 'expected_output_fields')
        assert hasattr(contract, 'processing_requirements')
        
        # 检查字段类型
        assert isinstance(contract.description, str)
        assert isinstance(contract.required_config_fields, list)
        assert isinstance(contract.optional_config_fields, list)
        assert isinstance(contract.expected_output_fields, list)
        assert isinstance(contract.processing_requirements, dict)
    
    @pytest.mark.parametrize("mode", list(EvaluationMode))
    def test_contract_fields_are_non_empty(self, mode):
        """测试契约字段非空"""
        contract = EVALUATION_MODE_CONTRACTS[mode]
        
        assert contract.description.strip(), f"{mode} 描述不能为空"
        assert len(contract.required_config_fields) > 0, f"{mode} 必需配置字段不能为空"
        assert len(contract.expected_output_fields) > 0, f"{mode} 期望输出字段不能为空"
    
    def test_common_config_fields_consistency(self):
        """测试通用配置字段的一致性"""
        common_required = ["symbol", "initial_capital"]
        common_optional = ["benchmark_symbol", "risk_free_rate", "commission", "slippage"]
        
        for mode, contract in EVALUATION_MODE_CONTRACTS.items():
            # 大多数模式应该包含基础字段
            if mode not in [EvaluationMode.PRODUCTION]:  # 生产模式可能有特殊要求
                for field in common_required:
                    if field not in contract.required_config_fields:
                        # 允许在可选字段中
                        assert field in contract.optional_config_fields, (
                            f"{mode} 缺少通用字段 {field}"
                        )


class TestStringCompatibility:
    """测试字符串兼容性功能"""
    
    @pytest.mark.parametrize("string_mode,expected_enum", [
        ("training", EvaluationMode.TRAINING),
        ("validation", EvaluationMode.VALIDATION),
        ("testing", EvaluationMode.TESTING),
        ("production", EvaluationMode.PRODUCTION),
        ("backtest", EvaluationMode.BACKTEST),
        ("forward_test", EvaluationMode.FORWARD_TEST),
        ("cross_validation", EvaluationMode.CROSS_VALIDATION),
        ("monte_carlo", EvaluationMode.MONTE_CARLO),
        # 扩展交易模式（整合111目录）
        ("live_trading", EvaluationMode.LIVE_TRADING),
        ("paper_trading", EvaluationMode.PAPER_TRADING),
        ("walk_forward", EvaluationMode.WALK_FORWARD),
        ("bootstrap", EvaluationMode.BOOTSTRAP),
        # 兼容性映射
        ("train", EvaluationMode.TRAINING),
        ("val", EvaluationMode.VALIDATION),
        ("test", EvaluationMode.TESTING),
        ("prod", EvaluationMode.PRODUCTION),
        ("bt", EvaluationMode.BACKTEST),
        ("ft", EvaluationMode.FORWARD_TEST),
        ("cv", EvaluationMode.CROSS_VALIDATION),
        ("mc", EvaluationMode.MONTE_CARLO),
        # 扩展交易模式兼容性映射
        ("live", EvaluationMode.LIVE_TRADING),
        ("paper", EvaluationMode.PAPER_TRADING),
        ("wf", EvaluationMode.WALK_FORWARD),
        ("bs", EvaluationMode.BOOTSTRAP),
    ])
    def test_string_to_enum_conversion(self, string_mode, expected_enum):
        """测试字符串到枚举的转换"""
        result = convert_string_to_enum(string_mode)
        assert result == expected_enum
    
    def test_invalid_string_raises_error(self):
        """测试无效字符串抛出错误"""
        with pytest.raises(ValueError, match="不支持的评估模式"):
            convert_string_to_enum("invalid_mode")
    
    def test_get_mode_contract_success(self):
        """测试获取模式契约成功"""
        contract = get_mode_contract(EvaluationMode.TRAINING)
        assert contract.mode == EvaluationMode.TRAINING
        assert contract.description
    
    def test_get_mode_contract_invalid_mode(self):
        """测试获取无效模式契约抛出错误"""
        # 由于所有枚举值都有契约定义，这个测试实际上验证函数的健壮性
        # 我们可以测试函数对None值的处理
        with pytest.raises((ValueError, AttributeError)):
            get_mode_contract(None)


class TestEvaluatorCompatibility:
    """测试评估器兼容性矩阵"""
    
    def test_all_evaluators_have_compatibility_info(self):
        """测试所有评估器都有兼容性信息"""
        expected_evaluators = [
            "UnifiedTrainingEvaluator",
            "RLUnifiedEvaluator", 
            "SSOTEvaluator",
            "BacktestEngine"
        ]
        
        for evaluator in expected_evaluators:
            assert evaluator in EVALUATOR_MODE_COMPATIBILITY, (
                f"评估器 {evaluator} 缺少兼容性信息"
            )
    
    @pytest.mark.parametrize("evaluator_name", list(EVALUATOR_MODE_COMPATIBILITY.keys()))
    def test_evaluator_compatibility_structure(self, evaluator_name):
        """测试评估器兼容性信息结构"""
        compat_info = EVALUATOR_MODE_COMPATIBILITY[evaluator_name]
        
        assert "supported_modes" in compat_info
        assert "default_mode" in compat_info
        assert "notes" in compat_info
        
        supported_modes = compat_info["supported_modes"]
        default_mode = compat_info["default_mode"]
        
        assert isinstance(supported_modes, list)
        assert len(supported_modes) > 0
        assert all(isinstance(mode, EvaluationMode) for mode in supported_modes)
        assert isinstance(default_mode, EvaluationMode)
        assert default_mode in supported_modes
    
    @pytest.mark.parametrize("evaluator_name,mode", [
        ("UnifiedTrainingEvaluator", EvaluationMode.TRAINING),
        ("UnifiedTrainingEvaluator", EvaluationMode.VALIDATION),
        ("UnifiedTrainingEvaluator", EvaluationMode.TESTING),
        ("UnifiedTrainingEvaluator", EvaluationMode.PRODUCTION),
        # 整合111目录：RL评估模式
        ("UnifiedTrainingEvaluator", EvaluationMode.BACKTEST),
        ("UnifiedTrainingEvaluator", EvaluationMode.FORWARD_TEST),
        ("UnifiedTrainingEvaluator", EvaluationMode.CROSS_VALIDATION),
        ("UnifiedTrainingEvaluator", EvaluationMode.MONTE_CARLO),
        # 整合111目录：扩展交易模式
        ("UnifiedTrainingEvaluator", EvaluationMode.LIVE_TRADING),
        ("UnifiedTrainingEvaluator", EvaluationMode.PAPER_TRADING),
        ("UnifiedTrainingEvaluator", EvaluationMode.WALK_FORWARD),
        ("UnifiedTrainingEvaluator", EvaluationMode.BOOTSTRAP),
        ("RLUnifiedEvaluator", EvaluationMode.BACKTEST),
        ("SSOTEvaluator", EvaluationMode.TRAINING),
        ("BacktestEngine", EvaluationMode.BACKTEST),
        ("BacktestEngine", EvaluationMode.WALK_FORWARD),
    ])
    def test_validate_evaluator_mode_support_positive(self, evaluator_name, mode):
        """测试评估器模式支持验证（正面案例）"""
        assert validate_evaluator_mode_support(evaluator_name, mode)
    
    @pytest.mark.parametrize("evaluator_name,mode", [
        # 这些组合应该不被支持（负面测试案例）
        ("RLUnifiedEvaluator", EvaluationMode.PRODUCTION),
        ("RLUnifiedEvaluator", EvaluationMode.LIVE_TRADING),
        ("SSOTEvaluator", EvaluationMode.BACKTEST),
        ("SSOTEvaluator", EvaluationMode.MONTE_CARLO),
        ("BacktestEngine", EvaluationMode.TRAINING),
        ("BacktestEngine", EvaluationMode.PRODUCTION),
        ("BacktestEngine", EvaluationMode.LIVE_TRADING),
    ])
    def test_validate_evaluator_mode_support_negative(self, evaluator_name, mode):
        """测试评估器模式支持验证（负面案例）"""
        assert not validate_evaluator_mode_support(evaluator_name, mode)
    
    def test_validate_unknown_evaluator(self):
        """测试未知评估器返回False"""
        assert not validate_evaluator_mode_support("UnknownEvaluator", EvaluationMode.TRAINING)


class TestIOAlignmentMatrix:
    """测试I/O对齐矩阵的完整性"""
    
    def test_training_modes_have_consistent_io(self):
        """测试训练相关模式有一致的I/O"""
        training_modes = [
            EvaluationMode.TRAINING,
            EvaluationMode.VALIDATION,
            EvaluationMode.TESTING
        ]
        
        common_required = ["symbol", "start_date", "end_date", "initial_capital"]
        common_output = ["total_return", "annualized_return", "volatility", "max_drawdown", "sharpe_ratio"]
        
        for mode in training_modes:
            contract = EVALUATION_MODE_CONTRACTS[mode]
            
            # 检查必需输入字段
            for field in common_required:
                assert field in contract.required_config_fields, (
                    f"{mode} 缺少必需字段 {field}"
                )
            
            # 检查通用输出字段
            for field in common_output:
                assert field in contract.expected_output_fields, (
                    f"{mode} 缺少输出字段 {field}"
                )
    
    def test_rl_modes_have_specialized_io(self):
        """测试RL模式有专门的I/O"""
        rl_modes = [
            EvaluationMode.BACKTEST,
            EvaluationMode.FORWARD_TEST,
            EvaluationMode.CROSS_VALIDATION,
            EvaluationMode.MONTE_CARLO
        ]
        
        for mode in rl_modes:
            contract = EVALUATION_MODE_CONTRACTS[mode]
            
            # RL模式应该有特殊的处理要求
            assert "data_split" in contract.processing_requirements
            assert "validation" in contract.processing_requirements
            assert "metrics_focus" in contract.processing_requirements
    
    def test_production_mode_has_realtime_requirements(self):
        """测试生产模式有实时要求"""
        contract = EVALUATION_MODE_CONTRACTS[EvaluationMode.PRODUCTION]
        
        # 生产模式应该有实时数据源要求
        assert "real_time_data_source" in contract.required_config_fields
        
        # 应该有实时输出字段
        realtime_outputs = ["real_time_return", "current_drawdown", "live_sharpe_ratio"]
        for field in realtime_outputs:
            assert field in contract.expected_output_fields, (
                f"生产模式缺少实时输出字段 {field}"
            )
        
        # 处理要求应该包含实时流
        assert contract.processing_requirements["data_split"] == "real_time_stream"


class TestIntegrationWithExistingCode:
    """测试与现有代码的集成"""
    
    def test_unified_training_evaluator_mode_support(self):
        """测试 UnifiedTrainingEvaluator 的模式支持"""
        evaluator = UnifiedTrainingEvaluator()
        supported_modes = evaluator.get_supported_modes()
        
        # 应该支持基础训练模式
        expected_modes = [
            EvaluationMode.TRAINING,
            EvaluationMode.VALIDATION,
            EvaluationMode.TESTING,
            EvaluationMode.PRODUCTION
        ]
        
        for mode in expected_modes:
            assert mode in supported_modes, f"UnifiedTrainingEvaluator 应该支持 {mode}"
    
    def test_mode_validation_in_config(self):
        """测试配置中的模式验证"""
        import datetime

        from contracts.unified_evaluator_schema import EvaluationConfig
        
        # 测试有效模式
        config = EvaluationConfig(
            mode=EvaluationMode.TRAINING,
            start_date=datetime.datetime(2023, 1, 1),
            end_date=datetime.datetime(2023, 12, 31)
        )
        
        evaluator = UnifiedTrainingEvaluator()
        # 应该不抛出异常
        evaluator.validate_config(config)
    
    def test_backward_compatibility_with_strings(self):
        """测试与字符串的向后兼容性"""
        import datetime

        from contracts.unified_evaluator_schema import EvaluationConfig
        
        # 测试字符串模式（向后兼容）
        config = EvaluationConfig(
            mode="training",  # 字符串模式
            start_date=datetime.datetime(2023, 1, 1),
            end_date=datetime.datetime(2023, 12, 31)
        )
        
        evaluator = UnifiedTrainingEvaluator()
        # 应该能够处理字符串模式
        evaluator.validate_config(config)