#!/usr/bin/env python3
"""Deprecated legacy tests placeholder.

The original `UnifiedDataDownloader` shim has been removed. This file remains as
an anchor for a future rewrite against `DataDownloadFacade` /
`UnifiedDataDownloadService`, but is intentionally skipped.
"""

import pytest

pytest.skip(
    "Legacy UnifiedDataDownloader shim has been removed; rewrite this suite against the new download pipeline.",
    allow_module_level=True,
)
