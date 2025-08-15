import json
import logging
import os
import threading
import time

from datetime import datetime, timedelta

import pandas as pd
import tushare as ts

try:
    from collections.abc import Queue
except ImportError:
    pass
import concurrent.futures as futures

from concurrent.futures import ThreadPoolExecutor

# 全局请求计数器和锁
request_counter = 0
counter_lock = threading.Lock()
last_reset_time = datetime.now()

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# 请求频率限制常量 (根据Tushare 5000积分服务性能数据)
MAX_REQUESTS_PER_MINUTE = 500  # 每分钟最多请求次数
BATCH_SIZE = 100  # 批量请求大小


def rate_limiter():
    """请求频率控制函数
    确保每分钟请求次数不超过MAX_REQUESTS_PER_MINUTE
    """
    global request_counter, last_reset_time
    with counter_lock:
        # 检查是否需要重置计数器
        current_time = datetime.now()
        if (current_time - last_reset_time).total_seconds() >= 60:
            request_counter = 0
            last_reset_time = current_time

        # 如果请求次数达到上限，等待
        if request_counter >= MAX_REQUESTS_PER_MINUTE:
            wait_time = 60 - (current_time - last_reset_time).total_seconds()
            logger.info(f"请求频率达到上限，等待 {wait_time:.2f} 秒")
            time.sleep(wait_time)
            request_counter = 0
            last_reset_time = datetime.now()

        # 增加请求计数
        request_counter += 1


