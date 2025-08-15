import json

# 配置日志
import logging
import os
import traceback

from data.data_loader import DataLoader

logging.basicConfig(level=logging.DEBUG, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def test_data_source_connection(source_name, stock_code, start_date, end_date):
    try:
        print(f"\n===== Testing {source_name} connection ======")
        # 加载配置文件
        config_path = os.path.join(os.path.dirname(__file__), "config", "config.json")
        print(f"Loading config from: {config_path}")

        if not os.path.exists(config_path):
            print(f"Config file not found at: {config_path}")
            return False

        with open(config_path) as f:
            config = json.load(f)
        print("Config file loaded successfully")

        # 初始化DataLoader
        print(f"Initializing DataLoader for {source_name}...")
        data_loader = DataLoader(config)

        # 检查数据源连接状态
        if source_name == "tushare":
            print(f"Checking {source_name} connection...")
            if hasattr(data_loader, "ts_pro"):
                print(f"{source_name} ts_pro attribute exists.")
                if data_loader.ts_pro is not None:
                    print(f"{source_name} initialized successfully!")
                    # 输出Tushare API信息
                    try:
                        # 检查Tushare连接状态
                        print("Checking Tushare connection status...")
                        api_status = "Unknown"
                        try:
                            # 直接使用daily接口测试，这是我们实际需要的接口
                            test_data = data_loader.ts_pro.daily(
                                ts_code="000001.SH", start_date="20230101", end_date="20230102"
                            )
                            if len(test_data) > 0:
                                print(f"Tushare API test successful, returned {len(test_data)} records")
                                api_status = "Valid token and data returned"
                            else:
                                print("Tushare API returned empty data")
                                api_status = "Valid connection, no data returned"
                        except Exception as e:
                            print(f"Tushare API test failed: {e}")
                            if "最多访问" in str(e):
                                api_status = "Valid token but rate limited"
                            elif "token" in str(e).lower():
                                api_status = "Invalid token"
                            else:
                                api_status = "Connection error"
                        print(f"Tushare API status: {api_status}")
                    except Exception as e:
                        print(f"Failed to check Tushare API status: {e}")
                        print(traceback.format_exc())
                    # 尝试直接调用API获取数据
                    try:
                        print("Attempting direct API call to Tushare...")
                        df_direct = data_loader.ts_pro.daily(
                            ts_code="000001.SH", start_date="20230101", end_date="20230110"
                        )
                        print(f"Direct API call returned {len(df_direct)} rows")
                    except Exception as e:
                        print(f"Direct API call failed: {e}")
                        print(traceback.format_exc())
                else:
                    print(f"{source_name} ts_pro is None.")
                    return False
            else:
                print(f"{source_name} ts_pro attribute does not exist.")
                return False
        elif source_name == "akshare":
            print(f"{source_name} module is available!")
        elif source_name == "baostock" and hasattr(data_loader, "bs_connected") and data_loader.bs_connected:
            print(f"{source_name} initialized successfully!")
        else:
            print(f"Failed to initialize {source_name}.")
            return False

        # 尝试获取测试数据
        print(f"Fetching test data from {source_name}...")
        try:
            df = data_loader.load_stock_data(stock_code, start_date, end_date, source=source_name)
            if not df.empty:
                print(f"Successfully fetched data from {source_name}:")
                print(df.head())
                print(f"Data shape: {df.shape}")
                return True
            else:
                print(f"No data returned from {source_name}, but connection was successful.")
                # 对于Tushare，尝试使用不同的股票代码格式
                if source_name == "tushare":
                    print("Trying alternative stock code format for Tushare...")
                    alternative_code = stock_code.replace(".SH", ".XSHG").replace(".SZ", ".XSHE")
                    print(f"Using alternative code: {alternative_code}")
                    df_alt = data_loader.load_stock_data(alternative_code, start_date, end_date, source=source_name)
                    if not df_alt.empty:
                        print("Successfully fetched data with alternative code:")
                        print(df_alt.head())
                        print(f"Data shape: {df_alt.shape}")
                        return True
                    else:
                        print("No data returned with alternative code either.")
                return False
        except Exception as e:
            print(f"Error fetching data from {source_name}: {e}")
            print(traceback.format_exc())
            return False

    except Exception as e:
        print(f"Error testing {source_name}: {e}")
        print(traceback.format_exc())
        return False


def test_all_data_sources():
    # 测试配置
    test_configs = [
        {"source": "tushare", "stock_code": "000001.SH", "start_date": "20230101", "end_date": "20230110"},
        {"source": "akshare", "stock_code": "sh000001", "start_date": "20230101", "end_date": "20230110"},
        {"source": "baostock", "stock_code": "sh.000001", "start_date": "2023-01-01", "end_date": "2023-01-10"},
    ]

    results = {}
    for config in test_configs:
        success = test_data_source_connection(
            config["source"], config["stock_code"], config["start_date"], config["end_date"]
        )
        results[config["source"]] = success

    # 打印总结
    print("\n===== Test Summary =====")
    all_success = True
    for source, success in results.items():
        status = "PASS" if success else "FAIL"
        print(f"{source}: {status}")
        if not success:
            all_success = False

    if all_success:
        print("All data sources tested successfully!")
    else:
        print("Some data sources failed to return data.")


if __name__ == "__main__":
    test_all_data_sources()
