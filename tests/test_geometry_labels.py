import unittest

from backend.geometry import normalized_to_pixel, pixel_to_normalized, validate_bbox
from backend.labels import build_label, parse_label


class GeometryLabelsTest(unittest.TestCase):
    def test_normalized_rounding_preserves_coverage(self):
        bbox = normalized_to_pixel([0.101, 0.202, 0.299, 0.401], 100, 200)
        self.assertEqual((bbox['x1'], bbox['y1'], bbox['x2'], bbox['y2']), (10, 40, 30, 81))
        self.assertFalse(validate_bbox(bbox, 100, 200))

    def test_rejects_invalid_boxes(self):
        with self.assertRaises(ValueError):
            normalized_to_pixel([0, 0, 1.1, 1], 100, 100)
        self.assertTrue(validate_bbox({'x1': 2, 'y1': 2, 'x2': 2, 'y2': 3}, 10, 10))

    def test_label_round_trip(self):
        cases = [
            ('C1', 'character'), ('H1@C1', 'head'), ('K2@C1', 'hand'),
            ('L1.2@C1', 'clothing'), ('O1-SHOE@C1', 'shoe'), ('O2-PHONE', 'other'),
        ]
        for label, category in cases:
            parsed = parse_label(label, category)
            parent = parsed.pop('parentLabel', None)
            self.assertEqual(build_label(parsed, parent), label)


if __name__ == '__main__':
    unittest.main()
