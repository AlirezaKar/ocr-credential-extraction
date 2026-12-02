"""Interactive menu-based CLI for testing dococr."""
from __future__ import annotations
import pathlib
import yaml


def _thresholds_path() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parents[2] / "config" / "thresholds.yaml"


def _settings_menu():
    p = _thresholds_path()
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    q = data.get("quality", {})
    keys = list(q.keys())
    while True:
        print("\n--- Quality Thresholds (config/thresholds.yaml) ---")
        for i, k in enumerate(keys, 1):
            print(f"  {i}. {k}: {q[k]}")
        print("  0. Back")
        choice = input("Select setting to edit (0 to go back): ").strip()
        if choice == "0" or not choice:
            break
        if choice.isdigit() and 1 <= int(choice) <= len(keys):
            k = keys[int(choice) - 1]
            val = input(f"New value for {k} (current={q[k]}): ").strip()
            if val:
                q[k] = float(val) if "." in val else int(val)
                data["quality"] = q
                p.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
                print(f"Updated {k} -> {q[k]}")


def run_menu(dump_fn):
    uploads = pathlib.Path("uploads")
    uploads.mkdir(exist_ok=True)
    while True:
        files = sorted(list(uploads.glob("*.jp*g")) + list(uploads.glob("*.png")))
        print("\n=== dococr Field-Crop OCR Menu ===")
        if not files:
            print("  (No images found in uploads/ — place .jpg/.png files there)")
        else:
            for i, f in enumerate(files, 1):
                print(f"  {i}. {f.name}")
        print("  S. Settings (adjust thresholds)")
        print("  Q. Quit")
        choice = input("Choose an option: ").strip()
        if choice.lower() == "q":
            break
        if choice.lower() == "s":
            _settings_menu()
            continue
        if choice.isdigit() and 1 <= int(choice) <= len(files):
            f = files[int(choice) - 1]
            from .field_crops import crop_national_id_front
            try:
                manifest = crop_national_id_front(f, "out")
                print(f"\nSaved {len(manifest['fields'])} cropped field images and OCR JSON to out/")
            except (ValueError, OSError) as e:
                print(f"Field crop failed: {e}")
