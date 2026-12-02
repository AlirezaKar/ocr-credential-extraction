"""Name-anchored row crops for the old Iranian national-ID front.

The printed fields share one vertical row pitch.  We locate the ``نام`` row,
measure that pitch from the other detected labels, and crop complete rows
(label plus value) rather than asking OCR to work on the entire card.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from statistics import median
from typing import Callable

import cv2
import numpy as np

from .io.loader import load_image
from .ocr.engine import OcrNode, read_nodes
from .ocr.regions import find_label, value_left_of
from .normalize.names import normalize_fa_text
from .preprocess.detect import detect_cards
from .preprocess.enhance import enhance
from .preprocess.rectify import deskew, warp_card


# The offset is in row pitches below the name row.  Image coordinates increase
# downwards, which is why these are positive even though the card is RTL.
ROWS = (
    ("national_code", -1, ["شماره ملی", "شماره ملى", "کد ملی"]),
    ("first_name", 0, ["نام"]),
    ("last_name", 1, ["نام خانوادگی", "نام و نام خانوادگی"]),
    ("birth_date", 2, ["تاریخ تولد", "تاريخ تولد"]),
    ("father_name", 3, ["نام پدر"]),
    ("expiry_date", 4, ["پایان اعتبار", "پايان اعتبار"]),
)
ROW_HALF_HEIGHT_PITCH = 0.65


def _label_nodes(nodes: list[OcrNode]) -> dict[str, OcrNode]:
    found: dict[str, OcrNode] = {}
    for key, _offset, labels in ROWS:
        node, score, _kind = find_label(nodes, labels)
        if node is not None and score >= 0.62:
            found[key] = node
    return found


def _row_pitch(labels: dict[str, OcrNode]) -> float:
    """Calculate pixels per row from all labels found below ``نام``."""
    name = labels.get("first_name")
    if name is None:
        raise ValueError("Could not find the name label (نام) to anchor field crops")
    pitches = [
        (labels[key].cy - name.cy) / offset
    for key, offset, _labels in ROWS
        if offset != 0 and key in labels
    ]
    if not pitches:
        raise ValueError("Could not measure field-row spacing from labels below نام")
    pitch = float(median(pitches))
    if pitch < max(8.0, name.h * 0.8):
        raise ValueError(f"Measured an implausible field-row spacing ({pitch:.1f}px)")
    return pitch


def _horizontal_bounds(labels: dict[str, OcrNode], nodes: list[OcrNode], pad: int, width: int) -> tuple[int, int]:
    """Bound all available labels and their left-side values in one crop width."""
    parts = list(labels.values())
    excluded = list(labels.values())
    excluded_norms = {node.norm for node in excluded}
    for label in labels.values():
        value = value_left_of(label, nodes, exclude=excluded, exclude_norms=excluded_norms)
        if value is not None:
            parts.append(value)
    return (max(0, min(node.x1 for node in parts) - pad),
            min(width, max(node.x2 for node in parts) + pad))


def _crop_text(nodes: list[OcrNode], expected_labels: list[str]) -> tuple[str | None, str | None]:
    label, score, _kind = find_label(nodes, expected_labels)
    if label is not None and score >= 0.62:
        value = value_left_of(label, nodes, exclude=[label])
        if value is not None:
            return label.text, value.text
        # The detector can return the label and number as one text node.
        match = re.search(r"[0-9۰-۹٠-٩]", label.text)
        if match:
            return label.text[:match.start()].strip() or None, label.text[match.start():].strip()
        return label.text, None
    else:
        # Small crops occasionally produce one OCR node containing both the
        # field label and its number (for example, "شماره ملی ۰۰۱...").
        # Preserve the OCR spelling but split at the first digit sequence.
        hints = {normalize_fa_text(text).split(" ")[0] for text in expected_labels}
        for node in nodes:
            normal = normalize_fa_text(node.text)
            if not any(hint and hint in normal for hint in hints):
                continue
            match = re.search(r"[0-9۰-۹٠-٩]", node.text)
            if match:
                return node.text[:match.start()].strip() or None, node.text[match.start():].strip()
            return node.text, None
        return None, None


def create_name_anchored_crops(
    frame: np.ndarray,
    nodes: list[OcrNode],
    output_dir: str | Path,
    *,
    read_crop: Callable[[np.ndarray], list[OcrNode]] = read_nodes,
    prefix: str = "",
) -> dict:
    """Save five row images and OCR each one.

    ``nodes`` must be OCR nodes from ``frame``.  The return value is also
    written as ``<prefix>field_crops.json`` in ``output_dir``.
    """
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    labels = _label_nodes(nodes)
    pitch = _row_pitch(labels)
    H, W = frame.shape[:2]
    pad_x = max(8, round(pitch * 0.15))
    x1, x2 = _horizontal_bounds(labels, nodes, pad_x, W)
    if x2 <= x1:
        raise ValueError("Calculated an empty horizontal crop")

    rows = []
    for key, offset, expected_labels in ROWS:
        center_y = labels["first_name"].cy + offset * pitch
        # The value glyphs can be a little taller/lower than their label.
        # Keep a small overlap with the next row instead of clipping descenders.
        y1 = max(0, int(round(center_y - pitch * ROW_HALF_HEIGHT_PITCH)))
        y2 = min(H, int(round(center_y + pitch * ROW_HALF_HEIGHT_PITCH)))
        crop = frame[y1:y2, x1:x2]
        if crop.size == 0:
            raise ValueError(f"Calculated an empty crop for {key}")
        filename = f"{prefix}{key}.png"
        path = output / filename
        if not cv2.imwrite(str(path), crop):
            raise OSError(f"Could not write crop: {path}")
        # OCR the exact PNG that was saved, so JSON always describes the
        # deliverable crop rather than an in-memory version of it.
        saved_crop = cv2.imread(str(path))
        crop_nodes = read_crop(saved_crop) if saved_crop is not None else []
        label_text, value_text = _crop_text(crop_nodes, expected_labels)
        rows.append({
            "field": key,
            "image": filename,
            "bbox": [x1, y1, x2, y2],
            "label_text": label_text,
            "value_text": value_text,
            "ocr_nodes": [node.to_source() for node in crop_nodes],
        })

    manifest = {
        "anchor": {"field": "first_name", "label_bbox": list(labels["first_name"].box)},
        "row_pitch_px": round(pitch, 2),
        "crop_x_range": [x1, x2],
        "fields": rows,
    }
    (output / f"{prefix}field_crops.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def crop_rectified_card(image: str | Path, output_dir: str | Path) -> dict:
    """Split a user-confirmed, already rectified card using the existing row splitter."""
    frame, _meta = load_image(image)
    frame = enhance(frame)
    nodes = read_nodes(frame, min_score=0.15, frame_size=(frame.shape[1], frame.shape[0]))
    return create_name_anchored_crops(frame, nodes, output_dir)


def crop_national_id_front(image: str | Path, output_dir: str | Path) -> dict:
    """Load the first detected card, rectify it, then create and OCR field crops."""
    img, _meta = load_image(image)
    cards = detect_cards(img)
    if not cards:
        raise ValueError("No card was found in the image")
    card = cards[0]
    frame = warp_card(img, card.quad, None, aspect_override=card.aspect)
    frame, _ = deskew(frame)
    frame = enhance(frame)
    nodes = read_nodes(frame, min_score=0.15, frame_size=(frame.shape[1], frame.shape[0]))
    return create_name_anchored_crops(frame, nodes, output_dir)
