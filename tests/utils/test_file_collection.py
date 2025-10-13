#!/usr/bin/env python3

from pathlib import Path

from create_backup import ProjectBackup


def main():
    backup = ProjectBackup()

    # 获取需要备份的文件列表
    files_to_backup = backup.get_files_to_backup()

    # 检查我们关心的文件是否在列表中
    target_files = [
        "trad_data/unified/field_mapper.py",
        "trad_data/unified/field_mapping.json",
        "news/config/ml_config.py",
        "news/config/news_entity_mapping.json",
    ]

    print("检查目标文件是否在备份列表�?")
    for target_file in target_files:
        found = False
        for file_path in files_to_backup:
            if target_file in file_path.relative_to(Path(__file__).parent).as_posix():
                found = True
                print(f"找到文件: {file_path.relative_to(Path(__file__).parent).as_posix()}")
                break
        print(f"{target_file}: {'找到' if found else '未找�?}")


if __name__ == "__main__":
    main()
