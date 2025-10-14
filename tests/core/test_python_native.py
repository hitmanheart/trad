#!/usr/bin/env python3
"""
Test Python native encoding safety commit functionality
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from zcore.execution.native_commit_executor import NativeCommitExecutor

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))


class TestPythonNativeCommit(unittest.TestCase):
    """Test Python native encoding safety commit functionality"""

    def setUp(self):
        """Setup test environment"""
        self.executor = NativeCommitExecutor()

    def test_native_commit_functionality(self):
        """Test Python native encoding safety commit functionality"""
        print("\n" + "="*50)
        print("Testing Python Native Encoding Safety Commit")
        print("="*50)

        # 1. Check prerequisites
        print("\n1. Check prerequisites...")
        staged_files = self.executor._get_staged_files()
        print(f"Staged files count: {len(staged_files)}")

        # 2. Test file encoding detection
        print("\n2. Test file encoding detection...")
        if staged_files:
            encoding_result = self.executor._check_encoding_safety(staged_files)
            print(json.dumps(encoding_result, indent=2, ensure_ascii=False))
        else:
            print("Staging area is empty, skip encoding check")

        # 3. Test staged content validation
        print("\n3. Test staged content validation...")
        if staged_files:
            content_result = self.executor._validate_staged_content_native(staged_files)
            print(json.dumps(content_result, indent=2, ensure_ascii=False))
        else:
            print("Staging area is empty, skip content validation")

        # 4. Test commit execution
        print("\n4. Test commit execution...")
        if staged_files:
            commit_result = self.executor.execute_safe_commit("Test commit message")
            print(json.dumps(commit_result, indent=2, ensure_ascii=False))
        else:
            print("Staging area is empty, skip commit execution")

        print("\nPython native commit test completed")

    def test_encoding_detection(self):
        """Test encoding detection functionality"""
        # Create temporary test file
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False, encoding='utf-8') as f:
            f.write('# Test file with UTF-8 encoding\nprint("Hello World")\n')
            temp_file = f.name

        try:
            result = self.executor._check_encoding_safety([temp_file])
            self.assertIsInstance(result, dict)
            self.assertIn('safe', result)
        finally:
            os.unlink(temp_file)


if __name__ == '__main__':
    unittest.main()
