#!/usr/bin/env python3

from pathlib import Path


def main():
    # Simulate project root directory and file path
    project_root = Path("g:/gp/trad")
    file_path = Path("g:/gp/trad/news/config/ml_config.py")

    # Calculate relative path
    relative_path = file_path.relative_to(project_root)
    print(f"File relative path: {relative_path}")
    print(f"File relative path string: {str(relative_path)}")

    # Include directories list
    include_dirs = {
        "config",
        "docs",
        "scripts",
        "examples",
        "templates",
        "trad_data/unified",
        "trad_data/metadata",
        "news/config",
    }

    # Check for matches
    for include_dir in include_dirs:
        if str(relative_path).startswith(include_dir):
            print(f"Matched include directory: {include_dir}")
            break
    else:
        print("No matching include directory found")


if __name__ == "__main__":
    main()
