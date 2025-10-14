"""检查Tushare Token配置"""

import os

token = os.getenv("TUSHARE_TOKEN", "")
print("=" * 60)
print("Tushare Token 配置检查")
print("=" * 60)

if token:
    print("✅ Token已配置")
    print(f"   Token长度: {len(token)}")
    print(f"   Token前10位: {token[:10]}...")
    print(f"   Token后4位: ...{token[-4:]}")
else:
    print("❌ Token未配置")
    print("")
    print("请在docker-compose.yml中配置TUSHARE_TOKEN环境变量")
    print("")
    print("方法1: 直接在docker-compose.yml中添加")
    print("  services:")
    print("    app:")
    print("      environment:")
    print("        - TUSHARE_TOKEN=your_token_here")
    print("")
    print("方法2: 使用.env文件")
    print("  1. 在项目根目录创建.env文件")
    print("  2. 添加: TUSHARE_TOKEN=your_token_here")
    print("  3. 在docker-compose.yml中引用: ${TUSHARE_TOKEN}")
    print("")

print("=" * 60)
