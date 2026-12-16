"""Ingestion: cleaning, chunking, extraction and safe replacement."""
import re
from pathlib import Path

import pytest
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Table, TableStyle

import config
import reingest
from core.embed import embedder
from infra import vector_store as vs
from ingestion import pipeline
from ingestion.chunker import adaptive_chunk, chunk_table
from ingestion.cleaner import clean_text, segment_paragraphs


def words(text):
    return set(re.findall(r"\w+", text))


def all_words(chunks):
    return words(" ".join(c["text"] for c in chunks))


# ── Cleaner ───────────────────────────────────────────────────────────

def test_cleaning_keeps_paragraph_breaks():
    text = "First paragraph about stores.\n\n• a bullet\n• another\n\nLast paragraph."
    cleaned = clean_text(text)
    assert segment_paragraphs(cleaned) == [
        "First paragraph about stores.", "- a bullet\n- another", "Last paragraph."]


def test_cleaning_removes_page_numbers_and_dot_leaders():
    assert clean_text("Intro ............ 4\n\n12\n\nBody") == "Intro ... 4\n\nBody"


# ── Chunker ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("n", [1, 150, 290, 325, 330, 1000])
def test_no_word_is_lost_and_size_is_respected(n):
    text = " ".join(f"w{i:04d}" for i in range(n))
    chunks = adaptive_chunk(text, "s.pdf", 1, "en")
    assert all_words(chunks) == words(text)
    assert max(len(c["text"]) for c in chunks) <= config.CHUNK_MAX


def test_word_longer_than_a_chunk_is_cut_not_lost():
    token = "x" * (config.CHUNK_MAX * 2 + 10)
    chunks = adaptive_chunk(f"before {token} after", "s.pdf", 1, "en")
    assert max(len(c["text"]) for c in chunks) <= config.CHUNK_MAX
    assert sum(c["text"].count("x") for c in chunks) >= len(token)
    assert {"before", "after"} <= all_words(chunks)


def test_short_paragraphs_and_headings_are_kept():
    text = "## Setup\n\nOK.\n\n2.1 Store parameters\nSet the code."
    chunks = adaptive_chunk(text, "s.pdf", 1, "en")
    joined = "\n".join(c["text"] for c in chunks)
    for expected in ("Setup", "OK.", "2.1 Store parameters", "Set the code."):
        assert expected in joined
    assert chunks[0]["metadata"]["section_title"] == "Setup"


def test_long_section_repeats_its_heading():
    body = "\n\n".join(f"Paragraph {i} explains one parameter of the store in detail." for i in range(60))
    chunks = adaptive_chunk(f"## Store parameters\n\n{body}", "s.pdf", 1, "en")
    assert len(chunks) > 2
    assert all(c["text"].startswith("Store parameters") for c in chunks)


def test_chunks_sharing_their_first_50_characters_get_distinct_ids():
    header = "| Parameter | Description | Default value | Comment for administrators |\n|---|---|---|---|\n"
    chunks = [c for i in range(3)
              for c in chunk_table(header + f"| P{i} | desc {i} | 0 | none |", "s.pdf", 1, "en", i)]
    assert len({c["id"] for c in chunks}) == 3


def test_identical_text_on_a_page_still_gets_distinct_ids():
    a = chunk_table("| a | b |\n| --- | --- |\n| 1 | 2 |", "s.pdf", 1, "en", 0)
    b = chunk_table("| a | b |\n| --- | --- |\n| 1 | 2 |", "s.pdf", 1, "en", 1)
    assert a[0]["id"] != b[0]["id"]


def test_table_is_split_by_rows_with_header_repeated():
    rows = "\n".join(f"| P{i} | description of parameter {i} |" for i in range(100))
    chunks = chunk_table(f"| Name | Meaning |\n| --- | --- |\n{rows}", "s.pdf", 1, "en")
    assert len(chunks) > 1
    for c in chunks:
        lines = c["text"].split("\n")
        assert lines[0] == "| Name | Meaning |"
        assert all(ln.startswith("|") and ln.endswith("|") for ln in lines)
        assert len(c["text"]) <= config.CHUNK_MAX
    assert {f"P{i}" for i in range(100)} <= all_words(chunks)


def test_table_with_huge_header_or_row_loses_nothing():
    header = "| " + " ".join(f"h{i}" for i in range(300)) + " | b |"
    row = "| " + " ".join(f"c{i}" for i in range(400)) + " | z |"
    chunks = chunk_table(f"{header}\n| --- | --- |\n{row}", "s.pdf", 1, "en")
    assert {f"h{i}" for i in range(300)} | {f"c{i}" for i in range(400)} <= all_words(chunks)
    assert max(len(c["text"]) for c in chunks) <= config.CHUNK_MAX


