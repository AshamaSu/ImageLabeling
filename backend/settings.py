from __future__ import annotations

import json
import os
import stat
import urllib.parse
from pathlib import Path

from .model_adapter import DEFAULT_COMPLETIONS_URL, DEFAULT_MAX_OUTPUT_TOKENS, DEFAULT_MODEL


def _env_model() -> dict:
    return {
        "endpoint": (os.environ.get("LABEL_MODEL_URL") or DEFAULT_COMPLETIONS_URL).strip(),
        "model": (os.environ.get("LABEL_MODEL_NAME") or DEFAULT_MODEL).strip(),
        "timeoutSeconds": int(os.environ.get("LABEL_MODEL_TIMEOUT_SECONDS", "180")),
        "maxOutputTokens": int(os.environ.get("LABEL_MODEL_MAX_OUTPUT_TOKENS", str(DEFAULT_MAX_OUTPUT_TOKENS))),
        "remoteEnabled": os.environ.get("LABEL_MODEL_REMOTE_ENABLED", "false").lower() in ("1", "true", "yes"),
    }


def normalize_endpoint(value: str) -> str:
    value = str(value or "").strip()
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("endpoint must be an absolute http(s) URL")
    if parsed.username or parsed.password:
        raise ValueError("endpoint must not include credentials")
    value = value.rstrip("/")
    return value if value.endswith("/chat/completions") else value + "/chat/completions"


class SettingsStore:
    """Non-secret model defaults stored locally with owner-only permissions.

    Values saved here override environment variables. API keys are never stored on
    the server: they travel with each model request so every browser can use its own.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def _saved(self) -> dict:
        if not self.path.is_file():
            return {}
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return value if isinstance(value, dict) else {}

    STORED_FIELDS = ("endpoint", "model", "timeoutSeconds", "maxOutputTokens", "remoteEnabled")

    def load(self) -> dict:
        config = _env_model()
        saved = self._saved()
        config.update({key: saved[key] for key in self.STORED_FIELDS if saved.get(key) not in (None, "")})
        return config

    def save(self, patch: dict) -> dict:
        current = self.load()
        if "endpoint" in patch:
            endpoint = str(patch["endpoint"] or "").strip()
            current["endpoint"] = normalize_endpoint(endpoint) if endpoint else ""
        if "model" in patch:
            current["model"] = str(patch["model"] or "").strip()
        if "timeoutSeconds" in patch:
            timeout = int(patch["timeoutSeconds"])
            if not 5 <= timeout <= 3600:
                raise ValueError("timeout must be between 5 and 3600 seconds")
            current["timeoutSeconds"] = timeout
        if "maxOutputTokens" in patch:
            max_output = int(patch["maxOutputTokens"])
            if not 256 <= max_output <= 200000:
                raise ValueError("max output tokens must be between 256 and 200000")
            current["maxOutputTokens"] = max_output
        if "remoteEnabled" in patch:
            current["remoteEnabled"] = bool(patch["remoteEnabled"])
        if str(patch.get("apiKey") or "").strip() or patch.get("clearApiKey"):
            raise ValueError("API keys are not stored on the server; send X-Model-Key with each model request")

        payload = {
            "endpoint": current["endpoint"],
            "model": current["model"],
            "timeoutSeconds": current["timeoutSeconds"],
            "maxOutputTokens": current["maxOutputTokens"],
            "remoteEnabled": current["remoteEnabled"],
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".pending")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, self.path)
        try:
            os.chmod(self.path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
        return current

    def public(self) -> dict:
        config = self.load()
        return {
            "endpoint": config["endpoint"],
            "model": config["model"],
            "timeoutSeconds": config["timeoutSeconds"],
            "maxOutputTokens": config["maxOutputTokens"],
            "remoteEnabled": config["remoteEnabled"],
        }
