#!/usr/bin/env python3
"""Download the two public observation snapshots used by the ENSO audit."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen


SOURCES = [
    {
        "filename": "gistemp.csv",
        "url": "https://data.giss.nasa.gov/gistemp/tabledata_v4/GLB.Ts+dSST.csv",
        "publisher": "NASA Goddard Institute for Space Studies",
        "dataset": "GISTEMP v4 Land-Ocean Temperature Index (monthly global means)",
        "expected_marker": "Land-Ocean: Global Means",
    },
    {
        "filename": "oni.txt",
        "url": "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt",
        "publisher": "NOAA Climate Prediction Center",
        "dataset": "Oceanic Nino Index (ERSSTv5-based 3-month anomalies)",
        "expected_marker": "SEAS",
    },
]


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def download(url: str, timeout: int = 45) -> bytes:
    request = Request(
        url,
        headers={
            "User-Agent": "enso-warming-audit/1.0 (reproducible scientific workflow)",
            "Accept": "text/csv,text/plain,*/*",
        },
    )
    with urlopen(request, timeout=timeout) as response:
        return response.read()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--force", action="store_true", help="Replace existing snapshots")
    args = parser.parse_args()

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "source_manifest.json"
    previous = {}
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
    previous_sources = {item["filename"]: item for item in previous.get("sources", [])}

    manifest_sources = []
    for source in SOURCES:
        target = output_dir / source["filename"]
        if target.exists() and not args.force:
            payload = target.read_bytes()
            retrieval = previous_sources.get(source["filename"], {})
            retrieved_at = retrieval.get("retrieved_at_utc")
            status = "existing snapshot retained"
        else:
            payload = download(source["url"])
            retrieved_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            status = "downloaded"
            target.write_bytes(payload)

        preview = payload[:512].decode("utf-8", errors="replace")
        if source["expected_marker"] not in preview and source["expected_marker"] not in payload[:2048].decode(
            "utf-8", errors="replace"
        ):
            raise RuntimeError(f"{source['filename']} does not look like the expected source file")

        manifest_sources.append(
            {
                "filename": source["filename"],
                "url": source["url"],
                "publisher": source["publisher"],
                "dataset": source["dataset"],
                "retrieved_at_utc": retrieved_at,
                "bytes": len(payload),
                "sha256": sha256_bytes(payload),
            }
        )
        print(f"[{status}] {source['filename']} ({len(payload):,} bytes, sha256 {manifest_sources[-1]['sha256'][:12]}…)")

    manifest = {
        "schema_version": 1,
        "updated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "sources": manifest_sources,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
