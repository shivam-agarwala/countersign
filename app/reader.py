"""Turns a PDF into words with positions. A PDF with a text layer is read directly. A scan goes through text
recognition. Both give the same output, so nothing after this needs to know which one ran."""
import threading
from dataclasses import dataclass, field

_ONE = threading.Lock()  # one document at a time: pdfium is not thread safe, and a small server cannot hold several pages in memory
DPI, SCAN_DPI, LONGEST = 120, 170, 2200  # sharper only when text recognition needs it. LONGEST caps poster-sized pages, in pixels


class UnreadableDocument(Exception):
    """The file cannot be processed. The message is shown to the vendor."""


@dataclass
class Word:
    text: str; page: int; x0: float; y0: float; x1: float; y1: float  # positions are 0..1 fractions of the page


@dataclass
class Document:
    pages: int
    method: str                                    # "text" or "ocr"
    lines: list = field(default_factory=list)      # list[list[Word]]
    images: list = field(default_factory=list)     # JPEG bytes, one per page
    made_with: str = ""                            # software recorded in the file. A hint only: easy to remove and easy to fake

    @property
    def text(self): return "\n".join(" ".join(w.text for w in l) for l in self.lines)


def group_lines(words):
    lines = []
    for w in sorted(words, key=lambda w: (w.page, (w.y0 + w.y1) / 2)):
        mid, last = (w.y0 + w.y1) / 2, lines[-1] if lines else None
        if last and last[0].page == w.page and abs(mid - (last[0].y0 + last[0].y1) / 2) < 0.006: last.append(w)
        else: lines.append([w])
    return [sorted(l, key=lambda w: w.x0) for l in lines]


def _ocr(img, page):
    """Reads the page as one block. If any word came out doubtful, reads it a second way and keeps the surer result."""
    import pytesseract
    def read(psm):
        d = pytesseract.image_to_data(img, config=f"--oem 1 --psm {psm}", output_type=pytesseract.Output.DICT, timeout=90)
        words = [(i, t.strip(), float(c)) for i, (t, c) in enumerate(zip(d["text"], d["conf"])) if t.strip()]
        return d, words, sum(len(t) * c for _, t, c in words), any(c < 60 and any(x.isalnum() for x in t) for _, t, c in words)
    best = read(6)
    if best[3]: best = max(best, read(4), key=lambda r: r[2])
    (d, words, _, _), groups, (W, H) = best, {}, img.size
    for i, t, conf in words:
        if conf < 20: continue
        w = Word(t, page, d["left"][i] / W, d["top"][i] / H, (d["left"][i] + d["width"][i]) / W, (d["top"][i] + d["height"][i]) / H)
        groups.setdefault((d["block_num"][i], d["par_num"][i], d["line_num"][i]), []).append(w)
    return group_lines([w for g in groups.values() for w in g])


def _straighten(img):
    """Photos are rarely square to the page. Turn it by the small angle at which the lines of text are sharpest."""
    from PIL import Image, ImageOps, ImageStat
    small = ImageOps.autocontrast(img.convert("L").resize((700, max(1, img.height * 700 // img.width)))); inner = small.point(lambda v: 255 if v < 110 else 0)
    def sharp(a): r = inner.rotate(a, Image.BILINEAR); return ImageStat.Stat(r.resize((1, r.height), Image.BOX)).var[0]
    best = max((a / 2 for a in range(-12, 13)), key=lambda a: (sharp(a), -abs(a)))
    best = max((best + d / 10 for d in range(-4, 5)), key=lambda a: (sharp(a), -abs(a)))
    return img if abs(best) < 0.25 else img.rotate(best, Image.BICUBIC, fillcolor=(255, 255, 255))


def _jpeg(img):
    import io
    b = io.BytesIO(); img.save(b, "JPEG", quality=85); return b.getvalue()


def read_document(content: bytes, max_pages=5) -> Document:
    with _ONE: return _read(content, max_pages)


def _read(content, max_pages):
    import io, pdfplumber, pypdfium2 as pdfium
    try:
        pdf = pdfium.PdfDocument(content); n = len(pdf)
        if n > max_pages: raise UnreadableDocument(f"This file has {n} pages. The limit is {max_pages}.")
        meta = pdf.get_metadata_dict(); made = " ".join(filter(None, [meta.get("Creator"), meta.get("Producer")]))[:120]
    except UnreadableDocument: raise
    except Exception as e: raise UnreadableDocument("This PDF could not be opened. It may be damaged or password protected.") from e
    if not n: raise UnreadableDocument("This PDF has no pages.")
    def page(i, dpi): pg = pdf[i]; return pg.render(scale=min(dpi / 72, LONGEST / max(pg.get_size()))).to_pil().convert("RGB")
    words = []
    try:
        with pdfplumber.open(io.BytesIO(content)) as p:
            for i, pg in enumerate(p.pages):
                W, H = float(pg.width), float(pg.height)
                words += [Word(w["text"], i, w["x0"] / W, w["top"] / H, w["x1"] / W, w["bottom"] / H) for w in pg.extract_words(x_tolerance=1.5)]
    except Exception: words = []  # a broken text layer is treated as a scan
    try:
        if len(words) >= 12: return Document(n, "text", group_lines(words), [_jpeg(page(i, DPI)) for i in range(n)], made)
        lines, jpegs = [], []
        for i in range(n): im = _straighten(page(i, SCAN_DPI)); lines += _ocr(im.convert("L"), i); jpegs.append(_jpeg(im))
    except Exception as e:
        if type(e).__name__ == "TesseractNotFoundError": raise RuntimeError("Tesseract is not installed, so scans and photos cannot be read. See the README.") from e
        raise UnreadableDocument("This document could not be read. A clearer copy is needed.") from e
    finally: pdf.close()
    if sum(map(len, lines)) < 8: raise UnreadableDocument("No readable text was found on this document. A clearer copy is needed.")
    return Document(n, "ocr", lines, jpegs, made)
