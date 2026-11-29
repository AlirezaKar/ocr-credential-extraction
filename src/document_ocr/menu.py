"""Interactive local test menu used by the Windows batch launcher."""

import os
import re
import subprocess
import sys
from pathlib import Path

from document_ocr.ocr.hezar import MODEL_FILES

_INPUT_EXTENSIONS = {".png", ".jpg", ".jpeg", ".pdf"}
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
_PROFILES = {"1": "persian_text", "2": "numeric", "3": "date", "4": "alphanumeric"}


class AppMenu:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.uploads = self.root / "uploads"
        self.selected: list[Path] = []
        self.model_dir = self._path(
            os.environ.get("DOC_OCR_HEZAR_MODEL_DIR") or "models/hezar-crnn-base-fa-v2"
        )
        self.template = "synthetic_card_front"
        self.templates_dir: Path | None = None
        self.alignment = "detect"
        self.profile = "persian_text"

    def _path(self, text: str) -> Path:
        value = text.strip()
        if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
            value = value[1:-1]
        path = Path(os.path.expandvars(value)).expanduser()
        return path if path.is_absolute() else self.root / path

    def _show_menu(self) -> None:
        selected = ", ".join(path.name for path in self.selected[:3]) or "none"
        if len(self.selected) > 3:
            selected += f", ... ({len(self.selected)} files)"
        template = self.template
        if template == "synthetic_card_front":
            template += " (fictional example, not a real credential)"
        print("\n=== Document OCR test menu ===")
        print(f"Uploads: {self.uploads}")
        print(f"Selected: {selected}")
        print(f"Template: {template} | Alignment: {self.alignment}")
        print(f"Model: {self.model_dir} | Crop profile: {self.profile}")
        print("\n1. Choose input files from uploads")
        print("2. Test preprocessing (images or PDFs)")
        print("3. Test OCR processing (one single-line image)")
        print("4. Extract fields from selected documents")
        print("5. Test evaluation (built-in fixture; no input needed)")
        print("6. List available templates")
        print("7. Settings")
        print("0. Exit")

    def _choose_inputs(self) -> None:
        try:
            files = sorted(
                (
                    path
                    for path in self.uploads.iterdir()
                    if path.suffix.lower() in _INPUT_EXTENSIONS
                    and not path.is_symlink()
                    and path.is_file()
                ),
                key=lambda path: (path.name.casefold(), path.name),
            )
        except OSError:
            print("Cannot read uploads. Check the directory and its permissions.")
            return
        if not files:
            print("No PNG, JPG, JPEG or PDF files found in uploads. Copy files there and retry.")
            return
        print("\nAvailable files (top level of uploads only):")
        for number, path in enumerate(files, 1):
            print(f"{number}. {path.name}")
        while True:
            value = input("Choose numbers separated by commas, 'all', or 0 to cancel: ").strip()
            if value in {"", "0"}:
                return
            if value.lower() == "all":
                self.selected = files
                break
            try:
                choices = [int(part.strip()) for part in value.split(",")]
                if not choices or any(number < 1 or number > len(files) for number in choices):
                    raise ValueError("selection out of range")
            except ValueError:
                print("Invalid selection. Enter listed numbers, 'all', or 0.")
                continue
            # Keep the requested order without processing any file twice.
            self.selected = [files[number - 1] for number in dict.fromkeys(choices)]
            break
        print(f"Selected {len(self.selected)} file(s).")

    def _inputs_ready(self) -> bool:
        if not self.selected:
            print("No input selected. Choose files from uploads using option 1 first.")
            return False
        if any(path.is_symlink() or not path.is_file() for path in self.selected):
            print("A selected file is missing or no longer a regular file. Select files again.")
            return False
        return True

    def _model_ready(self) -> bool:
        missing = [name for name in MODEL_FILES if not (self.model_dir / name).is_file()]
        if missing:
            print(f"Local Hezar model files are missing from: {self.model_dir}")
            print("Missing: " + ", ".join(missing))
            print("Set the model directory in Settings and see README.md for model setup.")
            return False
        return True

    def _page_options(self) -> list[str]:
        options = ["--auto"] if self.template == "auto" else ["--template", self.template]
        if self.templates_dir is not None:
            options += ["--templates", str(self.templates_dir)]
        return [*options, "--alignment", self.alignment]

    def _run_cli(self, args: list[str]) -> None:
        print("\n--- CLI output (may contain sensitive document data) ---", flush=True)
        try:
            result = subprocess.run(
                [sys.executable, "-m", "document_ocr", *args], cwd=self.root, check=False
            )
        except OSError:
            print("Could not start the CLI. Check the Python environment and installation.")
            return
        if result.returncode == 0:
            print("\nCommand completed. Inspect the JSON for warnings and review flags.")
        elif args[0] == "extract" and result.returncode == 2:
            print("\nExtraction completed with items requiring review (exit 2).")
        else:
            print(f"\nCommand failed (exit {result.returncode}). See the output above.")

    def _preprocess(self) -> None:
        if self._inputs_ready():
            self._run_cli(
                [
                    "test",
                    "preprocess",
                    *(str(path) for path in self.selected),
                    *self._page_options(),
                ]
            )

    def _process_crop(self) -> None:
        if not self._inputs_ready():
            return
        if len(self.selected) != 1 or self.selected[0].suffix.lower() not in _IMAGE_EXTENSIONS:
            print("OCR processing needs exactly one PNG/JPG/JPEG single-line crop, not a PDF.")
            return
        if self._model_ready():
            self._run_cli(
                [
                    "test",
                    "process",
                    str(self.selected[0]),
                    "--profile",
                    self.profile,
                    "--model-dir",
                    str(self.model_dir),
                ]
            )

    def _extract(self) -> None:
        if self._inputs_ready() and self._model_ready():
            self._run_cli(
                [
                    "extract",
                    *(str(path) for path in self.selected),
                    *self._page_options(),
                    "--model-dir",
                    str(self.model_dir),
                ]
            )

    def _list_templates(self) -> None:
        args = ["list-templates"]
        if self.templates_dir is not None:
            args += ["--templates", str(self.templates_dir)]
        self._run_cli(args)

    def _settings(self) -> None:
        while True:
            print("\n--- Settings (current session only) ---")
            print(f"1. Model directory: {self.model_dir}")
            print(f"2. Template ID (or auto): {self.template}")
            print(f"3. Templates directory: {self.templates_dir or 'bundled'}")
            print(f"4. Toggle alignment: {self.alignment}")
            print(f"5. Crop OCR profile: {self.profile}")
            print("0. Back")
            choice = input("Choose a setting: ").strip()
            if choice == "0":
                return
            if choice == "1":
                value = input("Model directory (Enter keeps current): ").strip()
                if value:
                    self.model_dir = self._path(value)
            elif choice == "2":
                value = input("Template ID or auto (Enter keeps current): ").strip()
                if value.lower() == "auto":
                    self.template = "auto"
                elif value and re.fullmatch(r"[a-z][a-z0-9_]{0,63}", value):
                    self.template = value
                elif value:
                    print("Invalid template ID: use lowercase letters, digits, and underscores.")
            elif choice == "3":
                value = input("Templates directory, '-' for bundled, or Enter to keep: ").strip()
                if value == "-":
                    self.templates_dir = None
                elif value:
                    self.templates_dir = self._path(value)
            elif choice == "4":
                self.alignment = "skip" if self.alignment == "detect" else "detect"
                if self.alignment == "skip":
                    print(
                        "Skip is only for already-cropped, upright, aligned documents; review is required."
                    )
            elif choice == "5":
                print("1. Persian text  2. Numeric  3. Date  4. Alphanumeric")
                value = input("Profile number (Enter keeps current): ").strip()
                if value in _PROFILES:
                    self.profile = _PROFILES[value]
                    if self.profile == "alphanumeric":
                        print("This Hezar model does not support Latin letters.")
                elif value:
                    print("Invalid profile.")
            else:
                print("Invalid setting.")

    def run(self) -> int:
        try:
            self.uploads.mkdir(parents=True, exist_ok=True, mode=0o700)
            if not self.uploads.is_dir():
                raise OSError("uploads is not a directory")
        except OSError:
            print(f"Could not create or open {self.uploads}. Check the path and permissions.")
            return 1
        while True:
            self._show_menu()
            choice = input("Choose an option: ").strip()
            if choice == "0":
                print("Exiting.")
                return 0
            if choice == "1":
                self._choose_inputs()
                continue
            if choice == "7":
                self._settings()
                continue
            actions = {
                "2": self._preprocess,
                "3": self._process_crop,
                "4": self._extract,
                "5": lambda: self._run_cli(["test", "evaluate"]),
                "6": self._list_templates,
            }
            action = actions.get(choice)
            if action is None:
                print("Invalid option. Choose a number from the menu.")
                continue
            action()
            input("\nPress Enter to return to the menu...")


def main() -> int:
    if os.name == "nt":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (AttributeError, OSError, ValueError):
            pass
    try:
        return AppMenu(Path.cwd()).run()
    except (EOFError, KeyboardInterrupt):
        print("\nExiting.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
