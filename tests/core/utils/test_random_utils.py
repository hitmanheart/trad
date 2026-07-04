"""RandomUtils test cases

Test coverage:
1. Random string generation
2. Random ID generation
3. Global seed setting
4. Reproducibility verification"""

import random
import string
import unittest
from unittest.mock import patch

from zcore.utils.random_utils import generate_random_id, generate_random_string, set_global_seed


class TestRandomUtils(unittest.TestCase):
    """RandomUtils functionality test"""

    def setUp(self):
        """Setup before test"""
        # Save original random state
        self.original_state = random.getstate()

    def tearDown(self):
        """Cleanup after test"""
        # Restore original random state
        random.setstate(self.original_state)

    def test_generate_random_string_default_length(self):
        """Test default length random string generation"""
        result = generate_random_string()

        # Verify length and character set
        self.assertEqual(len(result), 8)  # Default length
        self.assertTrue(all(c in string.ascii_letters + string.digits for c in result))

    def test_generate_random_string_custom_length(self):
        """Test custom length random string generation"""
        lengths = [1, 5, 10, 20, 50]

        for length in lengths:
            with self.subTest(length=length):
                result = generate_random_string(length)
                self.assertEqual(len(result), length)
                self.assertTrue(all(c in string.ascii_letters + string.digits for c in result))

    def test_generate_random_string_zero_length(self):
        """Test zero length string"""
        result = generate_random_string(0)
        self.assertEqual(result, "")

    def test_generate_random_string_uniqueness(self):
        """Test uniqueness of random strings"""
        results = set()

        # Generate multiple strings, should all be different
        for _ in range(100):
            result = generate_random_string(10)
            self.assertNotIn(result, results)
            results.add(result)

    def test_generate_random_id_format(self):
        """Test random ID format"""
        result = generate_random_id()

        # Verify format: should be UUID format or specific format
        self.assertIsInstance(result, str)
        self.assertGreater(len(result), 0)

    def test_generate_random_id_uniqueness(self):
        """Test uniqueness of random IDs"""
        results = set()

        # Generate multiple IDs, should all be different
        for _ in range(100):
            result = generate_random_id()
            self.assertNotIn(result, results)
            results.add(result)

    def test_set_global_seed_reproducibility(self):
        """Test reproducibility of global seed setting"""
        seed = 12345

        # Set seed and generate random data
        set_global_seed(seed)
        first_string = generate_random_string(10)
        first_id = generate_random_id()

        # Reset same seed and generate random data
        set_global_seed(seed)
        second_string = generate_random_string(10)
        second_id = generate_random_id()

        # Verify results are the same
        self.assertEqual(first_string, second_string)
        self.assertEqual(first_id, second_id)

    def test_set_global_seed_different_seeds(self):
        """Test different seeds produce different results"""
        seed1, seed2 = 12345, 67890

        # Use first seed
        set_global_seed(seed1)
        result1 = generate_random_string(10)

        # Use second seed
        set_global_seed(seed2)
        result2 = generate_random_string(10)

        # Verify results are different
        self.assertNotEqual(result1, result2)

    def test_set_global_seed_environment_variable(self):
        """Test setting environment variable"""
        seed = 12345

        with patch.dict("os.environ", {}, clear=True):
            set_global_seed(seed)

            # Verify PYTHONHASHSEED is set without replacing the environment mapping.
            import os

            self.assertEqual(os.environ["PYTHONHASHSEED"], str(seed))

    def test_set_global_seed_calls_random_seed(self):
        """Test set_global_seed calls random.seed"""
        with patch("random.seed") as mock_random_seed, patch.dict("os.environ", {}, clear=True):
            set_global_seed(42)
            mock_random_seed.assert_called_once_with(42)

    def test_generate_random_string_character_distribution(self):
        """Test reasonableness of character distribution"""
        # Generate large number of strings and count character distribution
        all_chars = ""
        for _ in range(1000):
            all_chars += generate_random_string(10)

        # Verify contains letters and digits
        has_letters = any(c.isalpha() for c in all_chars)
        has_digits = any(c.isdigit() for c in all_chars)

        self.assertTrue(has_letters)
        self.assertTrue(has_digits)

    def test_generate_random_string_negative_length(self):
        """Test negative length handling"""
        # Negative length should return empty string or raise exception
        try:
            result = generate_random_string(-1)
            self.assertEqual(result, "")
        except ValueError:
            # Raising exception is also reasonable
            pass
