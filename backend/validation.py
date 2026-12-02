from __future__ import annotations

from collections import Counter

from .geometry import intersection_area, validate_bbox
from .labels import build_label, parse_label


def issue(code: str, severity: str, path: str, message: str) -> dict:
    return {"code": code, "severity": severity, "path": path, "message": message}


def validate_document(document: dict) -> list[dict]:
    issues: list[dict] = []
    image = document.get("image") or {}
    width, height = image.get("width"), image.get("height")
    if type(width) is not int or type(height) is not int or width < 1 or height < 1:
        return [issue("IMAGE_SIZE", "error", "image", "image width and height must be positive integers")]
    layers = document.get("layers") or []
    layer_ids = [layer.get("id") for layer in layers]
    if len(layer_ids) != len(set(layer_ids)) or any(not item for item in layer_ids):
        issues.append(issue("DUPLICATE_LAYER_ID", "error", "layers", "layer IDs must be non-empty and unique"))
    objects = document.get("objects") or []
    ids = [item.get("id") for item in objects]
    duplicate_ids = {key for key, count in Counter(ids).items() if key and count > 1}
    for duplicate in sorted(duplicate_ids):
        issues.append(issue("DUPLICATE_ID", "error", "objects", f"object ID {duplicate} is duplicated"))
    by_id = {item.get("id"): item for item in objects if item.get("id")}
    active_labels = [item.get("label") for item in objects if item.get("active", True)]
    for duplicate in sorted(key for key, count in Counter(active_labels).items() if key and count > 1):
        issues.append(issue("DUPLICATE_LABEL", "error", "objects", f"active label {duplicate} is duplicated"))
    for index, item in enumerate(objects):
        path = f"objects[{index}]"
        object_id = item.get("id")
        if not object_id:
            issues.append(issue("MISSING_ID", "error", path, "object ID is required"))
        category = item.get("category")
        try:
            parsed = parse_label(item.get("label", ""), category)
            parent = by_id.get(item.get("parentRef")) if item.get("parentRef") else None
            parent_label = parent.get("label") if parent else None
            expected = build_label(item, parent_label)
            if item.get("label") != expected:
                issues.append(issue("LABEL_IDENTITY", "error", f"{path}.label", f"label must be {expected}"))
            if parsed.get("parentLabel") != parent_label:
                issues.append(issue("LABEL_PARENT", "error", f"{path}.label", "label parent and parentRef do not match"))
        except ValueError as exc:
            issues.append(issue("LABEL_FORMAT", "error", f"{path}.label", str(exc)))
        for message in validate_bbox(item.get("bbox"), width, height):
            issues.append(issue("BBOX_INVALID", "error", f"{path}.bbox", message))
        if item.get("layerRef") not in layer_ids:
            issues.append(issue("LAYER_REF", "error", f"{path}.layerRef", "layerRef does not exist"))
        parent_ref = item.get("parentRef")
        if parent_ref:
            parent = by_id.get(parent_ref)
            if not parent:
                issues.append(issue("PARENT_REF", "error", f"{path}.parentRef", "parentRef does not exist"))
            elif parent.get("category") != "character":
                issues.append(issue("PARENT_CATEGORY", "error", f"{path}.parentRef", "parentRef must point to a Character"))
            elif not validate_bbox(item.get("bbox"), width, height) and not validate_bbox(parent.get("bbox"), width, height):
                if intersection_area(item["bbox"], parent["bbox"]) == 0:
                    issues.append(issue("PARENT_INTERSECTION", "warning", f"{path}.bbox", "child bbox does not intersect its Character"))
    _validate_expected(document, issues)
    return issues


def _validate_expected(document: dict, issues: list[dict]) -> None:
    active = [item for item in document.get("objects", []) if item.get("active", True)]
    by_id = {item.get("id"): item for item in active}
    for index, expected in enumerate(document.get("expectedCatalog", [])):
        category = expected.get("category")
        object_type = str(expected.get("objectType") or expected.get("type") or "").upper()
        parent_label = expected.get("parent") or expected.get("parentLabel")
        roles = expected.get("roles") or []
        matches = []
        for item in active:
            if item.get("category") != category:
                continue
            if object_type and item.get("objectType") != object_type:
                continue
            if parent_label:
                parent = by_id.get(item.get("parentRef"))
                if not parent or parent.get("label") != parent_label:
                    continue
            matches.append(item)
        required = expected.get("required", True)
        wanted = expected.get("count", expected.get("minimum"))
        if wanted is None and roles and not expected.get("discoverAll"):
            wanted = len(roles)
        if wanted is None:
            wanted = 0 if expected.get("discoverAll") else 1
        if required and len(matches) < wanted:
            issues.append(issue("CATALOG_MISSING", "warning", f"expectedCatalog[{index}]", f"expected {wanted} {category}, found {len(matches)}"))
        if len(matches) > wanted:
            issues.append(issue("CATALOG_EXTRA", "warning", f"expectedCatalog[{index}]", f"expected {wanted} {category}, found {len(matches)}"))


def validation_result(document: dict) -> dict:
    issues = validate_document(document)
    return {"valid": not any(item["severity"] == "error" for item in issues), "issues": issues}
