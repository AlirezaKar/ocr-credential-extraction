"""گواهینامه رانندگی — new design, BACK face.

Extracts:
  - front_labels (1..6 legend for cross-side validation of front)
  - 7: blood_group (گروه خونی)
  - 8: driving_restrictions (محدودیت های رانندگی)
  - 9: license_types (نوع گواهینامه — middle table where 3rd column filled = included)
"""
from __future__ import annotations
import re
import cv2
import numpy as np
from ..base import Extractor, ExtractionContext, ExtractionResult
from ..registry import register
from ...ocr.regions import find_label, value_left_of
from ...normalize import clean_value_edges, only_digits
from ...normalize.script import to_ascii_canonical

_BLOOD_RE = re.compile(r"\b(AB|A|B|O)\s*([+-]|مثبت|منفی)?", re.IGNORECASE)
_LEGEND_RE = re.compile(r"^\s*([1-6\u06F1-\u06F6\u0661-\u0666])\s*[-–.:/)]*\s*(.+)$")


@register
class DrivingLicenseNewBack(Extractor):
    document_type = "driving_license"
    design = "new"
    face = "back"
    schema_key = "driving_license"

    def probe_labels(self) -> list[str]:
        return ["گروه خونی", "نوع گواهینامه", "محدودیت های رانندگی"]

    def extract(self, ctx: ExtractionContext) -> ExtractionResult:
        fm = ctx.field_map
        labels_map = fm.get("labels", {})
        rois = fm.get("rois", {})
        fields: dict = {}

        # --- 1. Extract numbered legend (1..6) for front cross-validation -
        front_labels: dict[int, str] = {}
        for n in ctx.nodes:
            m = _LEGEND_RE.match((n.text or "").strip())
            if m:
                idx = int(to_ascii_canonical(m.group(1)))
                front_labels[idx] = clean_value_edges(m.group(2))

        # --- 2. Locate back field labels (7, 8, 9) ------------------------
        label_nodes = {}
        for key in ("blood_group", "driving_restrictions", "license_types"):
            labs = labels_map.get(key, [])
            node, score, _ = find_label(ctx.nodes, labs)
            if node is not None and score >= 0.60:
                label_nodes[key] = node
        excluded = list(label_nodes.values())
        excluded_norms = {n.norm for n in excluded}

        # --- 7. blood_group -----------------------------------------------
        bg_node = None
        if "blood_group" in label_nodes:
            bg_node = value_left_of(
                label_nodes["blood_group"], ctx.nodes,
                exclude=excluded, exclude_norms=excluded_norms, row_tol=0.9,
            )
        bg_val = self._parse_blood_group(bg_node.text if bg_node else "")
        if not bg_val:
            for n in ctx.nodes:
                if n in excluded:
                    continue
                cand = self._parse_blood_group(n.text)
                if cand and (n.text or "").strip().upper() in {"A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"}:
                    bg_node, bg_val = n, cand
                    break
        if bg_val:
            fields["blood_group"] = self.field(
                bg_val, bg_node, raw=bg_node.text, confidence=bg_node.score, validation="pass"
            )
        else:
            fields["blood_group"] = self.missing({"reason": "value_not_readable"})
            ctx.warn("W_FIELD_NOT_FOUND", "blood_group")

        # --- 8. driving_restrictions --------------------------------------
        dr_node = None
        if "driving_restrictions" in label_nodes:
            dr_node = value_left_of(
                label_nodes["driving_restrictions"], ctx.nodes,
                exclude=excluded, exclude_norms=excluded_norms, row_tol=0.9,
            )
        if dr_node:
            d = only_digits(dr_node.text)
            val = d if d else clean_value_edges(dr_node.text)
            fields["driving_restrictions"] = self.field(
                val, dr_node, raw=dr_node.text, confidence=dr_node.score, validation="pass"
            )
        else:
            fields["driving_restrictions"] = self.missing({"reason": "value_not_readable"})
            ctx.warn("W_FIELD_NOT_FOUND", "driving_restrictions")

        # --- 9. license_types (middle table, 3rd column filled) -----------
        included_types = self._extract_license_types_table(ctx, rois)
        if included_types is not None:
            fields["license_types"] = self.field(
                included_types, confidence=0.85 if included_types else 0.6,
                validation="pass" if included_types else "unverified",
            )
        else:
            fields["license_types"] = self.missing({"reason": "table_not_readable"})
            ctx.warn("W_FIELD_NOT_FOUND", "license_types")

        return ExtractionResult(
            fields=fields,
            warnings=ctx.warnings,
            debug={
                "front_labels": front_labels,
                "labels_found": {k: v.text for k, v in label_nodes.items()},
            },
        )

    @staticmethod
    def _parse_blood_group(text: str) -> str:
        if not text:
            return ""
        m = _BLOOD_RE.search(text)
        if not m:
            return ""
        grp = m.group(1).upper()
        sign = m.group(2) or ""
        if sign == "مثبت":
            sign = "+"
        elif sign == "منفی":
            sign = "-"
        return f"{grp}{sign}"

    @staticmethod
    def _extract_license_types_table(ctx: ExtractionContext, rois: dict) -> list[str] | None:
        """Check rows in the middle table; if the 3rd column is filled, include that type."""
        roi = rois.get("license_types_table", [0.20, 0.28, 0.80, 0.78])
        h, w = ctx.img.shape[:2]
        x1, y1, x2, y2 = int(roi[0] * w), int(roi[1] * h), int(roi[2] * w), int(roi[3] * h)
        # Find OCR nodes inside the table ROI
        table_nodes = [
            n for n in ctx.nodes
            if x1 <= n.cx <= x2 and y1 <= n.cy <= y2
        ]
        if not table_nodes:
            return None

        # Group nodes by row (y-coordinate)
        table_nodes.sort(key=lambda n: n.cy)
        rows: list[list] = []
        for n in table_nodes:
            if not rows or abs(n.cy - rows[-1][0].cy) > 18:
                rows.append([n])
            else:
                rows[-1].append(n)

        # In each row, check if the 3rd column (rightmost or leftmost depending on RTL)
        # has a filled mark in the image crop.
        gray = cv2.cvtColor(ctx.img, cv2.COLOR_BGR2GRAY) if ctx.img.ndim == 3 else ctx.img
        col3_x1 = x1 + int(0.66 * (x2 - x1))
        col3_x2 = x2

        included: list[str] = []
        for row in rows:
            row_y = int(np.mean([n.cy for n in row]))
            ry1 = max(0, row_y - 12)
            ry2 = min(h, row_y + 12)
            cell = gray[ry1:ry2, col3_x1:col3_x2]
            has_col3_ocr = any(col3_x1 <= n.cx <= col3_x2 for n in row)
            dark_ratio = float(np.mean(cell < 128)) if cell.size > 0 else 0.0
            if has_col3_ocr or dark_ratio > 0.15:
                # Pick the type name from the row (excluding col3 date nodes)
                label_txt = " ".join(
                    clean_value_edges(n.text) for n in row
                    if n.cx < col3_x1 and clean_value_edges(n.text)
                )
                if label_txt:
                    included.append(label_txt)
        return included
