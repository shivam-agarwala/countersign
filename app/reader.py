"""Turns a PDF into words with positions. Pages with a text layer are read directly. Scans and photographs go through
text recognition. Both give the same output, so nothing after this needs to know which one ran."""
import io, re, threading
from collections import OrderedDict
from dataclasses import dataclass, field

_ONE = threading.Lock()  # one document at a time: pdfium is not thread safe, and a small server cannot hold several pages in memory
DPI, SCAN_DPI, LONGEST, SCAN_PAGES = 120, 170, 2200, 6  # sharper only when text recognition needs it. LONGEST caps poster-sized pages, in pixels
_recent = OrderedDict()  # the last few documents read, so a file checked when it was attached is not read again on submission


class UnreadableDocument(Exception):
    """The file cannot be processed. The message is shown to the vendor."""


@dataclass
class Word:
    text: str; page: int; x0: float; y0: float; x1: float; y1: float  # positions are 0..1 fractions of the page


@dataclass
class Document:
    pages: int
    lines: list = field(default_factory=list)      # list[list[Word]]
    scanned: dict = field(default_factory=dict)    # {page: [quarter turns, small angle]} for pages read by text recognition
    made_with: str = ""                            # software recorded in the file. A hint only: easy to remove and easy to fake
    source: bytes = b""

    @property
    def text(self): return "\n".join(" ".join(w.text for w in l) for l in self.lines)
    @property
    def numbers(self): return sorted({l[0].page for l in self.lines})
    @property
    def method(self): return "ocr" if any(p in self.scanned for p in self.numbers) else "text"
    def only(self, pages): return Document(self.pages, [l for l in self.lines if l[0].page in pages], self.scanned, self.made_with, self.source)


def group_lines(words):
    lines = []
    for w in sorted(words, key=lambda w: (w.page, (w.y0 + w.y1) / 2)):
        mid, last = (w.y0 + w.y1) / 2, lines[-1] if lines else None
        if last and last[0].page == w.page and abs(mid - (last[0].y0 + last[0].y1) / 2) < 0.006: last.append(w)
        else: lines.append([w])
    return [sorted(l, key=lambda w: w.x0) for l in lines]


def _ocr(img, page, mode=6):
    """Returns (score, lines, confident words, whether any word came out doubtful). mode is how the page is laid out: 6 one block, 4 columns."""
    import pytesseract
    d = pytesseract.image_to_data(img, config=f"--oem 1 --psm {mode}", output_type=pytesseract.Output.DICT, timeout=90)
    words, groups, (W, H) = [(i, t.strip().replace("§", "5"), float(c)) for i, (t, c) in enumerate(zip(d["text"], d["conf"])) if t.strip()], {}, img.size
    for i, t, conf in words:
        if conf < 20: continue
        w = Word(t, page, d["left"][i] / W, d["top"][i] / H, (d["left"][i] + d["width"][i]) / W, (d["top"][i] + d["height"][i]) / H)
        groups.setdefault((d["block_num"][i], d["par_num"][i], d["line_num"][i]), []).append(w)
    return sum(len(t) * c for _, t, c in words), group_lines([w for g in groups.values() for w in g]), sum(c >= 70 and len(re.sub(r"\W", "", t)) >= 4 for _, t, c in words), any(c < 60 and any(x.isalnum() for x in t) for _, t, c in words)


