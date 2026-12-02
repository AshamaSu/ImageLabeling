from __future__ import annotations

import copy
import json
import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .models import now_iso
from .validation import validation_result

KNOWN_ROOT = {"image", "objectCatalog", "expectedCatalog", "layers", "objects", "history", "extensions"}


def _bool(value: str | bool | None, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).lower() == "true"


def document_to_xml(document: dict) -> bytes:
    root = ET.Element("annotation", {"version": str(document.get("version", "1.0")), "revision": str(document.get("revision", 0))})
    image = document["image"]
    ET.SubElement(root, "image", {key: str(value) for key, value in image.items() if value not in (None, "")})
    catalog = ET.SubElement(root, "objectCatalog")
    for item in document.get("objectCatalog", []):
        ET.SubElement(catalog, "type", {key: str(value) for key, value in item.items() if value is not None})
    expected_root = ET.SubElement(root, "expectedCatalog")
    for item in document.get("expectedCatalog", []):
        node = ET.SubElement(expected_root, "expected")
        node.text = json.dumps(item, ensure_ascii=False, separators=(",", ":"))
    layers_root = ET.SubElement(root, "layers")
    for layer in sorted(document.get("layers", []), key=lambda value: value.get("order", 0)):
        attributes = {key: str(value).lower() if isinstance(value, bool) else str(value) for key, value in layer.items() if value is not None}
        ET.SubElement(layers_root, "layer", attributes)
    objects_root = ET.SubElement(root, "objects")
    for item in document.get("objects", []):
        attributes = {}
        for key, value in item.items():
            if key in ("bbox", "note") or value in (None, ""):
                continue
            attributes[key] = str(value).lower() if isinstance(value, bool) else str(value)
        node = ET.SubElement(objects_root, "object", attributes)
        bbox = item["bbox"]
        ET.SubElement(node, "bbox", {key: str(value) for key, value in bbox.items()})
        if item.get("note"):
            ET.SubElement(node, "note").text = item["note"]
    history_root = ET.SubElement(root, "history")
    for item in document.get("history", []):
        node = ET.SubElement(history_root, "revision")
        node.text = json.dumps(item, ensure_ascii=False, separators=(",", ":"))
    extensions_root = ET.SubElement(root, "extensions")
    for raw in document.get("extensions", []):
        try:
            extensions_root.append(ET.fromstring(raw))
        except ET.ParseError:
            ET.SubElement(extensions_root, "value").text = str(raw)
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def xml_to_document(data: bytes | str) -> dict:
    root = ET.fromstring(data)
    if root.tag != "annotation":
        raise ValueError("root element must be annotation")
    image_node = root.find("image")
    if image_node is None:
        raise ValueError("image element is required")
    image = dict(image_node.attrib)
    for key in ("width", "height"):
        image[key] = int(image[key])
    document = {
        "version": root.get("version", "1.0"),
        "revision": int(root.get("revision", "0")),
        "image": image,
        "objectCatalog": [],
        "expectedCatalog": [],
        "layers": [],
        "objects": [],
        "history": [],
        "extensions": [],
    }
    for node in root.findall("./objectCatalog/type"):
        document["objectCatalog"].append(dict(node.attrib))
    for node in root.findall("./expectedCatalog/expected"):
        document["expectedCatalog"].append(json.loads(node.text or "{}"))
    for node in root.findall("./layers/layer"):
        layer = dict(node.attrib)
        layer["order"] = int(layer.get("order", "0"))
        layer["visible"] = _bool(layer.get("visible"), True)
        layer["locked"] = _bool(layer.get("locked"))
        layer["opacity"] = float(layer.get("opacity", "1"))
        document["layers"].append(layer)
    for node in root.findall("./objects/object"):
        item = dict(node.attrib)
        for key in ("index", "subIndex"):
            if key in item:
                item[key] = int(item[key])
        if "confidence" in item:
            item["confidence"] = float(item["confidence"])
        item["locked"] = _bool(item.get("locked"))
        item["active"] = _bool(item.get("active"), True)
        bbox_node = node.find("bbox")
        if bbox_node is None:
            raise ValueError(f"object {item.get('id')} has no bbox")
        bbox = dict(bbox_node.attrib)
        for key in ("x1", "y1", "x2", "y2"):
            bbox[key] = int(bbox[key])
        item["bbox"] = bbox
        item["note"] = node.findtext("note", "")
        document["objects"].append(item)
    for node in root.findall("./history/revision"):
        document["history"].append(json.loads(node.text or "{}"))
    extensions = root.find("extensions")
    if extensions is not None:
        document["extensions"] = [ET.tostring(node, encoding="unicode") for node in list(extensions)]
    for node in list(root):
        if node.tag not in KNOWN_ROOT:
            document["extensions"].append(ET.tostring(node, encoding="unicode"))
    return document


def _prune(value):
    if isinstance(value, dict):
        return {key: _prune(item) for key, item in value.items() if item is not None}
    if isinstance(value, list):
        return [_prune(item) for item in value]
    return value


def semantic_projection(document: dict) -> dict:
    result = _prune(copy.deepcopy(document))
    result["layers"] = sorted(result.get("layers", []), key=lambda item: item.get("order", 0))
    result["objects"] = sorted(result.get("objects", []), key=lambda item: item.get("id", ""))
    return result


def atomic_save(path: str | Path, document: dict) -> None:
    result = validation_result(document)
    if not result["valid"]:
        raise ValueError("document is invalid: " + "; ".join(item["message"] for item in result["issues"] if item["severity"] == "error"))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = document_to_xml(document)
    descriptor, temporary_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".pending", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        reloaded = xml_to_document(temporary.read_bytes())
        if semantic_projection(reloaded) != semantic_projection(document):
            raise ValueError("XML round-trip changed document semantics")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
