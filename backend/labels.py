from __future__ import annotations

import re

CATEGORY_PREFIX = {
    "scene": "S",
    "character": "C",
    "head": "H",
    "hand": "K",
    "clothing": "L",
    "shoe": "O",
    "other": "O",
}

_SIMPLE = re.compile(r"^(?P<prefix>[SCHKO])(?P<index>[1-9]\d*)(?:@(?P<parent>C[1-9]\d*))?$")
_CLOTHING = re.compile(r"^L(?P<index>[1-9]\d*)\.(?P<sub>[1-9]\d*)@(?P<parent>C[1-9]\d*)$")
_OTHER = re.compile(r"^O(?P<index>[1-9]\d*)-(?P<type>[A-Z][A-Z0-9-]*)(?:@(?P<parent>C[1-9]\d*))?$")


def normalize_object_type(value: str) -> str:
    value = str(value or "").strip().upper().replace("_", "-").replace(" ", "-")
    value = re.sub(r"-+", "-", value).strip("-")
    if not re.fullmatch(r"[A-Z][A-Z0-9-]*", value):
        raise ValueError("object type must use uppercase English letters, digits and hyphens")
    return value


def build_label(identity: dict, parent_label: str | None = None) -> str:
    category = identity.get("category")
    index = identity.get("index")
    if category not in CATEGORY_PREFIX or type(index) is not int or index < 1:
        raise ValueError("invalid category or index")
    if category == "clothing":
        sub = identity.get("subIndex")
        if type(sub) is not int or sub < 1 or not parent_label:
            raise ValueError("clothing requires subIndex and parent")
        return f"L{index}.{sub}@{parent_label}"
    if category in ("shoe", "other"):
        object_type = "SHOE" if category == "shoe" else normalize_object_type(identity.get("objectType", ""))
        suffix = f"@{parent_label}" if parent_label else ""
        if category == "shoe" and not parent_label:
            raise ValueError("shoe requires parent")
        return f"O{index}-{object_type}{suffix}"
    prefix = CATEGORY_PREFIX[category]
    suffix = f"@{parent_label}" if parent_label else ""
    if category in ("head", "hand") and not parent_label:
        raise ValueError(f"{category} requires parent")
    if category in ("scene", "character") and parent_label:
        raise ValueError(f"{category} cannot have a parent")
    return f"{prefix}{index}{suffix}"


def parse_label(label: str, category: str | None = None) -> dict:
    label = str(label or "").strip()
    match = _CLOTHING.fullmatch(label)
    if match:
        result = {"category": "clothing", "index": int(match["index"]), "subIndex": int(match["sub"]), "parentLabel": match["parent"]}
    else:
        match = _OTHER.fullmatch(label)
        if match:
            object_type = match["type"]
            result = {
                "category": "shoe" if object_type == "SHOE" else "other",
                "index": int(match["index"]),
                "objectType": object_type,
                "parentLabel": match["parent"],
            }
        else:
            match = _SIMPLE.fullmatch(label)
            if not match:
                raise ValueError("label does not match the supported label grammar")
            prefix_categories = {"S": "scene", "C": "character", "H": "head", "K": "hand"}
            if match["prefix"] not in prefix_categories:
                raise ValueError("other labels require an object type")
            result = {
                "category": prefix_categories[match["prefix"]],
                "index": int(match["index"]),
                "parentLabel": match["parent"],
            }
    if category and result["category"] != category:
        raise ValueError(f"label category is {result['category']}, expected {category}")
    return result
