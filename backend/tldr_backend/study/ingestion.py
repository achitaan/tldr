"""Bounded append-only extraction; originals and prior page identities are retained."""

import hashlib
import io
from pathlib import Path

from django.core.files.base import ContentFile
from django.db import connection, transaction
from PIL import Image, ImageOps

from .models import Page, Source
from .preservation_models import PageExtractionProvenance, SourceExtractionVersion
from .retrieval import embedding, ensure_fts


MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 100
MAX_STAGED_BYTES = 256 * 1024 * 1024
EXTRACTOR_VERSION = "local-v2"
Image.MAX_IMAGE_PIXELS = 30_000_000


def tesseract_command():
    import os
    import shutil
    explicit = os.getenv("TESSERACT_CMD")
    # A path copied from another machine must not disable an installed Tesseract.
    found = (shutil.which(explicit) if explicit else None) or shutil.which("tesseract")
    standard = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    return found or (str(standard) if standard.is_file() else None)


def ocr_available():
    return bool(tesseract_command())


def ocr(image):
    if not ocr_available():
        return ""
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = tesseract_command()
    text = pytesseract.image_to_string(image, timeout=45)
    if not text.strip():
        text = pytesseract.image_to_string(image, config="--psm 11", timeout=45)
    return text[:100000]


def _encoded_image(image):
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((2400, 2400))
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue(), image.width, image.height


def _check_stage_budget(pages):
    size = sum(len(item.get("image_bytes", b"")) + len(item["text"].encode("utf-8")) for item in pages)
    if size > MAX_STAGED_BYTES:
        raise ValueError("Staged extraction exceeds the 256 MB safety limit.")


def _index_page_fts(page):
    ensure_fts()
    with connection.cursor() as cursor:
        cursor.execute("DELETE FROM study_page_fts WHERE rowid=%s", [page.id])
        cursor.execute("INSERT INTO study_page_fts(rowid,text,course) VALUES(%s,%s,%s)",
                       [page.id, page.text, page.source.course_id])


def _embed_page(page):
    vector = embedding(page.text)
    Page.objects.filter(pk=page.id).update(embedding=vector)


def _create_page(source, item, source_digest):
    page = Page(
        source=source,
        number=item["number"],
        text=item["text"][:100000],
        original_text=item["text"][:100000],
        width=item.get("width", 0),
        height=item.get("height", 0),
    )
    try:
        if item.get("image_bytes"):
            page.image.save(f"{source.id}-{item['number']}.png", ContentFile(item["image_bytes"]), save=False)
        page.save()
        PageExtractionProvenance.objects.create(page=page, method=item["provenance"], source_digest=source_digest)
        _index_page_fts(page)
        return page
    except Exception:
        if page.image:
            page.image.delete(save=False)
        raise


def make_page(source, number, text, image=None, provenance="unknown"):
    """Compatibility helper for authored pages; ingestion uses staged commits."""
    item = {"number": number, "text": text, "provenance": provenance}
    if image is not None:
        item["image_bytes"], item["width"], item["height"] = _encoded_image(image)
    page = _create_page(source, item, source.digest or "0" * 64)
    _embed_page(page)
    return page


def clear_pages(source):
    raise ValueError("Destructive page replacement is disabled; create a new source extraction version.")


def _version_for(source, input_digest, extractor_version):
    try:
        return source.extraction_version
    except SourceExtractionVersion.DoesNotExist:
        legacy = source.pages.exists()
        return SourceExtractionVersion.objects.create(
            source=source,
            number=1,
            predecessor=None,
            input_digest=(source.digest if legacy and len(source.digest) == 64 else input_digest),
            extractor_version="legacy" if legacy else extractor_version,
        )


