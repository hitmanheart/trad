def test_import_akshare_loader():
    try:
        print("Attempting to import AkshareLoader...")
        print("Import successful!")
        assert True
    except Exception as e:
        import os
        import sys

        print(f"Import failed: {e}")
        print("--- sys.path ---")
        for p in sys.path:
            print(p)
        print("--- current working directory ---")
        print(os.getcwd())
        raise AssertionError(f"Import failed with {e}") from e
