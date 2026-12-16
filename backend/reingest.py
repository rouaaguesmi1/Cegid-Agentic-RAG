"""
Rebuild the index from data/uploads into a NEW collection.

The live collection, the BM25 index, files_meta.json and the extracted images
are not touched, so the app can keep running on the old index.

  python reingest.py                        dry run: chunk stats and cost estimate
  python reingest.py --file "guide.pdf"     dry run of one file
  python reingest.py --apply                build (calls the embedding provider)

Extraction (including OCR, which can take hours for scanned documents) is cached
in data/reingest_cache, keyed by the file and the extraction code, so --apply
reuses the dry run's work. Delete that folder to force a fresh read.

--apply can be interrupted and run again: finished files are skipped.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config
from core.files import file_meta
from infra.vector_store import collection_stats, has_source, list_sources, verify_collection
from ingestion.pipeline import extract_chunks, ingest_pdf

# USD per million tokens.
_PRICES = {"text-embedding-3-small": 0.02, "text-embedding-3-large": 0.13, "text-embedding-ada-002": 0.10}
_CHARS_PER_TOKEN = 3.5       # rough average for mixed English and French


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Rebuild the index into a new collection.")
    ap.add_argument("--collection", default="documents_v2", help="target collection (default: %(default)s)")
    ap.add_argument("--apply", action="store_true", help="embed and store; without it the index is not touched")
    ap.add_argument("--file", help="only this file name")
    ap.add_argument("--limit", type=int, help="only the first N files")
    ap.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1),
                    help="files read in parallel (default: %(default)s)")
    args = ap.parse_args(argv)

    if args.collection == config.COLLECTION_NAME:
        ap.error(f"'{args.collection}' is the live collection; choose another --collection")

    files = sorted(config.UPLOAD_DIR.glob("*.pdf"))
    if args.file:
        files = [f for f in files if f.name == args.file]
    if args.limit is not None:
        files = files[:args.limit]
    if not files:
        print(f"No matching PDF in {config.UPLOAD_DIR}")
        return 1

    if args.apply:
        return _apply(files, args.collection, args.workers)
    return _dry_run(files, args.workers)


_EXTRACTION_CODE = ("ingestion/pipeline.py", "ingestion/chunker.py", "ingestion/cleaner.py",
                    "multimodal/table_extractor.py", "multimodal/ocr.py")


def _cache_file(path: Path) -> Path:
    """Changes with the file, the extraction code, the chunk settings and OCR availability."""
    from multimodal.ocr import ocr_unavailable_reason
    h = hashlib.sha256()
    root = Path(__file__).resolve().parent
    for name in _EXTRACTION_CODE:
        h.update((root / name).read_bytes())
    st = path.stat()
    h.update(f"{path.name}:{st.st_size}:{st.st_mtime_ns}:{config.CHUNK_MAX}:{config.CHUNK_OVERLAP}:"
             f"{not ocr_unavailable_reason()}".encode())
    return config.DATA_DIR / "reingest_cache" / f"{h.hexdigest()[:32]}.json"


def _extract(path: Path):
    """Runs in a worker process: (chunks, info, seconds) or the exception."""
    t0 = time.perf_counter()
    try:
        cache = _cache_file(path)
        if cache.exists():
            data = json.loads(cache.read_text(encoding="utf-8"))
            return data["chunks"], data["info"], time.perf_counter() - t0
        chunks, info = extract_chunks(path, path.name)
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        tmp.write_text(json.dumps({"chunks": chunks, "info": info}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(cache)
        return chunks, info, time.perf_counter() - t0
    except Exception as e:
        return e


def _extracted(files: list[Path], workers: int):
    """(path, result) in input order, reading up to `workers` files at a time."""
    if workers <= 1 or len(files) <= 1:
        for path in files:
            yield path, _extract(path)
        return
    # Largest first, so the long files don't all end up at the end.
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {path: pool.submit(_extract, path)
                   for path in sorted(files, key=lambda f: -f.stat().st_size)}
        for path in files:
            yield path, futures[path].result()


def _dry_run(files: list[Path], workers: int = 1) -> int:
    print(f"DRY RUN on {len(files)} file(s): the index is not touched and nothing is sent.\n")
    print(f"{'pages':>5} {'tables':>6} {'chunks':>6} {'median':>6} {'max':>5} {'sec':>5}  file")
    total_chunks = total_chars = failures = 0
    for path, result in _extracted(files, workers):
        if isinstance(result, Exception):
            failures += 1
            print(f"FAILED {path.name}: {result}")
            continue
        chunks, info, seconds = result
        sizes = [len(c["text"]) for c in chunks] or [0]
        total_chunks += len(chunks)
        total_chars  += sum(sizes)
        failures     += not chunks
        print(f"{info['pages']:>5} {info['tables']:>6} {len(chunks):>6} {median(sizes):>6.0f} "
              f"{max(sizes):>5} {seconds:>5.1f}  {path.name}", flush=True)
        for warning in info["errors"]:
            print(f"      warning: {warning}")

    tokens = int(total_chars / _CHARS_PER_TOKEN)
    print(f"\nTotal: {total_chunks} chunks, about {tokens:,} tokens to embed, {failures} file(s) without text")
    price = _PRICES.get(config.OPENAI_EMBED_MODEL) if config.LLM_PROVIDER == "openai" else None
    if price is not None:
        cost = tokens / 1e6 * price
        shown = f"about ${cost:.2f}" if cost >= 0.01 else "under $0.01"
        print(f"Estimated cost with {config.OPENAI_EMBED_MODEL}: {shown}")
    print("Run again with --apply to build the new collection.")
    return 1 if failures else 0


def _apply(files: list[Path], collection: str, workers: int = 1) -> int:
    manifest_path = config.DATA_DIR / f"reingest_{collection}.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    failed: list[str] = []

    todo = [f for f in files
            if not (manifest.get(f.name) == _fingerprint(f) and has_source(f.name, collection))]
    for f in files:
        if f not in todo:
            print(f"{f.name}: already done")

    # Workers only read PDFs; embedding and storing stay in this process.
    for n, (path, extracted) in enumerate(_extracted(todo, workers), start=1):
        label = f"[{n}/{len(todo)}] {path.name}"
        stamp = _fingerprint(path)
        if isinstance(extracted, Exception):
            failed.append(path.name)
            print(f"{label}: FAILED: {extracted}", flush=True)
            continue
        try:
            result = ingest_pdf(path, path.name, collection_name=collection, index_only=True,
                                prepared=extracted[:2])
        except Exception as e:
            failed.append(path.name)
            print(f"{label}: FAILED: {e}", flush=True)
            continue
        for warning in result["errors"]:
            print(f"      warning: {warning}")
        if not result["chunks_stored"]:
            failed.append(path.name)
            print(f"{label}: FAILED: no text extracted", flush=True)
            continue
        manifest[path.name] = stamp
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{label}: {result['chunks_stored']} chunks", flush=True)

    health = verify_collection(collection)
    if not health["ok"]:
        print(f"\nNOT READY: {health['unreadable']} of {health['rows']} stored vectors of "
              f"'{collection}' cannot be read. Was another process writing it? Delete the "
              f"collection and run again.")
        return 1
    built_sources = list_sources(collection)
    built   = {s["name"] for s in built_sources}
    print(f"\n'{collection}' holds {collection_stats(collection)['total_chunks']} chunks from {len(built)} file(s).")
    _register_unlisted(built_sources)
    if failed:
        print(f"{len(failed)} file(s) failed; run the same command again to retry: {', '.join(failed)}")
    # A document of the live index whose PDF is gone cannot be rebuilt: report
    # it, but it does not block the switch.
    on_disk = {f.name for f in config.UPLOAD_DIR.glob("*.pdf")}
    old     = {s["name"] for s in list_sources()} - built
    for name in sorted(old - on_disk):
        print(f"Not rebuilt, its PDF is no longer in {config.UPLOAD_DIR}: {name}")
    missing = sorted(old & on_disk)
    if missing:
        print(f"NOT READY to switch: {len(missing)} document(s) of the live index are missing from it:")
        for name in missing:
            print(f"  - {name}")
        return 1
    print(f"To switch over, set COLLECTION_NAME={collection} in backend/.env and restart the backend.\n"
          f"To go back, set COLLECTION_NAME={config.COLLECTION_NAME}.")
    return 1 if failed else 0


def _register_unlisted(sources: list[dict]) -> None:
    """
    Register indexed files that have no record as shared, as ingest_all.py does.
    Without a record no user can search a document. Existing records, and so
    their owners, are left as they are.
    """
    for src in sources:
        if file_meta.get_file(src["name"]) is not None:
            continue
        path = config.UPLOAD_DIR / src["name"]
        file_meta.upsert(filename=src["name"], size_bytes=path.stat().st_size if path.exists() else 0,
                         chunks=src.get("chunks", 0), pages=src.get("pages", 0), state="ready")
        print(f"Registered as shared (it had no record, so no one could search it): {src['name']}")


def _fingerprint(path: Path) -> str:
    """Changes when the file, the embedding model or the chunk settings change."""
    st = path.stat()
    model = config.OPENAI_EMBED_MODEL if config.LLM_PROVIDER == "openai" else config.OLLAMA_EMBED_MODEL
    return f"{st.st_size}:{st.st_mtime_ns}:{config.LLM_PROVIDER}:{model}:{config.CHUNK_MAX}:{config.CHUNK_OVERLAP}"


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")   # French names on Windows consoles
    sys.exit(main())
