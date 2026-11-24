import unittest

from stats import average


class TestAverage(unittest.TestCase):

    def test_normal_average(self):
        self.assertEqual(average([1, 2, 3]), 2.0)

    def test_negative_numbers(self):
        self.assertEqual(average([-2, 2]), 0.0)

    def test_empty_list(self):
        self.assertEqual(average([]), 0.0)


if __name__ == "__main__":
    unittest.main()
