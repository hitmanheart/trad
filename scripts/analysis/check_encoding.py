import glob

# 搜索所有Python文件
files = glob.glob("g:/gp/trad/zservices/**/*.py", recursive=True)
problematic = []

# 检查每个文件是否包含常见的乱码字符
for file_path in files:
    try:
        with open(file_path, "rb") as file:
            content = file.read()
            # 检查常见的中文乱码字符
            if (b"\xe7\xbb\xb4\xe6\x8a\xa4" in content or  # 维护
                b"\xe6\x95\xb0\xe6\x8d\xae" in content or  # 数据
                b"\xe7\xb3\xbb\xe7\xbb\x9f" in content or  # 系统
                b"\xe7\x8a\xb6\xe6\x80\x81" in content or  # 状态
                b"\xe5\x88\x9d\xe5\xa7\x8b\xe5\x8c\x96" in content or  # 初始化
                b"\xe5\xae\x9e\xe7\x8e\xb0" in content or  # 实现
                b"\xe6\x9c\x8d\xe5\x8a\xa1" in content or  # 服务
                b"\xe9\x85\x8d\xe7\xbd\xae" in content or  # 配置
                b"\xe5\x8f\x82\xe6\x95\xb0" in content or  # 参数
                b"\xe6\x96\xb9\xe6\xb3\x95" in content):   # 方法
                problematic.append(file_path)
    except Exception as e:
        print(f"Error reading {file_path}: {e}")

if problematic:
    print("Files with potential encoding issues:")
    for f in problematic:
        print(f)
else:
    print("No files with encoding issues found")
