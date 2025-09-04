#!/usr/bin/env python3
"""
连接测试脚本
用于测试4个数据源的基本连接功能
"""

import os
import sys

# 添加项目根目录到Python路径
# 使用相对路径而不是硬编码的绝对路径
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, project_root)


def test_connections():
    """测试数据源连接"""
    print("开始数据源连接测试")
    print("=" * 40)

    # 测试AkShare
    print("1. 测试AkShare连接...")
    try:
        import akshare as ak

        print("   ✓ AkShare导入成功")
        # 测试基本功能
        try:
            # 尝试获取一个简单的数据
            stock_df = ak.stock_zh_a_spot_em()
            if not stock_df.empty:
                print(f"   ✓ AkShare基本功能测试成功，获取到 {len(stock_df)} 条A股数据")
            else:
                print("   ! AkShare基本功能测试成功，但未获取到数据")
        except Exception as e:
            print(f"   ! AkShare基本功能测试失败: {e}")
    except Exception as e:
        print(f"   ✗ AkShare导入失败: {e}")

    # 测试Tushare
    print("\n2. 测试Tushare连接...")
    print("   ! Tushare测试被跳过 (功能已注释)")

    # 测试requests（用于NBS和NDA）
    print("\n3. 测试requests连接...")
    try:
        import requests

        print("   ✓ Requests导入成功")

        # 测试国家统计局网站连接
        try:
            response = requests.get("http://www.stats.gov.cn/", timeout=10)
            if response.status_code == 200:
                print(f"   ✓ 国家统计局网站连接成功 (状态码: {response.status_code})")
            else:
                print(f"   ! 国家统计局网站连接失败 (状态码: {response.status_code})")
        except Exception as e:
            print(f"   ! 国家统计局网站连接失败: {e}")

        # 测试国家数据局网站连接
        try:
            response = requests.get("https://www.ndrc.gov.cn/", timeout=10)
            if response.status_code == 200:
                print(f"   ✓ 国家数据局网站连接成功 (状态码: {response.status_code})")
            else:
                print(f"   ! 国家数据局网站连接失败 (状态码: {response.status_code})")
        except Exception as e:
            print(f"   ! 国家数据局网站连接失败: {e}")
    except Exception as e:
        print(f"   ✗ Requests导入失败: {e}")

    print("\n" + "=" * 40)
    print("连接测试完成!")


if __name__ == "__main__":
    test_connections()
