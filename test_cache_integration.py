#!/usr/bin/env python3
"""
缓存系统集成自检用例
验证DataCache的KV接口、分层缓存、过期清理等核心功能
"""

import os
import shutil
import sys
import tempfile
import time

# 添加项目路径以便导入
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import pandas as pd

from data.data_cache import DataCache


class CacheIntegrationTest:
    """缓存集成测试类"""

    def __init__(self):
        # 创建临时测试目录
        self.test_dir = tempfile.mkdtemp(prefix="cache_test_")
        print(f"测试目录: {self.test_dir}")

        # 初始化DataCache实例（不使用MongoDB，避免依赖）
        self.cache = DataCache(
            cache_dir=self.test_dir,
            mongodb_uri=None,  # 禁用MongoDB
            config={
                "cache": {
                    "kv_memory_capacity": 50,
                    "kv_ttl_seconds": 2  # 短TTL用于测试过期
                }
            }
        )

        self.test_results = []

    def log_result(self, test_name, success, message=""):
        """记录测试结果"""
        status = "✓ PASS" if success else "✗ FAIL"
        result = f"{status} {test_name}: {message}"
        print(result)
        self.test_results.append((test_name, success, message))

    def test_kv_basic_operations(self):
        """测试基本KV操作"""
        test_name = "KV基本操作"
        try:
            # 测试set/get
            self.cache.set("test_key", "test_value")
            value = self.cache.get("test_key")
            assert value == "test_value", f"期望 'test_value'，得到 '{value}'"

            # 测试默认值
            default_value = self.cache.get("nonexistent_key", "default")
            assert default_value == "default", f"期望 'default'，得到 '{default_value}'"

            # 测试复杂数据类型
            test_data = {"name": "张三", "age": 30, "scores": [85, 92, 78]}
            self.cache.set("user_data", test_data)
            retrieved_data = self.cache.get("user_data")
            assert retrieved_data == test_data, "复杂数据类型存储失败"

            # 测试delete
            success = self.cache.delete("test_key")
            assert success, "删除操作失败"

            deleted_value = self.cache.get("test_key")
            assert deleted_value is None, "删除后仍能获取到值"

            self.log_result(test_name, True, "set/get/delete操作正常")
        except Exception as e:
            self.log_result(test_name, False, str(e))

    def test_multilevel_cache_layers(self):
        """测试多级缓存层回填机制"""
        test_name = "多级缓存层回填"
        try:
            if self.cache.kv_cache is None:
                self.log_result(test_name, False, "KV缓存未初始化")
                return

            # 存储数据到所有层
            self.cache.set("layer_test", "layer_value")

            # 清空内存层，保留文件层
            if len(self.cache.kv_cache.layers) >= 2:
                memory_layer = self.cache.kv_cache.layers[0]
                memory_layer.clear()

                # 从文件层读取应该回填到内存层
                value = self.cache.get("layer_test")
                assert value == "layer_value", "多级缓存读取失败"

                # 验证内存层是否被回填
                memory_value = memory_layer.get("layer_test")
                assert memory_value == "layer_value", "内存层回填失败"

                self.log_result(test_name, True, "多级缓存回填正常")
            else:
                self.log_result(test_name, False, "缓存层数不足")
        except Exception as e:
            self.log_result(test_name, False, str(e))

    def test_cache_expiration(self):
        """测试缓存过期机制"""
        test_name = "缓存过期机制"
        try:
            # 存储短TTL数据
            self.cache.set("expire_test", "expire_value")

            # 立即读取应该成功
            value = self.cache.get("expire_test")
            assert value == "expire_value", "立即读取失败"

            # 等待过期（TTL设置为2秒）
            print("等待缓存过期...")
            time.sleep(3)

            # 手动触发过期清理
            if self.cache.kv_cache:
                for layer in self.cache.kv_cache.layers:
                    if hasattr(layer, 'cleanup_expired'):
                        layer.cleanup_expired()

            # 过期后读取应该返回None
            expired_value = self.cache.get("expire_test")
            assert expired_value is None, f"过期数据仍可读取: {expired_value}"

            self.log_result(test_name, True, "过期清理正常")
        except Exception as e:
            self.log_result(test_name, False, str(e))

    def test_traditional_cache_compatibility(self):
        """测试传统缓存接口兼容性"""
        test_name = "传统接口兼容性"
        try:
            # 创建测试数据
            test_data = pd.DataFrame({
                'date': pd.date_range('2024-01-01', periods=5),
                'close': [100.0, 101.5, 99.8, 102.3, 100.9],
                'volume': [1000, 1200, 800, 1500, 1100]
            })
            test_data.set_index('date', inplace=True)

            # 测试save_data_to_cache和get_cached_data
            self.cache.save_data_to_cache(
                data_type="stock",
                stock_code="000001",
                start_date="2024-01-01",
                end_date="2024-01-05",
                adjust="qfq",
                data=test_data
            )

            # 读取缓存数据
            cached_data = self.cache.get_cached_data(
                data_type="stock",
                stock_code="000001",
                start_date="2024-01-01",
                end_date="2024-01-05",
                adjust="qfq"
            )

            assert cached_data is not None, "传统接口读取失败"
            assert len(cached_data) == 5, f"数据长度错误: {len(cached_data)}"

            self.log_result(test_name, True, "传统接口正常工作")
        except Exception as e:
            self.log_result(test_name, False, str(e))

    def test_cache_stats(self):
        """测试缓存统计功能"""
        test_name = "缓存统计功能"
        try:
            # 重置统计
            initial_stats = dict(self.cache.cache_stats)

            # 执行一些操作
            self.cache.set("stats_test_1", "value1")
            self.cache.set("stats_test_2", "value2")
            self.cache.get("stats_test_1")
            self.cache.get("nonexistent")

            # 检查KV分层缓存的指标
            if self.cache.kv_cache:
                metrics = self.cache.kv_cache.get_metrics()
                # 修正断言：当前实现返回 'global' 和 'layer_0', 'layer_1' 等键
                assert "global" in metrics, "缺少全局指标"
                has_layer_key = any(k.startswith("layer_") for k in metrics.keys())
                assert has_layer_key, "缺少分层指标"

                # 验证命中率计算
                hit_ratio = self.cache.get_cache_hit_ratio()
                assert isinstance(hit_ratio, (int, float)), f"命中率类型错误: {type(hit_ratio)}"

                self.log_result(test_name, True, f"统计功能正常，global命中率: {metrics['global']['hit_ratio']:.2%}")
            else:
                self.log_result(test_name, False, "KV缓存未初始化")
        except Exception as e:
            self.log_result(test_name, False, str(e))

    def test_expired_cache_cleanup(self):
        """测试过期缓存清理功能"""
        test_name = "过期缓存清理"
        try:
            # 创建一些测试缓存文件（模拟旧缓存）
            old_cache_path = os.path.join(self.test_dir, "old_cache.csv")
            old_meta_path = os.path.join(self.test_dir, "old_cache_meta.json")

            # 创建旧文件
            with open(old_cache_path, 'w') as f:
                f.write("date,close\n2023-01-01,100.0\n")

            # 创建对应的元数据文件
            import json
            old_meta = {
                "stock_code": "000001",
                "start_date": "2023-01-01",
                "end_date": "2023-01-01",
                "adjust": "qfq",
                "source": "akshare",
                "timestamp": "2023-01-01 00:00:00"
            }
            with open(old_meta_path, 'w') as f:
                json.dump(old_meta, f)

            # 修改文件时间为过期时间
            old_time = time.time() - (8 * 24 * 3600)  # 8天前
            os.utime(old_cache_path, (old_time, old_time))

            # 执行过期清理
            self.cache.clear_expired_cache()

            # 验证过期文件被删除
            assert not os.path.exists(old_cache_path), "过期缓存文件未被删除"
            assert not os.path.exists(old_meta_path), "过期元数据文件未被删除"

            self.log_result(test_name, True, "过期清理功能正常")
        except Exception as e:
            self.log_result(test_name, False, str(e))

    def run_all_tests(self):
        """运行所有测试"""
        print("=" * 60)
        print("开始缓存系统集成测试")
        print("=" * 60)

        test_methods = [
            self.test_kv_basic_operations,
            self.test_multilevel_cache_layers,
            self.test_cache_expiration,
            self.test_traditional_cache_compatibility,
            self.test_cache_stats,
            self.test_expired_cache_cleanup
        ]

        for test_method in test_methods:
            try:
                test_method()
            except Exception as e:
                test_name = test_method.__name__.replace('test_', '').replace('_', ' ')
                self.log_result(test_name, False, f"测试异常: {e}")

        # 汇总结果
        print("\n" + "=" * 60)
        print("测试结果汇总")
        print("=" * 60)

        total_tests = len(self.test_results)
        passed_tests = sum(1 for _, success, _ in self.test_results if success)
        failed_tests = total_tests - passed_tests

        print(f"总测试数: {total_tests}")
        print(f"通过: {passed_tests}")
        print(f"失败: {failed_tests}")
        print(f"通过率: {passed_tests/total_tests:.1%}")

        if failed_tests > 0:
            print("\n失败的测试:")
            for test_name, success, message in self.test_results:
                if not success:
                    print(f"  • {test_name}: {message}")

        return failed_tests == 0

    def cleanup(self):
        """清理测试环境"""
        try:
            if os.path.exists(self.test_dir):
                shutil.rmtree(self.test_dir)
                print(f"\n已清理测试目录: {self.test_dir}")
        except Exception as e:
            print(f"清理测试目录失败: {e}")


def main():
    """主测试函数"""
    test = CacheIntegrationTest()
    try:
        success = test.run_all_tests()
        if success:
            print("\n🎉 所有测试通过！缓存系统运行正常。")
            return 0
        else:
            print("\n❌ 部分测试失败，请检查缓存系统。")
            return 1
    finally:
        test.cleanup()


if __name__ == "__main__":
    exit(main())
