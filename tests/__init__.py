"""
This file configures the test suite.

By extending the module path at runtime, it allows tests to be run from the project root,
ensuring that imports of project modules (e.g., from the 'core' directory) are resolved correctly
without requiring the project to be installed as a package.
"""

import os
import pkgutil

from pathlib import Path

# Add the project root directory to the module search path.
# This allows pytest to discover and import modules from the 'core' package
# when tests are run from the project root.
__path__ = pkgutil.extend_path(__path__, __name__)

# Define the project root path and add it to the module search path.
# This ensures that all source code is discoverable during test execution.
project_root = Path(__file__).parent.parent
# Insert the project root at the beginning of the path to prioritize it.
os.sys.path.insert(0, str(project_root))
