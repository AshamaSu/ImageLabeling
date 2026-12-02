from __future__ import annotations

import re

CATEGORY_ORDER = ["scene", "character", "head", "hand", "clothing", "shoe", "other"]
CATEGORY_COLORS = {
    "scene": "#4F7CAC",
    "character": "#D1495B",
    "head": "#F18F01",
    "hand": "#FFB000",
    "clothing": "#7A5195",
    "shoe": "#2CA58D",
}
OTHER_COLORS = ["#00A6A6", "#8E6C88", "#C47E3A", "#5B8E7D", "#9A7B4F", "#6A7BA2", "#B5546E", "#4C8C9E"]


def normalize_type(value: str | None) -> str:
    cleaned = re.sub(r"[^A-Z0-9-]", "-", str(value or "").upper())
    return re.sub(r"-{2,}", "-", cleaned).strip("-")[:32]


def layer_key(item: dict) -> str:
    category = item.get("category") or "other"
    if category == "other":
        return "other:" + (normalize_type(item.get("objectType")) or "OBJECT")
    return category


def layer_id(key: str) -> str:
    return "layer-" + key.replace(":", "-").lower()


def layer_label(key: str) -> str:
    return key.replace(":", " · ")


def layer_color(key: str) -> str:
    if key.startswith("other:"):
        digest = sum(ord(char) for char in key)
        return OTHER_COLORS[digest % len(OTHER_COLORS)]
    return CATEGORY_COLORS.get(key, "#64748b")


def _order(key: str) -> tuple[int, str]:
    name = key.split(":")[0]
    index = CATEGORY_ORDER.index(name) if name in CATEGORY_ORDER else len(CATEGORY_ORDER)
    return index, key


def sync_layers(document: dict) -> dict:
    """Derive layers from the objects actually present.

    One layer per detected category, and one per Other object type, so a
    device, a phone and a shoe never share a layer. Visibility, lock, colour and
    a user-renamed label are preserved by layer id. User-created layers stay.
    """
    existing = {layer.get("id"): layer for layer in document.get("layers", []) if layer.get("id")}
    keys: dict[str, str] = {}
    for item in document.get("objects", []):
        if not item.get("active", True):
            continue
        derived = layer_key(item)
        current = item.get("layerRef")
        current_layer = existing.get(current) if current else None
        is_custom = bool(current and str(current).startswith("layer-custom-") and current_layer)
        target = current if is_custom else layer_id(derived)
        item["layerRef"] = target
        keys[target] = derived
    for layer_id_value, layer in existing.items():
        if str(layer_id_value).startswith("layer-custom-"):
            keys.setdefault(layer_id_value, str(layer.get("name") or "custom"))
    if not keys:
        keys["layer-unassigned"] = "unassigned"
    layers = []
    for order, (target, key) in enumerate(sorted(keys.items(), key=lambda pair: _order(pair[1])), 1):
        old = existing.get(target, {})
        layers.append({
            "id": target,
            "name": old.get("name") or layer_label(key),
            "order": order,
            "visible": old.get("visible", True) is not False,
            "locked": bool(old.get("locked", False)),
            "color": old.get("color") or layer_color(key),
            "opacity": float(old.get("opacity", 1.0) or 1.0),
        })
    document["layers"] = layers
    return document


def default_layer_id(document: dict) -> str:
    layers = document.get("layers") or []
    return layers[0]["id"] if layers else "layer-unassigned"
