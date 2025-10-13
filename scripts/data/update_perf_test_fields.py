import pathlib

path = pathlib.Path('tests/contracts/test_performance_metrics_contract.py')
text = path.read_text(encoding='utf-8')
old = '''        # 验证每个字段都存在
        for field in expected_fields:
            assert hasattr(metrics, field), f"缺少必需字段: {field}"
        
        # 验证字段数量40
        actual_fields = [attr for attr in dir(metrics) 
                        if not attr.startswith('_') and attr != 'to_dict']
        assert len(actual_fields) == 40, f"字段数量错误: 实际{len(actual_fields)}, 期望40"
'''
new = '''        # 验证每个字段都存在
        for field in expected_fields:
            assert hasattr(metrics, field), f"缺少必需字段: {field}"

        # 使用dataclasses.fields确保字段数量
        actual_fields = [field_meta.name for field_meta in fields(PerformanceMetrics)]
        assert len(actual_fields) == 40, f"字段数量错误: 实际{len(actual_fields)}, 期望40"
        assert set(actual_fields) == set(expected_fields)
'''
if old not in text:
    raise SystemExit('pattern not found')
path.write_text(text.replace(old, new, 1), encoding='utf-8')
