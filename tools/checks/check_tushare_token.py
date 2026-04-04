"""检查 Tushare Token 配置。"""

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from zinfra.config.secret_provider import get_secret_provider


def _mask(token: str) -> str:
    token = str(token or "").strip()
    if not token:
        return ""
    if len(token) <= 8:
        return "*" * len(token)
    return f"{token[:4]}***{token[-4:]}"


token = get_secret_provider().get_optional("TUSHARE_TOKEN", default="")
print("=" * 60)
print("Tushare Token 配置检查")
print("=" * 60)

if token:
    print("✅ Token已配置")
    print(f"   Token长度: {len(token)}")
    print(f"   Token掩码: {_mask(token)}")
else:
    print("❌ Token未配置")
    print("")
    print("请通过 .env / 容器环境变量配置 TUSHARE_TOKEN")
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
