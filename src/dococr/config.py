"""Config loading (spec §5: no magic numbers in logic modules)."""
from __future__ import annotations
import functools, pathlib, yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"


@functools.lru_cache(maxsize=None)
def _load(name: str) -> dict:
    with open(CONFIG_DIR / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def thresholds() -> dict:      return _load("thresholds.yaml")
def canonical_sizes() -> dict: return _load("canonical_sizes.yaml")
def lexicon() -> dict:         return _load("lexicon_fa.yaml")
def field_maps() -> dict:      return _load("field_maps.yaml")
def output_policy() -> dict:   return _load("output.yaml")["output"]


def canonical_width(doc_type: str | None) -> int:
    cs = canonical_sizes()
    return int(cs.get(doc_type or "", cs["default"])["width_px"])
