import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

from PIL import Image

from backend.model_adapter import DEFAULT_COMPLETIONS_URL, DEFAULT_MAX_OUTPUT_TOKENS, DEFAULT_MODEL, ModelAdapter, ModelError, strict_json
from backend.layers import sync_layers
from backend.models import new_document
from backend.operations import apply_operations


class FakeResponse:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode('utf-8')

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, *args):
        return self._body


class ModelOperationsTest(unittest.TestCase):
    def setUp(self):
        self.document = new_document({'fileName': 'x.png', 'relativePath': 'image.png', 'width': 100, 'height': 100, 'sha256': 'x', 'mimeType': 'image/png'}, [{'category': 'character', 'count': 1}, {'category': 'head', 'parent': 'C1', 'count': 1}])
        self.document['objects'].append({'id': 'obj-c1', 'label': 'C1', 'category': 'character', 'index': 1, 'source': 'manual', 'locked': False, 'active': True, 'createdAt': '2026-01-01T00:00:00Z', 'updatedAt': '2026-01-01T00:00:00Z', 'note': '', 'bbox': {'space': 'pixel', 'format': 'xyxy', 'convention': 'half_open', 'x1': 10, 'y1': 10, 'x2': 90, 'y2': 95}})
        sync_layers(self.document)

    def test_default_model_configuration_is_empty_and_disabled(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            adapter = ModelAdapter()
        self.assertEqual(DEFAULT_MODEL, '')
        self.assertEqual(DEFAULT_COMPLETIONS_URL, '')
        self.assertEqual(adapter.model, '')
        self.assertEqual(adapter.completions_url, '')
        self.assertEqual(adapter.max_output_tokens, DEFAULT_MAX_OUTPUT_TOKENS)
        self.assertFalse(adapter.remote_enabled)
        self.assertFalse(adapter.status()['configured'])

    def test_environment_never_supplies_an_api_key(self):
        values = {
            'LABEL_MODEL_URL': 'https://model.example.com/v1/chat/completions',
            'LABEL_MODEL_NAME': 'vision-test',
            'LABEL_MODEL_API_KEY': 'secret',
        }
        with mock.patch.dict(os.environ, values, clear=True):
            adapter = ModelAdapter()
        self.assertTrue(adapter.status()['configured'])
        self.assertTrue(adapter.status()['apiKeyRequired'])
        self.assertEqual(adapter.api_key, '')

    def test_explicit_configuration_carries_the_api_key(self):
        adapter = ModelAdapter({
            'endpoint': 'https://model.example.com/v1',
            'model': 'vision-test',
            'apiKey': 'secret',
            'remoteEnabled': True,
        })
        self.assertEqual(adapter.api_key, 'secret')
        self.assertEqual(adapter.completions_url, 'https://model.example.com/v1/chat/completions')

    def test_full_url_is_not_duplicated(self):
        endpoint = 'https://model.example.com/v1/chat/completions'
        with mock.patch.dict(os.environ, {'LABEL_MODEL_URL': endpoint}, clear=True):
            adapter = ModelAdapter()
        self.assertEqual(adapter.completions_url, endpoint)

    def test_ping_requires_remote_enabled(self):
        adapter = ModelAdapter({
            'endpoint': 'https://model.example.com/v1/chat/completions',
            'model': 'vision-test',
            'apiKey': 'secret',
            'remoteEnabled': False,
        })
        with self.assertRaisesRegex(ModelError, 'disabled'):
            adapter.ping()

    def test_http_error_includes_provider_message(self):
        error = HTTPError('https://api.example.com/v1/chat/completions', 400, 'Bad Request', {}, io.BytesIO(b'{"error":{"message":"The supported API model names are deepseek-flash","type":"invalid_request_error"}}'))
        self.assertEqual(ModelAdapter._safe_error(error), 'HTTP 400: The supported API model names are deepseek-flash')

    def test_http_error_without_body_keeps_status(self):
        error = HTTPError('https://api.example.com/v1/chat/completions', 502, 'Bad Gateway', {}, io.BytesIO(b''))
        self.assertEqual(ModelAdapter._safe_error(error), 'HTTP 502')

    def test_http_error_plain_text_is_normalized_and_truncated(self):
        error = HTTPError('https://api.example.com/v1/chat/completions', 502, 'Bad Gateway', {}, io.BytesIO(b'<html>\n  <body>bad   gateway</body>\n</html>'))
        self.assertEqual(ModelAdapter._safe_error(error), 'HTTP 502: <html> <body>bad gateway</body> </html>')
        long_error = HTTPError('https://api.example.com/v1/chat/completions', 400, 'Bad Request', {}, io.BytesIO(b'x' * 600))
        self.assertEqual(ModelAdapter._safe_error(long_error), 'HTTP 400: ' + 'x' * 500 + '...')

    def test_ping_surfaces_upstream_error(self):
        adapter = ModelAdapter({
            'endpoint': 'https://api.example.com/v1/chat/completions',
            'model': 'DeepSeek-V4.1-Flash',
            'apiKey': 'secret',
            'remoteEnabled': True,
        })
        error = HTTPError(adapter.completions_url, 400, 'Bad Request', {}, io.BytesIO(b'{"error":{"message":"The supported API model names are deepseek-flash, deepseek-v4-pro"}}'))
        with mock.patch('backend.model_adapter.urllib.request.urlopen', side_effect=error):
            with self.assertRaisesRegex(ModelError, 'supported API model names are deepseek-flash'):
                adapter.ping()

    def test_request_uses_configured_max_output_tokens(self):
        adapter = ModelAdapter({
            'endpoint': 'https://api.example.com/v1/chat/completions',
            'model': 'vision-test',
            'apiKey': 'secret',
            'remoteEnabled': True,
            'maxOutputTokens': 64000,
        })
        payload = {'choices': [{'message': {'content': '{"operations":[]}'}, 'finish_reason': 'stop'}]}
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / 'image.png'
            Image.new('RGB', (8, 8), 'white').save(image)
            with mock.patch('backend.model_adapter.urllib.request.urlopen', return_value=FakeResponse(payload)) as urlopen:
                proposal = adapter.request(image, self.document, 'initial', '', True)
        body = json.loads(urlopen.call_args.args[0].data)
        self.assertEqual(body['max_tokens'], 64000)
        self.assertEqual(proposal['operations'], [])

    def test_request_reports_truncated_reasoning(self):
        adapter = ModelAdapter({
            'endpoint': 'https://api.example.com/v1/chat/completions',
            'model': 'vision-test',
            'apiKey': 'secret',
            'remoteEnabled': True,
        })
        payload = {
            'choices': [{'message': {'content': ''}, 'finish_reason': 'length'}],
            'usage': {'completion_tokens': 5000, 'completion_tokens_details': {'reasoning_tokens': 5000}},
        }
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / 'image.png'
            Image.new('RGB', (8, 8), 'white').save(image)
            with mock.patch('backend.model_adapter.urllib.request.urlopen', return_value=FakeResponse(payload)):
                with self.assertRaisesRegex(ModelError, 'no text content.*reasoning_tokens=5000.*max output tokens is 32000'):
                    adapter.request(image, self.document, 'initial', '', True)

    def test_request_reports_truncated_json(self):
        adapter = ModelAdapter({
            'endpoint': 'https://api.example.com/v1/chat/completions',
            'model': 'vision-test',
            'apiKey': 'secret',
            'remoteEnabled': True,
        })
        payload = {'choices': [{'message': {'content': '{"operations":['}, 'finish_reason': 'length'}]}
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / 'image.png'
            Image.new('RGB', (8, 8), 'white').save(image)
            with mock.patch('backend.model_adapter.urllib.request.urlopen', return_value=FakeResponse(payload)):
                with self.assertRaisesRegex(ModelError, 'invalid JSON.*finish_reason=length.*32000-token'):
                    adapter.request(image, self.document, 'initial', '', True)

    def test_strict_json(self):
        self.assertEqual(strict_json('{"operations":[]}'), {'operations': []})
        for raw in (' ```json\n{}\n```', '{"a":1,"a":2}', '{"x":NaN}'):
            with self.assertRaises(ModelError):
                strict_json(raw)

    def test_model_add_normalizes_bbox(self):
        adapter = ModelAdapter()
        proposal = adapter._proposal(self.document, {'operations': [{'op': 'add', 'label': 'H1@C1', 'category': 'head', 'parent': 'C1', 'bbox': [0.2, 0.1, 0.5, 0.4], 'confidence': 0.9, 'reason': 'head'}]}, 'initial')
        self.assertEqual(len(proposal['operations']), 1)
        item = proposal['operations'][0]['object']
        self.assertEqual(item['parentRef'], 'obj-c1')
        self.assertEqual(item['bbox']['x2'], 50)

    def test_common_model_labels_are_canonicalized(self):
        document = new_document(self.document['image'], [
            {'category': 'character', 'minimum': 0, 'discoverAll': True, 'required': False},
            {'category': 'clothing', 'minimum': 0, 'discoverAll': True, 'perCharacter': True, 'required': False},
            {'category': 'shoe', 'minimum': 0, 'discoverAll': True, 'perCharacter': True, 'required': False},
            {'category': 'other', 'minimum': 0, 'discoverAll': True, 'allowAnyType': True, 'required': False},
        ])
        proposal = ModelAdapter()._proposal(document, {'operations': [
            {'op': 'add', 'label': 'C1', 'category': 'character', 'bbox': [0.1, 0.1, 0.8, 0.9], 'reason': 'character'},
            {'op': 'add', 'label': 'L1-UPPER@C1', 'category': 'clothing', 'parent': 'C1', 'bbox': [0.2, 0.3, 0.6, 0.6], 'reason': 'upper'},
            {'op': 'add', 'label': 'O1-LEFT_SHOE@C1', 'category': 'shoe', 'parent': 'C1', 'bbox': [0.2, 0.8, 0.3, 0.9], 'reason': 'shoe'},
            {'op': 'add', 'label': 'O2-SERVER_RACK', 'category': 'other', 'bbox': [0.7, 0.1, 0.9, 0.9], 'reason': 'rack'},
        ]}, 'initial')
        self.assertEqual([item['object']['label'] for item in proposal['operations']], ['C1', 'L1.1@C1', 'O1-SHOE@C1', 'O2-SERVER-RACK'])
        self.assertFalse(proposal['rejected'])

    def test_parent_created_in_same_response_is_accepted(self):
        document = new_document(self.document['image'], [
            {'category': 'character', 'minimum': 0, 'discoverAll': True, 'required': False},
            {'category': 'head', 'minimum': 0, 'discoverAll': True, 'perCharacter': True, 'required': False},
        ])
        adapter = ModelAdapter()
        proposal = adapter._proposal(document, {'operations': [
            {'op': 'add', 'label': 'C1', 'category': 'character', 'bbox': [0.1, 0.1, 0.8, 0.9], 'reason': 'character'},
            {'op': 'add', 'label': 'H1@C1', 'category': 'head', 'parent': 'C1', 'bbox': [0.2, 0.1, 0.5, 0.4], 'reason': 'head'},
        ]}, 'initial')
        self.assertEqual(len(proposal['operations']), 2)
        self.assertEqual(proposal['operations'][1]['object']['parentRef'], proposal['operations'][0]['object']['id'])

    def test_invalid_parent_is_rejected(self):
        adapter = ModelAdapter()
        proposal = adapter._proposal(self.document, {'operations': [{'op': 'add', 'label': 'H1@C9', 'category': 'head', 'parent': 'C9', 'bbox': [0.2, 0.1, 0.5, 0.4], 'reason': 'x'}]}, 'initial')
        self.assertFalse(proposal['operations'])
        self.assertEqual(len(proposal['rejected']), 1)


if __name__ == '__main__':
    unittest.main()