def commit_extraction(source, *, input_digest, pages, extractor_version=EXTRACTOR_VERSION,
                      original_bytes=None, original_name=None, updates=None,
                      cancelled=lambda: False):
    """Commit a complete run or return an identical ready lineage version."""
    if not pages:
        raise ValueError("Extraction produced no pages.")
    if len(pages) > MAX_PAGES:
        raise ValueError(f"Extraction exceeds {MAX_PAGES} pages.")
    updates = dict(updates or {})
    created_files = []
    committed_page_ids = []
    try:
        with transaction.atomic():
            locked = Source.objects.select_for_update().get(pk=source.pk)
            base_version = _version_for(locked, input_digest, extractor_version)
            identical = (
                SourceExtractionVersion.objects.select_related("source")
                .filter(lineage=base_version.lineage, input_digest=input_digest,
                        extractor_version=extractor_version, source__status="ready")
                .order_by("-number").first()
            )
            if identical:
                return identical.source

            if locked.pages.exists():
                latest = (SourceExtractionVersion.objects.select_related("source")
                          .filter(lineage=base_version.lineage).order_by("-number").first())
                target = Source(
                    course=locked.course,
                    title=updates.get("title", locked.title),
                    kind=locked.kind,
                    source_url=locked.source_url,
                    fetched_url=updates.get("fetched_url", locked.fetched_url),
                    fetched_at=updates.get("fetched_at", locked.fetched_at),
                    extraction_notes=updates.get("extraction_notes", locked.extraction_notes),
                    status="queued",
                    digest=input_digest,
                )
                if original_bytes is None:
                    if not locked.original:
                        raise ValueError("Source original is missing.")
                    locked.original.open("rb")
                    try:
                        original_bytes = locked.original.read(MAX_BYTES + 1)
                    finally:
                        locked.original.close()
                    if len(original_bytes) > MAX_BYTES:
                        raise ValueError("File exceeds 20 MB.")
                    original_name = Path(locked.original.name).name
                target.original.save(original_name or "source.bin", ContentFile(original_bytes), save=False)
                created_files.append(target.original)
                target.save()
                SourceExtractionVersion.objects.create(
                    source=target, lineage=base_version.lineage, number=latest.number + 1,
                    predecessor=latest.source, input_digest=input_digest,
                    extractor_version=extractor_version,
                )
            else:
                target = locked
                if original_bytes is not None and not target.original:
                    target.original.save(original_name or "source.bin", ContentFile(original_bytes), save=False)
                    created_files.append(target.original)
                for field, value in updates.items():
                    setattr(target, field, value)
                target.digest = input_digest
                target.status, target.error = "queued", ""
                target.save()
                base_version.input_digest = input_digest
                base_version.extractor_version = extractor_version
                base_version.save(update_fields=["input_digest", "extractor_version"])

            for item in pages:
                if cancelled():
                    raise InterruptedError("Cancelled.")
                page = _create_page(target, item, input_digest)
                committed_page_ids.append(page.id)
                if page.image:
                    created_files.append(page.image)
            target.status, target.error = "ready", ""
            target.save(update_fields=["status", "error"])
            if target.pk != locked.pk and locked.status != "ready":
                locked.status = "error"
                locked.error = f"This incomplete extraction was preserved; use source version {target.id}."
                locked.save(update_fields=["status", "error"])
    except Exception:
        for field in reversed(created_files):
            try:
                field.delete(save=False)
            except (OSError, ValueError):
                pass
        raise
    for page in Page.objects.filter(pk__in=committed_page_ids).select_related("source"):
        if cancelled():
            break
        _embed_page(page)
    return target


def ingest(source, cancelled=lambda: False):
    if source.kind == "web":
        from .web_ingestion import ingest_web
        return ingest_web(source, cancelled)
    if not source.original:
        raise ValueError("Source original is missing.")
    source.original.open("rb")
    try:
        original_bytes = source.original.read(MAX_BYTES + 1)
    finally:
        source.original.close()
    if len(original_bytes) > MAX_BYTES:
        raise ValueError("File exceeds 20 MB.")
    digest = hashlib.sha256(original_bytes).hexdigest()
    pages = []
    if source.kind == "pdf":
        import pypdfium2 as pdfium
        document = pdfium.PdfDocument(io.BytesIO(original_bytes))
        try:
            if len(document) > MAX_PAGES:
                raise ValueError("PDF exceeds 100 pages; split it before importing.")
            for index in range(len(document)):
                if cancelled():
                    raise InterruptedError("Cancelled.")
                pdf_page = document[index]
                try:
                    text_page = pdf_page.get_textpage()
                    try:
                        text = text_page.get_text_range()
                    finally:
                        text_page.close()
                    width, height = pdf_page.get_size()
                    bitmap = pdf_page.render(scale=min(2, 2400 / max(width, height)))
                    try:
                        image = bitmap.to_pil().copy()
                    finally:
                        bitmap.close()
                    provenance = "embedded"
                    if not text.strip():
                        text, provenance = ocr(image), "ocr"
                    image_bytes, pixel_width, pixel_height = _encoded_image(image)
                    pages.append({"number": index + 1, "text": text, "image_bytes": image_bytes,
                                  "width": pixel_width, "height": pixel_height,
                                  "provenance": provenance})
                    _check_stage_budget(pages)
                finally:
                    pdf_page.close()
        finally:
            document.close()
    elif source.kind == "image":
        with Image.open(io.BytesIO(original_bytes)) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((2400, 2400))
            text = ocr(image)
            image_bytes, width, height = _encoded_image(image)
        pages.append({"number": 1, "text": text, "image_bytes": image_bytes,
                      "width": width, "height": height, "provenance": "ocr"})
        _check_stage_budget(pages)
    elif source.kind == "text":
        text = original_bytes.decode("utf-8-sig")
        if len(text) > 500000:
            raise ValueError("Text exceeds 500,000 characters.")
        chunks = [text[index:index + 12000] for index in range(0, len(text), 12000)] or [""]
        for index, chunk in enumerate(chunks, 1):
            if cancelled():
                raise InterruptedError("Cancelled.")
            pages.append({"number": index, "text": chunk, "provenance": "source_text"})
        _check_stage_budget(pages)
    else:
        raise ValueError("Unsupported file type.")
    if cancelled():
        raise InterruptedError("Cancelled.")
    return commit_extraction(
        source, input_digest=digest, pages=pages, original_bytes=original_bytes,
        original_name=Path(source.original.name).name, cancelled=cancelled,
    )
