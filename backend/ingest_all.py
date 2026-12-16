"""
Ingest every PDF in data/uploads into the live collection.

New files are registered as shared (no owner). Existing owners are kept.
Usage: python ingest_all.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config
from core.files.file_meta import upsert as meta_upsert
from ingestion.pipeline import ingest_pdf


def main() -> int:
    pdf_files = sorted(config.UPLOAD_DIR.glob("*.pdf"))
    if not pdf_files:
        print(f"No PDF files found in {config.UPLOAD_DIR}.")
        return 0

    print(f"Found {len(pdf_files)} PDF(s).")
    failures = 0
    for pdf_path in pdf_files:
        name = pdf_path.name
        print(f"\n--- {name}")
        try:
            result = ingest_pdf(pdf_path, source_name=name)
        except Exception as e:
            failures += 1
            print(f"  FAILED: {e}")
            continue

        for warning in result["errors"]:
            print(f"  warning: {warning}")
        if result["chunks_stored"] == 0:
            # The previous version, if any, is still indexed: leave its metadata.
            failures += 1
            print("  FAILED: no text extracted")
            continue
        # user_id is omitted on purpose: upsert() then keeps the current owner,
        # or registers a new file as shared.
        meta_upsert(
            filename=name,
            size_bytes=pdf_path.stat().st_size,
            chunks=result["chunks_stored"],
            tables=result["tables"],
            pages=result["pages_processed"],
            state="ready",
        )
        print(f"  {result['chunks_stored']} chunks, {result['tables']} tables, "
              f"{result['images_extracted']} images")

    print(f"\nDone: {len(pdf_files) - failures} succeeded, {failures} failed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
