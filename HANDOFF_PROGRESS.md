# Temporary handoff: dococr project

## How to use this handoff
The authoritative detailed specification is `spec.md` (v0.5); this file summarizes progress and decisions for a new conversation. The accompanying `dococr-handoff.zip` contains the source, configs, tests, README and specification. Extract it and provide the files to the next conversation if its workspace does not retain them. This handoff is not a substitute for the source code.

**Requested repository:** https://github.com/AlirezaKar/ocr-credential-extraction  
**Push status:** Not pushed. The workspace is not a Git repository, and GitHub was not available as a connected app in this conversation. The remote was reachable for reading, but no write authentication or target branch was established. In the new conversation, inspect the existing remote and its default branch before making changes; preserve existing work, and ask about any conflict or uncertain destination. Do not assume the repository is empty or overwrite its history.

## User requirements
- Build a modular Iranian document OCR system, spec first, for six document types, two designs and two faces per type. Process one document type at a time as templates are supplied. User has authorized implementation of the ID card.
- A main pipeline detects type, design and side and dispatches to standalone per-type/design/side extractors (24 planned). Front always contains the face image, per user.
- Output structured JSON suitable for a backend database. CLI and batch processing are v1; FastAPI is deferred to v2. One image can contain both sides, returned as separate paired results.
- Across the entire app, canonicalize field values to Persian digits and letters, including ASCII and Arabic-Indic digits and Arabic letter variants. Keep raw OCR unchanged. ASCII machine-readable companions and technical identifiers are exceptions described in spec §7.8 and `config/output.yaml`.
- Vehicle make/model recognition is required in v1. The user's details on handwritten old birth certificates are still pending.
- Record engineering decisions and open questions in `spec.md`, and measurement-based choices in its implementation log. Configuration holds thresholds.

## Progress
- Implemented and exercised `national_id` old-design front and back only; new-design templates have not been provided. Other five document types and their extractors remain unimplemented.
- Old front requested fields: national code, first name, last name, Jalali birth date, birth certificate number, father's name, portrait, red serial below and right of portrait. Old back: postal code, validity date, long number in lower left.
- Last reported run on the supplied reference photo detected and paired both sides; extracted names `کامبیز`, `هجیر`, `پرویز`. The photo is approximately 180 DPI and numeric fields are blacked out, so real numeric-field extraction has not been validated. The red serial could only be partially read and was correctly returned as null rather than guessed. Postal-code label was not detected; ROI fallback remains unverified on real unredacted data.
- Last reported test run: 32 passed. Verify tests and runtime in the new environment; these are not guarantees about future deployments.
- `spec.md` describes full requirements, architecture, field contracts, open questions and measured experiment/bug logs; `README.md` covers setup and use.

## Implementation and operational details
- Source: `src/dococr/`; configs: `config/`; tests: `tests/`; helper scripts: `tools/`.
- PaddlePaddle 3.3.1 and PaddleOCR 3.7.0 were used on CPU, with `arabic_PP-OCRv5_mobile_rec`; server detector OOM-killed the 2 GB test environment. `enable_mkldnn=False` was required for the tested environment. Models were cached outside the project; the cache is not included in this archive, so provision models before offline inference.
- Reference preprocessing experiments favored bilateral filtering and 1400 px canonical width; original CLAHE/unsharp was harmful on that sample. See spec §9 for settings and measurement limits.
- JSON canonicalization is centralized in `extractors/base.py` (`Field.to_dict`) and `normalize/script.py`; `value_ascii` is provided when digits occur, while `raw` preserves provenance. Machine-readable exceptions remain ASCII. Validation must continue to work with ASCII-normalized inputs.
- Numeric validation and Jalali conversions are covered by synthetic fixtures, not a real unredacted end-to-end example. Red serial attempts and partial reads must not be promoted to complete values.
- Useful commands, after installing dependencies:
  - `PYTHONPATH=src python -m pytest tests -q`
  - `PYTHONPATH=src python -m dococr.cli extractors`
  - `PYTHONPATH=src python -m dococr.cli extract <image> -o <output.json> --no-quality-gate --debug-dir <debug-dir>`
  - The quality-gate bypass is for testing, not a recommended production default.

## Next steps and blockers
1. Connect GitHub in the new conversation, inspect the target repository/default branch, and push the project without destroying existing repository content.
2. Obtain user-supplied new-design national ID templates, front and back, before implementing those extractors. Obtain an appropriate unredacted, higher-resolution sample for end-to-end numeric validation, with careful privacy handling.
3. Confirm the red-serial digit count (currently assumed 8–10) and whether the back long number always uses 9-2-3-5 digits. Resolve handwriting scope and vehicle dataset questions with the user.
4. Continue other document types one at a time when templates arrive. Vehicle make/model recognition is required in v1; see spec §8.4.

## Privacy and transfer notes
The archive intentionally excludes `uploads/`, `out/` and `analysis/` because they may contain identity-document images, OCR values or derived crops. It also excludes caches and model weights. Obtain explicit permission before committing any real document images or sensitive output to GitHub; the original reference image must be transferred separately if needed. Consider `.gitignore` and repository privacy before any push.
