import glob
import os


def main():
    """
    删除指定目录下所有的CSV文件。
    """
    # 定义股票数据目录路径
    stock_data_dir = "g:/GP/docker/TRADDOCKER/data/stock_data"

    # 检查目录是否存在
    if not os.path.isdir(stock_data_dir):
        print(f"错误：目录 '{stock_data_dir}' 不存在。")
        return

    # 获取目录下所有的CSV文件
    csv_files = glob.glob(os.path.join(stock_data_dir, "*.csv"))

    # 统计文件数量
    total_files = len(csv_files)
    if total_files == 0:
        print("没有找到需要删除的CSV文件。")
        return

    print(f"找到 {total_files} 个CSV文件，准备删除...")

    # 删除所有CSV文件
    deleted_count = 0
    for csv_file in csv_files:
        try:
            os.remove(csv_file)
            deleted_count += 1
            if deleted_count % 100 == 0:
                print(f"已删除 {deleted_count}/{total_files} 个文件")
        except Exception as e:
            print(f"删除文件 {csv_file} 失败: {e}")

    print(f"删除完成，共删除 {deleted_count} 个文件")


if __name__ == "__main__":
    main()
