#!/usr/bin/env python3
import sys

# 读取文件
with open('./zservices/data/accurate_coverage_analyzer.py', 'rb') as f:
    content = f.read()
print("=== Direct fix approach ===")
# 将内容转换为字符
try:
    decoded_content = content.decode('utf-8')
except Exception:
    decoded_content = content.decode('latin-1')
# 找到400行附近的内容
lines = decoded_content.split('\n')
# 找到_get_trading_days方法的开始
method_start = None
for i, line in enumerate(lines):
    if 'def _get_trading_days' in line:
        method_start = i
        break
if method_start is None:
    print("Could not find _get_trading_days method")
    sys.exit(1)
print(f"Found _get_trading_days method at line {method_start + 1}")
# 找到方法的结束(下一个def或类定义)
method_end = None
for i in range(method_start + 1, len(lines)):
    if lines[i].strip().startswith('def ') or lines[i].strip().startswith('class '):
        method_end = i
        break
if method_end is None:
    method_end = len(lines)
print(f"Method ends at line {method_end}")

# 重新构建_get_trading_days方法
new_method = '''    def _get_trading_days(self, start_date: str, end_date: str) -> list[str]:
        """Get trading days list."""
        cache_key = f"{start_date}:{end_date}"

        # Check cache
        if cache_key in self._trading_days_cache:
            cached_time, cached_days = self._trading_days_cache[cache_key]
            if (datetime.now() - cached_time).total_seconds() < self.cache_ttl_seconds:
                return cached_days
        try:
            calendar_result = self.calendar_service.get_trading_days(start_date, end_date)
            trading_days = calendar_result.trading_days
            # Cache result
            self._trading_days_cache[cache_key] = (datetime.now(), trading_days)
            return trading_days
        except Exception as e:
            logger.error(f"Failed to get trading days: {e}")
            raise CalendarServiceUnavailableError(f"Calendar service unavailable: {e}") from e'''
# 替换方法内容
new_lines = lines[:method_start+1] + [new_method] + lines[method_end:]
new_content = '\n'.join(new_lines)
# 写回文件
with open('./zservices/data/accurate_coverage_analyzer.py', 'w', encoding='utf-8', newline='\n') as f:
    f.write(new_content)
print("Method has been replaced")
# 验证修复
print("\n=== Verifying fix ===")
try:
    compile(new_content, './zservices/data/accurate_coverage_analyzer.py', 'exec')
    print("?File syntax is now OK")
except SyntaxError as e:
    print(f"?Still has syntax error: {e}")
    if e.lineno is not None:
        error_line_idx = e.lineno - 1
        print(f"Error at line {e.lineno}: {e.msg}")
        # 显示错误上下文
        error_lines = new_content.split('\n')
        print("Error context:")
        start = max(0, error_line_idx - 2)
        end = min(len(error_lines), error_line_idx + 3)
        for i in range(start, end):
            marker = ">>> " if i == error_line_idx else "    "
            print(f"{marker}{i+1}: {error_lines[i]}")
    else:
        print(f"Error: {e.msg}")
except Exception as e:
    print(f"?Other error: {e}")
