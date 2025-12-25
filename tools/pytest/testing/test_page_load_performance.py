#!/usr/bin/env python3
"""Test page load performance after optimization."""

import statistics
import time

import requests  # type: ignore[import-untyped]


def test_page_load_performance(url: str = "http://localhost:8502", num_tests: int = 5) -> None:
    """Test page load performance with multiple requests."""
    print(f"Testing page load performance for {url}")
    print(f"Running {num_tests} tests...")

    load_times: list[float] = []

    for i in range(num_tests):
        try:
            start_time = time.time()
            response = requests.get(url, timeout=30)
            end_time = time.time()

            load_time = (end_time - start_time) * 1000  # Convert to ms
            load_times.append(load_time)

            print(f"Test {i + 1}: {load_time:.2f}ms (Status: {response.status_code})")

            # Wait between requests
            time.sleep(1)

        except requests.exceptions.RequestException as e:
            print(f"Test {i + 1} failed: {e}")

    if load_times:
        avg_time = statistics.mean(load_times)
        min_time = min(load_times)
        max_time = max(load_times)

        print("\n=== Performance Results ===")
        print(f"Average load time: {avg_time:.2f}ms")
        print(f"Min load time: {min_time:.2f}ms")
        print(f"Max load time: {max_time:.2f}ms")
        print(f"Tests completed: {len(load_times)}/{num_tests}")

        # Performance assessment
        if avg_time < 1000:
            print("✅ Excellent performance (< 1s)")
        elif avg_time < 3000:
            print("✅ Good performance (< 3s)")
        elif avg_time < 5000:
            print("⚠️ Acceptable performance (< 5s)")
        else:
            print("❌ Poor performance (> 5s)")
    else:
        print("❌ All tests failed")


if __name__ == "__main__":
    test_page_load_performance()
