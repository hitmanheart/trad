"""Core utilities module.

This module provides common utility functions used across the project.
"""

from .governance.version_control import get_git_commit_hash

__all__ = ["get_git_commit_hash"]
