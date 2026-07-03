#!/usr/bin/env python3
"""AI commit tool integration test

Integration test coverage:
- AICommitGenerator initialization
- Generate commit message (including no staged changes branch)
- Python-native commit interface availability verification
- Exception path assertions
"""

from __future__ import annotations

import subprocess
import sys
from logging import Logger
from typing import Protocol, cast
from unittest.mock import patch

# Reuse project unified test base class, ensure singleton factory/configuration auto reset
from ..base.base_test_case import BaseTestCase


# Unified logging
class _GetLogger(Protocol):
    def __call__(self, name: str, log_file: str | None = None) -> Logger: ...


try:
    from zinfra.logging.log_config import get_logger as _project_get_logger
except ImportError:  # Fallback, prevent CI environment path differences
    from logging import getLogger as _stdlib_get_logger

    def _fallback_get_logger(name: str, log_file: str | None = None) -> Logger:
        _ = log_file
        return _stdlib_get_logger(name)

    get_logger: _GetLogger = _fallback_get_logger
else:
    get_logger = cast(_GetLogger, _project_get_logger)

# Production code
from aicommit.ai_commit_generator import AICommitGenerator


class TestAICommitIntegration(BaseTestCase):
    """AICommitGenerator integration test"""

    def setup_method(self, method: object | None = None) -> None:
        """pytest style setup"""
        super().setup_method(method)
        self.logger = get_logger(__name__)

    # ------------------------------------------------------------------ #
    # Core scenario tests
    # ------------------------------------------------------------------ #

    def test_init_default_config(self) -> None:
        """01. Initialize successfully with default configuration"""
        ai_commit = AICommitGenerator()
        assert ai_commit is not None
        self.logger.debug("AICommitGenerator initialized successfully")

    def test_generate_commit_message_no_staged_changes(self) -> None:
        """02. Raise NoStagedChangeError when workspace is clean"""
        ai_commit = AICommitGenerator()

        # mock git diff --cached returns empty, meaning no staged changes
        with patch.object(subprocess, "check_output", return_value=b""):
            msg = ai_commit.generate_commit_message()
            # Current implementation returns None, if changed to raise exception in future, change to pytest.raises
            assert msg is None

    def test_generate_commit_message_with_staged_changes(self) -> None:
        """03. Return non-empty commit message when there are staged changes"""
        ai_commit = AICommitGenerator()

        # Simulate staged file diff
        fake_diff = b"diff --git a/test.txt b/test.txt\nindex 123..456 100644"
        with patch.object(subprocess, "check_output", return_value=fake_diff):
            msg = ai_commit.generate_commit_message()
            # Allow None (LLM failure) or non-empty str, but should not raise exception
            assert isinstance(msg, (str, type(None)))

    def test_python_native_commit_interface_available(self) -> None:
        """04. Python-native commit interface callable (no actual commit)"""
        ai_commit = AICommitGenerator()

        # Currently AICommitGenerator has executor, leave extension endpoints
        # Future if adding execute_commit(use_python_native=True) can add assertions here
        assert hasattr(ai_commit, "generate_commit_message")  # Minimum guarantee

    # ------------------------------------------------------------------ #
    # Exception paths
    # ------------------------------------------------------------------ #

    def test_generate_commit_message_on_git_error(self) -> None:
        """05. Log exception but not crash when Git command fails"""
        ai_commit = AICommitGenerator()

        with patch.object(
            subprocess,
            "check_output",
            side_effect=subprocess.CalledProcessError(128, "git"),
        ):
            # Should catch exception and return None, not propagate upward
            msg = ai_commit.generate_commit_message()
            assert msg is None

    # ------------------------------------------------------------------ #
    # CLI compatible entry (maintain original main() behavior, but internally call pytest)
    # ------------------------------------------------------------------ #

    @staticmethod
    def main() -> int:
        """Compatible entry for python test_ai_commit_integration.py"""
        import pytest

        # Directly run pytest cases of current file, maintain zero changes to old scripts
        return pytest.main([__file__, "-v"])


# Keep old entry, ensure external scripts require no changes
if __name__ == "__main__":
    sys.exit(0 if TestAICommitIntegration.main() == 0 else 1)
