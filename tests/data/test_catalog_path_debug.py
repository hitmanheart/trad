"""测试方法"""

#!/usr/bin/env python3
"""
调试CatalogService路径配置问题

检查DATA_TYPE_CONFIGS中的路径配置与实际数据存在路径的匹配情况
"""

from pathlib import Path

from trad_data.metadata.metadata_config import DATA_TYPE_CONFIGS, get_data_type_config


def test_path_configuration():
    "测试è·¯å¾éç½®é®é¢"
    print("=== CatalogServiceè·¯å¾éç½®è°è¯ ===")

    # 1. æ£æ¥DATA_TYPE_CONFIGSä¸­stock_dailyçéç½?    print("\n1. æ£æ¥DATA_TYPE_CONFIGSéç½®:")
    try:
        stock_daily_config = get_data_type_config("stock_daily")
        configured_path = stock_daily_config["data_directory"]
        print(f"  éç½®çæ°æ®ç®å½? {configured_path}")
        print(f"  éç½®è·¯å¾å­å¨: {Path(configured_path).exists()}")

        if Path(configured_path).exists():
            csv_files = list(Path(configured_path).rglob("*.csv"))
            print(f"  éç½®è·¯å¾ä¸CSVæä»¶æ? {len(csv_files)}")

    except Exception as e:
        print(f"  è·åstock_dailyéç½®å¤±è´¥: {e}")

    # 2. æ£æ¥å®éæ°æ®å­å¨è·¯å¾?    print("\n2. æ£æ¥å®éæ°æ®å­å¨è·¯å¾?")
    actual_paths = [
        "/app/trad_data/unified/raw/stock/daily",
        "/app/data/trad_data/unified/raw/stock/daily",
        "./trad_data/unified/raw/stock/daily",
    ]

    for path_str in actual_paths:
        path = Path(path_str)
        print(f"  è·¯å¾: {path_str}")
        print(f"    å­å¨: {path.exists()}")
        if path.exists():
            csv_files = list(path.rglob("*.csv"))
            print(f"    CSVæä»¶æ? {len(csv_files)}")
            if csv_files:
                print(f"    ç¤ºä¾æä»¶: {csv_files[0]}")

    # 3. 测试CatalogServiceæ«æ
    print("\n3. 测试CatalogServiceæ«æ:")
    try:
        from zinfra.interfaces.data_catalog_service import IDataCatalogService

        from zinfra.di.bootstrap import get_initialized_container

        container = get_initialized_container()
        catalog_service = container.get(IDataCatalogService)
        entries = catalog_service.scan_data_directory("stock_daily")
        print(f"  CatalogServiceæ«æå°çæç®æ? {len(entries)}")

        if entries:
            print(f"  ç¤ºä¾æç®: {entries[0].symbol} - {entries[0].file_path}")

    except Exception as e:
        print(f"  CatalogServiceæ«æå¤±è´¥: {e}")

    # 4. ä®å¤å»ºè®®
    print("\n4. è·¯å¾éç½®åæ:")
    print("  é®é¢åæ: éç½®è·¯å¾ä¸å®éå­å¨è·¯å¾ä¸å¹é")
    print("  éç½®è·¯å¾: /app/data/trad_data/unified/raw/stock/daily")
    print("  å®éè·¯å¾: /app/trad_data/unified/raw/stock/daily")
    print("  å·®å¼: éç½®ä¸­å¤äºä¸å±?'data' ç®å½")

    # 5. æ£æ¥æææ°æ®类åçè·¯å¾éç½�?    print("\n5. æ£æ¥æææ°æ®类åçè·¯å¾éç½�?")
    for data_type, config in DATA_TYPE_CONFIGS.items():
        configured_path = config.get("data_directory", "")
        path_exists = Path(configured_path).exists()
        print(f"  {data_type}: {configured_path} (å­å¨: {path_exists})")

        if not path_exists:
            # å°è¯ä®æ­£è·¯å¾
            corrected_path = configured_path.replace("/app/data/trad_data/", "/app/trad_data/")
            corrected_exists = Path(corrected_path).exists()
            print(f"    ä®æ­£è·¯å¾: {corrected_path} (å­å¨: {corrected_exists})")


if __name__ == "__main__":
    test_path_configuration()
