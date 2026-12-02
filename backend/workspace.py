from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

from .models import new_document

ALLOWED_FORMATS = {"PNG": ("image/png", ".png"), "JPEG": ("image/jpeg", ".jpg")}
DEFAULT_CATALOG_PATH = Path(__file__).resolve().parents[1] / "contracts" / "default-object-catalog.xml"


def parse_catalog_xml(payload: str | bytes) -> list[dict]:
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise WorkspaceError(f"invalid object catalog XML: {exc}") from exc
    if root.tag != "objectCatalog":
        raise WorkspaceError("object catalog root must be objectCatalog")
    result = []
    for node in root.findall("expected"):
        item = dict(node.attrib)
        category = str(item.get("category") or "").strip().lower()
        if category not in ("scene", "character", "head", "hand", "clothing", "shoe", "other"):
            raise WorkspaceError(f"unsupported catalog category: {item.get('category') or '(empty)'}")
        item["category"] = category
        for key in ("required", "discoverAll", "perCharacter", "allowAnyType"):
            if key in item:
                item[key] = item[key].lower() == "true"
        for key in ("count", "minimum"):
            if key in item:
                try:
                    item[key] = int(item[key])
                except ValueError as exc:
                    raise WorkspaceError(f"catalog {key} must be an integer") from exc
        if item.get("roles"):
            item["roles"] = [value.strip() for value in item["roles"].split(",") if value.strip()]
        result.append(item)
    if not result:
        raise WorkspaceError("object catalog is empty")
    return result


def load_default_catalog(path: str | Path = DEFAULT_CATALOG_PATH) -> list[dict]:
    return parse_catalog_xml(Path(path).read_bytes())


class WorkspaceError(ValueError):
    pass


class WorkspaceStore:
    def __init__(self, root: str | Path, max_upload_mb: int = 25, max_pixels: int = 80_000_000):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.max_bytes = max_upload_mb * 1024 * 1024
        self.max_pixels = max_pixels

    def _project(self, project_id: str) -> Path:
        if not isinstance(project_id, str) or not project_id.startswith("project-") or not project_id[8:].isalnum():
            raise WorkspaceError("invalid project ID")
        path = (self.root / project_id).resolve()
        if path.parent != self.root:
            raise WorkspaceError("project path escapes data directory")
        return path

    def create(self, upload_path: Path, original_name: str, expected: list[dict] | None = None) -> tuple[str, dict]:
        if expected is None:
            expected = load_default_catalog()
        if upload_path.stat().st_size > self.max_bytes:
            raise WorkspaceError("image exceeds upload size limit")
        try:
            with Image.open(upload_path) as image:
                image.load()
                fmt = image.format
                width, height = image.size
        except Exception as exc:
            raise WorkspaceError(f"cannot read image: {exc}") from exc
        if fmt not in ALLOWED_FORMATS:
            raise WorkspaceError("only PNG and JPEG images are supported")
        if width * height > self.max_pixels:
            raise WorkspaceError("image exceeds pixel limit")
        mime, suffix = ALLOWED_FORMATS[fmt]
        digest = hashlib.sha256(upload_path.read_bytes()).hexdigest()
        project_id = "project-" + uuid.uuid4().hex
        project = self._project(project_id)
        project.mkdir(mode=0o700)
        (project / "exports").mkdir()
        safe_name = Path(original_name or f"image{suffix}").name
        if not safe_name.lower().endswith((".png", ".jpg", ".jpeg")):
            safe_name += suffix
        image_path = project / ("image" + suffix)
        shutil.move(str(upload_path), image_path)
        image_info = {"fileName": safe_name, "relativePath": image_path.name, "width": width, "height": height, "sha256": digest, "mimeType": mime}
        document = new_document(image_info, expected)
        self.write_snapshot(project_id, document)
        return project_id, document

    def image_path(self, project_id: str) -> Path:
        project = self._project(project_id)
        matches = list(project.glob("image.*"))
        if len(matches) != 1:
            raise WorkspaceError("project image is missing")
        return matches[0]

    def document_path(self, project_id: str) -> Path:
        return self._project(project_id) / "annotation.xml"

    def snapshot_path(self, project_id: str) -> Path:
        return self._project(project_id) / "document.json"

    def write_snapshot(self, project_id: str, document: dict) -> None:
        path = self.snapshot_path(project_id)
        path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")

    def read_snapshot(self, project_id: str) -> dict:
        path = self.snapshot_path(project_id)
        if not path.is_file():
            raise WorkspaceError("project does not exist")
        return json.loads(path.read_text(encoding="utf-8"))

    def export_path(self, project_id: str, filename: str) -> Path:
        filename = Path(filename).name
        if not filename or filename in (".", ".."):
            raise WorkspaceError("invalid export filename")
        return self._project(project_id) / "exports" / filename


def temporary_upload(data: bytes) -> Path:
    descriptor, name = tempfile.mkstemp(prefix="imagelabeling-upload-")
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)
    return Path(name)
