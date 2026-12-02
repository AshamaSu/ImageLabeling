from __future__ import annotations

import math
from typing import Iterable


def validate_bbox(bbox: dict, width: int, height: int) -> list[str]:
    errors: list[str] = []
    required = ("x1", "y1", "x2", "y2")
    if not isinstance(bbox, dict) or any(key not in bbox for key in required):
        return ["bbox must contain x1, y1, x2 and y2"]
    values = [bbox[key] for key in required]
    if any(type(value) is not int for value in values):
        errors.append("bbox coordinates must be integers")
        return errors
    x1, y1, x2, y2 = values
    if not (0 <= x1 < x2 <= width):
        errors.append(f"bbox x coordinates must satisfy 0 <= x1 < x2 <= {width}")
    if not (0 <= y1 < y2 <= height):
        errors.append(f"bbox y coordinates must satisfy 0 <= y1 < y2 <= {height}")
    return errors


def normalized_to_pixel(values: Iterable[float], width: int, height: int) -> dict:
    values = list(values)
    if len(values) != 4 or any(type(value) not in (int, float) for value in values):
        raise ValueError("normalized bbox must contain four numbers")
    if any(not math.isfinite(float(value)) or not 0 <= float(value) <= 1 for value in values):
        raise ValueError("normalized bbox values must be finite numbers in [0, 1]")
    x1, y1, x2, y2 = [float(value) for value in values]
    if x2 <= x1 or y2 <= y1:
        raise ValueError("normalized bbox must have positive area")
    bbox = {
        "space": "pixel",
        "format": "xyxy",
        "convention": "half_open",
        "x1": math.floor(x1 * width),
        "y1": math.floor(y1 * height),
        "x2": math.ceil(x2 * width),
        "y2": math.ceil(y2 * height),
    }
    errors = validate_bbox(bbox, width, height)
    if errors:
        raise ValueError("; ".join(errors))
    return bbox


def pixel_to_normalized(bbox: dict, width: int, height: int) -> list[float]:
    errors = validate_bbox(bbox, width, height)
    if errors:
        raise ValueError("; ".join(errors))
    return [bbox["x1"] / width, bbox["y1"] / height, bbox["x2"] / width, bbox["y2"] / height]


def intersection_area(first: dict, second: dict) -> int:
    width = max(0, min(first["x2"], second["x2"]) - max(first["x1"], second["x1"]))
    height = max(0, min(first["y2"], second["y2"]) - max(first["y1"], second["y1"]))
    return width * height
