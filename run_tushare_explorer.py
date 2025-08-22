import json
import os
import sys
from datetime import datetime

# 添加项目根目录到Python路径，以便导入其他模块
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from config.config_manager import ConfigManager
from common.data_cache import DataCache

# 导入TushareExplorer类
try:
    from data.tushare_explorer import TushareExplorer
    print("成功导入TushareExplorer类")
except ImportError as e:
    print(f"导入TushareExplorer类失败: {e}, 请确保项目结构正确。")
    sys.exit(1)


def get_tushare_token():
    """获取Tushare token
    优先从统一配置、环境变量获取，若不存在则从旧配置文件读取，最后提示用户输入
    """
    # 1. 尝试从统一配置获取
    try:
        config_manager = ConfigManager()
        # 兼容两种可能的key: tushare_token 或 data_sources.tushare.token
        token = config_manager.get_config().get("tushare_token")
        if not token:
            token = config_manager.get_data_source_config().get("tushare", {}).get("token")

        if token:
            print("从统一配置获取Tushare token成功")
            return token
    except Exception as e:
        # 统一配置失败是正常情况（例如尚未配置），静默处理
        pass

    # 2. 尝试从环境变量获取
    token = os.environ.get("TUSHARE_TOKEN")
    if token:
        print("从环境变量获取Tushare token成功")
        return token

    # 3. 尝试从旧配置文件读取 (兼容)
    config_path = os.path.join(os.path.dirname(__file__), "config", "config.json")
    if os.path.exists(config_path):
        try:
            with open(config_path) as f:
                config = json.load(f)
                token = config.get("tushare_token")
                if token:
                    print("从旧配置文件获取Tushare token成功")
                    return token
        except Exception as e:
            print(f"从旧配置文件读取token失败: {e}")

    # 4. 提示用户输入
    print("请输入您的Tushare API Token（获取地址：https://tushare.pro/user/setting/token）:")
    token = input().strip()
    if not token:
        print("错误：Token不能为空")
        sys.exit(1)
    return token


