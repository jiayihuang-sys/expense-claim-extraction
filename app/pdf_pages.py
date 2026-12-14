"""Renders the first pages of a PDF receipt as images the model can read."""
from __future__ import annotations

import re
from io import BytesIO

import pypdfium2 as pdfium
from PIL import Image

MAX_PAGES = 3
SCALE = 2.0  # 144 dpi: a PDF point is 1/72 inch

_CANNOT_OPEN = ("Can't open this PDF: it is damaged or password-protected. "
                "Save or screenshot the receipt as an image and upload that.")
_NO_PAGES = "This PDF has no pages."
_EMPTY_PAGE_TREE = re.compile(rb"/Count\s*0(?![\d.])")
_PAGE_OBJECT = re.compile(rb"/Type\s*/Page(?![a-zA-Z])")


class PdfError(ValueError):
    """The PDF cannot be read. The message is shown to the user."""


def is_pdf(data: bytes) -> bool:
    """Decides by content: the PDF header anywhere in the first 1024 bytes."""
    return b"%PDF-" in data[:1024]


def render_pages(data: bytes, max_pages: int = MAX_PAGES, scale: float = SCALE) -> list[Image.Image]:
    """Pages 1 to max_pages, in order, each rendered at scale and converted to RGB."""
    try:
        doc = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        if _declares_no_pages(data):
            raise PdfError(_NO_PAGES) from exc
        raise PdfError(_CANNOT_OPEN) from exc
    try:
        if len(doc) == 0:
            raise PdfError(_NO_PAGES)
        return [_render(doc, index, scale) for index in range(min(len(doc), max_pages))]
    finally:
        doc.close()


def _declares_no_pages(data: bytes) -> bool:
    """PDFium refuses to load an empty page tree, and its error code is left over from the
    previous failure, so the bytes decide: a /Pages node with /Count 0 and no /Page object."""
    return (_EMPTY_PAGE_TREE.search(data) is not None) and _PAGE_OBJECT.search(data) is None


def _render(doc: pdfium.PdfDocument, index: int, scale: float) -> Image.Image:
    page = None
    try:
        page = doc[index]
        bitmap = page.render(scale=scale)
        try:
            return bitmap.to_pil().convert("RGB")
        finally:
            bitmap.close()
    except pdfium.PdfiumError as exc:
        raise PdfError(_CANNOT_OPEN) from exc
    finally:
        if page is not None:
            page.close()


def stack(pages: list[Image.Image]) -> Image.Image:
    """One page unchanged; several pages top to bottom on white, as wide as the widest."""
    if len(pages) == 1:
        return pages[0]
    stacked = Image.new("RGB", (max(p.width for p in pages), sum(p.height for p in pages)), "white")
    top = 0
    for page in pages:
        stacked.paste(page, (0, top))
        top += page.height
    return stacked


def png_bytes(image: Image.Image) -> bytes:
    out = BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()
