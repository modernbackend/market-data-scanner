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
    """Load index-constituent universe data with governance checks.

    The file is data refreshed only by scripts/refresh_nifty200.py from
    the approved source (metadata sidecar alongside it). Missing /
    unverified / stale metadata warns or fails per
    filters.universe_stale_policy; another list is never substituted.
    """
    import datetime as dt
    import json
    import warnings
    f = ROOT / profile["filters"]["universe_file"]
    if not f.exists():
        return set()
    policy = profile["filters"].get("universe_stale_policy", "warn")
    max_age = profile["filters"].get("universe_max_age_days", 45)
    problem = None
    meta_file = f.with_suffix(".meta.json")
    if not meta_file.exists():
        problem = "universe metadata sidecar missing"
    else:
        try:
            meta = json.loads(meta_file.read_text())
        except json.JSONDecodeError:
            meta, problem = {}, "universe metadata sidecar unparseable"
        if problem is None:
            if meta.get("status") != "OK" or not meta.get("last_successful_refresh"):
                problem = f"universe not verified from approved source (status={meta.get('status')})"
            else:
                refreshed = dt.datetime.fromisoformat(meta["last_successful_refresh"])
                age = (dt.datetime.now(dt.timezone.utc) - refreshed).days
                if age > max_age:
                    problem = f"universe data stale: {age}d since refresh (max {max_age}d)"
    if problem:
        if policy == "fail":
            raise RuntimeError(problem + "; run scripts/refresh_nifty200.py")
        warnings.warn(problem + "; run scripts/refresh_nifty200.py", stacklevel=2)
    return {ln.strip().upper() for ln in f.read_text().splitlines()
            if ln.strip() and not ln.lstrip().startswith("#")}
