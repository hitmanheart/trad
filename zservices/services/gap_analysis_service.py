"""Compatibility alias for legacy import path.

Historically, some tests and callers imported GapAnalysisService from
`zservices.services.gap_analysis_service`. The implementation lives in
`zservices.data.gap_analysis_service`. Expose the same module object to keep
monkeypatching behavior consistent.
"""

from __future__ import annotations

import sys

from zservices.data import gap_analysis_service as _impl

# Make this module name resolve to the implementation module object.
sys.modules[__name__] = _impl

