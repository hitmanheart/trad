"""Deprecated legacy tests placeholder.

The original `UnifiedDataDownloader` shim has been removed. This suite must be
rewritten against the new download pipeline before re-enabling.
"""

import pytest

pytest.skip(
    "Legacy UnifiedDataDownloader shim has been removed; rewrite this suite against the new download pipeline.",
    allow_module_level=True,
)
