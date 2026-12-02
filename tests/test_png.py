import tempfile
import unittest
from pathlib import Path

from PIL import Image

from backend.layers import sync_layers
from backend.models import new_document
from backend.png_renderer import render_png


class PngTest(unittest.TestCase):
    def test_render_does_not_mutate_document(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'source.png'
            output = Path(directory) / 'output.png'
            Image.new('RGB', (20, 20), 'white').save(source)
            document = new_document({'fileName': 'source.png', 'relativePath': 'image.png', 'width': 20, 'height': 20, 'sha256': 'x', 'mimeType': 'image/png'})
            document['objects'].append({'id': 'obj-c1', 'label': 'C1', 'category': 'character', 'index': 1, 'source': 'manual', 'locked': False, 'active': True, 'createdAt': 'x', 'updatedAt': 'x', 'note': '', 'bbox': {'space': 'pixel', 'format': 'xyxy', 'convention': 'half_open', 'x1': 2, 'y1': 2, 'x2': 10, 'y2': 10}})
            sync_layers(document)
            before = repr(document)
            render_png(source, output, document, include_labels=False)
            self.assertEqual(repr(document), before)
            self.assertTrue(output.is_file())
            self.assertNotEqual(Image.open(output).getpixel((2, 2)), (255, 255, 255))


if __name__ == '__main__':
    unittest.main()
