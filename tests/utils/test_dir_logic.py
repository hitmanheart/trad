#!/usr/bin/env python3

from pathlib import Path

from create_backup import ProjectBackup


def main():
    backup = ProjectBackup()

    # Test some directories
    test_dirs = [
        Path("trad_data"),
        Path("trad_data/unified"),
        Path("trad_data/metadata"),
        Path("trad_data/loader"),
        Path("news"),
        Path("news/config"),
        Path("news/loaders"),
    ]

    for test_dir in test_dirs:
        full_path = Path(__file__).parent / test_dir
        should_exclude = backup.should_exclude_dir(full_path)
        print(f"{test_dir}: {'Exclude' if should_exclude else 'Include'}")


if __name__ == "__main__":
    main()
