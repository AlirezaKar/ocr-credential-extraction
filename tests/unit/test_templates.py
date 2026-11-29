import json

import pytest
from pydantic import ValidationError

from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.templates.registry import TemplateRegistry
from document_ocr.templates.schema import TemplateConfig


def test_bundled_template_is_explicitly_fictional(registry):
    entry = registry.get("synthetic_card_front")
    assert entry.reference.shape == (630, 1000, 3)
    assert entry.config.production_ready is False
    assert "not an Iranian" in entry.config.description
    with pytest.raises(DocumentError) as error:
        registry.get("missing")
    assert error.value.code == ErrorCode.TEMPLATE_NOT_FOUND


def test_invalid_rois_unknown_keys_and_regex_rejected(registry):
    config = registry.list()[0].config.model_dump(mode="json")
    config["fields"]["name"]["roi"] = [0, 0, 1001, 630]
    with pytest.raises(ValidationError):
        TemplateConfig.model_validate(config)
    config["fields"]["name"]["roi"] = [0, 0, 10, 10]
    config["fields"]["name"]["validation"]["allowed_pattern"] = "["
    with pytest.raises(ValidationError):
        TemplateConfig.model_validate(config)
    config["fields"]["name"]["validation"]["allowed_pattern"] = None
    config["unexpected"] = 1
    with pytest.raises(ValidationError):
        TemplateConfig.model_validate(config)


def test_template_reference_cannot_escape_directory(registry, tmp_path):
    data = registry.list()[0].config.model_dump(mode="json")
    data["matching"]["reference_image"] = "../private.png"
    (tmp_path / "template.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(DocumentError) as error:
        TemplateRegistry.load(tmp_path)
    assert error.value.code == ErrorCode.INVALID_TEMPLATE_CONFIGURATION


def test_duplicate_template_ids_are_rejected(registry, tmp_path):
    data = registry.list()[0].config.model_dump(mode="json")
    data["matching"]["reference_image"] = None
    data["matching"]["anchors"] = []
    for filename in ("a.json", "b.json"):
        (tmp_path / filename).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(DocumentError) as error:
        TemplateRegistry.load(tmp_path)
    assert error.value.code == ErrorCode.INVALID_TEMPLATE_CONFIGURATION


def test_preprocessing_configuration_is_bounded():
    from document_ocr.templates.schema import PreprocessConfig

    with pytest.raises(ValidationError):
        PreprocessConfig(operations=["upscale", "upscale"])
    with pytest.raises(ValidationError):
        PreprocessConfig(quality_overrides={"misspelled_warning": ["contrast"]})


def test_invalid_template_reports_safe_schema_location_without_value(registry, tmp_path):
    data = registry.list()[0].config.model_dump(mode="json")
    data["fields"]["name"]["profile"] = "sensitive_untrusted_content"
    (tmp_path / "template.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(DocumentError) as error:
        TemplateRegistry.load(tmp_path)
    assert "fields.name.profile" in error.value.message
    assert "sensitive_untrusted_content" not in error.value.message
