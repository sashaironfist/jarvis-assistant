"""Files you give Jarvis (attach button, drag and drop, or paste): turned into something the AI can read.

  text, code, data   read as text (CSV, JSON, logs, scripts, web pages, emails, notebooks...)
  documents          Word, PowerPoint, Excel, OpenDocument, EPUB, RTF and PDF: their text
  pictures           shrunk and shown to the AI, which can see
  audio              written out with the speech recogniser
  video              a few frames to look at, plus what's said in it
  zip files          what's inside

Everything stays on this PC. To stay quick on a laptop, a long file isn't pasted whole into the AI's
message: it gets the beginning, and finds the rest with the read_file tool (a search, or a part number).
"""

import email
import email.policy
import html
import json
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path

MAX_TEXT_BYTES = 8 * 1024 * 1024     # read at most this much of a text file
MAX_TEXT_CHARS = 400_000             # keep at most this much text from any file
PART_CHARS = 4000                    # read_file hands out the text in parts this big
MAX_AUDIO_SECONDS = 30 * 60          # transcribe at most half an hour
VIDEO_FRAMES = 4
IMAGE_SIDE = 1024

TEXT = {".txt", ".md", ".markdown", ".rst", ".log", ".ini", ".cfg", ".conf", ".toml", ".yaml", ".yml", ".json",
        ".jsonl", ".csv", ".tsv", ".xml", ".srt", ".vtt", ".tex", ".bib", ".sql", ".env", ".properties",
        ".py", ".pyw", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".java", ".kt", ".c", ".h", ".cpp", ".hpp", ".cc",
        ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".lua", ".r", ".m", ".pl", ".sh", ".bash", ".ps1", ".psm1",
        ".bat", ".cmd", ".vbs", ".css", ".scss", ".less", ".vue", ".svelte", ".dart", ".scala", ".hs", ".gd",
        ".gitignore", ".dockerfile", ".reg", ".nfo", ".lrc", ".gcode", ".obj", ".mtl", ".stl"}
WEB = {".html", ".htm", ".xhtml", ".svg"}
IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".ico", ".jfif", ".avif"}
AUDIO = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".opus", ".aac", ".wma", ".aiff", ".aif", ".amr"}
VIDEO = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".m4v", ".flv", ".mpg", ".mpeg", ".3gp", ".ts"}
ARCHIVES = {".zip", ".jar", ".apk", ".whl", ".nupkg"}


