"""PaddleOCR wrapper (spec §9, §9.1 pinned configuration).

Verified working set on 2 GB / 2-core CPU / Python 3.13:
  * PP-OCRv5_mobile_det        (server det OOM-kills the container)
  * arabic_PP-OCRv5_mobile_rec (Persian is served by the Arabic model)
  * enable_mkldnn=False        (oneDNN path raises on this CPU)
"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np, cv2
from ..config import thresholds
from ..normalize.names import normalize_fa_text


class OcrEngineError(RuntimeError):
    pass


@dataclass
class OcrNode:
    text: str
    score: float
    box: tuple[int, int, int, int]          # x1,y1,x2,y2 in the frame the OCR ran on
    norm: str = ""
    rel: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

    def __post_init__(self):
        if not self.norm:
            self.norm = normalize_fa_text(self.text)

    # geometry helpers
    @property
    def x1(self): return self.box[0]
    @property
    def y1(self): return self.box[1]
    @property
    def x2(self): return self.box[2]
    @property
    def y2(self): return self.box[3]
    @property
    def cx(self): return (self.x1 + self.x2) / 2
    @property
    def cy(self): return (self.y1 + self.y2) / 2
    @property
    def w(self): return self.x2 - self.x1
    @property
    def h(self): return self.y2 - self.y1
    @property
    def cbox(self): return (self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2

    def with_rel(self, width: int, height: int) -> "OcrNode":
        self.rel = (round(self.x1 / width, 4), round(self.y1 / height, 4),
                    round(self.w / width, 4), round(self.h / height, 4))
        return self

    def to_source(self) -> dict:
        d = {"bbox": [int(v) for v in self.box], "rel_bbox": list(self.rel),
             "ocr_text": self.text, "ocr_score": round(float(self.score), 3)}
        return d


_ENGINE = None


def engine():
    global _ENGINE
    if _ENGINE is None:
        try:
            from paddleocr import PaddleOCR
        except Exception as e:  # pragma: no cover
            raise OcrEngineError(f"paddleocr import failed: {e}") from e
        _ENGINE = PaddleOCR(
            text_detection_model_name="PP-OCRv5_mobile_det",
            text_recognition_model_name="arabic_PP-OCRv5_mobile_rec",
            enable_mkldnn=False,
            text_det_limit_side_len=int(thresholds().get("ocr", {}).get("det_limit_side_len", 1280)),
            text_det_limit_type="max",
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
            device="cpu",
        )
    return _ENGINE


def read_nodes(img: np.ndarray, min_score: float | None = None,
               offset: tuple[int, int] = (0, 0), frame_size: tuple[int, int] | None = None) -> list[OcrNode]:
    """Run OCR and return geometry-carrying nodes. `offset` maps ROI coords back to the card frame."""
    if img is None or img.size == 0:
        return []
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    thr = min_score if min_score is not None else float(thresholds()["ocr"]["min_rec_score"]) \
        if "ocr" in thresholds() else 0.30
    res = engine().predict(img)
    nodes: list[OcrNode] = []
    for r in res:
        d = r.json["res"]
        for text, score, box in zip(d.get("rec_texts", []), d.get("rec_scores", []), d.get("rec_boxes", [])):
            if float(score) < thr or not str(text).strip():
                continue
            x1, y1, x2, y2 = [int(v) for v in box]
            nodes.append(OcrNode(text=str(text), score=float(score),
                                 box=(x1 + offset[0], y1 + offset[1],
                                      x2 + offset[0], y2 + offset[1])))
    if frame_size:
        W, H = frame_size
        for n in nodes:
            n.with_rel(W, H)
    return nodes
