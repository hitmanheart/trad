import chardet

# 检测文件编码
file_path = "core/services/gap_analysis_service.py"
with open(file_path, "rb") as f:
    raw_data = f.read()
    encoding_info = chardet.detect(raw_data)
    print(f"File: {file_path}")
    print(f"Detected encoding: {encoding_info['encoding']}")
    print(f"Confidence: {encoding_info['confidence']}")

    # 尝试用检测到的编码读取文件
    try:
        content = raw_data.decode(encoding_info["encoding"])
        print("File can be decoded with detected encoding")
    except Exception as e:
        print(f"Error decoding with detected encoding: {e}")

    # 尝试用UTF-8读取文件
    try:
        content = raw_data.decode("utf-8")
        print("File can be decoded with UTF-8")
    except Exception as e:
        print(f"Error decoding with UTF-8: {e}")
