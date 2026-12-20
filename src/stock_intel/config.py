from __future__ import annotations
import pathlib
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]

def load_profile(path: pathlib.Path | None = None) -> dict:
    p = path or ROOT / "config" / "profile.yaml"
    return yaml.safe_load(p.read_text())

def load_scanners(path: pathlib.Path | None = None) -> list[dict]:
    p = path or ROOT / "config" / "scanners.yaml"
    data = yaml.safe_load(p.read_text())
    scanners = data["scanners"]
    ids = [s["id"] for s in scanners]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate scanner ids: {ids}")
    return scanners

def scanner_index(scanners: list[dict]) -> dict[str, dict]:
    return {s["id"]: s for s in scanners}

def load_universe(profile: dict) -> set[str]:
    f = ROOT / profile["filters"]["universe_file"]
    if not f.exists():
        return set()
    return {ln.strip().upper() for ln in f.read_text().splitlines() if ln.strip()}
