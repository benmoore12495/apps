"""Shared plumbing: config, paths, HTTP with retries + on-disk cache, parquet IO."""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import logging
import os
import time
from pathlib import Path

import pandas as pd
import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "raw"          # downloaded files (gitignored, re-creatable)
CLEAN = DATA / "clean"      # one parquet per source table (committed, small)
MARTS = DATA / "marts"      # modelled outputs (committed, small)
for p in (RAW, CLEAN, MARTS):
    p.mkdir(parents=True, exist_ok=True)

log = logging.getLogger("tracker")
BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def load_config() -> dict:
    with open(ROOT / "config.yaml") as f:
        cfg = yaml.safe_load(f)
    cfg["zip_set"] = set(cfg["zips"])
    cfg["county_set"] = set(cfg["counties"])
    return cfg


CFG = load_config()

_session = requests.Session()


def http_get(url: str, *, params=None, headers=None, retries: int = 4, timeout: int = 30,
             stream: bool = False) -> requests.Response:
    hdrs = {"User-Agent": BROWSER_UA}
    hdrs.update(headers or {})
    last = None
    for attempt in range(retries):
        try:
            # Fresh session per request: federalreserve.gov hangs on a reused
            # keep-alive connection for the second H.15 download, which used
            # to sink the whole rates extract (and freeze the dashboard).
            r = requests.get(url, params=params, headers=hdrs, timeout=timeout, stream=stream)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"{r.status_code} for {url}")
            r.raise_for_status()
            return r
        except Exception as e:  # noqa: BLE001
            last = e
            wait = 2 ** attempt
            log.warning("GET %s failed (%s); retry in %ss", url, e, wait)
            time.sleep(wait)
    raise RuntimeError(f"GET {url} failed after {retries} tries: {last}")


def cached_download(url: str, *, source: str, max_age_hours: float = 24, params=None,
                    headers=None, suffix: str = "") -> Path:
    """Download url to data/raw/<source>/ unless a fresh copy exists. Streams large files."""
    key = hashlib.sha1((url + repr(sorted((params or {}).items()))).encode()).hexdigest()[:16]
    name = Path(url.split("?")[0]).name or "index"
    dest = RAW / source / f"{key}_{name}{suffix}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and (time.time() - dest.stat().st_mtime) < max_age_hours * 3600:
        return dest
    r = http_get(url, params=params, headers=headers, stream=True, timeout=600)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with open(tmp, "wb") as f:
        for chunk in r.iter_content(1 << 20):
            f.write(chunk)
    tmp.replace(dest)
    return dest


def get_text(url: str, **kw) -> str:
    return http_get(url, **kw).text


def read_csv_url(url: str, *, source: str, max_age_hours: float = 24, **read_kw) -> pd.DataFrame:
    path = cached_download(url, source=source, max_age_hours=max_age_hours)
    return pd.read_csv(path, **read_kw)


def save(df: pd.DataFrame, table: str, layer: Path = CLEAN) -> Path:
    df = df.copy()
    df["_loaded_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    out = layer / f"{table}.parquet"
    df.to_parquet(out, index=False)
    log.info("wrote %s rows -> %s", len(df), out.relative_to(ROOT))
    return out


def load(table: str, layer: Path = CLEAN) -> pd.DataFrame:
    return pd.read_parquet(layer / f"{table}.parquet")


def exists(table: str, layer: Path = CLEAN) -> bool:
    return (layer / f"{table}.parquet").exists()


def zip5(s: pd.Series) -> pd.Series:
    return s.astype(str).str.extract(r"(\d{1,5})")[0].str.zfill(5)
