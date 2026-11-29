from enum import Enum


class ErrorCode(str, Enum):
    INPUT_READ_FAILURE = "input_read_failure"
    UNSUPPORTED_FILE_TYPE = "unsupported_file_type"
    PDF_RENDERING_FAILURE = "pdf_rendering_failure"
    DOCUMENT_ALIGNMENT_FAILURE = "document_alignment_failure"
    TEMPLATE_NOT_FOUND = "template_not_found"
    INVALID_TEMPLATE_CONFIGURATION = "invalid_template_configuration"
    TEMPLATE_INCOMPATIBLE = "template_incompatible"
    UNKNOWN_TEMPLATE = "unknown_template"
    AMBIGUOUS_TEMPLATE = "ambiguous_template"
    ROI_EXTRACTION_FAILURE = "roi_extraction_failure"
    OCR_FAILURE = "ocr_failure"
    PROCESSING_FAILURE = "processing_failure"
    LOGGING_FAILURE = "logging_failure"
    OUTPUT_SERIALIZATION_FAILURE = "output_serialization_failure"
    INVALID_CONFIGURATION = "invalid_configuration"


class DocumentError(Exception):
    """An expected, safe-to-return error (never put OCR text in the message)."""

    def __init__(self, code: ErrorCode, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
