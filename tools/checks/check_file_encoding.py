import sys

import chardet


def detect_encoding(file_path):
    with open(file_path, "rb") as f:
        raw_data = f.read()
        result = chardet.detect(raw_data)
        return result


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python check_file_encoding.py <file_path>")
        sys.exit(1)

    file_path = sys.argv[1]
    encoding_info = detect_encoding(file_path)
    print(f"File: {file_path}")
    print(f"Encoding: {encoding_info['encoding']}")
    print(f"Confidence: {encoding_info['confidence']}")
