#!/usr/bin/env python3
"""Find files with syntax errors"""

import os
import py_compile


def find_syntax_errors(directory='.'):
    """Find Python files with syntax errors"""
    error_files = []

    for root, dirs, files in os.walk(directory):
        # Skip certain directories
        skip_dirs = {'.git', '__pycache__', '.pytest_cache', 'node_modules', '.venv', 'venv'}
        dirs[:] = [d for d in dirs if d not in skip_dirs]

        for file in files:
            if file.endswith('.py'):
                filepath = os.path.join(root, file)
                try:
                    py_compile.compile(filepath, doraise=True)
                except py_compile.PyCompileError as e:
                    error_files.append((filepath, str(e)))
                except Exception as e:
                    error_files.append((filepath, str(e)))

    return error_files

if __name__ == '__main__':
    errors = find_syntax_errors()

    if not errors:
        print("No syntax errors found!")
    else:
        print(f"Found {len(errors)} files with syntax errors:")
        for i, (filepath, error) in enumerate(errors[:10], 1):  # Show first 10
            print(f"{i}. {filepath}")
            print(f"   Error: {error}")
            print()
