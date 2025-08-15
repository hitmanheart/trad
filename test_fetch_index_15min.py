#!/usr/bin/env python3
"""
实际验证：使用 DataLoader 加载 15 分钟指数数据
注意：此脚本会调用 AKShare 接口，需联网。
"""

from data.data_loader import DataLoader


def main():
    print("=" * 80)
    print("AKShare 15 分钟指数数据拉取测试")
    print("=" * 80)

    # 使用空 token，避免触发 Tushare
    cfg = {"tushare_token": ""}
    loader = DataLoader(config=cfg)

    index_code = "000001.SH"  # 上证指数
    start_date = "2023-12-01"
    end_date = "2023-12-05"
    freq = "15min"

    print(f"准备拉取: 指数={index_code}, 频率={freq}, 区间={start_date}~{end_date}")

    try:
        df = loader.load_index_data(index_code, start_date, end_date, frequency=freq)
        if df is None or df.empty:
            print("⚠️ 返回空数据 DataFrame")
        else:
            print(f"✅ 拉取成功: shape={df.shape}")
            print(f"列: {list(df.columns)}")
            print("示例(前5行):")
            print(df.head().to_string())
    except Exception as e:
        print(f"❌ 调用失败: {e}")


if __name__ == "__main__":
    main()