def _angle(img):
    """Photos are rarely square to the page. Finds the small angle at which the lines of text are sharpest."""
    from PIL import Image, ImageOps, ImageStat
    small = ImageOps.autocontrast(img.convert("L").resize((700, max(1, img.height * 700 // img.width)))); inner = small.point(lambda v: 255 if v < 110 else 0)
    def sharp(a): r = inner.rotate(a, Image.BILINEAR); return ImageStat.Stat(r.resize((1, r.height), Image.BOX)).var[0]
    best = max(range(-16, 17), key=lambda a: (sharp(a), -abs(a)))
    best = max((best + d / 2 for d in (-1, 0, 1)), key=lambda a: (sharp(a), -abs(a))); best = max((best + d / 10 for d in range(-4, 5)), key=lambda a: (sharp(a), -abs(a)))
    return 0 if abs(best) < 0.25 else best


def _turn(img, quarters, angle):
    from PIL import Image
    if quarters: img = img.transpose({1: Image.ROTATE_90, 2: Image.ROTATE_180, 3: Image.ROTATE_270}[quarters])
    return img.rotate(angle, Image.BICUBIC, fillcolor=(255, 255, 255)) if angle else img


def _read_scan(img, page):
    """Upright first. If little of it makes sense, the photo is probably sideways or upside down."""
    import pytesseract
    def attempt(q): im = _turn(img, q, 0); turn = [q, _angle(im)]; return _ocr(_turn(im, 0, turn[1]).convert("L"), page), turn
    best = attempt(0)
    if best[0][2] < 8:
        try: guess = (4 - int(re.search(r"Rotate: (\d+)", pytesseract.image_to_osd(img)).group(1)) // 90) % 4  # which way up does it look
        except Exception: guess = 0  # too little text to tell
        for q in dict.fromkeys(x for x in (guess, 3, 1, 2) if x):
            best = max(best, attempt(q), key=lambda r: r[0][2])
            if best[0][2] >= 8: break
    read, turn = best
    if read[3]: read = max(read, _ocr(_turn(img, *turn).convert("L"), page, 4), key=lambda r: r[0])  # some words are doubtful: read it a second way and keep the surer result
    return read[1], turn


def _open(content):
    import pypdfium2 as pdfium
    try: return pdfium.PdfDocument(content)
    except Exception as e: raise UnreadableDocument("This PDF could not be opened. It may be damaged or password protected.") from e


def _picture(pdf, i, dpi): pg = pdf[i]; return pg.render(scale=min(dpi / 72, LONGEST / max(pg.get_size()))).to_pil().convert("RGB")


def read_document(content: bytes, max_pages=25) -> Document:
    import hashlib
    key = hashlib.sha256(content).hexdigest()
    with _ONE:
        if key not in _recent:
            _recent[key] = _read(content, max_pages)
            while len(_recent) > 24: _recent.popitem(last=False)
        _recent.move_to_end(key); return _recent[key]


def page_image(content, i, turn=None):
    """One page as a JPEG, turned the same way as when it was read, so marks land on the right words."""
    with _ONE:
        pdf = _open(content)
        try: im = _picture(pdf, i, SCAN_DPI if turn else DPI); im = _turn(im, *turn) if turn else im; b = io.BytesIO(); im.save(b, "JPEG", quality=85); return b.getvalue()
        finally: pdf.close()


def _read(content, max_pages):
    import pdfplumber
    pdf = _open(content)
    try:
        n = len(pdf); meta = pdf.get_metadata_dict(); made = " ".join(filter(None, [meta.get("Creator"), meta.get("Producer")]))[:120]
        if not n: raise UnreadableDocument("This PDF has no pages.")
        if n > max_pages: raise UnreadableDocument(f"This file has {n} pages. The limit is {max_pages}.")
        words = {i: [] for i in range(n)}
        try:
            with pdfplumber.open(io.BytesIO(content)) as p:
                for i, pg in enumerate(p.pages):
                    W, H = float(pg.width), float(pg.height)
                    words[i] = [Word(w["text"], i, w["x0"] / W, w["top"] / H, w["x1"] / W, w["bottom"] / H) for w in pg.extract_words(x_tolerance=1.5)]; pg.close()
        except Exception: pass  # a broken text layer is treated as a scan
        lines, scanned = [], {}
        for i in range(n):
            if len(words[i]) >= 12: lines += group_lines(words[i])
            elif len(scanned) < SCAN_PAGES: found, scanned[i] = _read_scan(_picture(pdf, i, SCAN_DPI), i); lines += found
    except UnreadableDocument: raise
    except Exception as e:
        if type(e).__name__ == "TesseractNotFoundError": raise RuntimeError("Tesseract is not installed, so scans and photos cannot be read. See the README.") from e
        raise UnreadableDocument("This document could not be read. A clearer copy is needed.") from e
    finally: pdf.close()
    if sum(map(len, lines)) < 8: raise UnreadableDocument("No readable text was found on this document. A clearer copy is needed.")
    return Document(n, lines, scanned, made, content)
