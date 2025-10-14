#!/usr/bin/env python3
import sys

import chardet


def detect_encoding(file_path):
    with open(file_path, "rb") as f:
        raw_data = f.read()
        result = chardet.detect(raw_data)
        print(f"File: {file_path}")
        print(f"Encoding: {result['encoding']}")
        print(f"Confidence: {result['confidence']}")
        return result["encoding"]


if __name__ == "__main__":
    if len(sys.argv) > 1:
        detect_encoding(sys.argv[1])
    else:
        print("Usage: python check_encoding.py <file_path>")
