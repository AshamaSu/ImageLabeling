from __future__ import annotations

import argparse
import copy
import io
import ipaddress
import json
import mimetypes
import os
import socket
import sys
import traceback
import urllib.parse
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.layers import sync_layers
from backend.model_adapter import ModelAdapter, ModelError
from backend.models import now_iso
from backend.operations import apply_operations
from backend.png_renderer import render_png
from backend.settings import SettingsStore, normalize_endpoint
from backend.validation import validation_result
from backend.workspace import DEFAULT_CATALOG_PATH, WorkspaceError, WorkspaceStore, load_default_catalog, parse_catalog_xml, temporary_upload
from backend.xml_adapter import atomic_save, document_to_xml, xml_to_document

WEB_ROOT = ROOT / "web"
DATA_ROOT = Path(os.environ.get("LABEL_DATA_DIR") or ROOT / "data")
STORE = WorkspaceStore(DATA_ROOT, int(os.environ.get("LABEL_MAX_UPLOAD_MB", "25")), int(os.environ.get("LABEL_MAX_IMAGE_PIXELS", "80000000")))
SETTINGS = SettingsStore(DATA_ROOT / "model-settings.json")


def model_adapter() -> ModelAdapter:
    return ModelAdapter(SETTINGS.load())


class ApiError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _bounded_int(value, low: int, high: int, label: str) -> int:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise ApiError(f"{label} must be an integer") from None
    if not low <= number <= high:
        raise ApiError(f"{label} must be between {low} and {high}")
    return number


def _assert_public_endpoint(endpoint: str) -> None:
    """Refuse endpoints that resolve to local or private addresses.

    Callers choose the endpoint in BYOK mode, so the server must not become a proxy
    into its own network. Local models can still be enabled explicitly.
    """
    if os.environ.get("LABEL_MODEL_ALLOW_PRIVATE_ENDPOINTS", "").lower() in ("1", "true", "yes"):
        return
    host = urllib.parse.urlparse(endpoint).hostname
    if not host:
        raise ApiError("endpoint must be an absolute http(s) URL")
    try:
        addresses = {item[4][0].split("%")[0] for item in socket.getaddrinfo(host, None)}
    except socket.gaierror:
        raise ApiError("endpoint host cannot be resolved") from None
    for raw in addresses:
        address = ipaddress.ip_address(raw)
        if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved or address.is_multicast or address.is_unspecified:
            raise ApiError("endpoint must not resolve to a local or private address")


def model_config_from_headers(headers) -> dict:
    """Per-request model configuration; the API key is never read from server state.

    A key is accepted only together with endpoint and model in the same request, so a
    caller-supplied key can never be paired with a server-side endpoint it did not choose.
    """
    config = SETTINGS.load()
    endpoint = str(headers.get("X-Model-Endpoint") or "").strip()
    name = str(headers.get("X-Model-Model") or "").strip()
    key = str(headers.get("X-Model-Key") or "").strip()
    timeout = str(headers.get("X-Model-Timeout-Seconds") or "").strip()
    tokens = str(headers.get("X-Model-Max-Output-Tokens") or "").strip()
    if len(key) > 4096:
        raise ApiError("API key is too long")
    if key and not (endpoint and name):
        raise ApiError("X-Model-Key requires X-Model-Endpoint and X-Model-Model in the same request")
    if endpoint:
        config["endpoint"] = normalize_endpoint(endpoint)
        _assert_public_endpoint(config["endpoint"])
    if name:
        config["model"] = name
    config["apiKey"] = key
    if timeout:
        config["timeoutSeconds"] = _bounded_int(timeout, 5, 3600, "timeout")
    if tokens:
        config["maxOutputTokens"] = _bounded_int(tokens, 256, 200000, "max output tokens")
    return config