def main():
    """主函数"""
    print("=" * 50)
    print("        Tushare API接口探索工具        ")
    print("=" * 50)
    print("此工具将帮助您探索Tushare API接口可获取的数据和字段")
    print("探索结果将保存在项目目录下的 tushare_api_docs 文件夹中")
    print("\n")

    # 获取Tushare token
    token = get_tushare_token()

    # --- 从统一配置加载参数 ---
    try:
        cm = ConfigManager()
        explorer_config = cm.get_config().get('tushare_explorer', {})
        print("成功从统一配置加载tushare_explorer设置")
    except Exception as e:
        print(f"无法从统一配置加载设置，将使用默认值: {e}")
        explorer_config = {}

    # 自动化设置，优先从配置读取，否则使用默认值
    use_discovery = explorer_config.get('use_discovery', True)
    use_custom = explorer_config.get('use_custom', False)
    custom_apis = explorer_config.get('custom_apis', [])
    print(f"将使用API自动发现模式探索所有可用接口: {'是' if use_discovery else '否'}")

    # 使用官方字段表进行对比
    use_official_fields = explorer_config.get('use_official_fields', True)
    default_path = os.path.join(os.path.dirname(__file__), "tushare_doc_fields.csv")
    official_fields_path = explorer_config.get('official_fields_path', default_path)
    if use_official_fields and os.path.exists(official_fields_path):
        print(f"将使用官方字段表: {official_fields_path}")
    elif use_official_fields:
        print(f"警告：官方字段表文件 {official_fields_path} 不存在，已禁用对比功能")
        use_official_fields = False

    # 生成权限报告
    generate_permission_report = explorer_config.get('generate_permission_report', use_official_fields)

    # 使用并发请求加速探索
    use_concurrent = explorer_config.get('use_concurrent', True)
    max_workers = explorer_config.get('max_workers', 5)
    print(f"将使用并发请求，最大工作线程数: {max_workers}")

    # --- 配置并初始化数据缓存 ---
    # 假设 DataCache 已从 common.data_cache 导入
    cache_config = cm.get_config().get('data_cache', {})
    cache_enabled = cache_config.get('enabled', True)
    if cache_enabled:
        cache_path = cache_config.get('path', 'cache')
        cache_ttl = cache_config.get('ttl', 86400)
        print(f"数据缓存已启用。路径: {cache_path}, TTL: {cache_ttl}秒")
        cache = DataCache(cache_dir=cache_path, default_ttl=cache_ttl, enabled=True)
    else:
        print("数据缓存已禁用。")
        cache = DataCache(enabled=False)

    # 创建探索器实例
    explorer = TushareExplorer(
        token,
        custom_apis=custom_apis,
        discovery_mode=use_discovery,
        official_fields_path=official_fields_path if use_official_fields else None,
        cache=cache,
    )

    # 初始化API连接
    if not explorer.init_api():
        print("无法连接到Tushare API，请检查您的Token是否有效")
        sys.exit(1)

    # 如果不使用缓存，清除之前的缓存
    if not use_cache:
        cache_dir = os.path.join(explorer.output_dir, "cache")
        if os.path.exists(cache_dir):
            import shutil

            try:
                shutil.rmtree(cache_dir)
                print("已清除旧缓存")
            except Exception as e:
                print(f"清除缓存失败: {e}")

    # 开始探索所有API
    print("\n开始探索Tushare API接口...")
    start_time = datetime.now()
    api_info = explorer.explore_all_apis(
        use_custom_apis=use_custom,
        use_discovered_apis=use_discovery,
        generate_permission_report=generate_permission_report,
        concurrent=use_concurrent,
        max_workers=max_workers,
    )
    end_time = datetime.now()

    # 输出探索结果摘要
    print("\n" + "=" * 50)
    print("            探索结果摘要            ")
    print("=" * 50)
    print(f"开始时间: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"结束时间: {end_time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"耗时: {end_time - start_time}")
    print(f"\n探索的API接口数量: {len(api_info)}")

    # 统计成功和失败的API数量
    success_count = sum(1 for info in api_info.values() if info.get("success"))
    failed_count = len(api_info) - success_count
    print(f"成功探索的API: {success_count} 个")
    print(f"探索失败的API: {failed_count} 个")

    # 输出成功探索的API列表
    if success_count > 0:
        print("\n成功探索的API接口:")
        for api_name, info in api_info.items():
            if info.get("success"):
                desc = info.get("description", "无描述")
                print(f"  - {api_name}: {desc[:50]}{'...' if len(desc) > 50 else ''}")

    # 输出失败的API列表
    if failed_count > 0:
        print("\n探索失败的API接口:")
        for api_name, info in api_info.items():
            if not info.get("success"):
                error = info.get("error", "无详细信息")
                print(f"  - {api_name}: {error[:50]}{'...' if len(error) > 50 else ''}")

    # 提供额外功能选项
    print("\n额外功能:")
    print("1. 生成API文档索引")
    print("2. 批量获取日线数据(按股票代码)")
    print("3. 批量获取日线数据(按交易日期，推荐)")
    print("4. 退出")
    choice = input("请选择功能 (1-4): ")

    if choice == "1":
        explorer.generate_api_index()
        print("API文档索引已生成")
    elif choice == "2":
        start_date = input("请输入开始日期 (格式: 20230101): ")
        end_date = input("请输入结束日期 (格式: 20231231): ")
        explorer.fetch_daily_data(start_date, end_date)
    elif choice == "3":
        start_date = input("请输入开始日期 (格式: 20230101): ")
        end_date = input("请输入结束日期 (格式: 20231231): ")
        explorer.fetch_daily_data_by_trade_date(start_date, end_date)
    else:
        print("感谢使用Tushare API接口探索工具，再见！")

    print("\n" + "=" * 50)
    print(f"探索完成！详细结果请查看输出目录: {explorer.output_dir}")
    print("提示: 启用自动发现模式可以探索Tushare提供的所有可用API接口，无需手动预设")
    print("提示: 若想指定特定接口进行探索，可以在运行程序时选择'使用自定义API列表'选项")
    print("=" * 50)


if __name__ == "__main__":
    main()
