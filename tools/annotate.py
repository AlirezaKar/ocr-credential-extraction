"""Dev tool: draw what the pipeline detected (nodes, labels, portrait, red-serial ROI)."""
from __future__ import annotations
import json, sys, pathlib
import cv2

def draw(debug_dir: str, out_path: str, envelope_path: str):
    env = json.load(open(envelope_path, encoding="utf-8"))
    frames = []
    for r in env["results"]:
        i = r["index"]
        frame = cv2.imread(f"{debug_dir}/side{i}_frame.png")
        if frame is None:
            continue
        h, w = frame.shape[:2]
        scale = 700 / w
        frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        H, W = frame.shape[:2]
        nodes = json.load(open(f"{debug_dir}/side{i}_ocr.json", encoding="utf-8"))
        for n in nodes:
            x1, y1, x2, y2 = [int(v * c) for v, c in zip(n["bbox"], (scale, scale, scale, scale))]
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 200, 0), 1)
            cv2.putText(frame, f"{n['ocr_score']:.2f}", (x1, max(10, y1 - 3)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 140, 0), 1, cv2.LINE_AA)
        fields = r.get("fields") or {}
        # portrait
        p = fields.get("portrait", {})
        if isinstance(p, dict) and isinstance(p.get("value"), dict) and p["value"].get("bbox"):
            bx, by, bw, bh = p["value"]["bbox"]
            cv2.rectangle(frame, (int(bx * W), int(by * H)), (int((bx + bw) * W), int((by + bh) * H)),
                          (255, 0, 255), 2)
            cv2.putText(frame, "portrait -> FRONT", (int(bx * W), int(by * H) - 6),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 0, 255), 1, cv2.LINE_AA)
        # red serial ROI
        rs = fields.get("red_serial", {})
        if isinstance(rs, dict) and isinstance(rs.get("source"), dict) and rs["source"].get("rel_bbox"):
            bx, by, bw, bh = rs["source"]["rel_bbox"]
            cv2.rectangle(frame, (int(bx * W), int(by * H)), (int((bx + bw) * W), int((by + bh) * H)),
                          (0, 165, 255), 2)
            cv2.putText(frame, "red_serial ROI", (int(bx * W), int(by * H) - 6),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 165, 255), 1, cv2.LINE_AA)
        # field value boxes
        for k, f in fields.items():
            if not isinstance(f, dict) or not f.get("value") or not isinstance(f.get("source"), dict):
                continue
            bb = f["source"].get("bbox")
            if not bb or k in ("portrait", "barcode"):
                continue
            x1, y1, x2, y2 = [int(v * c) for v, c in zip(bb, (scale, scale, scale, scale))]
            cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 0, 0), 2)
        label = r.get("document") or {}
        tag = f"side {i}: {label.get('type')} / {label.get('design')} / {label.get('face')}"
        cv2.rectangle(frame, (0, 0), (W, 26), (0, 0, 0), -1)
        cv2.putText(frame, tag, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
        frames.append(frame)
    if frames:
        h = min(f.shape[0] for f in frames)
        canvas = cv2.hconcat([f[:h] for f in frames])
        cv2.imwrite(out_path, canvas)
        print("wrote", out_path, canvas.shape)

if __name__ == "__main__":
    draw(*sys.argv[1:4])
