from io import BytesIO

import pypdfium2 as pdfium
import pytest

import pdf_pages


def blank_pdf(pages: int, width: float = 200, height: float = 300) -> bytes:
    doc = pdfium.PdfDocument.new()
    try:
        for _ in range(pages):
            doc.new_page(width, height).close()
        out = BytesIO()
        doc.save(out)
        return out.getvalue()
    finally:
        doc.close()


def test_five_page_pdf_renders_three_rgb_pages():
    pages = pdf_pages.render_pages(blank_pdf(5))
    assert [(p.size, p.mode) for p in pages] == [((400, 600), "RGB")] * 3
    assert pdf_pages.stack(pages).size == (400, 1800)


def test_one_page_pdf_stacks_to_the_same_image():
    pages = pdf_pages.render_pages(blank_pdf(1))
    assert [p.size for p in pages] == [(400, 600)]
    assert pdf_pages.stack(pages) is pages[0]


def test_stack_uses_the_widest_page_on_white():
    from PIL import Image

    narrow = Image.new("RGB", (10, 5), "black")
    wide = Image.new("RGB", (20, 5), "black")
    stacked = pdf_pages.stack([narrow, wide])
    assert stacked.size == (20, 10)
    assert stacked.mode == "RGB"
    assert stacked.getpixel((15, 2)) == (255, 255, 255)
    assert stacked.getpixel((15, 7)) == (0, 0, 0)


def test_broken_pdf_raises_advice():
    with pytest.raises(pdf_pages.PdfError) as info:
        pdf_pages.render_pages(b"%PDF-1.4 not really a pdf")
    assert str(info.value) == ("Can't open this PDF: it is damaged or password-protected. "
                               "Save or screenshot the receipt as an image and upload that.")
    assert issubclass(pdf_pages.PdfError, ValueError)


def test_pdf_with_leading_junk_is_detected_and_renders():
    data = b"x" * 40 + blank_pdf(1)
    assert pdf_pages.is_pdf(data)
    assert len(pdf_pages.render_pages(data)) == 1


def test_non_pdf_bytes_are_not_a_pdf():
    assert not pdf_pages.is_pdf(b"\xff\xd8 jpeg")
    assert not pdf_pages.is_pdf(b"x" * 1024 + b"%PDF-1.4")


def test_pdf_without_pages_is_refused():
    with pytest.raises(pdf_pages.PdfError, match="^This PDF has no pages.$"):
        pdf_pages.render_pages(blank_pdf(0))


def test_png_bytes_writes_a_png():
    page = pdf_pages.render_pages(blank_pdf(1))[0]
    assert pdf_pages.png_bytes(page).startswith(b"\x89PNG")


def test_limits_are_three_pages_at_144_dpi():
    assert (pdf_pages.MAX_PAGES, pdf_pages.SCALE) == (3, 2.0)


def test_pdf_without_pages_is_refused_after_a_broken_one():
    # PDFium keeps the previous failure's error code, so the order of uploads must not matter.
    with pytest.raises(pdf_pages.PdfError):
        pdf_pages.render_pages(b"%PDF-1.4 broken")
    with pytest.raises(pdf_pages.PdfError, match="^This PDF has no pages.$"):
        pdf_pages.render_pages(blank_pdf(0))


def test_truncated_pdf_with_pages_raises_advice():
    with pytest.raises(pdf_pages.PdfError, match="upload that"):
        pdf_pages.render_pages(blank_pdf(2)[:-60])
