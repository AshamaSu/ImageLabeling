from __future__ import annotations

import copy
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

from .validation import validation_result

CATEGORY_COLORS = {
    "scene": "#4F7CAC",
    "character": "#D1495B",
    "head": "#F18F01",
    "hand": "#FFB000",
    "clothing": "#7A5195",
    "shoe": "#2CA58D",
    "other": "#00A6A6",
}


def render_png(image_path: str | Path, output_path: str | Path, document: dict, mode: str = "visible", layer_ids: list[str] | None = None, include_labels: bool = True) -> None:
    snapshot = copy.deepcopy(document)
    result = validation_result(snapshot)
    if not result["valid"]:
        raise ValueError("cannot export an invalid document")
    layers = {item["id"]: item for item in snapshot["layers"]}
    selected = set(layer_ids or [])
    with Image.open(image_path) as source:
        image = source.convert("RGBA")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = ImageFont.load_default()
    replaced = {item.get("replacesRef") for item in snapshot["objects"] if item.get("active", True) and item.get("replacesRef")}
    for item in snapshot["objects"]:
        layer = layers.get(item.get("layerRef"))
        if not item.get("active", True) or item.get("id") in replaced or not layer:
            continue
        if mode == "layer" and item.get("layerRef") not in selected:
            continue
        if mode == "visible" and not layer.get("visible", True):
            continue
        color = ImageColor.getrgb(layer.get("color") or CATEGORY_COLORS.get(item.get("category"), "#ffffff"))
        opacity = max(0, min(255, round(float(layer.get("opacity", 1)) * 255)))
        rgba = (*color, opacity)
        bbox = item["bbox"]
        rectangle = (bbox["x1"], bbox["y1"], bbox["x2"] - 1, bbox["y2"] - 1)
        draw.rectangle(rectangle, outline=rgba, width=3)
        if include_labels:
            label = item.get("label", "")
            label_box = draw.textbbox((0, 0), label, font=font)
            text_width = label_box[2] - label_box[0] + 6
            text_height = label_box[3] - label_box[1] + 4
            tx = bbox["x1"]
            ty = max(0, bbox["y1"] - text_height)
            draw.rectangle((tx, ty, tx + text_width, ty + text_height), fill=rgba)
            draw.text((tx + 3, ty + 2), label, fill=(255, 255, 255, 255), font=font)
    combined = Image.alpha_composite(image, overlay).convert("RGB")
    combined.save(output_path, "PNG")
