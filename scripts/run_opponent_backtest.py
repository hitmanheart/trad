"""执行OpponentAnalyzer历史回测验证

测试OpponentAnalyzer的预测准确率（T+3验证）
"""

import sys
from datetime import datetime, timedelta

print("=" * 80)
print("OpponentAnalyzer历史回测验证")
print("=" * 80)
print(f"开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

try:
    # 导入必要的类
    import importlib.util

    # 导入OpponentAnalyzer
    spec_analyzer = importlib.util.spec_from_file_location(
        "opponent_analyzer", "/app/strategies/opponent_analyzer.py"
    )
    analyzer_module = importlib.util.module_from_spec(spec_analyzer)
    spec_analyzer.loader.exec_module(analyzer_module)
    OpponentAnalyzer = analyzer_module.OpponentAnalyzer

    # 导入DataLoader
    from trad_data.loader.data_loader import DataLoader

    # 导入Validator
    spec_validator = importlib.util.spec_from_file_location(
        "opponent_analyzer_validator", "/app/strategies/opponent_analyzer_validator.py"
    )
    validator_module = importlib.util.module_from_spec(spec_validator)
    spec_validator.loader.exec_module(validator_module)
    OpponentAnalyzerValidator = validator_module.OpponentAnalyzerValidator

    # 创建实例
    opponent_analyzer = OpponentAnalyzer()
    data_loader = DataLoader.get_instance()
    validator = OpponentAnalyzerValidator(
        opponent_analyzer=opponent_analyzer, data_loader=data_loader, validation_window=3
    )
    print("✅ OpponentAnalyzerValidator初始化成功")

    # 设置回测参数
    end_date = datetime.now()
    start_date = end_date - timedelta(days=30)  # 最近30天

    # 测试股票列表（Top 10）
    test_symbols = [
        "000001.SZ",  # 平安银行
        "600000.SH",  # 浦发银行
        "000002.SZ",  # 万科A
        "600519.SH",  # 贵州茅台
        "000858.SZ",  # 五粮液
    ]

    print("\n回测参数:")
    print(f"  时间范围: {start_date.strftime('%Y-%m-%d')} ~ {end_date.strftime('%Y-%m-%d')}")
    print(f"  测试股票: {len(test_symbols)}只")
    print("  验证窗口: T+3天")
    print("\n开始执行回测...\n")

    # 执行回测
    result = validator.validate_historical_predictions(
        start_date=start_date.strftime("%Y-%m-%d"),
        end_date=end_date.strftime("%Y-%m-%d"),
        symbols=test_symbols,
    )

    print("\n" + "=" * 80)
    print("回测结果")
    print("=" * 80)

    # 总体准确率
    total = result["overall"]["total"]
    correct = result["overall"]["correct"]
    accuracy = result["overall"]["accuracy"]

    print("\n【总体准确率】")
    print(f"  总预测数: {total}")
    print(f"  正确预测: {correct}")
    print(f"  准确率: {accuracy:.2%}")

    # 判断是否达标
    if total > 0:
        if accuracy >= 0.70:
            print("  ✅ 准确率达标（目标70%）")
            status = "PASS"
        else:
            print(f"  ⚠️ 准确率未达标（目标70%，实际{accuracy:.2%}）")
            status = "FAIL"
    else:
        print("  ⚠️ 无有效预测数据，无法验证准确率")
        status = "NO_DATA"

    # 分模式准确率
    if result["by_pattern"]:
        print("\n【分模式准确率】")
        for pattern, stats in result["by_pattern"].items():
            if stats["total"] > 0:
                pattern_accuracy = stats["correct"] / stats["total"]
                print(
                    f"  {pattern:20s}: {pattern_accuracy:6.2%} "
                    f"({stats['correct']}/{stats['total']})"
                )

    # 分阶段准确率
    if result["by_stage"]:
        print("\n【分阶段准确率】")
        for stage, stats in result["by_stage"].items():
            if stats["total"] > 0:
                stage_accuracy = stats["correct"] / stats["total"]
                print(f"  {stage:20s}: {stage_accuracy:6.2%} ({stats['correct']}/{stats['total']})")

    print("\n" + "=" * 80)
    print(f"回测完成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"验证状态: {status}")
    print("=" * 80)

    # 返回状态码
    if status == "PASS":
        sys.exit(0)
    elif status == "NO_DATA":
        print("\n💡 提示: 需要先运行OpponentAnalyzer生成历史分析数据")
        sys.exit(2)
    else:
        sys.exit(1)

except Exception as e:
    print(f"\n❌ 回测失败: {e}")
    import traceback

    traceback.print_exc()
    sys.exit(1)
