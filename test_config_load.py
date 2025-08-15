import json
import os

# 打印当前工作目录
print(f"Current working directory: {os.getcwd()}")

# 尝试加载配置文件
config_path = os.path.join(os.path.dirname(__file__), "config", "config.json")
print(f"Config path: {config_path}")

# 检查文件是否存在
if os.path.exists(config_path):
    print("Config file exists!")
    # 尝试读取文件
    try:
        with open(config_path) as f:
            config = json.load(f)
        print("Config file loaded successfully!")
        # 检查是否包含 tushare_token
        if "tushare_token" in config:
            print("Tushare token found in config!")
            print(f"Token length: {len(config['tushare_token'])}")
        else:
            print("tushare_token not found in config!")
    except Exception as e:
        print(f"Error reading config file: {e}")
else:
    print("Config file does not exist!")
