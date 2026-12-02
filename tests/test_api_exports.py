import copy
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image

import app
from backend.models import new_document
from backend.workspace import WorkspaceStore
from backend.xml_adapter import document_to_xml


class ApiExportsTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.old_store = app.STORE
        app.STORE = WorkspaceStore(Path(self.directory.name), 25, 80_000_000)
        with NamedTemporaryFile(suffix='.png', delete=False) as stream:
            self.image_path = Path(stream.name)
        Image.new('RGB', (32, 24), 'white').save(self.image_path)
        self.project_id, self.document = app.STORE.create(self.image_path, '测试 image.png')
        self.server = app.ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        app.STORE = self.old_store
        self.directory.cleanup()

    def request(self, path, method='GET', body=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, method=method, headers={'Content-Type': 'application/json'})
        return urllib.request.urlopen(request)

    def test_import_rebases_revision_and_history(self):
        saved = copy.deepcopy(self.document)
        saved['revision'] = 7
        saved['history'] = [{'revision': 7, 'summary': 'server'}]
        app.STORE.write_snapshot(self.project_id, saved)
        imported = copy.deepcopy(self.document)
        imported['revision'] = 1
        imported['history'] = [{'revision': 1, 'summary': 'external'}]
        response = json.load(self.request(f'/api/v1/projects/{self.project_id}/xml/import', 'POST', {'xml': document_to_xml(imported).decode()}))
        self.assertEqual(response['document']['revision'], 7)
        self.assertEqual(response['document']['history'], saved['history'])

    def test_unicode_export_url_downloads(self):
        body = {'expectedRevision': 0, 'document': self.document, 'mode': 'visible', 'layerIds': [], 'includeLabels': True}
        response = json.load(self.request(f'/api/v1/projects/{self.project_id}/exports/png', 'POST', body))
        self.assertIn('%', response['url'])
        downloaded = self.request(response['url'])
        self.assertEqual(downloaded.status, 200)
        self.assertEqual(downloaded.headers.get_content_type(), 'image/png')
        self.assertTrue(downloaded.read().startswith(b'\x89PNG'))

    def test_invalid_png_returns_issues_without_file(self):
        invalid = copy.deepcopy(self.document)
        invalid['objects'] = [{'id': 'bad', 'label': 'C1', 'category': 'character', 'index': 1, 'layerRef': 'layer-missing', 'source': 'manual', 'locked': False, 'active': True, 'createdAt': 'x', 'updatedAt': 'x', 'note': '', 'bbox': {'space': 'pixel', 'format': 'xyxy', 'convention': 'half_open', 'x1': 5, 'y1': 5, 'x2': 5, 'y2': 8}}]
        body = {'expectedRevision': 0, 'document': invalid, 'mode': 'visible', 'layerIds': [], 'includeLabels': True}
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self.request(f'/api/v1/projects/{self.project_id}/exports/png', 'POST', body)
        self.assertEqual(raised.exception.code, 422)
        payload = json.load(raised.exception)
        self.assertFalse(payload['valid'])
        self.assertTrue(payload['issues'])
        self.assertFalse(list((Path(self.directory.name) / self.project_id / 'exports').glob('*.png')))


if __name__ == '__main__':
    unittest.main()
