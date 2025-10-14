#!/usr/bin/env python3
import os


def find_syntax_errors():
    errors = []
    for root, _dirs, files in os.walk('tests'):
        for file in files:
            if file.endswith('.py'):
                filepath = os.path.join(root, file)
                try:
                    with open(filepath, encoding='utf-8') as f:
                        compile(f.read(), filepath, 'exec')
                except SyntaxError as e:
                    errors.append((filepath, str(e)))
                except UnicodeDecodeError as e:
                    errors.append((filepath, f'UnicodeDecodeError: {e}'))
                except Exception as e:
                    errors.append((filepath, f'Other error: {e}'))
    return errors

if __name__ == "__main__":
    errors = find_syntax_errors()
    for i, (filepath, error) in enumerate(errors[:15]):
        print(f'{i+1}. {filepath}: {error}')
