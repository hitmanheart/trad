import json
import subprocess
from collections import Counter

# 运行ruff检查并获取JSON结果
result = subprocess.run(['ruff', 'check', '--select', 'E,F,B,I,UP', '.', '--output-format=json'],
                       capture_output=True, text=True)

data = json.loads(result.stdout)

print(f'总问题数: {len(data)}')

files = set(item['filename'] for item in data)
print(f'涉及文件数: {len(files)}')

counter = Counter(item['code'] for item in data)
print('\n问题类型分布:')
for code, count in counter.most_common(10):
    print(f'  {code}: {count}个')

print('\n前10个问题文件:')
file_counts = Counter(item['filename'] for item in data)
for file, count in file_counts.most_common(10):
    print(f'  {file}: {count}个问题')
