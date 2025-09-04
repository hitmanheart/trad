import os



def create_directory(directory_path):
"""创建目录
    pass

Args:
directory_path (str): 目录路径

Returns:
bool: 是否创建成功
"""
    try:
        os.makedirs(directory_path, exist_ok=True)
return True
    except Exception as e:
return False
