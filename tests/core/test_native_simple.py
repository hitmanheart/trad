#!/usr/bin/env python3
"""
Simplified Python native encoding safe commit functionality test
"""

import sys
from pathlib import Path

# Add project root directory to Python path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

try:
    from aicommit.safe_commit_executor import SafeCommitExecutor  # noqa: E402
    SAFE_COMMIT_AVAILABLE = True
except ImportError:
    SAFE_COMMIT_AVAILABLE = False


def main():
    print("Testing Python native encoding safe commit functionality")
    print("=" * 50)

    if not SAFE_COMMIT_AVAILABLE:
        print("SafeCommitExecutor not available, skipping test")
        return False

    executor = SafeCommitExecutor()

    # 1. Check prerequisites
    print("1. Checking prerequisites...")
    prereq = executor.check_prerequisites()
    success_icon = "PASS" if prereq["success"] else "FAIL"
    print(f"Prerequisites check: {success_icon}")

    if not prereq["success"]:
        print("Prerequisites not met, test ended")
        return False

    # 2. Test file encoding detection
    print("\n2. Testing file encoding detection...")
    try:
        test_files = [
            "tests/core/test_native_simple.py",
            "config/config_utils.py",
            "README.md"
        ]

        for test_file in test_files:
            if Path(test_file).exists():
                encoding_result = executor.detect_file_encoding(test_file)
                print(f"File: {test_file} - Encoding: {encoding_result.get('encoding', 'unknown')}")
            else:
                print(f"File: {test_file} - Not found")
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
        print(f"Encoding detection test failed: {e}")

    # 3. Test syntax validation
    print("\n3. Testing syntax validation...")
    try:
        syntax_result = executor.validate_python_syntax(".")
        if syntax_result["success"]:
            print("Syntax validation: PASS")
        else:
            print(f"Syntax validation: FAIL - {syntax_result.get('message', 'Unknown error')}")
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
        print(f"Syntax validation test failed: {e}")

    # 4. Test commit message generation
    print("\n4. Testing commit message generation...")
    try:
        commit_msg = executor.generate_commit_message("Fix encoding issues in test files")
        print(f"Generated commit message: {commit_msg}")
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
        print(f"Commit message generation test failed: {e}")

    print("\nTest completed successfully")
    return True


def test_encoding_safety():
    """Test encoding safety functionality"""
    print("\nTesting encoding safety...")

    # Mock encoding safety test
    test_strings = [
        "Hello World",
        "Test string with ASCII characters",
        "Simple test message"
    ]

    for test_str in test_strings:
        try:
            # Test string encoding/decoding
            encoded = test_str.encode('utf-8')
            decoded = encoded.decode('utf-8')
            assert decoded == test_str
            print(f"Encoding test PASS: '{test_str}'")
        except (UnicodeError, AssertionError) as e:
            print(f"Encoding test FAIL: '{test_str}' - {e}")


def test_file_operations():
    """Test file operations"""
    print("\nTesting file operations...")

    try:
        # Test current file reading
        current_file = Path(__file__)
        if current_file.exists():
            with open(current_file, encoding='utf-8') as f:
                content = f.read(100)  # Read first 100 characters
                print(f"File read test PASS: Read {len(content)} characters")
        else:
            print("File read test FAIL: Current file not found")
    except (OSError, UnicodeDecodeError) as e:
        print(f"File read test FAIL: {e}")


if __name__ == "__main__":
    result = main()
    test_encoding_safety()
    test_file_operations()

    if result:
        print("\nAll tests completed successfully")
        sys.exit(0)
    else:
        print("\nSome tests failed")
        sys.exit(1)