# ── Embedder ──────────────────────────────────────────────────────────

def test_embedder_batches_and_dedupes(monkeypatch):
    calls = []
    monkeypatch.setattr(embedder, "_openai_embed",
                        lambda t: calls.append(len(t)) or [[float(len(x)), 1.0] for x in t])
    texts = [f"batch text {i}" for i in range(600)] + ["batch text 0"]
    vectors = embedder.embed_texts(texts)
    assert calls == [256, 256, 88]
    assert len(vectors) == 601 and vectors[0] == vectors[-1]


def test_embedder_rejects_wrong_vector_count(monkeypatch):
    monkeypatch.setattr(embedder, "_openai_embed", lambda t: [[1.0]] * (len(t) - 1))
    with pytest.raises(RuntimeError, match="vectors"):
        embedder.embed_texts(["count one", "count two"])


def test_cache_key_depends_on_model(monkeypatch):
    first = embedder._cache_key("x")
    monkeypatch.setattr(config, "OPENAI_EMBED_MODEL", "another-model")
    assert embedder._cache_key("x") != first


# ── Full pipeline on a generated PDF ──────────────────────────────────

@pytest.fixture
def fake_embeddings(monkeypatch):
    monkeypatch.setattr(embedder, "_openai_embed", lambda t: [[float(len(x)), 1.0, 0.5] for x in t])


def make_pdf(path, marker="warehouse"):
    st = getSampleStyleSheet()
    grid = TableStyle([("GRID", (0, 0), (-1, -1), 1, colors.black)])
    story = []
    for n in range(1, 6):
        story += [
            Paragraph(f"Chapter {n} title", st["Heading1"]),
            Paragraph(f"The {marker} parameter number {n} controls the replenishment of the stores. " * 4, st["Normal"]),
            Paragraph(f"A second paragraph about topic{n}.", st["Normal"]),
        ]
        if n == 2:
            story.append(Table([["Code", "Meaning"], ["ZXCODE", "Opening balance"]], style=grid))
        story.append(PageBreak())

    def footer(canvas, doc):
        canvas.drawString(50, 30, f"Confidential Retail Manual page {doc.page}")

    SimpleDocTemplate(str(path), pagesize=A4).build(story, onFirstPage=footer, onLaterPages=footer)
    return path


def test_numbered_body_lines_are_not_mistaken_for_footers():
    def line(text, top):
        return {"text": text, "top": top, "bottom": top + 10, "size": 10}
    pages = [{"page": n, "height": 800, "lines": [
        line("Company manual", 20), line(f"Set parameter {n} to yes", 400),
        line(f"Error code {n * 7}", 770), line(f"Page {n} of 8", 785)]} for n in range(1, 9)]
    pipeline._drop_running_lines(pages)
    kept = [ln["text"] for p in pages for ln in p["lines"]]
    assert kept.count("Company manual") == 1
    assert [t for t in kept if t.startswith("Page")] == ["Page 1 of 8"]
    assert all(f"Set parameter {n} to yes" in kept and f"Error code {n * 7}" in kept for n in range(1, 9))


def test_extraction_structure(tmp_path):
    chunks, info = pipeline.extract_chunks(make_pdf(tmp_path / "m.pdf"), "m.pdf")
    joined = "\n".join(c["text"] for c in chunks)
    assert info["pages"] == 5 and info["tables"] == 1 and info["errors"] == []
    assert joined.count("ZXCODE") == 1, "table content must not also be in the page text"
    assert joined.count("Confidential Retail Manual") == 1, "running footer kept once"
    assert {f"topic{n}" for n in range(1, 6)} <= words(joined)
    assert {c["metadata"]["section_title"] for c in chunks} >= {"Chapter 1 title", "[Table]"}
    assert len({c["id"] for c in chunks}) == len(chunks)


def test_reingest_replaces_old_chunks(tmp_path, fake_embeddings):
    pipeline.ingest_pdf(make_pdf(tmp_path / "a.pdf", "oldmarker"), "replace.pdf")
    result = pipeline.ingest_pdf(make_pdf(tmp_path / "b.pdf", "newmarker"), "replace.pdf")
    docs = [d for d in vs.get_all_documents() if d["metadata"]["source"] == "replace.pdf"]
    text = " ".join(d["text"] for d in docs)
    assert len(docs) == result["chunks_stored"]
    assert "newmarker" in text and "oldmarker" not in text
    assert vs.has_source("replace.pdf") and not vs.has_source("absent.pdf")
    assert {"name": "replace.pdf", "chunks": len(docs), "pages": 5} in vs.list_sources()


