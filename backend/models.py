from __future__ import annotations

import copy
import datetime as dt
import uuid

from .layers import sync_layers


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def new_document(image: dict, expected: list[dict] | None = None) -> dict:
    document = {
        "version": "1.0",
        "revision": 0,
        "image": copy.deepcopy(image),
        "objectCatalog": [
            {"category": category, "prefix": prefix}
            for category, prefix in (("scene", "S"), ("character", "C"), ("head", "H"), ("hand", "K"), ("clothing", "L"), ("shoe", "O"), ("other", "O"))
        ],
        "expectedCatalog": copy.deepcopy(expected or []),
        "layers": [],
        "objects": [],
        "history": [],
        "extensions": [],
    }
    return sync_layers(document)


def canonical_object(value: dict) -> dict:
    result = {key: item for key, item in copy.deepcopy(value).items() if item is not None}
    result.setdefault("id", new_id("obj"))
    result.setdefault("source", "manual")
    result.setdefault("locked", False)
    result.setdefault("active", True)
    result.setdefault("createdAt", now_iso())
    result["updatedAt"] = now_iso()
    result.setdefault("note", "")
    bbox = result.get("bbox", {})
    bbox.update({"space": "pixel", "format": "xyxy", "convention": "half_open"})
    result["bbox"] = bbox
    return result
