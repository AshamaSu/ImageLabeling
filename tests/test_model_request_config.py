import ipaddress
import os
import socket
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest import mock

import app


def make_headers(**values):
    headers = Message()
    for key, value in values.items():
        headers[key.replace("_", "-")] = value
    return headers


class ModelRequestConfigTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings = app.SettingsStore(Path(self.temp.name) / "model-settings.json")
        patcher = mock.patch.object(app, "SETTINGS", self.settings)
        patcher.start()
        self.addCleanup(patcher.stop)

        def fake_getaddrinfo(host, port, *args, **kwargs):
            try:
                ipaddress.ip_address(host)
            except ValueError:
                host = "93.184.216.34"
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host, 0))]

        resolver = mock.patch.object(app.socket, "getaddrinfo", fake_getaddrinfo)
        resolver.start()
        self.addCleanup(resolver.stop)

    def test_key_requires_endpoint_and_model(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            for headers in (make_headers(X_Model_Key="k"), make_headers(X_Model_Key="k", X_Model_Endpoint="https://x/v1")):
                with self.assertRaisesRegex(app.ApiError, "requires X-Model-Endpoint and X-Model-Model"):
                    app.model_config_from_headers(headers)

    def test_key_comes_only_from_the_request(self):
        self.settings.path.write_text(
            '{"apiKey": "legacy-secret", "endpoint": "https://stored/v1", "model": "stored-model"}',
            encoding="utf-8",
        )
        with mock.patch.dict(os.environ, {"LABEL_MODEL_API_KEY": "env-secret"}, clear=True):
            config = app.model_config_from_headers(make_headers(
                X_Model_Key="user-key",
                X_Model_Endpoint="https://user/v1/chat/completions",
                X_Model_Model="user-model",
            ))
            self.assertEqual(config["apiKey"], "user-key")
            self.assertEqual(config["endpoint"], "https://user/v1/chat/completions")
            self.assertEqual(config["model"], "user-model")
            self.assertEqual(app.model_config_from_headers(make_headers())["apiKey"], "")

    def test_numeric_overrides_are_bounded(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            config = app.model_config_from_headers(make_headers(X_Model_Timeout_Seconds="30", X_Model_Max_Output_Tokens="4096"))
            self.assertEqual(config["timeoutSeconds"], 30)
            self.assertEqual(config["maxOutputTokens"], 4096)
            with self.assertRaisesRegex(app.ApiError, "timeout"):
                app.model_config_from_headers(make_headers(X_Model_Timeout_Seconds="4"))
            with self.assertRaisesRegex(app.ApiError, "max output tokens"):
                app.model_config_from_headers(make_headers(X_Model_Max_Output_Tokens="abc"))

    def test_private_endpoints_are_rejected_unless_allowed(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(app.ApiError, "local or private"):
                app.model_config_from_headers(make_headers(
                    X_Model_Key="k",
                    X_Model_Endpoint="http://127.0.0.1:11434/v1",
                    X_Model_Model="local-model",
                ))
        with mock.patch.dict(os.environ, {"LABEL_MODEL_ALLOW_PRIVATE_ENDPOINTS": "true"}, clear=True):
            config = app.model_config_from_headers(make_headers(
                X_Model_Key="k",
                X_Model_Endpoint="http://127.0.0.1:11434/v1",
                X_Model_Model="local-model",
            ))
            self.assertEqual(config["endpoint"], "http://127.0.0.1:11434/v1/chat/completions")

    def test_endpoint_credentials_are_rejected(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "credentials"):
                app.model_config_from_headers(make_headers(
                    X_Model_Key="k",
                    X_Model_Endpoint="https://user:pass@example.com/v1",
                    X_Model_Model="m",
                ))

    def test_oversized_key_is_rejected(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(app.ApiError, "too long"):
                app.model_config_from_headers(make_headers(
                    X_Model_Key="k" * 4097,
                    X_Model_Endpoint="https://x/v1",
                    X_Model_Model="m",
                ))


if __name__ == "__main__":
    unittest.main()
