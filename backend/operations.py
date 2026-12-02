from __future__ import annotations

import copy

from .layers import layer_id, layer_key, sync_layers
from .models import canonical_object, now_iso


class OperationError(ValueError):
    pass


def apply_operations(document: dict, operations: list[dict]) -> dict:
    result = copy.deepcopy(document)
    objects = result.setdefault("objects", [])
    by_id = {item["id"]: item for item in objects}
    layer_ids = {item["id"] for item in result.get("layers", [])}
    for operation in operations:
        kind = operation.get("op")
        if kind == "add":
            item = canonical_object(operation.get("object", {}))
            if item["id"] in by_id:
                raise OperationError(f"object {item['id']} already exists")
            if not item.get("layerRef"):
                item["layerRef"] = layer_id(layer_key(item))
            objects.append(item)
            by_id[item["id"]] = item
            sync_layers(result)
            continue
        object_id = operation.get("objectId")
        if object_id not in by_id:
            raise OperationError(f"object {object_id!r} does not exist")
        item = by_id[object_id]
        if kind == "update":
            patch = copy.deepcopy(operation.get("patch", {}))
            allowed = {"bbox", "note", "confidence", "locked"}
            if set(patch) - allowed:
                raise OperationError("update contains unsupported fields")
            item.update(patch)
        elif kind == "delete":
            item["active"] = False
        elif kind == "relabel":
            identity = operation.get("identity") or {}
            for key in ("label", "category", "index", "subIndex", "objectType", "parentRef"):
                if key in identity:
                    if identity[key] is None:
                        item.pop(key, None)
                    else:
                        item[key] = identity[key]
            item["layerRef"] = layer_id(layer_key(item))
        elif kind == "move_layer":
            target = operation.get("layerId")
            if target not in layer_ids:
                raise OperationError(f"layer {target!r} does not exist")
            item["layerRef"] = target
        else:
            raise OperationError(f"unsupported operation {kind!r}")
        item["updatedAt"] = now_iso()
        sync_layers(result)
    return result
