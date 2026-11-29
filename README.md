# Local Iranian-document OCR

A local-first Python CLI for **explicitly configured** document layouts. It loads JPEG/PNG or PDF pages, aligns a known layout, crops its fields, recognizes Persian text with **Hezar CRNN v2 on CPU**, normalizes and validates the results, and returns JSON with conservative review routing. The recognizer replaces the PaddleOCR backend named in the original [specification](specs.md); the old detection/recognition model flags have been replaced by `--model-dir`.

> **Prototype, not an accepted release.** No owner-selected real Iranian ID or vehicle-document layout or representative evaluation set has been supplied. The only bundled template is a fictional card; its coordinates must not be used for real credentials. OCR, a checksum, and `accepted` do **not** verify identity, individual values, or document authenticity. Human review and independent verification are essential. See [evaluation and limitations](docs/evaluation.md).

## Model capabilities and limitations

[`hezarai/crnn-base-fa-v2`](https://huggingface.co/hezarai/crnn-base-fa-v2) is a **recognizer, not a text detector**. Every field ROI must tightly contain **one upright printed text line**, without labels or borders. The application does not detect or segment lines, read full pages, or reliably read handwriting. Fields marked `multiline` fail explicitly; unmarked/`unknown` fields are routed to review. See [the template guide](docs/templates.md). The model card says it works best on text up to roughly 50 characters.

The model's vocabulary contains Persian letters, Persian/ASCII digits and some punctuation, but **no Latin letters**. VINs and other Latin-letter fields need another recognizer; `alphanumeric` fields are always flagged for review with this backend. The returned `ocr_confidence` is Hezar's mean maximum CTC-timestep score **including blank timesteps**, not a calibrated probability of a correct field. Nonempty Hezar results require review by default regardless of the score. `review.allow_uncalibrated_ocr` is an explicit owner opt-in, not a calibration procedure; enable it only after representative calibration and a risk assessment. Layout, validation and other review checks still apply.

## Installation and model setup

Tested locally on Linux x86-64, Python 3.11 and CPU inference; the project supports Python 3.10+. The model-free CI matrix includes Windows. From the repository root (the folder containing `requirements.txt` and `pyproject.toml`), create and activate an environment, then install everything in one command:

**Linux/macOS Bash or zsh:**

```bash
python3 -m venv .venv  # only needed once
source .venv/bin/activate
python -m pip install -r requirements.txt
document-ocr --help
```

**Windows PowerShell:**

```powershell
py -m venv .venv  # only needed once
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
document-ocr --help
```

For Git Bash on Windows, use `source .venv/Scripts/activate`. Reactivate the environment whenever you open a new terminal. The requirements file installs the project itself in editable mode, which creates the `document-ocr` command, plus the Hezar runtime, Hugging Face CLI, tests and example tools including `arabic-reshaper` and `python-bidi`. The version constraints are maintained in `pyproject.toml`. **Model weights are not included**; download them separately below.

If `document-ocr` is still not found, check that the same environment is active and run `python -m document_ocr --help` instead. If `arabic_reshaper` is missing, rerun `python -m pip install -r requirements.txt` in that environment and check it with `python -c "import arabic_reshaper; print('OK')"`. Use `python -m pip`, not a different `pip`, to target the interpreter you are running.

The normal requirements install can download large CUDA runtime dependencies on Linux even though this application runs on CPU. On supported platforms, you can first install a CPU-only PyTorch wheel inside the activated environment, then run the requirements command:

```bash
python -m pip install 'torch==2.6.0' --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
```

See the [PyTorch installation selector](https://pytorch.org/get-started/locally/) for other platforms. For model-free development, `python -m pip install -e '.[test]'` remains available. Hezar 0.44.0 and PyTorch 2.6 are pinned/constrained for the supported API and safe weights-only loading. The application loads the model once per process, uses CPU, and does not download models during extraction.

### Download the trusted model separately

No model weights are committed. With internet access, obtain the publisher's files at a pinned revision and verify all three hashes (the `huggingface-cli` comes from the OCR dependencies):

```bash
huggingface-cli download hezarai/crnn-base-fa-v2 \
  model.pt model_config.yaml preprocessor/image_processor_config.yaml \
  --revision 543881fc1d4eb8e409f7351466eecb0370af3fd0 \
  --local-dir models/hezar-crnn-base-fa-v2

cd models/hezar-crnn-base-fa-v2
printf '%s\n' \
  '232a6234b84737f705fc39fa74d31d6ff52c44ec5277f78bd782924e544a5284  model.pt' \
  '788febbb3d50885169503632fb1e620abe2865878075e63d1885e9b0b15efda5  model_config.yaml' \
  '0edd566b597fa28bfb9a788f04aa6889eb08bcf9ba80f142319ad2e81440515e  preprocessor/image_processor_config.yaml' \
  | sha256sum --check
cd ../..
export DOC_OCR_HEZAR_MODEL_DIR="$PWD/models/hezar-crnn-base-fa-v2"
```

On macOS, replace `sha256sum --check` with `shasum -a 256 --check`. Review the [publisher's model card and license](https://huggingface.co/hezarai/crnn-base-fa-v2) and obtain these files through a trusted channel. The runtime checks that the files exist but **does not automatically verify their hashes**. PyTorch files can be dangerous when untrusted; the adapter forces weights-only loading, but you must still verify and trust all model/config files. Set `DOC_OCR_HEZAR_MODEL_DIR` or pass `--model-dir PATH` to `extract` and `test process`. Missing or incompatible files produce an `ocr_failure`, never an automatic download. The adapter sets `HF_HUB_OFFLINE`, `TRANSFORMERS_OFFLINE` and `TORCH_FORCE_WEIGHTS_ONLY_LOAD`, and clears `TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD`, in the process environment; account for this if embedding the library. Installation/model provisioning may require network access, but documents and OCR values are never uploaded by the application.

## Quick start: fictional card

The sample generators use the included [DejaVu Sans font](examples/assets/README.md), so no system font installation is needed on Windows, macOS or Linux. To use another Persian-capable font, pass `--font PATH` or set `DOC_OCR_TEST_FONT`; the argument takes precedence. An invalid override is reported rather than silently ignored. If the bundled font is missing, the generators try common system fonts.

```bash
mkdir -p outputs
python examples/generate_synthetic.py outputs/synthetic.png  # no real personal data
document-ocr list-templates

document-ocr extract outputs/synthetic.png \
  --template synthetic_card_front --alignment skip \
  --output outputs/synthetic-results.json
# Exit 2 is expected: the fictional template, skipped alignment and uncalibrated
# OCR require review. Exit 1 means a page or setup failed.

document-ocr evaluate --truth examples/synthetic_truth.json \
  --results outputs/synthetic-results.json --output outputs/synthetic-metrics.json
```

`--alignment skip` is only for an **already cropped, upright, aligned document**, not a full sheet; it cannot verify the boundary and always requires review. For a photo use the default `--alignment detect`, which rejects implausible boundaries instead of silently resizing. EXIF rotation is honored; arbitrary or upside-down orientation is not automatically corrected.

## Windows interactive test menu

After the installation above, double-click **`test_app.bat`** in the repository root, or run `.\test_app.bat` from PowerShell. The launcher uses `.venv\Scripts\python.exe` if present, otherwise Python on your PATH, and works regardless of the directory from which it is launched. It creates the local `uploads/` folder if needed; copy your test files there. This folder is Git-ignored. Before using real documents, restrict its Windows ACLs as described under [privacy](#logs-privacy-and-retention).

1. Choose **1** to list top-level PNG, JPG, JPEG, and PDF files in `uploads/`. Enter one number, several comma-separated numbers such as `1,3`, or `all`; **0** cancels. Subdirectories and symbolic links are not listed. Files are read locally, not sent to a server.
2. Choose **2** to test preprocessing, **3** to test recognition, or **4** to extract fields. Preprocessing and extraction accept multiple files; recognition needs **one already-cropped single-line PNG/JPEG**, not a PDF. Recognition and extraction require the trusted local Hezar model. JSON results appear in the console and are not automatically saved; they may contain sensitive text.
3. Choose **7** for session settings: model directory, template ID (or `auto`), custom template directory, alignment, and crop profile. The model defaults to `DOC_OCR_HEZAR_MODEL_DIR` when set, otherwise `models/hezar-crnn-base-fa-v2`. The default `synthetic_card_front` template is **fictional**; configure an owner-selected template for real layouts. Alignment `skip` is only for already-aligned images and requires review.
4. Choose **5** for the model-free evaluation self-test or **6** to list templates. Press **0** to exit. Settings are not saved between menu sessions.

The menu uses the same CLI, sanitized logs, and review rules documented below; a successful diagnostic is not proof that OCR or a document is correct.

## Test one stage at a time

Stage diagnostics are independent. They report whether the stage ran, **not whether the OCR is accurate or the document is authentic**. A diagnostic `passed` can still have quality warnings, failed validation, or `review_required: true`.

**1. Preprocessing**: load pages, assess quality, choose a template, align, crop each field and apply its primary preprocessing. No OCR package/model or truth data is needed.

```bash
document-ocr test preprocess outputs/synthetic.png \
  --template synthetic_card_front --alignment skip \
  --output outputs/preprocess.json
```

The JSON reports page/field status, errors, warnings, image dimensions and applied operations. To inspect images or feed a field to step 2, explicitly opt in with `--debug-dir outputs/debug` on that command (use a **new** output path if re-running). This stores sensitive originals, aligned pages and field crops. Each field's `processed_artifact` is relative to the debug directory; for example:

```bash
document-ocr test preprocess outputs/synthetic.png \
  --template synthetic_card_front --alignment skip --debug-dir outputs/debug \
  --output outputs/preprocess-with-crops.json
CROP=$(python -c 'import json; d=json.load(open("outputs/preprocess-with-crops.json")); print(d["results"][0]["fields"]["name"]["processed_artifact"])')
```

**2. Processing**: recognize one already-cropped, single-line PNG/JPEG; this needs the local model, but no full document, alignment or truth data. The input is used as the primary processed crop; the model's own internal resize/grayscale still runs. No fallback attempts are run. Supplying `--template` and `--field` applies that field's normalization/validation; neither option is required for a generic recognizer test.

```bash
document-ocr test process "outputs/debug/$CROP" \
  --template synthetic_card_front --field name
# Alternatively, generate and test a fictional crop without a template:
python examples/generate_persian_crops.py
document-ocr test process outputs/persian_crops/persian_text.png --profile persian_text
```

For example, on Windows PowerShell with the model downloaded to `models/hezar-crnn-base-fa-v2`:

```powershell
python examples/generate_persian_crops.py
document-ocr test process outputs/persian_crops/persian_text.png --model-dir models/hezar-crnn-base-fa-v2
```

This output includes **sensitive raw and normalized OCR text** for real crops. On Windows the CLI writes UTF-8 JSON, including when redirected; configure downstream tools to decode UTF-8. `status: passed` means inference completed; inspect `result.validation`, `result.review_required`, `result.ocr_confidence` and `warnings`. The test assumes you supplied a single-line crop and cannot establish that the crop or value is correct.

**3. Evaluation**: test the evaluator with a built-in fictional match and mismatch, without a model, document or truth file:

```bash
document-ocr test evaluate
# Or evaluate actual extraction results independently of OCR:
document-ocr test evaluate --truth data/truth.json --results outputs/results.jsonl --results-format jsonl
```

For real aggregate metrics, the regular `document-ocr evaluate` command takes the same `--truth`, `--results`, and optional `--results-format`. The processing-crop diagnostic returns a field result, not an extraction batch; use `extract` output for real evaluation. The built-in evaluator self-test is a software check, **not** a measure of recognition accuracy. Diagnostic commands exit 0 when the stage runs and 1 on stage/setup failure; command-line argument errors use argparse's exit 2.

## Use your own configured layouts

Author owner-selected templates with private, non-personal reference images following [the template guide](docs/templates.md). `--templates` replaces the bundled registry. Never treat the fictional template as a real layout.

```bash
# A known template; every PDF page yields a result.
document-ocr extract data/input.pdf --templates data/templates \
  --template my_document_front --output outputs/result.json
# Non-recursive directory batch, with one JSONL result per page.
document-ocr extract data/incoming --templates data/templates --auto \
  --format jsonl --output outputs/batch.jsonl
```

Automatic selection requires visual reference evidence; geometry alone never selects a template. Unknown/ambiguous layouts fail safely. Field-specific retries run only when configured, bounded by `fallback.max_retries_per_field` (0–2). The default thresholds are starting points, not measurements; use `--settings` and calibrate with private representative data. Full-page OCR/label association is not implemented.

The JSON envelope has `results` and `summary`; JSONL has one `{"kind":"result","result":...}` per page and a final summary. Both stream incrementally. Each page records a random ID, safe basename/page, template, raw/normalized values, validation, attempts, scores, warnings and timings. `processing.outcome` distinguishes completion, partial failure and failure. A failed field does not suppress other fields or later pages. Extraction exit codes: **0** all accepted, **2** at least one needs review and none failed, **1** at least one failed or setup invalid, **3** output could not be serialized/written. Standard output intentionally contains sensitive extracted values—it is not a log.

## Logs, privacy and retention

- Every CLI command and library pipeline writes sanitized structured JSONL events to **`./logs/document-ocr.jsonl`** by default (relative to the current working directory). Use `DOC_OCR_LOG_DIR` or `--log-dir PATH` to override. On POSIX, the log directory is created mode `0700`; an existing directory must already be private, and the log file is set to `0600`. The log directory and file themselves must not be symlinks or Windows reparse points; an existing file must be regular and have one hard link. If logging cannot be opened or written, the application reports `logging_failure` rather than silently continuing.
- **On Windows, POSIX mode bits do not describe or enforce access control.** The application does not validate or repair Windows ACLs on the log directory or file. Depending on the Python version and filesystem, a newly created directory may inherit its parent's ACL or receive a more restrictive one; an existing log file can also have its own ACL. Before using real documents, choose a user-controlled location and use Windows Security or `icacls` to restrict and verify access to **both** the directory and any existing log file. Use `--log-dir PATH` or `DOC_OCR_LOG_DIR` for that location. Apply and verify appropriate ACLs on output and debug directories/files too; administrators and system accounts may retain access. The application does not guarantee Windows ACL privacy.
- Events include a run ID, timestamps, stage/status, random document IDs, non-sensitive template/field identifiers, timings, warning and validation codes, and exception **types and source-code locations**. They deliberately omit document filenames, OCR/ground-truth values, exception messages and images. Do not put personal data into template/field identifiers. These are app-controlled diagnostic events, not a capture of arbitrary third-party stderr, OS crashes or forcibly terminated processes. Inspect with `tail -f logs/document-ocr.jsonl` or, in PowerShell, `Get-Content .\logs\document-ocr.jsonl -Wait`.
- Logs append across runs and have **no automatic deletion or size limit**. On Windows, simultaneous processes should use separate log directories because the runtime does not guarantee atomic cross-process appends. Restrict access and implement retention/rotation appropriate to your environment. After processes have stopped, remove or archive the log file yourself; reconfigure/restart long-running processes after rotation. Deletion is not secure erasure and backups can persist. The default `logs/` is Git-ignored; custom paths are your responsibility.
- Documents, private templates, ground truth, model weights and output must stay out of Git (`data/`, `models/`, `outputs/`, `uploads/`, images and PDFs are ignored). Use a private directory and, on POSIX, `umask 077`. JSON results and truth files contain personal data. `--output` creates a new file (mode `0600` on POSIX) and refuses to overwrite an existing file or symlink; Windows ACLs, stdout redirection and existing parent permissions are your responsibility.
- Images are not retained unless `--debug-dir PATH` is supplied. Debug directories are marked and random-named; on POSIX directories are mode `0700` and files `0600`. They can contain **all original document contents**. `--debug-retention-days 7` prunes old marked directories only when a run starts; alternatively run `document-ocr cleanup-debug PATH --older-than-days 7`. This does not manage JSON results or logs, is not a scheduler, and is not secure erasure.

## Tests

```bash
pytest -q  # Model-free tests; real inference smoke tests skip without model files.
# With DOC_OCR_HEZAR_MODEL_DIR set, also exercise the local model with network
# connections blocked and fictional Persian/card fixtures.
```

See [the evaluation plan and smoke results](docs/evaluation.md). Real-world accuracy, template-identification performance, alignment success and safe thresholds remain unmeasured.
