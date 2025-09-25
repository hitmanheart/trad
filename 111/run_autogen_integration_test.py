#!/usr/bin/env python3
"""
AutoGen集成测试脚本

验证autogen/generator.py策略生成能力，测试GeneratedStrategy与现有交易员协作，
确保策略自动生成和评估流程正常运行。
"""

import json
import os
import sys
import traceback

from datetime import datetime
from pathlib import Path

# 添加项目根目录到Python路径
sys.path.insert(0, os.path.abspath('.'))

from autogen.generated_strategy import GeneratedStrategy
from autogen.generator import StrategyGenerator
from autogen.search_space import IndicatorSpace, ParameterSpace, StrategySearchSpace
from core.logging.log_config import get_logger

# 初始化日志
logger = get_logger("AutoGenIntegrationTest")

class AutoGenIntegrationTester:
    """AutoGen集成测试器"""
    
    def __init__(self, output_dir: str):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.test_results = {
            "test_time": datetime.now().isoformat(),
            "tests": [],
            "summary": {
                "total_tests": 0,
                "passed": 0,
                "failed": 0,
                "errors": []
            }
        }
    
    def run_all_tests(self):
        """运行所有集成测试"""
        logger.info("=== AutoGen集成测试开始 ===")
        
        test_methods = [
            self.test_search_space_creation,
            self.test_strategy_generator_creation,
            self.test_strategy_generation,
            self.test_generated_strategy_structure,
            self.test_strategy_mutation,
            self.test_strategy_serialization
        ]
        
        for test_method in test_methods:
            try:
                logger.info(f"运行测试: {test_method.__name__}")
                result = test_method()
                self.test_results["tests"].append(result)
                if result["status"] == "PASS":
                    self.test_results["summary"]["passed"] += 1
                else:
                    self.test_results["summary"]["failed"] += 1
                    self.test_results["summary"]["errors"].append(result["error"])
            except Exception as e:
                error_msg = f"测试 {test_method.__name__} 执行异常: {str(e)}"
                logger.error(error_msg)
                logger.error(traceback.format_exc())
                self.test_results["tests"].append({
                    "test_name": test_method.__name__,
                    "status": "ERROR",
                    "error": error_msg,
                    "details": traceback.format_exc()
                })
                self.test_results["summary"]["failed"] += 1
                self.test_results["summary"]["errors"].append(error_msg)
        
        self.test_results["summary"]["total_tests"] = len(test_methods)
        
        # 保存测试结果
        self.save_test_results()
        
        # 输出测试摘要
        self.print_test_summary()
        
        logger.info("=== AutoGen集成测试完成 ===")
    
    def test_search_space_creation(self):
        """测试搜索空间创建"""
        try:
            # 创建指标空间
            sma_space = IndicatorSpace(
                name="SMA",
                indicator_class="indicators.sma.SMA",
                parameters=[
                    ParameterSpace(name="window", param_type="int", range=[5, 10, 20, 50])
                ]
            )
            
            rsi_space = IndicatorSpace(
                name="RSI",
                indicator_class="indicators.rsi.RSI",
                parameters=[
                    ParameterSpace(name="period", param_type="int", range=[14, 21, 28])
                ]
            )
            
            # 创建策略搜索空间
            search_space = StrategySearchSpace(
                entry_signals=[sma_space, rsi_space],
                exit_signals=[sma_space],
                stop_loss_rules=[],
                take_profit_rules=[]
            )
            
            # 验证搜索空间
            assert len(search_space.entry_signals) == 2
            assert len(search_space.exit_signals) == 1
            assert search_space.entry_signals[0].name == "SMA"
            assert search_space.entry_signals[1].name == "RSI"
            
            return {
                "test_name": "test_search_space_creation",
                "status": "PASS",
                "details": "搜索空间创建成功"
            }
        except Exception as e:
            return {
                "test_name": "test_search_space_creation",
                "status": "FAIL",
                "error": str(e),
                "details": traceback.format_exc()
            }
    
    def test_strategy_generator_creation(self):
        """测试策略生成器创建"""
        try:
            # 创建搜索空间
            search_space = self._create_test_search_space()
            
            # 创建策略生成器
            generator = StrategyGenerator(search_space)
            
            # 验证生成器
            assert generator is not None
            assert hasattr(generator, 'search_space')
            assert hasattr(generator, 'generate')
            assert hasattr(generator, 'mutate')
            
            return {
                "test_name": "test_strategy_generator_creation",
                "status": "PASS",
                "details": "策略生成器创建成功"
            }
        except Exception as e:
            return {
                "test_name": "test_strategy_generator_creation",
                "status": "FAIL",
                "error": str(e),
                "details": traceback.format_exc()
            }
    
    def test_strategy_generation(self):
        """测试策略生成"""
        try:
            # 创建生成器
            search_space = self._create_test_search_space()
            generator = StrategyGenerator(search_space)
            
            # 生成策略
            strategy = generator.generate("test_strategy_001")
            
            # 验证生成的策略
            assert strategy is not None
            assert isinstance(strategy, GeneratedStrategy)
            assert hasattr(strategy, 'parameters')
            assert hasattr(strategy, 'symbols')
            
            # 验证策略参数结构
            params = strategy.parameters
            assert 'indicators' in params
            assert 'buy_logic' in params
            assert 'sell_logic' in params
            
            return {
                "test_name": "test_strategy_generation",
                "status": "PASS",
                "details": f"策略生成成功，包含 {len(params['indicators'])} 个指标"
            }
        except Exception as e:
            return {
                "test_name": "test_strategy_generation",
                "status": "FAIL",
                "error": str(e),
                "details": traceback.format_exc()
            }
    
    def test_generated_strategy_structure(self):
        """测试生成策略的结构完整性"""
        try:
            # 创建生成器并生成策略
            search_space = self._create_test_search_space()
            generator = StrategyGenerator(search_space)
            strategy = generator.generate("test_strategy_002")
            
            # 验证策略结构
            params = strategy.parameters
            
            # 验证指标配置
            indicators = params.get('indicators', [])
            assert len(indicators) > 0, "策略应包含至少一个指标"
            
            for indicator in indicators:
                assert 'name' in indicator, "指标应包含name字段"
                assert 'id' in indicator, "指标应包含id字段"
                assert 'indicator_class' in indicator, "指标应包含indicator_class字段"
            
            # 验证买卖逻辑
            buy_logic = params.get('buy_logic', {})
            sell_logic = params.get('sell_logic', {})
            
            assert 'operator' in buy_logic, "买入逻辑应包含operator字段"
            assert 'conditions' in buy_logic, "买入逻辑应包含conditions字段"
            assert 'operator' in sell_logic, "卖出逻辑应包含operator字段"
            assert 'conditions' in sell_logic, "卖出逻辑应包含conditions字段"
            
            assert len(buy_logic['conditions']) > 0, "买入逻辑应包含至少一个条件"
            assert len(sell_logic['conditions']) > 0, "卖出逻辑应包含至少一个条件"
            
            return {
                "test_name": "test_generated_strategy_structure",
                "status": "PASS",
                "details": "策略结构验证通过"
            }
        except Exception as e:
            return {
                "test_name": "test_generated_strategy_structure",
                "status": "FAIL",
                "error": str(e),
                "details": traceback.format_exc()
            }
    
    def test_strategy_mutation(self):
        """测试策略变异功能"""
        try:
            # 创建生成器并生成原始策略
            search_space = self._create_test_search_space()
            generator = StrategyGenerator(search_space)
            original_strategy = generator.generate("test_strategy_003")
            
            # 执行变异
            mutated_strategy = generator.mutate(original_strategy)
            
            # 验证变异结果
            assert mutated_strategy is not None
            assert isinstance(mutated_strategy, GeneratedStrategy)
            
            # 验证变异策略仍保持完整结构
            params = mutated_strategy.parameters
            assert 'indicators' in params
            assert 'buy_logic' in params
            assert 'sell_logic' in params
            
            return {
                "test_name": "test_strategy_mutation",
                "status": "PASS",
                "details": "策略变异功能正常"
            }
        except Exception as e:
            return {
                "test_name": "test_strategy_mutation",
                "status": "FAIL",
                "error": str(e),
                "details": traceback.format_exc()
            }
    
    def test_strategy_serialization(self):
        """测试策略序列化和反序列化"""
        try:
            # 创建生成器并生成策略
            search_space = self._create_test_search_space()
            generator = StrategyGenerator(search_space)
            strategy = generator.generate("test_strategy_004")
            
            # 测试序列化
            strategy_dict = {
                "parameters": strategy.parameters,
                "symbols": strategy.symbols,
                "content": strategy.content
            }
            
            # 转换为JSON字符串
            json_str = json.dumps(strategy_dict, indent=2, ensure_ascii=False)
            
            # 从JSON恢复
            restored_dict = json.loads(json_str)
            
            # 验证恢复的数据
            assert 'parameters' in restored_dict
            assert 'symbols' in restored_dict
            # 将parameters转换为JSON再比较，确保数据结构一致
            original_params_json = json.dumps(strategy.parameters, sort_keys=True)
            restored_params_json = json.dumps(restored_dict['parameters'], sort_keys=True)
            assert restored_params_json == original_params_json
            assert restored_dict['symbols'] == strategy.symbols
            
            return {
                "test_name": "test_strategy_serialization",
                "status": "PASS",
                "details": "策略序列化功能正常"
            }
        except Exception as e:
            return {
                "test_name": "test_strategy_serialization",
                "status": "FAIL",
                "error": str(e),
                "details": traceback.format_exc()
            }
    
    def _create_test_search_space(self):
        """创建测试用的搜索空间"""
        sma_space = IndicatorSpace(
            name="SMA",
            indicator_class="indicators.sma.SMA",
            parameters=[
                ParameterSpace(name="window", param_type="int", range=[5, 10, 20, 50])
            ]
        )
        
        rsi_space = IndicatorSpace(
            name="RSI",
            indicator_class="indicators.rsi.RSI",
            parameters=[
                ParameterSpace(name="period", param_type="int", range=[14, 21, 28])
            ]
        )
        
        return StrategySearchSpace(
            entry_signals=[sma_space, rsi_space],
            exit_signals=[sma_space],
            stop_loss_rules=[],
            take_profit_rules=[]
        )
    
    def save_test_results(self):
        """保存测试结果"""
        results_file = self.output_dir / "autogen_integration_test_results.json"
        with open(results_file, 'w', encoding='utf-8') as f:
            json.dump(self.test_results, f, indent=2, ensure_ascii=False)
        logger.info(f"测试结果已保存到: {results_file}")
    
    def print_test_summary(self):
        """打印测试摘要"""
        summary = self.test_results["summary"]
        logger.info("\n=== 测试摘要 ===")
        logger.info(f"总测试数: {summary['total_tests']}")
        logger.info(f"通过: {summary['passed']}")
        logger.info(f"失败: {summary['failed']}")
        
        if summary['errors']:
            logger.info("\n=== 错误详情 ===")
            for i, error in enumerate(summary['errors'], 1):
                logger.info(f"{i}. {error}")
        
        # 计算成功率
        if summary['total_tests'] > 0:
            success_rate = (summary['passed'] / summary['total_tests']) * 100
            logger.info(f"\n成功率: {success_rate:.1f}%")

def main():
    """主函数"""
    # 确定输出目录
    run_dir = None
    for item in os.listdir("runs"):
        if item.startswith("test_run_") and os.path.isdir(os.path.join("runs", item)):
            run_dir = os.path.join("runs", item)
            break
    
    if not run_dir:
        logger.error("未找到测试运行目录")
        return 1
    
    output_dir = os.path.join(run_dir, "autogen_integration_test")
    
    try:
        # 创建测试器并运行测试
        tester = AutoGenIntegrationTester(output_dir)
        tester.run_all_tests()
        
        # 检查测试结果
        summary = tester.test_results["summary"]
        if summary["failed"] == 0:
            logger.info("\n🎉 所有AutoGen集成测试通过！")
            return 0
        else:
            logger.error(f"\n❌ {summary['failed']} 个测试失败")
            return 1
    
    except Exception as e:
        logger.error(f"AutoGen集成测试执行失败: {e}")
        logger.error(traceback.format_exc())
        return 1

if __name__ == "__main__":
    exit(main())
