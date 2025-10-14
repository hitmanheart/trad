#!/usr/bin/env python3
import sys


def hexdump(file_path, lines=20):
    with open(file_path, "rb") as f:
        for i, line in enumerate(f):
            if i >= lines:
                break
            hex_line = " ".join(f"{byte:02x}" for byte in line)
            print(f"{i:04x}: {hex_line}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        hexdump(sys.argv[1])
    else:
        print("Usage: python hexdump.py <file_path>")
