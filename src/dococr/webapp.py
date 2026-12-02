"""Small optional browser UI for manual card rectification and OCR."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import uuid

from flask import Flask, jsonify, request, send_file, send_from_directory

from .field_crops import crop_rectified_card
from .text_extractor import extract_field

ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = ROOT / "web"
OUTPUT_DIR = ROOT / "output" / "web"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
FIELD_NAMES = ("national_code", "first_name", "last_name", "birth_date", "father_name", "expiry_date")

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES


@app.get("/")
def index():
    return send_from_directory(WEB_DIR, "index.html")


@app.get("/<path:asset>")
def static_asset(asset: str):
    if asset not in {"style.css", "interaction.css", "app.js"}:
        return jsonify({"error": "Not found"}), 404
    if asset == "app.js" and not (WEB_DIR / asset).exists():
        return jsonify({"error": "Web assets are not built. Run npm run build:web."}), 503
    return send_from_directory(WEB_DIR, asset)


@app.get("/api/health")
def health():
    return jsonify({"status": "ok"})


@app.post("/api/process")
def process_card():
    uploaded = request.files.get("image")
    if uploaded is None or not uploaded.filename:
        return jsonify({"error": "یک تصویر کارت انتخاب کنید."}), 400
    source_name = request.form.get("source_name", uploaded.filename)
    if not uploaded.mimetype.startswith("image/"):
        return jsonify({"error": "فرمت فایل تصویر نیست."}), 415

    job_id = uuid.uuid4().hex
    job_dir = OUTPUT_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=False)
    card_path = job_dir / "rectified-card.png"
    uploaded.save(card_path)
    if card_path.stat().st_size > MAX_UPLOAD_BYTES:
        card_path.unlink(missing_ok=True)
        job_dir.rmdir()
        return jsonify({"error": "حجم تصویر از ۲۰ مگابایت بیشتر است."}), 413

    try:
        # The crop/straighten step has already been confirmed in the browser.
        # Continue with the original project splitter; do not replace field crops.
        manifest = crop_rectified_card(card_path, job_dir)
        extracted = {}
        for row in manifest["fields"]:
            key = row["field"]
            if key not in FIELD_NAMES:
                continue
            value = extract_field(job_dir / row["image"], key)
            extracted[key] = {
                **value,
                "image": row["image"],
                "label_text": row.get("label_text"),
                "split_bbox": row.get("bbox"),
            }
        result = {
            "schema_version": "1.0",
            "document_type": "iranian_national_id_front",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_file": Path(source_name).name,
            "orientation": "portrait/photo on left; text on right",
            "fields": extracted,
            "artifacts": {
                "rectified_card": "rectified-card.png",
                "field_crop_manifest": "field_crops.json",
                "field_crops": [row["image"] for row in manifest["fields"]],
            },
        }
        result_path = job_dir / "result.json"
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:
        app.logger.exception("Card OCR pipeline failed")
        # Avoid leaking local paths or stack traces; make optional OCR installation actionable.
        message = str(exc)
        if "EasyOCR" in message or "easyocr" in message.lower():
            message = "برای OCR با text.py، وابستگی‌های اختیاری را نصب کنید: pip install -e '.[web]'"
        return jsonify({"error": message or "پردازش کارت ناموفق بود."}), 422

    return jsonify({
        "job_id": job_id,
        "download_url": f"/api/download/{job_id}",
        "result": result,
    })


@app.get("/api/download/<job_id>")
def download_result(job_id: str):
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        return jsonify({"error": "Invalid result id"}), 404
    path = OUTPUT_DIR / job_id / "result.json"
    if not path.is_file():
        return jsonify({"error": "نتیجه پیدا نشد."}), 404
    return send_file(path, as_attachment=True, download_name="extracted-card.json", mimetype="application/json")


def main() -> None:
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), debug=False)


if __name__ == "__main__":
    main()
