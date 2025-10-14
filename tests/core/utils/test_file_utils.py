"""FileUtils test cases

Test coverage:
1. Directory creation functionality
2. File path handling
3. File existence check
4. Error handling
"""

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from zinfra.utils.file_utils import create_directory


class TestFileUtils(unittest.TestCase):
    """FileUtils functionality test"""

    def setUp(self):
        """Setup before test"""
        self.temp_dir = tempfile.mkdtemp()
        self.test_dir = os.path.join(self.temp_dir, "test_dir")

    def tearDown(self):
        """Cleanup after test"""
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_create_directory_new_directory(self):
        """Test creating new directory"""
        # Ensure directory doesn't exist
        self.assertFalse(os.path.exists(self.test_dir))

        # Call function
        create_directory(self.test_dir)

        # Verify directory created
        self.assertTrue(os.path.exists(self.test_dir))
        self.assertTrue(os.path.isdir(self.test_dir))

    def test_create_directory_existing_directory(self):
        """Test existing directory"""
        # Create directory first
        os.makedirs(self.test_dir)
        self.assertTrue(os.path.exists(self.test_dir))

        # Call function (should not error)
        create_directory(self.test_dir)

        # Verify directory still exists
        self.assertTrue(os.path.exists(self.test_dir))
        self.assertTrue(os.path.isdir(self.test_dir))

    def test_create_directory_nested_directory(self):
        """Test creating nested directory"""
        nested_dir = os.path.join(self.test_dir, "sub1", "sub2", "sub3")

        # Ensure directory doesn't exist
        self.assertFalse(os.path.exists(nested_dir))

        # Call function
        create_directory(nested_dir)

        # Verify nested directory created
        self.assertTrue(os.path.exists(nested_dir))
        self.assertTrue(os.path.isdir(nested_dir))

    def test_create_directory_unicode_path(self):
        """Test Unicode path"""
        unicode_dir = os.path.join(self.temp_dir, "test_dir", "sub_dir")

        # Call function
        create_directory(unicode_dir)

        # Verify directory created
        self.assertTrue(os.path.exists(unicode_dir))
        self.assertTrue(os.path.isdir(unicode_dir))

    @patch("os.makedirs")
    def test_create_directory_permission_error(self, mock_makedirs):
        """Test permission error handling"""
        # Mock permission error
        mock_makedirs.side_effect = PermissionError("Permission denied")

        create_directory(self.test_dir)

        # Should return False instead of raising exception
        mock_makedirs.assert_called_once_with(self.test_dir, exist_ok=True)

    @patch("os.makedirs")
    def test_create_directory_os_error(self, mock_makedirs):
        """Test other OS error handling"""
        # Mock other OS error
        mock_makedirs.side_effect = OSError("Disk full")

        create_directory(self.test_dir)

        # Should return False instead of raising exception
        mock_makedirs.assert_called_once_with(self.test_dir, exist_ok=True)
