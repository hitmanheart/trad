import os


def convert_line_endings(file_path):
    """将文件的行尾序列从CRLF转换为LF"""
    # 读取文件内容
    with open(file_path, "rb") as f:
        content = f.read()

    # 将CRLF替换为LF
    content = content.replace(b"\r\n", b"\n")

    # 写回文件
    with open(file_path, "wb") as f:
        f.write(content)

    print(f"已转换文件: {file_path}")

files = [
    "g:\\gp\\trad\\zinfra\\base\\__init__.py",
    "g:\\gp\\trad\\zinfra\\base\\audit.py",
    "g:\\gp\\trad\\zinfra\\base\\base_data_loader.py",
    "g:\\gp\\trad\\zinfra\\base\\enhanced_data_loader.py",
    "g:\\gp\\trad\\zinfra\\base\\factory_base.py",
    "g:\\gp\\trad\\zinfra\\base\\factory_testing.py",
    "g:\\gp\\trad\\zinfra\\base\\unified_base_manager.py",
    "g:\\gp\\trad\\zinfra\\logging\\__init__.py",
    "g:\\gp\\trad\\zinfra\\logging\\log_config.py",
]

for f in files:
    if os.path.exists(f):
        convert_line_endings(f)
    else:
        print(f"{f}: File not found")
