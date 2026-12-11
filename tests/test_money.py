import random
import unittest

from backend.money import MAX_MINOR, MIN_MINOR, format_minor, parse_minor


class MoneyTests(unittest.TestCase):
    def test_plain_decimals_and_explicit_currency_scale(self):
        for text, scale, expected in [('-0.01', 2, -1), ('0.1', 3, 100), ('11', 0, 11),
                                      ('-0.00', 2, 0), ('90071992547409.93', 2, 9007199254740993)]:
            with self.subTest(text=text, scale=scale):
                self.assertEqual(parse_minor(text, scale), expected)
        self.assertEqual(format_minor(-1, 3), '-0.001')
        self.assertEqual(format_minor(100, 0), '100')
        self.assertEqual(format_minor(0, 2), '0.00')

    def test_rejects_rounding_and_ambiguous_or_nontext_input(self):
        for text in ['1.005', '1.000', '1e2', '1,000', '+1', ' 1', '1\n', '01', '.5', '1.',
                     '１２', 'NaN', 'Infinity', 1.25, 1, True, None]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_minor(text, 2)
        with self.assertRaises(ValueError):
            parse_minor('3.0', 0)

    def test_signed_sqlite_storage_endpoints(self):
        self.assertEqual(parse_minor('-92233720368547758.08', 2), MIN_MINOR)
        self.assertEqual(parse_minor('92233720368547758.07', 2), MAX_MINOR)
        for text in ['92233720368547758.08', '-92233720368547758.09']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_minor(text, 2)
        for value in [MIN_MINOR - 1, MAX_MINOR + 1, True, 2.0]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                format_minor(value, 2)

    def test_scale_is_never_inferred_or_coerced(self):
        for scale in [-1, 10, True, '2', 2.0]:
            with self.subTest(scale=scale), self.assertRaises(ValueError):
                parse_minor('1', scale)
            with self.subTest(scale=scale), self.assertRaises(ValueError):
                format_minor(1, scale)

    def test_round_trip_across_all_supported_scales(self):
        rng = random.Random(813)
        values = [MIN_MINOR, 0, MAX_MINOR] + [rng.randint(MIN_MINOR, MAX_MINOR) for _ in range(50)]
        for scale in range(10):
            for value in values:
                self.assertEqual(parse_minor(format_minor(value, scale), scale), value)
