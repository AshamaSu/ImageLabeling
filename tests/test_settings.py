import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.settings import SettingsStore


class SettingsStoreTest(unittest.TestCase):
    def test_defaults_are_unconfigured_and_remote_disabled(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {}, clear=True):
            store = SettingsStore(Path(directory) / 'settings.json')
            config = store.load()
            self.assertEqual(config['endpoint'], '')
            self.assertEqual(config['model'], '')
            self.assertEqual(config['apiKey'], '')
            self.assertFalse(config['remoteEnabled'])

    def test_public_settings_never_return_plain_key(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {}, clear=True):
            store = SettingsStore(Path(directory) / 'settings.json')
            store.save({
                'endpoint': 'https://model.example.com/v1/chat/completions',
                'model': 'vision-test',
                'apiKey': 'not-a-real-secret',
                'remoteEnabled': True,
            })
            public = store.public()
            self.assertNotIn('apiKey', public)
            self.assertTrue(public['apiKeySet'])
            self.assertEqual(public['apiKeyMask'], '••••cret')
            saved = json.loads(store.path.read_text(encoding='utf-8'))
            self.assertEqual(saved['apiKey'], 'not-a-real-secret')

    def test_empty_endpoint_and_model_can_disable_configuration(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {}, clear=True):
            store = SettingsStore(Path(directory) / 'settings.json')
            config = store.save({'endpoint': '', 'model': '', 'remoteEnabled': False})
            self.assertEqual(config['endpoint'], '')
            self.assertEqual(config['model'], '')
            self.assertFalse(config['remoteEnabled'])


if __name__ == '__main__':
    unittest.main()
