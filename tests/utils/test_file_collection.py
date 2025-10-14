#!/usr/bin/env python3

from pathlib import Path

from create_backup import ProjectBackup


def main():
    backup = ProjectBackup()

    # Get list of files to backup
    files_to_backup = backup.get_files_to_backup()

    # Check if target files are in the list
    target_files = [
        "trad_data/unified/field_mapper.py",
        "trad_data/unified/field_mapping.json",
        "news/config/ml_config.py",
        "news/config/news_entity_mapping.json",
    ]

    print("Check if target files are in backup list:")
    for target_file in target_files:
        found = False
        for file_path in files_to_backup:
            if target_file in file_path.relative_to(Path(__file__).parent).as_posix():
                found = True
                print(f"Found file: {file_path.relative_to(Path(__file__).parent).as_posix()}")
                break
        print(f"{target_file}: {'Found' if found else 'Not found'}")


if __name__ == "__main__":
    main()
