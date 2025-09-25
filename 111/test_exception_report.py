#!/usr/bin/env python3

import tempfile

from pathlib import Path

from core.exception_refactor import analyze_and_suggest_refactoring


def test_directory_report():
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir)
        
        # 创建测试文件
        file1 = temp_path / "test1.py"
        file1.write_text('''
class TestClass:
    def __init__(self):
        try:
            self.setup()
        except Exception:
            self.setup_failed = True
''')
        
        file2 = temp_path / "test2.py"
        file2.write_text('''
def load_config():
    try:
        with open('config.json') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
''')
        
        report = analyze_and_suggest_refactoring(str(temp_path))
        
        print('=== DIRECTORY REPORT START ===')
        print(report)
        print('=== DIRECTORY REPORT END ===')

if __name__ == '__main__':
    test_directory_report()