class Attachment:
    def __init__(self, name, kind, size=0, text="", images=(), note=""):
        self.name, self.kind, self.size = name, kind, size
        self.text = (text or "")[:MAX_TEXT_CHARS]
        self.images = list(images)   # JPEG bytes
        self.note = note             # a short line about it: "12 pages", "3 min 20 s", "1920 x 1080"

    @property
    def parts(self):
        return max(1, -(-len(self.text) // PART_CHARS))

    def summary(self):
        bits = [self.kind, _size(self.size)] + ([self.note] if self.note else [])
        return ", ".join(b for b in bits if b)

    def for_prompt(self, limit):
        head = f"--- File: {self.name} ({self.summary()}) ---"
        if not self.text:
            body = "(The picture is attached to this message, so you can see it.)" if self.images else "(Nothing readable inside.)"
            return f"{head}\n{body}"
        if len(self.text) <= limit:
            return f"{head}\n{self.text}"
        cut = self.text[:limit].rsplit("\n", 1)[0] if "\n" in self.text[limit // 2:limit] else self.text[:limit]
        return (f"{head}\n{cut}\n[... that's the first {len(cut):,} of {len(self.text):,} characters. "
                f"Use read_file with name \"{self.name}\" and a phrase to find, or a part number "
                f"(1 to {self.parts}), to read more.]")

    def read(self, find="", part=None):
        """For the read_file tool: the parts that best match `find`, or part number `part`."""
        if not self.text:
            return f"{self.name} has no text to read" + (" (it's a picture)." if self.images else ".")
        chunks = [self.text[i:i + PART_CHARS] for i in range(0, len(self.text), PART_CHARS)]
        if find:
            words = [w for w in re.findall(r"\w+", find.lower()) if len(w) > 2] or [find.lower()]
            scored = sorted(((sum(c.lower().count(w) for w in words), i) for i, c in enumerate(chunks)), reverse=True)
            best = [i for score, i in scored[:2] if score > 0]
            if not best:
                return f"Nothing in {self.name} matches \"{find}\". It has {len(chunks)} parts; ask for one by number."
            return "\n\n".join(f"[{self.name}, part {i + 1} of {len(chunks)}]\n{chunks[i]}" for i in sorted(best))
        n = min(max(int(part or 1), 1), len(chunks))
        return f"[{self.name}, part {n} of {len(chunks)}]\n{chunks[n - 1]}"


class Shelf:
    """The files attached in this session, so the AI can come back to them."""

    def __init__(self, keep=20):
        self.keep, self.files = keep, {}

    def add(self, attachment):
        name, n = attachment.name, 2
        while name in self.files and self.files[name] is not attachment:
            stem, dot, ext = attachment.name.rpartition(".")
            name = f"{stem} ({n}).{ext}" if dot else f"{attachment.name} ({n})"
            n += 1
        attachment.name = name
        self.files[name] = attachment
        while len(self.files) > self.keep:
            self.files.pop(next(iter(self.files)))
        return attachment

    def find(self, name):
        if name in self.files:
            return self.files[name]
        low = name.lower().strip()
        hits = [f for n, f in self.files.items() if low in n.lower()]
        return hits[-1] if hits else None


# ---------------------------------------------------------------- reading

def read(path, transcribe=None):
    """Turn a file into an Attachment. transcribe(path, max_seconds) -> text, for audio and video."""
    path = Path(path)
    ext = path.suffix.lower() if path.suffix else "." + path.name.lower()
    size = path.stat().st_size
    name = path.name
    try:
        if ext in IMAGES:
            jpeg, w, h = _picture(path)
            return Attachment(name, "picture", size, images=[jpeg], note=f"{w} x {h}")
        if ext in AUDIO:
            return _audio(path, name, size, transcribe)
        if ext in VIDEO:
            return _video(path, name, size, transcribe)
        if ext == ".pdf":
            text, pages = _pdf(path)
            return Attachment(name, "PDF", size, text, note=_count(pages, "page") if pages else "")
        if ext in (".docx", ".docm", ".dotx"):
            return Attachment(name, "Word document", size, _docx(path))
        if ext in (".pptx", ".ppsx"):
            text, slides = _pptx(path)
            return Attachment(name, "PowerPoint", size, text, note=_count(slides, "slide"))
        if ext in (".xlsx", ".xlsm"):
            text, sheets = _xlsx(path)
            return Attachment(name, "spreadsheet", size, text, note=_count(sheets, "sheet"))
        if ext in (".odt", ".ods", ".odp"):
            return Attachment(name, "OpenDocument", size, _odf(path))
        if ext == ".epub":
            return Attachment(name, "e-book", size, _epub(path))
        if ext == ".rtf":
            return Attachment(name, "document", size, _rtf(_text(path)))
        if ext == ".eml":
            return Attachment(name, "email", size, _eml(path))
        if ext == ".ipynb":
            return Attachment(name, "notebook", size, _notebook(path))
        if ext in WEB:
            return Attachment(name, "web page" if ext != ".svg" else "SVG picture", size, _html_text(_text(path)))
        if ext in ARCHIVES or zipfile.is_zipfile(path) and ext not in TEXT:
            return Attachment(name, "zip file", size, _zip(path))
        if ext in (".csv", ".tsv"):
            text = _text(path)
            facts = table_facts(text, "\t" if ext == ".tsv" else None)
            return Attachment(name, "table", size, (facts + "\n\n" if facts else "") + text,
                              note=_count(max(0, len(text.splitlines()) - 1), "row"))
        if ext in TEXT or _looks_like_text(path):
            text = _text(path)
            return Attachment(name, "code" if ext in _CODE else "text", size, text,
                              note=_count(len(text.splitlines()), "line"))
        return Attachment(name, "file", size, note=f"a {ext.lstrip('.').upper() or 'binary'} file I can't read inside")
    except Exception as e:  # a strange file must never crash Jarvis
        return Attachment(name, "file", size, note=f"couldn't be read ({type(e).__name__}: {str(e)[:120]})")


_CODE = TEXT - {".txt", ".md", ".markdown", ".rst", ".log", ".csv", ".tsv", ".srt", ".vtt", ".nfo", ".lrc"}


def _count(n, word):
    return f"{n:,} {word}" + ("" if n == 1 else "s")


def _size(n):
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("bytes", "KB") else f"{n:.1f} {unit}"
        n /= 1024


def _looks_like_text(path):
    with open(path, "rb") as f:
        head = f.read(4096)
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return True
    return b"\x00" not in head and sum(32 <= b < 127 or b in (9, 10, 13) or b >= 128 for b in head) > 0.95 * len(head)


def _decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("utf-8", errors="replace")


def _text(path):
    with open(path, "rb") as f:
        data = f.read(MAX_TEXT_BYTES)
    return _decode(data).replace("\r\n", "\n")


class _TextOnly(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table",
             "blockquote", "pre", "title"}

    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def _html_text(markup):
    p = _TextOnly()
    p.feed(markup)
    return _tidy("".join(p.out))


def _tidy(text):
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()


def _xml_text(xml, para_end, text_tag):
    """Text out of Office-style XML: a newline at each paragraph end, text from the text elements."""
    out = []
    for para in re.split(para_end, xml):
        bits = re.findall(rf"<{text_tag}(?:\s[^>]*)?>([^<]*)</{text_tag}>", para)
        line = "".join(bits)
        if "<w:tab/>" in para:
            line = line.replace("\t", " ")
        if line.strip():
            out.append(html.unescape(line))
    return "\n".join(out)


def _docx(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    xml = re.sub(r"<w:tab/>", "<w:t>\t</w:t>", xml)
    xml = re.sub(r"</w:tc>", "<w:t> | </w:t></w:tc>", xml)  # table cells side by side
    return _xml_text(xml, r"</w:p>", "w:t")


def _pptx(path):
    with zipfile.ZipFile(path) as z:
        slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                        key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)))
        out = [f"Slide {i}:\n" + _xml_text(z.read(n).decode("utf-8", errors="replace"), r"</a:p>", "a:t")
               for i, n in enumerate(slides, 1)]
    return "\n\n".join(out), len(slides)


def _xlsx(path, max_rows=3000):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            xml = z.read("xl/sharedStrings.xml").decode("utf-8", errors="replace")
            shared = [html.unescape("".join(re.findall(r"<t(?:\s[^>]*)?>([^<]*)</t>", si)))
                      for si in re.findall(r"<si>(.*?)</si>", xml, re.S)]
        titles = re.findall(r'<sheet [^>]*name="([^"]+)"', z.read("xl/workbook.xml").decode("utf-8", errors="replace"))
        sheets = sorted((n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)),
                        key=lambda n: int(re.search(r"sheet(\d+)", n).group(1)))
        out, rows_left = [], max_rows
        for i, n in enumerate(sheets):
            xml = z.read(n).decode("utf-8", errors="replace")
            lines = []
            for row in re.findall(r"<row[^>]*>(.*?)</row>", xml, re.S):
                cells = []
                for attrs, inner in re.findall(r"<c([^>]*)>(.*?)</c>", row, re.S):
                    v = re.search(r"<v>([^<]*)</v>", inner)
                    t = re.search(r'\st="(\w+)"', attrs)
                    if t and t.group(1) == "s" and v:
                        cells.append(shared[int(v.group(1))] if int(v.group(1)) < len(shared) else "")
                    elif t and t.group(1) == "inlineStr":
                        cells.append(html.unescape("".join(re.findall(r"<t[^>]*>([^<]*)</t>", inner))))
                    else:
                        cells.append(html.unescape(v.group(1)) if v else "")
                if any(cells):
                    lines.append("\t".join(cells))
                rows_left -= 1
                if rows_left <= 0:
                    lines.append("(more rows not shown)")
                    break
            title = titles[i] if i < len(titles) else f"Sheet {i + 1}"
            facts = table_facts("\n".join(lines), "\t")
            out.append(f"Sheet: {html.unescape(title)}\n" + (facts + "\n" if facts else "") + "\n".join(lines))
            if rows_left <= 0:
                break
    return "\n\n".join(out), len(sheets)