class TushareExplorer:
    def __init__(
        self,
        token,
        output_dir="tushare_api_docs",
        custom_apis=None,
        discovery_mode=True,
        official_fields_path=None,
        use_cache=True,
    ):
        """初始化Tushare探索器
        Args:
            token (str): Tushare API token
            output_dir (str): 输出目录，用于保存探索结果
            custom_apis (list, optional): 自定义API接口列表，如果提供则使用该列表进行探索
            discovery_mode (bool): 是否启用自动发现模式，自动发现所有可用API接口
            official_fields_path (str, optional): 官方字段表CSV文件路径
            use_cache (bool): 是否启用缓存机制
        """
        self.token = token
        self.output_dir = output_dir
        self.pro = None
        self.discovery_mode = discovery_mode
        self.common_free_apis = self._initialize_api_list()
        self.custom_apis = custom_apis if custom_apis else []
        self.all_apis = []  # 存储所有发现的API接口
        self.official_fields_path = official_fields_path
        self.official_fields = {}  # 存储官方字段信息
        self.use_cache = use_cache  # 缓存机制开关
        logger.info(f"初始化Tushare探索器，自动发现模式: {self.discovery_mode}, 缓存机制: {self.use_cache}")

    def _initialize_api_list(self):
        """初始化API列表，包含预设的常见接口"""
        # 预设的常见免费接口
        common_apis = [
            "stock_basic",
            "daily",
            "index_basic",
            "index_daily",
            "trade_cal",
            "stock_company",
            "fina_indicator",
            "concept",
            "concept_detail",
            "suspend",
            "limit_list",
            "hsgt_top10",
            "ggt_daily",
            "moneyflow",
            "broker",
            "stk_holdernumber",
            "stk_holdertrade",
            "top10_floatholders",
            "top10_holders",
            "fina_mainbz",
            "fina_audit",
            "fina_express",
            "fina_focus",
            "disclosure_date",
            "block_trade",
            "margin",
            "margin_detail",
            "repurchase",
            "dividend",
            "consensus",
            "index_classify",
            "index_member",
            "index_weight",
            "fund_basic",
            "fund_manager",
            "fund_company",
            "futures_basic",
            "options_basic",
        ]
        return common_apis

    def init_api(self):
        """初始化Tushare API连接
        Returns:
            bool: 是否初始化成功
        """
        try:
            self.pro = ts.pro_api(self.token)
            logger.info("Tushare API初始化成功")
            # 如果启用发现模式，初始化时获取所有可用API
            if self.discovery_mode:
                self._discover_all_apis()
            # 如果提供了官方字段表路径，加载官方字段信息
            if self.official_fields_path:
                self.load_official_fields()
            return True
        except Exception as e:
            logger.error(f"Tushare API初始化失败: {e}")
            return False

    def load_official_fields(self):
        """加载官方字段表CSV文件
        Returns:
            bool: 是否加载成功
        """
        if not self.official_fields_path or not os.path.exists(self.official_fields_path):
            logger.error(f"官方字段表文件不存在: {self.official_fields_path}")
            return False

        try:
            # 读取CSV文件
            df = pd.read_csv(self.official_fields_path)
            # 按接口名分组
            grouped = df.groupby("接口名")
            # 构建官方字段字典
            for api_name, group in grouped:
                self.official_fields[api_name] = []
                for _, row in group.iterrows():
                    field_info = {
                        "name": row["字段名"],
                        "type": row["字段类型"],
                        "is_default": row["默认字段"] == "Y",
                        "description": row["字段说明"],
                    }
                    self.official_fields[api_name].append(field_info)
            logger.info(f"成功加载官方字段表，共 {len(self.official_fields)} 个接口")
            return True
        except Exception as e:
            logger.error(f"加载官方字段表失败: {e}")
            return False

    def _discover_all_apis(self):
        """自动发现Tushare所有可用API接口"""
        import inspect

        logger.info("开始自动发现Tushare API接口...")
        try:
            # 获取pro对象的所有方法
            pro_methods = [name for name, _ in inspect.getmembers(self.pro, predicate=inspect.ismethod)]
            # 过滤掉私有方法和非API方法
            api_methods = [method for method in pro_methods if not method.startswith("_")]
            # 初始化all_apis属性
            if not hasattr(self, "all_apis"):
                self.all_apis = []
            # 添加到API列表
            self.all_apis = list(set(self.all_apis + api_methods))
            logger.info(f"自动发现 {len(api_methods)} 个API接口")
        except Exception as e:
            logger.error(f"自动发现API接口失败: {e}")
            # 如果发现失败，继续使用预设列表
            logger.info("使用预设API列表继续")

    def create_output_dir(self):
        """创建输出目录"""
        try:
            os.makedirs(self.output_dir, exist_ok=True)
            logger.info(f"输出目录创建成功: {self.output_dir}")
        except Exception as e:
            logger.error(f"输出目录创建失败: {e}")
            return False
        return True

    def explore_api(self, api_name, **kwargs):
        """探索单个API接口
        Args:
            api_name (str): API接口名称
            **kwargs: 调用API的额外参数
        Returns:
            dict: API信息字典
        """
        api_info = {
            "name": api_name,
            "success": False,
            "fields": [],
            "description": "",
            "preview_data": None,
            "error": "",
        }

        try:
            # 获取API对象
            if not hasattr(self.pro, api_name):
                api_info["error"] = f"接口不存在: {api_name}"
                logger.warning(api_info["error"])
                return api_info

            api = getattr(self.pro, api_name)

            # 获取字段信息
            try:
                fields_info = api.fields
                api_info["fields"] = fields_info.get("fields", [])
                api_info["description"] = fields_info.get("description", "无描述")
            except Exception as e:
                logger.warning(f"无法获取{api_name}字段信息: {e}")

            # 准备调用参数
            params = self._prepare_params(api_name, **kwargs)

            # 调用API获取数据预览
            try:
                # 应用请求频率控制
                rate_limiter()
                logger.info(f"调用API: {api_name}, 参数: {params}")
                df = api(**params)
                api_info["preview_data"] = df.head(5).to_dict("records")
                api_info["success"] = True
                logger.info(f"成功获取{api_name}数据预览，共{len(df)}条记录")

                # 保存数据预览到CSV
                csv_path = os.path.join(self.output_dir, f"{api_name}_preview.csv")
                df.to_csv(csv_path, index=False, encoding="utf-8-sig")
                logger.info(f"数据预览已保存到: {csv_path}")
            except Exception as e:
                api_info["error"] = f"调用API失败: {e!s}"
                logger.error(api_info["error"])

        except Exception as e:
            api_info["error"] = f"探索API时发生错误: {e!s}"
            logger.error(api_info["error"])

        return api_info

    def fetch_daily_data_by_trade_date(self, start_date, end_date):
        """按交易日期批量获取日线数据（推荐方式）
        根据Tushare最佳实践，按日期而非股票代码循环获取数据效率更高

        Args:
            start_date (str): 开始日期，格式如'20230101'
            end_date (str): 结束日期，格式如'20231231'
        Returns:
            pd.DataFrame: 合并后的日线数据
        """
        try:
            # 获取交易日历
            cal_df = self.pro.trade_cal(start_date=start_date, end_date=end_date, is_open=1)
            trade_dates = cal_df["cal_date"].tolist()
            logger.info(f"共获取{len(trade_dates)}个交易日")

            all_data = []
            # 批量处理交易日
            for i in range(0, len(trade_dates), BATCH_SIZE):
                batch_dates = trade_dates[i : i + BATCH_SIZE]
                logger.info(f"处理第{i // BATCH_SIZE + 1}批交易日，共{len(batch_dates)}天")

                for date in batch_dates:
                    # 应用请求频率控制
                    rate_limiter()
                    try:
                        logger.info(f"获取{date}的日线数据")
                        df = self.pro.daily(trade_date=date)
                        if not df.empty:
                            all_data.append(df)
                    except Exception as e:
                        logger.error(f"获取{date}日线数据失败: {e}")
                        continue

            if all_data:
                result_df = pd.concat(all_data, ignore_index=True)
                logger.info(f"成功获取{len(result_df)}条日线数据")
                return result_df
            else:
                logger.warning("未获取到任何日线数据")
                return pd.DataFrame()
        except Exception as e:
            logger.error(f"批量获取日线数据失败: {e}")
            return pd.DataFrame()

    def _prepare_params(self, api_name, **kwargs):
        """准备API调用参数
        Args:
            api_name (str): API接口名称
            **kwargs: 额外参数
        Returns:
            dict: 调用参数
        """
        params = {}

        # 根据接口类型设置默认参数
        if api_name == "stock_basic":
            params = {"market": "SZ", "list_status": "L"}
        elif api_name == "daily":
            # 获取最近10个交易日的数据
            end_date = datetime.now().strftime("%Y%m%d")
            start_date = (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")
            params = {"ts_code": "000001.SZ", "start_date": start_date, "end_date": end_date}
        elif api_name == "index_basic":
            params = {"market": "CSI"}
        elif api_name == "index_daily":
            end_date = datetime.now().strftime("%Y%m%d")
            start_date = (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")
            params = {"ts_code": "000001.SH", "start_date": start_date, "end_date": end_date}
        elif api_name == "trade_cal":
            params = {"start_date": "20230101", "end_date": "20231231", "is_open": "1"}
        elif api_name == "stock_company":
            params = {"ts_code": "000001.SZ"}
        elif api_name == "fina_indicator":
            params = {"ts_code": "000001.SZ", "period": "20231231", "limit": 10}
        elif api_name == "concept":
            params = {}
        elif api_name == "concept_detail":
            # 先获取第一个概念
            try:
                concept_df = self.pro.concept()
                if not concept_df.empty:
                    params = {"id": concept_df.iloc[0]["code"]}
            except:
                params = {"id": "TS013"}

        # 合并用户提供的额外参数
        params.update(kwargs)

        # 添加limit参数，避免返回过多数据
        if "limit" not in params:
            params["limit"] = 100

        return params

    def explore_all_apis(
        self,
        use_custom_apis=False,
        use_discovered_apis=True,
        generate_permission_report=True,
        concurrent=False,
        max_workers=5,
    ):
        """探索所有API接口
        Args:
            use_custom_apis (bool): 是否只使用自定义API列表进行探索
            use_discovered_apis (bool): 是否使用自动发现的API列表
            generate_permission_report (bool, optional): 是否生成权限报告. Defaults to True.
            concurrent (bool): 是否使用并发请求
            max_workers (int): 最大工作线程数
        Returns:
            dict: 所有API的探索结果
        """
        if not self.pro:
            if not self.init_api():
                logger.error("API初始化失败，无法继续探索")
                return {}

        if not self.create_output_dir():
            return {}

        all_api_info = {}
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # 确定要探索的API列表
        if use_custom_apis and self.custom_apis:
            apis_to_explore = self.custom_apis
            logger.info(f"开始探索 {len(apis_to_explore)} 个自定义API接口...")
        else:
            apis_to_explore = self.common_free_apis + self.custom_apis
            # 如果启用了发现模式且有发现的API，则添加到探索列表
            if self.discovery_mode and use_discovered_apis and self.all_apis:
                apis_to_explore += self.all_apis
            # 去重
            apis_to_explore = list(set(apis_to_explore))
            logger.info(
                f"开始探索 {len(apis_to_explore)} 个API接口 (常见免费接口 + 自定义接口{' + 发现的接口' if self.discovery_mode and use_discovered_apis and self.all_apis else ''})..."
            )

        if concurrent:
            # 使用线程池并发处理
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_api = {
                    executor.submit(self._explore_api_with_cache, api_name): api_name for api_name in apis_to_explore
                }
                for future in futures.as_completed(future_to_api):
                    api_name = future_to_api[future]
                    try:
                        api_info = future.result()
                        all_api_info[api_name] = api_info
                    except Exception as e:
                        logger.error(f"探索API {api_name}时发生异常: {e}")
                        all_api_info[api_name] = {"name": api_name, "success": False, "error": str(e)}
        else:
            # 串行处理
            for api_name in apis_to_explore:
                logger.info(f"开始探索API: {api_name}")
                api_info = self._explore_api_with_cache(api_name)
                all_api_info[api_name] = api_info

        return all_api_info

    def _explore_api_with_cache(self, api_name, **kwargs):
        """带缓存的API探索
        Args:
            api_name (str): API接口名称
            **kwargs: 调用API的额外参数
        Returns:
            dict: API信息字典
        """
        # 如果禁用缓存，直接探索API
        if not self.use_cache:
            return self.explore_api(api_name, **kwargs)

        # 尝试从缓存获取数据
        cache_key = f"{api_name}_info"
        cached_data = self._get_cached_data(cache_key)
        if cached_data:
            return cached_data

        # 缓存未命中，探索API
        api_info = self.explore_api(api_name, **kwargs)

        # 保存到缓存
        self._save_to_cache(cache_key, api_info)
        return api_info

    def _get_cached_data(self, cache_key):
        """从缓存获取数据
        Args:
            cache_key (str): 缓存键
        Returns:
            dict or None: 缓存的数据，如果不存在返回None
        """
        cache_path = os.path.join(self.output_dir, "cache", f"{cache_key}.json")
        if os.path.exists(cache_path):
            try:
                with open(cache_path, encoding="utf-8") as f:
                    logger.info(f"从缓存获取数据: {cache_key}")
                    return json.load(f)
            except Exception as e:
                logger.error(f"读取缓存失败: {e}")
        return None

    def _save_to_cache(self, cache_key, data):
        """保存数据到缓存
        Args:
            cache_key (str): 缓存键
            data (dict): 要缓存的数据
        """
        cache_dir = os.path.join(self.output_dir, "cache")
        os.makedirs(cache_dir, exist_ok=True)
        cache_path = os.path.join(cache_dir, f"{cache_key}.json")
        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                logger.info(f"数据已保存到缓存: {cache_key}")
        except Exception as e:
            logger.error(f"保存缓存失败: {e}")

        # 保存所有API信息到JSON文件
        json_path = os.path.join(self.output_dir, f"tushare_free_api_info_{timestamp}.json")
        try:
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(all_api_info, f, ensure_ascii=False, indent=2)
            logger.info(f"API探索结果已保存到: {json_path}")
        except Exception as e:
            logger.error(f"保存API探索结果失败: {e}")

        # 生成Markdown文档
        self._generate_markdown_doc(all_api_info, timestamp)

        # 生成权限报告（如果启用且官方字段表已加载）
        if generate_permission_report and self.official_fields:
            logger.info("开始对比官方字段与实际获取字段...")
            comparison_result = self.compare_with_official_fields(all_api_info)
            if comparison_result:
                self.generate_permission_report(comparison_result, timestamp)
        elif generate_permission_report and not self.official_fields:
            logger.warning("未加载官方字段表，无法生成权限报告")

        return all_api_info

    def compare_with_official_fields(self, api_info_dict):
        """对比实际获取的字段与官方字段表
        Args:
            api_info_dict (dict): API探索结果字典
        Returns:
            dict: 对比结果
        """
        if not self.official_fields:
            logger.warning("未加载官方字段表，无法进行对比")
            return {}

        comparison_result = {}

        for api_name, api_info in api_info_dict.items():
            # 检查API是否在官方字段表中
            if api_name not in self.official_fields:
                continue

            # 获取实际字段名称集合
            actual_fields = {field.get("name", "") for field in api_info.get("fields", [])}
            # 获取官方字段名称集合
            official_fields = {field["name"] for field in self.official_fields[api_name]}

            # 计算交集和差集
            available_fields = actual_fields & official_fields
            missing_fields = official_fields - actual_fields

            # 构建对比结果
            comparison_result[api_name] = {
                "total_official_fields": len(official_fields),
                "available_fields": list(available_fields),
                "missing_fields": list(missing_fields),
                "availability_rate": len(available_fields) / len(official_fields) if official_fields else 0,
            }

        logger.info(f"完成字段对比，共对比 {len(comparison_result)} 个API接口")
        return comparison_result

    def generate_permission_report(self, comparison_result, timestamp):
        """生成权限报告
        Args:
            comparison_result (dict): 对比结果
            timestamp (str): 时间戳
        """
        report_path = os.path.join(self.output_dir, f"tushare_permission_report_{timestamp}.md")

        try:
            with open(report_path, "w", encoding="utf-8") as f:
                f.write("# Tushare API权限报告\n")
                f.write(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
                f.write("## 权限概览\n")
                f.write("| API接口 | 官方字段数 | 可用字段数 | 可用率 |\n")
                f.write("| ------- | ---------- | ---------- | ------ |\n")

                # 按可用率排序
                sorted_apis = sorted(comparison_result.items(), key=lambda x: x[1]["availability_rate"], reverse=True)

                for api_name, result in sorted_apis:
                    availability_rate = result["availability_rate"] * 100
                    f.write(
                        f"| {api_name} | {result['total_official_fields']} | {len(result['available_fields'])} | {availability_rate:.2f}% |\n"
                    )

                f.write("\n## 详细字段信息\n")
                for api_name, result in sorted_apis:
                    f.write(f"### {api_name}\n")
                    f.write("#### 可用字段\n")
                    if result["available_fields"]:
                        f.write("| 字段名 | 描述 |\n")
                        f.write("| ------ | ---- |\n")
                        # 获取可用字段的描述
                        for field in self.official_fields.get(api_name, []):
                            if field["name"] in result["available_fields"]:
                                f.write(f"| {field['name']} | {field['description']} |\n")
                    else:
                        f.write("无可用字段\n")

                    f.write("\n#### 缺失字段\n")
                    if result["missing_fields"]:
                        f.write("| 字段名 | 描述 |\n")
                        f.write("| ------ | ---- |\n")
                        # 获取缺失字段的描述
                        for field in self.official_fields.get(api_name, []):
                            if field["name"] in result["missing_fields"]:
                                f.write(f"| {field['name']} | {field['description']} |\n")
                    else:
                        f.write("无缺失字段\n")

                    f.write("\n")

            logger.info(f"权限报告已生成: {report_path}")
        except Exception as e:
            logger.error(f"生成权限报告失败: {e}")

    def _generate_markdown_doc(self, api_info_dict, timestamp):
        """生成Markdown文档
        Args:
            api_info_dict (dict): API信息字典
            timestamp (str): 时间戳
        """
        md_path = os.path.join(self.output_dir, f"tushare_free_api_docs_{timestamp}.md")

        try:
            with open(md_path, "w", encoding="utf-8") as f:
                f.write("# Tushare 免费API接口探索报告\n")
                f.write(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")

                for api_name, api_info in api_info_dict.items():
                    f.write(f"## {api_name}\n")
                    f.write(f"### 描述\n{api_info.get('description', '无描述')}\n\n")

                    if api_info.get("success"):
                        f.write("### 可用字段\n")
                        fields = api_info.get("fields", [])
                        if fields:
                            f.write("| 字段名 | 类型 | 描述 |\n")
                            f.write("| ------ | ---- | ---- |\n")
                            for field in fields:
                                f.write(
                                    f"| {field.get('name', '')} | {field.get('type', '')} | {field.get('desc', '')} |\n"
                                )
                        f.write("\n")

                        f.write("### 数据预览\n")
                        f.write(f"数据预览已保存到: `{api_name}_preview.csv`\n\n")
                        f.write("前5条数据:\n")
                        f.write("```json\n")
                        f.write(json.dumps(api_info.get("preview_data", []), ensure_ascii=False, indent=2))
                        f.write("\n```\n\n")
                    else:
                        f.write("### 探索失败\n")
                        f.write(f"错误信息: {api_info.get('error', '无详细信息')}\n\n")

            logger.info(f"Markdown文档已生成: {md_path}")
        except Exception as e:
            logger.error(f"生成Markdown文档失败: {e}")


if __name__ == "__main__":
    # 示例用法
    print("Tushare Explorer 工具")
    print("请通过 run_tushare_explorer.py 脚本运行此工具")
