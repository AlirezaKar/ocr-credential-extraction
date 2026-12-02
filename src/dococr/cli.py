"""CLI (spec §12.1)."""
from __future__ import annotations
import argparse, json, pathlib, sys
from .pipeline import process, Options
from .errors import DocError


def _compact_data(obj: dict) -> dict:
    """Keep only the extracted document type and field values."""
    compact_results = []
    for r in obj.get("results", []):
        fields = {
            k: (v.get("value") if isinstance(v, dict) else v)
            for k, v in (r.get("fields") or {}).items()
        }
        doc = dict(r.get("document") or {})
        doc.pop("face", None)
        if doc.get("vehicle_category") is None:
            doc.pop("vehicle_category", None)
        compact_results.append({
            "document": doc,
            "fields": fields,
        })
    return {"status": obj.get("status"), "results": compact_results}


def _dump(obj: dict, out: str | None, pretty: bool):
    indent = 2 if pretty else None
    clean_text = json.dumps(_compact_data(obj), ensure_ascii=False, indent=indent)
    if out:
        p = pathlib.Path(out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(clean_text, encoding="utf-8")
        meta_path = p.with_name(f"{p.stem}.meta{p.suffix}")
        meta_path.write_text(json.dumps(obj, ensure_ascii=False, indent=indent), encoding="utf-8")
        print(f"written: {out} (metadata/scores: {meta_path})", file=sys.stderr)
    else:
        print(clean_text)


def main(argv: list[str] | None = None) -> int:
    if argv is None and len(sys.argv) == 1:
        from .menu import run_menu
        run_menu(_dump)
        return 0
    ap = argparse.ArgumentParser(prog="dococr", description="Iranian document OCR pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("menu")

    for name in ("extract", "identify"):
        p = sub.add_parser(name)
        p.add_argument("image")
        p.add_argument("-o", "--out")
        p.add_argument("--pretty", action="store_true", default=True)
        p.add_argument("--force", help="bypass classification: type:design:face")
        p.add_argument("--no-quality-gate", action="store_true")
        p.add_argument("--no-enhance", action="store_true")
        p.add_argument("--debug-dir")

    pb = sub.add_parser("batch")
    pb.add_argument("dir")
    pb.add_argument("-o", "--outdir", required=True)
    pb.add_argument("--no-quality-gate", action="store_true")
    pb.add_argument("--debug-dir")

    pc = sub.add_parser("crop-fields", help="crop and OCR rows anchored on the national-ID name field")
    pc.add_argument("image")
    pc.add_argument("-o", "--outdir", default="out",
                    help="directory for field PNGs and field_crops.json (default: out)")

    sub.add_parser("extractors")

    a = ap.parse_args(argv)

    if a.cmd == "extractors":
        from .extractors.registry import available
        for t, d, f in available():
            print(f"{t}:{d}:{f}")
        return 0

    if a.cmd == "batch":
        indir = pathlib.Path(a.dir)
        outdir = pathlib.Path(a.outdir); outdir.mkdir(parents=True, exist_ok=True)
        opts = Options(quality_gate=not a.no_quality_gate, debug_dir=a.debug_dir)
        summary = []
        for f in sorted(list(indir.glob("*.jp*g")) + list(indir.glob("*.png"))):
            try:
                res = process(f, opts)
            except DocError as e:
                res = {"status": "needs_resubmission", "error": e.to_dict(), "results": []}
            (outdir / f"{f.stem}.json").write_text(
                json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            summary.append({"file": f.name, "status": res.get("status"),
                            "sides": len(res.get("results", []))})
            print(f"{f.name}: {res.get('status')} ({len(res.get('results', []))} sides)")
        (outdir / "_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0

    if a.cmd == "crop-fields":
        from .field_crops import crop_national_id_front
        try:
            manifest = crop_national_id_front(a.image, a.outdir)
        except (DocError, ValueError, OSError) as e:
            print(f"field crop failed: {e}", file=sys.stderr)
            return 2
        # Windows consoles may still use cp1252; write UTF-8 bytes directly so
        # Persian OCR text cannot turn a successful crop run into an error.
        sys.stdout.buffer.write((json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        return 0

    debug_dir = a.debug_dir or str(pathlib.Path("logs") / pathlib.Path(a.image).stem)
    pathlib.Path(debug_dir).mkdir(parents=True, exist_ok=True)
    log_file = pathlib.Path(debug_dir) / "process.log"
    opts = Options(quality_gate=not a.no_quality_gate, force=a.force,
                   debug_dir=debug_dir, enhance=not a.no_enhance)
    try:
        res = process(a.image, opts)
        lines = [f"status={res.get('status')}", f"sides={len(res.get('results', []))}"]
        for r in res.get("results", []):
            doc = r.get("document") or {}
            lines.append(f"side[{r.get('index')}]: {doc.get('type')}/{doc.get('design')}/{doc.get('face')}")
            lines.append(f"  quality: {r.get('quality', {}).get('metrics')}")
            lines.append(f"  warnings: {r.get('warnings')}")
            for k, v in (r.get("fields") or {}).items():
                val = v.get("value") if isinstance(v, dict) else v
                lines.append(f"  field {k}: {val!r}")
        lines.append(f"timing_ms={res.get('timing_ms')}")
        log_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except DocError as e:
        res = {"status": "needs_resubmission", "error": e.to_dict(), "results": []}
        log_file.write_text(f"ERROR: {e.to_dict()}\n", encoding="utf-8")
    _dump(res, a.out, a.pretty)
    return 0 if res.get("status") == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
