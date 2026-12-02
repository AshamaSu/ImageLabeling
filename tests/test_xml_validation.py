import tempfile
import unittest
from pathlib import Path

from backend.layers import sync_layers
from backend.models import new_document
from backend.validation import validation_result
from backend.workspace import WorkspaceError, load_default_catalog, parse_catalog_xml
from backend.xml_adapter import atomic_save, xml_to_document


class XmlValidationTest(unittest.TestCase):
    def test_default_catalog_loads_all_supported_categories(self):
        catalog = load_default_catalog()
        self.assertEqual({item['category'] for item in catalog}, {'scene', 'character', 'head', 'hand', 'clothing', 'shoe', 'other'})
        self.assertTrue(next(item for item in catalog if item['category'] == 'character')['discoverAll'])
        self.assertTrue(next(item for item in catalog if item['category'] == 'other')['allowAnyType'])

    def test_parse_catalog_xml_converts_attributes(self):
        catalog = parse_catalog_xml('<objectCatalog><expected category="character" minimum="2" discoverAll="true" required="false"/></objectCatalog>')
        self.assertEqual(catalog[0]['category'], 'character')
        self.assertEqual(catalog[0]['minimum'], 2)
        self.assertTrue(catalog[0]['discoverAll'])
        self.assertFalse(catalog[0]['required'])

    def test_parse_catalog_xml_rejects_invalid_root_category_and_empty(self):
        for payload in (
            '<catalog/>',
            '<objectCatalog><expected category="person"/></objectCatalog>',
            '<objectCatalog><expected category="head" minimum="x"/></objectCatalog>',
            '<objectCatalog/>',
        ):
            with self.assertRaises(WorkspaceError):
                parse_catalog_xml(payload)

    def document(self):
        document = new_document({'fileName': 'sample.png', 'relativePath': 'image.png', 'width': 100, 'height': 80, 'sha256': 'abc', 'mimeType': 'image/png'})
        document['objects'] = [
            {'id': 'obj-c1', 'label': 'C1', 'category': 'character', 'index': 1, 'source': 'manual', 'locked': False, 'active': True, 'createdAt': '2026-01-01T00:00:00Z', 'updatedAt': '2026-01-01T00:00:00Z', 'note': '', 'bbox': {'space': 'pixel', 'format': 'xyxy', 'convention': 'half_open', 'x1': 10, 'y1': 10, 'x2': 70, 'y2': 75}},
            {'id': 'obj-h1', 'label': 'H1@C1', 'category': 'head', 'index': 1, 'parentRef': 'obj-c1', 'source': 'model', 'confidence': 0.9, 'locked': False, 'active': True, 'createdAt': '2026-01-01T00:00:00Z', 'updatedAt': '2026-01-01T00:00:00Z', 'note': 'hair', 'bbox': {'space': 'pixel', 'format': 'xyxy', 'convention': 'half_open', 'x1': 20, 'y1': 10, 'x2': 40, 'y2': 30}},
        ]
        return sync_layers(document)

    def test_layers_are_derived_per_category(self):
        document = self.document()
        names = {layer['name'] for layer in document['layers']}
        self.assertEqual(names, {'character', 'head'})
        self.assertEqual(document['objects'][0]['layerRef'], 'layer-character')
        self.assertEqual(document['objects'][1]['layerRef'], 'layer-head')

    def test_other_types_get_their_own_layer(self):
        document = self.document()
        for index, object_type in enumerate(['PHONE', 'SERVER-RACK', 'PHONE'], 1):
            document['objects'].append({'id': f'obj-o{index}', 'label': f'O{index}-{object_type}', 'category': 'other', 'objectType': object_type, 'index': index, 'source': 'model', 'locked': False, 'active': True, 'createdAt': 'x', 'updatedAt': 'x', 'note': '', 'bbox': {'space': 'pixel', 'format': 'xyxy', 'convention': 'half_open', 'x1': 5, 'y1': 5, 'x2': 20, 'y2': 20}})
        sync_layers(document)
        for item in document['objects'][2:]:
            self.assertIn(item['layerRef'], {'layer-other-phone', 'layer-other-server-rack'})
        self.assertEqual(document['objects'][2]['layerRef'], document['objects'][4]['layerRef'])
        self.assertNotEqual(document['objects'][2]['layerRef'], document['objects'][3]['layerRef'])

    def test_round_trip(self):
        document = self.document()
        self.assertTrue(validation_result(document)['valid'])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'annotation.xml'
            atomic_save(path, document)
            loaded = xml_to_document(path.read_bytes())
            self.assertEqual(loaded['objects'][1]['bbox'], document['objects'][1]['bbox'])
            self.assertEqual(loaded['objects'][1]['parentRef'], 'obj-c1')
            self.assertEqual(loaded['layers'], document['layers'])

    def test_save_ignores_none_fields(self):
        document = self.document()
        document['objects'][0]['objectType'] = None
        document['objects'][1]['confidence'] = None
        document['objects'][1]['subIndex'] = None
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'annotation.xml'
            atomic_save(path, document)
            self.assertTrue(path.is_file())

    def test_duplicate_label_is_error(self):
        document = self.document()
        duplicate = dict(document['objects'][1])
        duplicate['id'] = 'obj-h2'
        document['objects'].append(duplicate)
        result = validation_result(document)
        self.assertFalse(result['valid'])
        self.assertIn('DUPLICATE_LABEL', {item['code'] for item in result['issues']})


if __name__ == '__main__':
    unittest.main()
