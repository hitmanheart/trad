#!/usr/bin/env python3
"""Deprecated legacy integration test stub.

Keep this file syntactically valid so pytest collection does not fail.
"""

import pytest

pytest.skip(
    "Legacy cache invalidation integration test is deprecated; rewrite against the new download pipeline.",
    allow_module_level=True,
)
