import chardet

# 打开文件并读取内容
with open("/app/autogen/analysis/result_analyzer.py", "rb") as f:
    raw_data = f.read()
    result = chardet.detect(raw_data)
    print(result)
