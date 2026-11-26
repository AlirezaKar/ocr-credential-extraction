"""Image ingest (spec §6.1)."""
from __future__ import annotations
import hashlib, pathlib
from dataclasses import dataclass
import cv2, numpy as np


@dataclass
class ImageMeta:
    file_name: str
    sha256: str
    bytes: int
    width: int
    height: int
    mime: str = "image/jpeg"

    def to_dict(self) -> dict:
        return {"file_name": self.file_name, "file_hash_sha256": self.sha256,
                "bytes": self.bytes, "mime": self.mime,
                "width": self.width, "height": self.height}


def load_image(src: str | pathlib.Path | np.ndarray) -> tuple[np.ndarray, ImageMeta]:
    if isinstance(src, np.ndarray):
        img = src
        meta = ImageMeta("array", hashlib.sha256(img.tobytes()).hexdigest(),
                         int(img.nbytes), img.shape[1], img.shape[0], "application/octet-stream")
        return img, meta

    p = pathlib.Path(src)
    raw = p.read_bytes()
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        from ..errors import DocError
        raise DocError("E_IMAGE_CORRUPT", {"file": str(p)})
    # EXIF orientation
    try:
        from PIL import Image, ImageOps
        import io as _io
        with Image.open(_io.BytesIO(raw)) as pil:
            fixed = ImageOps.exif_transpose(pil).convert("RGB")
            img = cv2.cvtColor(np.array(fixed), cv2.COLOR_RGB2BGR)
    except Exception:
        pass
    meta = ImageMeta(p.name, hashlib.sha256(raw).hexdigest(), len(raw),
                     img.shape[1], img.shape[0],
                     "image/png" if p.suffix.lower() == ".png" else "image/jpeg")
    return img, meta