class Handler(BaseHTTPRequestHandler):
    server_version = "ImageLabeling/1.0"

    def do_GET(self):
        try:
            self._get()
        except Exception as exc:
            self._error(exc)

    def do_POST(self):
        try:
            self._post()
        except Exception as exc:
            self._error(exc)

    def do_PUT(self):
        try:
            self._put()
        except Exception as exc:
            self._error(exc)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _get(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/v1/health":
            return self._json({"ok": True, "version": "1.0", "contractVersion": "1.0"})
        if path == "/api/v1/model/status":
            return self._json(model_adapter().status())
        if path == "/api/v1/model/settings":
            return self._json(SETTINGS.public())
        if path == "/api/v1/catalog/default":
            return self._json({"expected": load_default_catalog()})
        if path == "/api/v1/catalog/template":
            return self._payload(DEFAULT_CATALOG_PATH.read_bytes(), "application/xml", "object-catalog-template.xml")
        parts = path.strip("/").split("/")
        if len(parts) >= 4 and parts[:3] == ["api", "v1", "projects"]:
            project_id = parts[3]
            if len(parts) == 4:
                return self._json({"projectId": project_id, "document": STORE.read_snapshot(project_id), "model": model_adapter().status()})
            if parts[4:] == ["image"]:
                return self._file(STORE.image_path(project_id))
            if parts[4:] == ["xml"]:
                path = STORE.document_path(project_id)
                if path.is_file():
                    return self._file(path, "application/xml", True)
                return self._payload(document_to_xml(STORE.read_snapshot(project_id)), "application/xml", self._xml_name(project_id))
            if len(parts) == 6 and parts[4] == "exports":
                return self._file(STORE.export_path(project_id, urllib.parse.unquote(parts[5])), "image/png", True)
        return self._static(path)

    def _post(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/v1/projects":
            form = self._multipart()
            image_item = form["image"] if "image" in form else None
            if image_item is None or not getattr(image_item, "file", None):
                raise ApiError("multipart image is required")
            data = image_item.file.read()
            catalog = None
            if "catalog" in form:
                catalog_item = form["catalog"]
                raw_catalog = catalog_item.file.read().decode("utf-8") if catalog_item.file else catalog_item.value
                if raw_catalog:
                    parsed = json.loads(raw_catalog)
                    catalog = parsed.get("expected", parsed) if isinstance(parsed, dict) else parsed
                    if not isinstance(catalog, list):
                        raise ApiError("catalog must be an array or contain expected array")
            upload = temporary_upload(data)
            try:
                project_id, document = STORE.create(upload, image_item.filename, catalog)
            finally:
                upload.unlink(missing_ok=True)
            return self._json({"projectId": project_id, "document": document}, 201)
        if path == "/api/v1/validation":
            return self._json(validation_result(self._json_body().get("document")))
        if path == "/api/v1/catalog/parse":
            return self._json({"expected": parse_catalog_xml(self._json_body().get("xml", ""))})
        if path == "/api/v1/model/test":
            return self._json(ModelAdapter(model_config_from_headers(self.headers)).ping())
        parts = path.strip("/").split("/")
        if len(parts) >= 5 and parts[:3] == ["api", "v1", "projects"]:
            project_id = parts[3]
            action = parts[4:]
            if action == ["xml", "import"]:
                body = self._json_body()
                document = xml_to_document(body.get("xml", ""))
                project = STORE.read_snapshot(project_id)
                document["revision"] = project.get("revision", 0)
                document["history"] = copy.deepcopy(project.get("history", []))
                warnings = []
                for key in ("width", "height", "sha256"):
                    if document.get("image", {}).get(key) != project.get("image", {}).get(key):
                        warnings.append({"code": "IMAGE_MISMATCH", "severity": "warning", "path": f"image.{key}", "message": f"XML image {key} differs from the open image"})
                result = validation_result(document)
                result["issues"] = warnings + result["issues"]
                return self._json({"document": document, "validation": result})
            if action == ["exports", "png"]:
                body = self._json_body()
                document = body.get("document")
                if body.get("expectedRevision") != STORE.read_snapshot(project_id).get("revision"):
                    raise ApiError("document revision is stale", 409)
                mode = body.get("mode", "visible")
                if mode not in ("layer", "visible", "all"):
                    raise ApiError("invalid export mode")
                validation = validation_result(document)
                if not validation["valid"]:
                    validation["error"] = "cannot export an invalid document"
                    return self._json(validation, 422)
                suffix = "-" + ("-".join(body.get("layerIds", [])) if mode == "layer" else mode)
                filename = Path(document["image"]["fileName"]).stem + suffix + ".png"
                output = STORE.export_path(project_id, filename)
                render_png(STORE.image_path(project_id), output, document, mode, body.get("layerIds"), body.get("includeLabels", True))
                return self._json({"fileName": filename, "url": f"/api/v1/projects/{project_id}/exports/{urllib.parse.quote(filename)}"})
            if action == ["model", "proposals"]:
                body = self._json_body()
                snapshot = STORE.read_snapshot(project_id)
                if body.get("baseRevision") != snapshot.get("revision"):
                    raise ApiError("model proposal base revision is stale", 409)
                proposal = ModelAdapter(model_config_from_headers(self.headers)).request(STORE.image_path(project_id), body.get("document", snapshot), body.get("mode", "initial"), body.get("instruction", ""), body.get("remoteConsent", False))
                return self._json(proposal)
        raise ApiError("route not found", 404)

    def _put(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/v1/model/settings":
            SETTINGS.save(self._json_body())
            return self._json(SETTINGS.public())
        parts = path.strip("/").split("/")
        if len(parts) == 5 and parts[:3] == ["api", "v1", "projects"] and parts[4] == "document":
            project_id = parts[3]
            body = self._json_body()
            current = STORE.read_snapshot(project_id)
            if body.get("expectedRevision") != current.get("revision"):
                raise ApiError("document revision is stale", 409)
            document = copy.deepcopy(body.get("document"))
            document = sync_layers(document)
            result = validation_result(document)
            if not result["valid"]:
                first = next(item["message"] for item in result["issues"] if item["severity"] == "error")
                result["error"] = first
                return self._json(result, 422)
            document["revision"] = current.get("revision", 0) + 1
            document.setdefault("history", []).append({"revision": document["revision"], "source": body.get("source", "manual"), "summary": body.get("summary", "Saved document"), "createdAt": now_iso()})
            atomic_save(STORE.document_path(project_id), document)
            STORE.write_snapshot(project_id, document)
            return self._json({"document": document, "validation": validation_result(document)})
        raise ApiError("route not found", 404)

    def _multipart(self):
        content_type = self.headers.get("Content-Type", "")
        if not content_type.startswith("multipart/form-data"):
            raise ApiError("multipart/form-data is required")
        length = int(self.headers.get("Content-Length", "0"))
        if length > 50 * 1024 * 1024:
            raise ApiError("request body is too large", 413)
        payload = self.rfile.read(length)
        message = BytesParser(policy=policy.default).parsebytes(
            b"Content-Type: " + content_type.encode("ascii") + b"\r\nMIME-Version: 1.0\r\n\r\n" + payload
        )
        fields = {}
        if not message.is_multipart():
            raise ApiError("invalid multipart request")
        for part in message.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if not name:
                continue
            data = part.get_payload(decode=True) or b""
            filename = part.get_filename()
            fields[name] = SimpleNamespace(
                filename=filename,
                file=io.BytesIO(data) if filename else None,
                value=data.decode(part.get_content_charset() or "utf-8") if not filename else None,
            )
        return fields

    def _json_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length > 50 * 1024 * 1024:
            raise ApiError("request body is too large", 413)
        try:
            value = json.loads(self.rfile.read(length))
        except json.JSONDecodeError as exc:
            raise ApiError(f"invalid JSON: {exc}") from exc
        if not isinstance(value, dict):
            raise ApiError("JSON body must be an object")
        return value

    def _static(self, request_path: str):
        relative = request_path.lstrip("/") or "index.html"
        candidate = (WEB_ROOT / relative).resolve()
        if WEB_ROOT.resolve() not in candidate.parents and candidate != WEB_ROOT.resolve():
            raise ApiError("invalid path", 403)
        if not candidate.is_file():
            candidate = WEB_ROOT / "index.html"
        return self._file(candidate)

    def _file(self, path: Path, mime: str | None = None, attachment: bool = False):
        if not path.is_file():
            raise ApiError("file not found", 404)
        self._payload(path.read_bytes(), mime or mimetypes.guess_type(path.name)[0] or "application/octet-stream", path.name if attachment else None)

    def _xml_name(self, project_id: str) -> str:
        snapshot = STORE.read_snapshot(project_id)
        return Path(snapshot.get("image", {}).get("fileName", "annotation.png")).stem + ".xml"

    def _payload(self, payload: bytes, mime: str, download_name: str | None = None):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{urllib.parse.quote(download_name)}"')
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, value, status=200):
        payload = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _error(self, exc: Exception):
        if isinstance(exc, ApiError):
            status, message = exc.status, str(exc)
        elif isinstance(exc, (WorkspaceError, ModelError, ValueError, KeyError)):
            status, message = 400, str(exc)
        else:
            traceback.print_exc()
            status, message = 500, "internal server error"
        try:
            self._json({"error": message}, status)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    parser = argparse.ArgumentParser(description="Local multi-layer multimodal image labeling tool")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"ImageLabeling running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
