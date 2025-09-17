#!/usr/bin/env python3

import os

print("检查各个数据目录:")
dirs = ["/app/data/stock", "/app/data/fund", "/app/data/index"]
for d in dirs:
    print(f"{d}: {os.path.exists(d)}")

print("\n检查根数据目录:")
print(f"/app/data: {os.path.exists('/app/data')}")

if os.path.exists("/app/data"):
    print(f"子目录: {os.listdir('/app/data')}")
else:
    print("根数据目录不存在")

print("\n检查容器内的目录结构:")
print(f"/app: {os.path.exists('/app')}")
if os.path.exists("/app"):
    items = os.listdir("/app")
    print(f"app目录内容: {items}")
