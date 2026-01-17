"""
File: tests/core/data/test_data_loader.py
Purpose: Smoke tests to ensure DataLoader / UnifiedDataManager are importable and instantiable.

This file used to be a diagnostic script disguised as a test (import-time side effects + prints
and no assertions). It is now a proper pytest module with explicit assertions and no network.
"""


def test_data_loader_importable_and_instantiable() -> None:
    from trad_data.loader.data_loader import DataLoader

    dl = DataLoader()
    assert dl is not None


def test_unified_data_manager_importable_and_instantiable() -> None:
    from zinfra.persistence.unified_data_manager import UnifiedDataManager

    udm = UnifiedDataManager()
    assert udm is not None
