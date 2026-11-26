"""Error taxonomy (spec §6.4). Every error carries a machine code + Persian + English text."""
from __future__ import annotations

RETAKES = {
    "E_IMAGE_CORRUPT":      ("تصویر ارسالی قابل خواندن نیست. لطفاً تصویر را دوباره ارسال کنید.",
                             "Image could not be decoded."),
    "E_QUALITY_LOW_RES":    ("کیفیت تصویر پایین است. لطفاً با نور کافی و دوربین با کیفیت‌تر تصویر را دوباره ثبت کنید.",
                             "Resolution below threshold."),
    "E_QUALITY_BLUR":       ("تصویر تار است. لطفاً دوربین را ثابت نگه دارید و تصویر را دوباره ثبت کنید.",
                             "Image too blurred."),
    "E_QUALITY_GLARE":      ("بازتاب نور روی سند وجود دارد. لطفاً از زاویه‌ای دیگر و بدون نور مستقیم تصویر را دوباره ثبت کنید.",
                             "Glare detected on the document."),
    "E_QUALITY_COVERAGE":   ("سند در تصویر کامل مشخص نیست. لطفاً سند را داخل کادر و به‌طور کامل ثبت کنید.",
                             "Document does not fill enough of the frame."),
    "E_QUALITY_EXPOSURE":   ("نور تصویر نامناسب است. لطفاً تصویر را در روشنایی متعادل دوباره ثبت کنید.",
                             "Exposure out of range."),
    "E_IDENTIFY_UNKNOWN":   ("نوع سند شناسایی نشد. لطفاً تصویر واضح‌تری از سند ارسال کنید.",
                             "Document type could not be identified."),
    "E_IDENTIFY_LOW_CONFIDENCE": ("سند شناسایی شد اما اطمینان کافی وجود ندارد. لطفاً تصویر را با زاویه مستقیم دوباره ثبت کنید.",
                             "Identification confidence below threshold."),
    "E_IDENTIFY_FACE_AMBIGUOUS": ("روی سند (پشت/رو) تشخیص داده نشد. لطفاً روی سند را جداگانه ارسال کنید.",
                             "Could not decide front vs back."),
    "E_UNSUPPORTED_DOCUMENT": ("این نوع سند در حال حاضر پشتیبانی نمی‌شود.", "Unsupported document type."),
    "E_UNSUPPORTED_DESIGN":  ("طراحی این سند در نسخه فعلی پشتیبانی نمی‌شود.", "Unsupported design generation."),
    "E_NO_DOCUMENT_FOUND":   ("سندی در تصویر پیدا نشد. لطفاً تصویر را دوباره ثبت کنید.",
                             "No document contour found."),
}

WARNINGS = {
    "W_FIELD_NOT_FOUND": "field not found in image",
    "W_FIELD_LOW_CONF": "field extracted with low confidence",
    "W_HANDWRITING": "handwritten content, low reliability",
    "W_NO_CONTOUR": "no document quad detected, full frame used",
    "W_SIDE_MISSING": "only one side of the document present",
    "W_DIGIT_COUNT_MISMATCH": "recovered digit count differs from expected format",
    "W_BARCODE_UNDECODED": "barcode present but not decoded",
    "W_QUALITY": "quality warning (non blocking)",
    "W_UNREDACTED_EXPECTED": "value region appears overwritten/redacted",
}


class DocError(Exception):
    """Terminal error: the image must be retaken / re-uploaded (spec §6.5)."""

    def __init__(self, code: str, details: dict | None = None):
        self.code = code
        msg_fa, msg_en = RETAKES.get(code, ("خطای نامشخص در پردازش تصویر.", "Unknown error."))
        self.message_fa, self.message_en = msg_fa, msg_en
        self.details = details or {}
        super().__init__(f"{code}: {msg_en}")

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "message_fa": self.message_fa,
            "message_en": self.message_en,
            "retake_required": True,
            "details": self.details,
        }
