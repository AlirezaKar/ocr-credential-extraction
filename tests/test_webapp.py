from __future__ import annotations

from io import BytesIO
import json

import pytest

pytest.importorskip("flask")
from dococr import webapp


def test_confirmed_card_processing_persists_downloadable_json(tmp_path, monkeypatch):
    monkeypatch.setattr(webapp, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(
        webapp,
        "crop_rectified_card",
        lambda _image, _out: {"fields": [{"field": "first_name", "image": "first_name.png", "bbox": [0, 0, 10, 10], "label_text": "نام"}]},
    )
    monkeypatch.setattr(
        webapp,
        "extract_field",
        lambda image, field: {"value": "کامبیز", "raw": "Text: کامبیز", "status": "ok"},
    )

    client = webapp.app.test_client()
    response = client.post(
        "/api/process",
        data={"source_name": "front.jpg", "image": (BytesIO(b"rectified"), "rectified-card.png", "image/png")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    payload = response.get_json()
    result_path = tmp_path / payload["job_id"] / "result.json"
    assert result_path.is_file()
    saved = json.loads(result_path.read_text(encoding="utf-8"))
    assert saved["source_file"] == "front.jpg"
    assert saved["fields"]["first_name"]["value"] == "کامبیز"
    downloaded = client.get(payload["download_url"])
    assert downloaded.status_code == 200
    assert json.loads(downloaded.data)["fields"]["first_name"]["value"] == "کامبیز"


def test_process_requires_an_uploaded_image():
    response = webapp.app.test_client().post("/api/process", data={})
    assert response.status_code == 400
    assert "error" in response.get_json()
