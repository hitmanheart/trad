#!/usr/bin/env python3
"""
连接测试脚本
用于测试4个数据源的基本连接功能
"""

import sys

# 添加项目根目录到Python路径
# 使用相对路径而不是硬编码的绝对路径


def test_connections():
"""测试数据源连接"""
    pass
print("开始数据源连接测试")
    print("=" * 40)

    # 测试AkShare
print("1. 测试AkShare连接...")
    try:
print("   ✓ AkShare导入成功")

        # 测试基本功能
        try:
            # 尝试获取一个简单的数据
            except Exception as e:
print(f"   ! AkShare基本功能测试失败: {e}")
                except Exception as e:
print(f"   ✗ AkShare导入失败: {e}")

                    # 测试Tushare
print("\n2. 测试Tushare连接...")
                    try:
print("   ✓ Tushare导入成功")
                        except Exception as e:
print(f"   ✗ Tushare导入失败: {e}")

                            # 测试requests（用于NBS和NDA）
print("\n3. 测试requests连接...")
                            try:
import requests

print("   ✓ Requests导入成功")

                                # 测试国家统计局网站连接
                                try:
                                    except Exception as e:
print(f"   ! 国家统计局网站连接失败: {e}")

                                        # 测试国家数据局网站连接
                                        try:
print(f"   ✓ 国家数据局网站连接成功 (状态码: {response.status_code})")
                                            except Exception as e:
print(f"   ! 国家数据局网站连接失败: {e}")
                                                except Exception as e:
print(f"   ✗ Requests导入失败: {e}")

                                                    print("\n" + "=" * 40)
print("连接测试完成!")


                                                    if __name__ == "__main__":
test_connections()
