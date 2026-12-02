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
            self.assertNotIn('apiKey', config)
            self.assertEqual(config['maxOutputTokens'], 32000)
            self.assertFalse(config['remoteEnabled'])

    def test_api_keys_are_rejected_and_never_stored(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {}, clear=True):
            store = SettingsStore(Path(directory) / 'settings.json')
            store.save({
                'endpoint': 'https://model.example.com/v1/chat/completions',
                'model': 'vision-test',
                'maxOutputTokens': 48000,
                'remoteEnabled': True,
            })
            with self.assertRaisesRegex(ValueError, 'not stored'):
                store.save({'apiKey': 'not-a-real-secret'})
            public = store.public()
            self.assertNotIn('apiKey', public)
            self.assertNotIn('apiKeySet', public)
            self.assertEqual(public['maxOutputTokens'], 48000)
            saved = json.loads(store.path.read_text(encoding='utf-8'))
            self.assertNotIn('apiKey', saved)
            self.assertEqual(saved['maxOutputTokens'], 48000)

    def test_legacy_stored_key_is_ignored(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {}, clear=True):
            path = Path(directory) / 'settings.json'
            path.write_text(json.dumps({'endpoint': 'https://model.example.com/v1', 'apiKey': 'legacy-secret'}), encoding='utf-8')
            store = SettingsStore(path)
            self.assertNotIn('apiKey', store.load())
            self.assertNotIn('apiKey', store.public())

    def test_max_output_tokens_must_be_in_range(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {}, clear=True):
            store = SettingsStore(Path(directory) / 'settings.json')
            for value in (255, 200001):
                with self.assertRaisesRegex(ValueError, 'max output tokens'):
                    store.save({'maxOutputTokens': value})
            self.assertEqual(store.save({'maxOutputTokens': 256})['maxOutputTokens'], 256)
            self.assertEqual(store.save({'maxOutputTokens': 200000})['maxOutputTokens'], 200000)

    def test_empty_endpoint_and_model_can_disable_configuration(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {}, clear=True):
            store = SettingsStore(Path(directory) / 'settings.json')
            config = store.save({'endpoint': '', 'model': '', 'remoteEnabled': False})
            self.assertEqual(config['endpoint'], '')
            self.assertEqual(config['model'], '')
            self.assertFalse(config['remoteEnabled'])


if __name__ == '__main__':
    unittest.main()
