"""
tools/collector/harvester.py
Scrapes PDFs from given URLs, directories, or the Cegid API and triggers ingestion.

Usage:
    python tools/collector/harvester.py --cegid
    python tools/collector/harvester.py --url https://example.com/doc.pdf
    python tools/collector/harvester.py --dir /path/to/pdfs
    python tools/collector/harvester.py --file /path/to/local.pdf
"""
from __future__ import annotations

import os
import sys

# Ensure the 'backend' root directory is in the path to allow imports like `ingestion.pipeline`
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import argparse
import logging
import re
from pathlib import Path

import httpx
from tqdm import tqdm

_logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


# ─────────────────────────────────────────────
# CEGID API HARVESTER LOGIC
# ─────────────────────────────────────────────
CEGID_BASE = "https://retail-docs.cegid.cloud/api/khub"
CEGID_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://retail-docs.cegid.cloud/",
}

def fetch_cegid_documents() -> list[dict]:
    endpoints = [
        "/documents",
        "/documents?size=1000",
        "/search?query=",
        "/content",
        "/documents?page=2"
    ]

    for ep in endpoints:
        try:
            _logger.info("Trying Cegid endpoint: %s", ep)
            with httpx.Client(timeout=10.0) as client:
                r = client.get(CEGID_BASE + ep, headers=CEGID_HEADERS)
                if r.status_code == 200:
                    data = r.json()

                    if isinstance(data, dict):
                        if "items" in data: return data["items"]
                        if "results" in data: return data["results"]
                    if isinstance(data, list):
                        return data
        except Exception as e:
            _logger.warning("Failed %s: %s", ep, e)

    return []

def clean_filename(name: str) -> str:
    name = re.sub(r"[^\w\-_. ]", "_", name)
    return name[:120]

def harvest_cegid_api(dest_dir: Path) -> list[str]:
    """Downloads all documents from Cegid and returns their local file paths."""
    docs = fetch_cegid_documents()
    if not docs:
        _logger.error("No documents found from Cegid API. Likely protected or changed.")
        return []

    _logger.info("Found %d documents from Cegid API", len(docs))
    dest_dir.mkdir(parents=True, exist_ok=True)
    downloaded_paths = []

    for doc in tqdm(docs, desc="Downloading Cegid PDFs"):
        doc_id = doc.get("id") or doc.get("documentId")
        if not doc_id:
            continue

        title = clean_filename(doc.get("title", str(doc_id)))
        url = f"{CEGID_BASE}/documents/{doc_id}/content"
        path = dest_dir / f"{title}.pdf"

        # Skip if already downloaded
        if path.exists():
            downloaded_paths.append(str(path))
            continue

        try:
            with httpx.Client(follow_redirects=True, timeout=30.0) as client:
                r = client.get(url, headers=CEGID_HEADERS)
                if r.status_code == 200 and "application/pdf" in r.headers.get("content-type", ""):
                    path.write_bytes(r.content)
                    downloaded_paths.append(str(path))
                else:
                    _logger.debug("Not a PDF or failed download: %s", doc_id)
        except Exception as e:
            _logger.error("Error downloading %s: %s", doc_id, e)

    return downloaded_paths


# ─────────────────────────────────────────────
# GENERAL HARVESTER LOGIC
# ─────────────────────────────────────────────
def download_pdf(url: str, dest_dir: Path) -> Path | None:
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        # Extract filename, fallback to generic if none
        filename = url.split("/")[-1].split("?")[0] or "downloaded.pdf"
        if not filename.lower().endswith('.pdf'):
            filename += ".pdf"

        dest = dest_dir / filename
        with httpx.Client(follow_redirects=True, timeout=60.0) as client:
            resp = client.get(url)
            resp.raise_for_status()
            dest.write_bytes(resp.content)

        _logger.info("Downloaded: %s → %s", url, dest)
        return dest
    except Exception as e:
        _logger.error("Failed to download %s: %s", url, e)
        return None

def scan_directory(directory: str) -> list[str]:
    d = Path(directory)
    return [str(p) for p in d.glob("**/*.pdf")]

def harvest_and_ingest(sources: list[str]) -> list[dict]:
    import config
    from ingestion.pipeline import ingest_pdf

    results = []
    # Save everything specifically in data/uploads so the frontend PDF viewer can access them
    tmp_dir = config.UPLOAD_DIR

    for src in sources:
        if src.startswith("http"):
            pdf_path = download_pdf(src, tmp_dir)
            if pdf_path is None:
                continue
        else:
            pdf_path = Path(src)
            if not pdf_path.exists():
                _logger.error("File not found: %s", src)
                continue

        try:
            result = ingest_pdf(pdf_path)
            results.append(result)
            _logger.info("Ingested: %s — %d chunks", result["source"], result["chunks_stored"])
        except Exception as e:
            _logger.error("Error ingesting %s: %s", pdf_path, e)

    return results

# ─────────────────────────────────────────────
# CLI ENTRY POINT
# ─────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Harvest and ingest PDFs")
    parser.add_argument("--url",   nargs="*", default=[], help="PDF URL(s) to download and ingest")
    parser.add_argument("--dir",   nargs="*", default=[], help="Directory/ies to scan for PDFs")
    parser.add_argument("--file",  nargs="*", default=[], help="PDF file path(s) to ingest directly")
    parser.add_argument("--cegid", action="store_true",   help="Scrape and ingest documents from the Cegid API")
    args = parser.parse_args()

    sources: list[str] = list(args.url) + list(args.file)
    for d in args.dir:
        sources.extend(scan_directory(d))

    # Trigger Cegid API logic if flag is used
    if args.cegid:
        import config
        cegid_pdf_dir = config.UPLOAD_DIR
        _logger.info("Starting Cegid API Harvest...")
        cegid_files = harvest_cegid_api(cegid_pdf_dir)
        sources.extend(cegid_files)

    if not sources:
        parser.print_help()
        sys.exit(1)

    # Process all collected sources
    results = harvest_and_ingest(sources)

    print("\n--- Summary ---")
    for r in results:
        # Using .get() for safety depending on exact returned dictionary structure
        print(f"✓ {r.get('source', 'Unknown')}: {r.get('chunks_stored', 0)} chunks, {r.get('tables', 0)} tables")
