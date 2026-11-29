import numpy as np
import pytest

from document_ocr.config import AlignmentSettings
from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.templates.matching import identify_template
from document_ocr.templates.registry import RegisteredTemplate, TemplateRegistry


def test_reference_matching_and_unknown(sample, registry):
    match = identify_template(sample, "image", registry, "skip", AlignmentSettings())
    assert match.template.config.template_id == "synthetic_card_front"
    assert match.score >= 0.75
    with pytest.raises(DocumentError) as error:
        identify_template(np.full_like(sample, 127), "image", registry, "skip", AlignmentSettings())
    assert error.value.code == ErrorCode.UNKNOWN_TEMPLATE


def test_automatic_photo_matching(photo, registry):
    match = identify_template(photo, "image", registry, "detect", AlignmentSettings())
    assert match.template.config.template_id == "synthetic_card_front"
    assert match.alignment.score >= 0.6


def test_ambiguous_identical_templates_are_rejected(sample, registry):
    first = registry.list()[0]
    second = RegisteredTemplate(
        first.config.model_copy(update={"template_id": "second_card"}), first.path, first.reference
    )
    with pytest.raises(DocumentError) as error:
        identify_template(
            sample, "image", TemplateRegistry([first, second]), "skip", AlignmentSettings()
        )
    assert error.value.code == ErrorCode.AMBIGUOUS_TEMPLATE


def test_geometry_without_reference_is_never_sufficient(sample, registry):
    first = registry.list()[0]
    no_reference = RegisteredTemplate(first.config, first.path, None)
    with pytest.raises(DocumentError) as error:
        identify_template(
            sample, "image", TemplateRegistry([no_reference]), "skip", AlignmentSettings()
        )
    assert error.value.code == ErrorCode.UNKNOWN_TEMPLATE


def test_zero_threshold_cannot_force_geometry_only_or_break_ties(sample, registry):
    first = registry.list()[0]
    permissive = first.config.matching.model_copy(
        update={"min_score": 0.0, "min_visual_score": 0.0, "ambiguity_margin": 0.0}
    )
    config = first.config.model_copy(update={"matching": permissive})
    first = RegisteredTemplate(config, first.path, first.reference)
    with pytest.raises(DocumentError) as error:
        identify_template(
            np.full_like(sample, 127),
            "image",
            TemplateRegistry([first]),
            "skip",
            AlignmentSettings(),
        )
    assert error.value.code == ErrorCode.UNKNOWN_TEMPLATE
    second = RegisteredTemplate(
        config.model_copy(update={"template_id": "other"}), first.path, first.reference
    )
    with pytest.raises(DocumentError) as error:
        identify_template(
            sample, "image", TemplateRegistry([first, second]), "skip", AlignmentSettings()
        )
    assert error.value.code == ErrorCode.AMBIGUOUS_TEMPLATE