def table_facts(text, delimiter=None, max_rows=100_000):
    """Highest, lowest, total and average of each number column, worked out here, because small AIs
    often get sums and comparisons wrong. Rows are named by their first column."""
    import csv
    import io
    try:
        dialect = csv.excel_tab if delimiter == "\t" else csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)][:max_rows]
    if len(rows) < 3:
        return ""
    head, body = rows[0], rows[1:]
    out = []
    for col, title in enumerate(head):
        if col == 0:
            continue
        values = []
        for r in body:
            if col < len(r):
                cell = r[col].strip().replace(",", "").replace("£", "").replace("$", "").replace("€", "").rstrip("%")
                try:
                    values.append((float(cell), r[0].strip()))
                except ValueError:
                    pass
        if len(values) < max(2, len(body) // 2):
            continue  # mostly not numbers
        hi, lo = max(values), min(values)
        total = sum(v for v, _ in values)
        num = lambda x: f"{x:,.2f}".rstrip("0").rstrip(".")  # noqa: E731
        out.append(f"- {title.strip() or f'column {col + 1}'}: highest {num(hi[0])} ({hi[1]}), lowest {num(lo[0])} "
                   f"({lo[1]}), difference {num(hi[0] - lo[0])}, total {num(total)}, average {num(total / len(values))}")
    if not out:
        return ""
    return f"Quick facts (worked out exactly, {len(body)} rows):\n" + "\n".join(out)


def _odf(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("content.xml").decode("utf-8", errors="replace")
    xml = re.sub(r"</table:table-cell>", "\t", xml)
    xml = re.sub(r"</(text:p|text:h|table:table-row)>", "\n", xml)
    return _tidy(html.unescape(re.sub(r"<[^>]+>", "", xml)))


def _epub(path):
    with zipfile.ZipFile(path) as z:
        pages = sorted(n for n in z.namelist() if n.lower().endswith((".xhtml", ".html", ".htm")))
        return "\n\n".join(_html_text(z.read(n).decode("utf-8", errors="replace")) for n in pages)


def _rtf(text):
    text = re.sub(r"\\'([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("cp1252", "replace"), text)
    text = re.sub(r"\\(par|line)\b ?", "\n", text)
    text = re.sub(r"\{\\\*[^{}]*\}|\\[a-z]+-?\d* ?|[{}]", "", text)
    return _tidy(text)


def _eml(path):
    msg = email.message_from_bytes(path.read_bytes(), policy=email.policy.default)
    head = "\n".join(f"{k}: {msg[k]}" for k in ("From", "To", "Date", "Subject") if msg[k])
    body = msg.get_body(preferencelist=("plain", "html"))
    text = body.get_content() if body else ""
    if body is not None and body.get_content_type() == "text/html":
        text = _html_text(text)
    files = [p.get_filename() for p in msg.iter_attachments() if p.get_filename()]
    return head + "\n\n" + text.strip() + (f"\n\nAttachments: {', '.join(files)}" if files else "")


def _notebook(path):
    nb = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for cell in nb.get("cells", []):
        src = "".join(cell.get("source", []))
        out.append(("# [markdown]\n" if cell.get("cell_type") == "markdown" else "# [code]\n") + src)
        for o in cell.get("outputs", []):
            txt = "".join(o.get("text", []) or (o.get("data", {}).get("text/plain") or []))
            if txt:
                out.append("# [output]\n" + txt[:2000])
    return "\n\n".join(out)


def _zip(path):
    with zipfile.ZipFile(path) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        lines = [f"{i.filename}  ({_size(i.file_size)})" for i in infos[:300]]
    more = f"\n... and {len(infos) - 300} more" if len(infos) > 300 else ""
    return f"{len(infos)} files inside:\n" + "\n".join(lines) + more


# ---------------------------------------------------------------- PDF

def _pdf(path):
    """(text, pages). Uses pypdf if it's installed; otherwise a simple built-in reader that handles most
    ordinary PDFs (not scanned ones, which are pictures of pages)."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return _pdf_simple(path)
    reader = PdfReader(str(path))
    pages = [f"[Page {i}]\n{(p.extract_text() or '').strip()}" for i, p in enumerate(reader.pages, 1)]
    return "\n\n".join(pages), len(reader.pages)


def _pdf_simple(path):
    import zlib
    data = path.read_bytes()
    pages = len(re.findall(rb"/Type\s*/Page\b", data))
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        raw = m.group(1)
        try:
            raw = zlib.decompress(raw)
        except zlib.error:
            pass
        if b"BT" not in raw:
            continue
        for block in re.findall(rb"BT(.*?)ET", raw, re.S):
            line = []
            for tj in re.finditer(rb"\((?:\\.|[^\\)])*\)|\[(?:[^\]])*\]\s*TJ|T\*|Td|TD|'", block):
                tok = tj.group(0)
                if tok in (b"T*", b"Td", b"TD", b"'"):
                    line.append(" ")
                    continue
                for s in re.findall(rb"\(((?:\\.|[^\\)])*)\)", tok) if tok.startswith(b"[") else [tok[1:-1]]:
                    line.append(_pdf_string(s))
            text = re.sub(r"\s+", " ", "".join(line)).strip()
            if text:
                out.append(text)
    text = "\n".join(out)
    if not text.strip():
        text = ""
    return text, pages


def _pdf_string(s):
    s = re.sub(rb"\\([nrtbf()\\])", lambda m: {b"n": b"\n", b"r": b"", b"t": b"\t", b"b": b"", b"f": b""}.get(
        m.group(1), m.group(1)), s)
    s = re.sub(rb"\\(\d{1,3})", lambda m: bytes([int(m.group(1), 8) & 255]), s)
    return s.decode("cp1252", errors="replace")


# ---------------------------------------------------------------- pictures, sound, video (PyAV)

def _picture(path):
    import av
    from .pc import jpeg_from_frame
    with av.open(str(path)) as box:
        frame = next(box.decode(video=0))
        return jpeg_from_frame(frame, IMAGE_SIDE), frame.width, frame.height


def _duration(box):
    if box.duration:
        return box.duration / 1_000_000
    s = box.streams[0]
    return float(s.duration * s.time_base) if s.duration and s.time_base else 0


def _clock(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min {s} s" if m else f"{s} s"


def _audio(path, name, size, transcribe):
    import av
    with av.open(str(path)) as box:
        length = _duration(box)
    if not transcribe:
        return Attachment(name, "audio", size, note=f"{_clock(length)}, can't be transcribed here")
    text = transcribe(path, MAX_AUDIO_SECONDS)
    note = _clock(length) + (" (first 30 minutes transcribed)" if length > MAX_AUDIO_SECONDS else "")
    return Attachment(name, "audio", size, "What's said:\n" + text if text else "", note=note)


def _video(path, name, size, transcribe):
    import av
    from .pc import jpeg_from_frame
    frames = []
    with av.open(str(path)) as box:
        length = _duration(box)
        stream = box.streams.video[0]
        width, height = stream.codec_context.width, stream.codec_context.height
        has_sound = bool(box.streams.audio)
        for i in range(VIDEO_FRAMES):
            at = length * (i + 0.5) / VIDEO_FRAMES
            try:
                box.seek(int(at / stream.time_base), stream=stream)
                frames.append(jpeg_from_frame(next(box.decode(stream)), 768))
            except (StopIteration, av.error.FFmpegError):
                break
    text = ""
    if has_sound and transcribe:
        said = transcribe(path, MAX_AUDIO_SECONDS)
        text = f"What's said:\n{said}" if said else "(No speech in it.)"
    note = f"{_clock(length)}, {width} x {height}, {len(frames)} frames from it are attached, in order"
    return Attachment(name, "video", size, text, images=frames, note=note)