@pytest.mark.parametrize("broken", ["embed_texts", "upsert_chunks"])
def test_failed_reingest_keeps_the_old_version(tmp_path, fake_embeddings, monkeypatch, broken):
    pipeline.ingest_pdf(make_pdf(tmp_path / "a.pdf", "survivor"), "keep.pdf")

    def boom(*a, **k):
        raise RuntimeError("provider down")
    monkeypatch.setattr(pipeline, broken, boom)
    with pytest.raises(RuntimeError):
        pipeline.ingest_pdf(make_pdf(tmp_path / "b.pdf", "other"), "keep.pdf")
    docs = [d["text"] for d in vs.get_all_documents() if d["metadata"]["source"] == "keep.pdf"]
    assert docs and "survivor" in " ".join(docs)


def test_unreadable_file_reports_errors(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    result = pipeline.ingest_pdf(bad)
    assert result["chunks_stored"] == 0 and result["errors"]


def test_image_only_page_is_reported_when_ocr_is_missing(tmp_path, monkeypatch):
    from PIL import Image
    from reportlab.pdfgen.canvas import Canvas
    img = tmp_path / "i.png"
    Image.new("RGB", (200, 200), "red").save(img)
    c = Canvas(str(tmp_path / "scan.pdf"))
    c.drawImage(str(img), 50, 50)
    c.save()
    monkeypatch.setattr(pipeline, "ocr_unavailable_reason", lambda: "OCR unavailable")
    chunks, info = pipeline.extract_chunks(tmp_path / "scan.pdf", "scan.pdf")
    assert chunks == []
    assert "image-only" in info["errors"][0] and "OCR unavailable" in info["errors"][0]


# ── reingest.py ───────────────────────────────────────────────────────

def test_reingest_cli(tmp_path, fake_embeddings, monkeypatch, capsys):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    make_pdf(uploads / "cli.pdf")
    monkeypatch.setattr(config, "UPLOAD_DIR", uploads)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    live_before = vs.list_sources()

    def forbidden(*a, **k):
        raise AssertionError("must not touch live state")
    for name in ("build_index", "save_images", "delete_images_for_source"):
        monkeypatch.setattr(pipeline, name, forbidden)

    assert reingest.main(["--collection", "t_v2", "--workers", "1"]) == 0
    assert not vs.has_source("cli.pdf", "t_v2"), "dry run must not write"

    reingest.main(["--collection", "t_v2", "--apply", "--workers", "1"])
    assert vs.has_source("cli.pdf", "t_v2")
    assert vs.list_sources() == live_before
    capsys.readouterr()
    reingest.main(["--collection", "t_v2", "--apply", "--workers", "1"])
    assert "already done" in capsys.readouterr().out

    with pytest.raises(SystemExit):
        reingest.main(["--collection", config.COLLECTION_NAME, "--apply"])


def test_embedding_text_carries_document_and_section():
    chunk = {"text": "Set it in the menu.",
             "metadata": {"source": "Store_Admin  Guide.pdf", "section_title": "Warehouses"}}
    assert pipeline.embedding_text(chunk) == "Store Admin Guide > Warehouses\n\nSet it in the menu."
    chunk["metadata"]["section_title"] = ""
    assert pipeline.embedding_text(chunk).startswith("Store Admin Guide\n\n")


def test_reingest_reads_files_in_parallel(tmp_path, fake_embeddings, monkeypatch, capsys):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    for name in ("p1.pdf", "p2.pdf", "p3.pdf"):
        make_pdf(uploads / name, name.replace(".pdf", "marker"))
    monkeypatch.setattr(config, "UPLOAD_DIR", uploads)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    reingest.main(["--collection", "t_par", "--apply", "--workers", "2"])
    for name in ("p1.pdf", "p2.pdf", "p3.pdf"):
        assert vs.has_source(name, "t_par")
    out = capsys.readouterr().out
    assert "[3/3]" in out and "FAILED" not in out


def test_page_drawn_as_vector_paths_counts_as_scanned(tmp_path, monkeypatch):
    from reportlab.pdfgen.canvas import Canvas
    c = Canvas(str(tmp_path / "vector.pdf"))
    for i in range(8):                     # glyphs drawn as paths: no text layer, no image
        c.line(50 + 10 * i, 700, 55 + 10 * i, 720)
    c.save()
    monkeypatch.setattr(pipeline, "ocr_unavailable_reason", lambda: "OCR unavailable")
    _, info = pipeline.extract_chunks(tmp_path / "vector.pdf", "vector.pdf")
    assert "image-only" in info["errors"][0]


@pytest.mark.skipif(bool(__import__("multimodal.ocr", fromlist=["x"]).ocr_unavailable_reason()),
                    reason="Tesseract is not installed")
def test_scanned_pages_are_read_with_ocr(tmp_path):
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.pdfgen.canvas import Canvas
    img = Image.new("RGB", (1700, 300), "white")
    try:
        font = ImageFont.truetype("arial.ttf", 60)
    except OSError:
        font = ImageFont.load_default(size=60)
    ImageDraw.Draw(img).text((40, 100), "Inventaire du magasin principal", fill="black", font=font)
    img.save(tmp_path / "scan.png")
    c = Canvas(str(tmp_path / "scan.pdf"))
    for _ in range(3):
        c.drawImage(str(tmp_path / "scan.png"), 20, 500, width=560, height=100)
        c.showPage()
    c.save()
    chunks, info = pipeline.extract_chunks(tmp_path / "scan.pdf", "scan.pdf")
    assert "Inventaire" in " ".join(ch["text"] for ch in chunks), info


def test_reingest_reuses_cached_extraction(tmp_path, fake_embeddings, monkeypatch):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    make_pdf(uploads / "c.pdf", "cachedmarker")
    monkeypatch.setattr(config, "UPLOAD_DIR", uploads)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    reingest.main(["--collection", "t_cache", "--workers", "1"])          # dry run fills the cache

    def forbidden(*a, **k):
        raise AssertionError("extraction should come from the cache")
    monkeypatch.setattr(reingest, "extract_chunks", forbidden)
    reingest.main(["--collection", "t_cache", "--apply", "--workers", "1"])
    assert vs.has_source("c.pdf", "t_cache")


# ── One writer per collection ─────────────────────────────────────────

def test_second_process_cannot_write_the_same_collection(tmp_path):
    import subprocess
    import sys
    vs.upsert_chunks([{"id": "w1", "text": "t", "metadata": {"source": "w.pdf", "page": 1}}],
                     [[0.1, 0.2, 0.3]], "writer_test")
    code = ("import infra.vector_store as vs\n"
            "try:\n"
            "    vs.upsert_chunks([{'id': 'w2', 'text': 't', 'metadata': {'source': 'w.pdf', 'page': 1}}],"
            " [[0.1, 0.2, 0.3]], 'writer_test')\n"
            "    print('WROTE')\n"
            "except vs.WriterConflict:\n"
            "    print('REFUSED')\n"
            "vs.upsert_chunks([{'id': 'o1', 'text': 't', 'metadata': {'source': 'o.pdf', 'page': 1}}],"
            " [[0.1, 0.2, 0.3]], 'other_collection')\n"
            "print('OTHER OK')\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         cwd=str(Path(__file__).resolve().parents[1]), timeout=300)
    assert "REFUSED" in out.stdout and "OTHER OK" in out.stdout, out.stderr[-2000:]


def test_verify_collection_detects_unreadable_vectors(monkeypatch):
    vs.upsert_chunks([{"id": f"v{i}", "text": "t", "metadata": {"source": "v.pdf", "page": 1}}
                      for i in range(5)], [[0.1, 0.2, float(i)] for i in range(5)], "verify_test")
    assert vs.verify_collection("verify_test") == {"rows": 5, "checked": 5, "unreadable": 0, "ok": True}
    assert vs.verify_collection("verify_test", sample=3)["ok"]

    real = vs.get_collection

    class Damaged:
        def __init__(self, col):
            self.col = col

        def __getattr__(self, name):
            return getattr(self.col, name)

        def get(self, ids=None, include=None, **kw):
            if include and "embeddings" in include and ids and "v3" in ids:
                raise RuntimeError("Error finding id")
            return self.col.get(ids=ids, include=include, **kw)

    monkeypatch.setattr(vs, "get_collection", lambda name=None: Damaged(real(name)))
    result = vs.verify_collection("verify_test")
    assert result["unreadable"] == 1 and not result["ok"]


def test_reingest_registers_indexed_files_without_a_record_as_shared():
    import reingest
    from core.files import file_meta
    file_meta.upsert("owned.pdf", 10, user_id="alice")
    reingest._register_unlisted([{"name": "owned.pdf", "chunks": 3, "pages": 1},
                                 {"name": "orphan.pdf", "chunks": 9, "pages": 4}])
    assert file_meta.get_file("owned.pdf")["user_id"] == "alice"     # owner kept
    orphan = file_meta.get_file("orphan.pdf")
    assert orphan["user_id"] is None and orphan["chunks"] == 9       # shared, searchable
    file_meta.remove("owned.pdf"); file_meta.remove("orphan.pdf")
